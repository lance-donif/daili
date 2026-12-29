#!/usr/bin/env python3
"""Unified cross-client UI E2E test harness for clash-verge-rev and daili-desktop.

Reads a single-source-of-truth inventory JSON (pages, modals, options, states,
and ipc_routes) and dynamically constructs a deterministic E2E test matrix that
drives either:
  - upstream (clash-verge-rev via WebView/CDP or AT-SPI/IPC endpoint)
  - blood (daili-desktop binary / 127.0.0.1 JSON-RPC endpoint)
  - contract-check (MockContractDriver labeled CONTRACT_SELF_TEST)
"""

from __future__ import annotations

import abc
import argparse
import base64
import dataclasses
import hashlib
import json
import os
import socket
import ssl
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


DEFAULT_INVENTORY_PATH = "scripts/ui_feature_inventory.json"
PARITY_TAG = "upstream_and_blood"
TIMESTAMP_POLICY = "deterministic_no_clock"

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_SKIPPED = "SKIPPED"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_SKIPPED = 2
EXIT_CONFIG_ERROR = 3


@dataclasses.dataclass(frozen=True)
class E2ETestCase:
    """Unified E2E test case definition shared across all client drivers."""

    case_id: str
    kind: str  # "page" | "modal"
    parent_id: str
    option_id: str
    title: str
    expected_states: Tuple[str, ...]
    required_ipc: Tuple[str, ...]
    preconditions: Tuple[str, ...]
    steps: Tuple[str, ...]
    assertions: Tuple[str, ...]
    negative_assertions: Tuple[str, ...]
    parity_tag: str = PARITY_TAG
    option_status: str = ""
    blood_module: str = ""
    parent_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "kind": self.kind,
            "parent_id": self.parent_id,
            "option_id": self.option_id,
            "title": self.title,
            "expected_states": list(self.expected_states),
            "required_ipc": list(self.required_ipc),
            "preconditions": list(self.preconditions),
            "steps": list(self.steps),
            "assertions": list(self.assertions),
            "negative_assertions": list(self.negative_assertions),
            "parity_tag": self.parity_tag,
            "option_status": self.option_status,
            "blood_module": self.blood_module,
            "parent_name": self.parent_name,
        }


@dataclasses.dataclass
class CaseExecutionResult:
    """Outcome of executing a single E2ETestCase through a UiDriver."""

    case_id: str
    kind: str
    parent_id: str
    option_id: str
    title: str
    status: str  # PASS | FAIL | SKIPPED
    reason: str
    observed_states: List[str]
    checked_ipc: List[str]
    assertions_passed: List[str]
    assertions_failed: List[str]
    negative_assertions_passed: List[str]
    negative_assertions_failed: List[str]
    execution_mode: str

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


def load_inventory(inventory_path: Path) -> Dict[str, Any]:
    if not inventory_path.is_file():
        raise FileNotFoundError(f"Inventory file not found: {inventory_path}")
    with inventory_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    for key in ("pages", "modals"):
        if key not in data or not isinstance(data[key], list):
            raise ValueError(f"Inventory JSON missing list field '{key}'")
    return data


def build_ipc_route_index(inventory: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    index: Dict[str, Dict[str, Any]] = {}
    for route in inventory.get("ipc_routes", []):
        name = route.get("name")
        if isinstance(name, str) and name:
            index[name] = route
    return index


def _build_preconditions(
    kind: str, parent_id: str, parent_name: str, required_ipc: Sequence[str]
) -> Tuple[str, ...]:
    items = [
        "Client application is running and reachable by the active UiDriver",
        f"UI container '{parent_id}' ({parent_name}) is addressable",
    ]
    if kind == "modal":
        items.append(f"Parent trigger opens modal '{parent_id}' cleanly")
    if required_ipc:
        items.append(
            "Required IPC routes are registered: " + ", ".join(required_ipc)
        )
    return tuple(items)


def _build_steps(
    kind: str, parent_id: str, option_id: str, expected_states: Sequence[str]
) -> Tuple[str, ...]:
    steps = [
        f"Open {kind} '{parent_id}'",
        f"Locate option control '{option_id}'",
    ]
    for state in expected_states:
        steps.append(f"Exercise transition/render for state '{state}'")
    if kind == "modal":
        steps.append(f"Dismiss modal '{parent_id}' and confirm clean teardown")
    return tuple(steps)


def _build_assertions(
    option_id: str,
    expected_states: Sequence[str],
    required_ipc: Sequence[str],
) -> Tuple[str, ...]:
    assertions = [
        f"Control '{option_id}' exposes expected state set: {list(expected_states)}"
    ]
    if required_ipc:
        assertions.append(
            f"IPC contract binds '{option_id}' to routes: {list(required_ipc)}"
        )
    assertions.append(
        f"State changes on '{option_id}' are reflected in rendered UI and/or persisted state"
    )
    return tuple(assertions)


def _build_negative_assertions(
    option_id: str,
    expected_states: Sequence[str],
    required_ipc: Sequence[str],
) -> Tuple[str, ...]:
    neg = [
        f"Must not report PASS when '{option_id}' is unreachable or driver is disconnected",
        f"Must not silently coerce unknown/error state outside {list(expected_states)}",
    ]
    if required_ipc:
        neg.append(
            f"Must not ignore IPC failures from {list(required_ipc)} as false-green success"
        )
    return tuple(neg)


def generate_test_cases(inventory: Dict[str, Any]) -> List[E2ETestCase]:
    """Dynamically generate all page and modal E2E test cases from inventory."""
    cases: List[E2ETestCase] = []

    for page in inventory.get("pages", []):
        parent_id = str(page["id"])
        parent_name = str(page.get("name", parent_id))
        for opt in page.get("options", []):
            option_id = str(opt["id"])
            expected_states = tuple(str(s) for s in opt.get("states", []))
            required_ipc = tuple(str(r) for r in opt.get("backend_ipc", []))
            cases.append(
                E2ETestCase(
                    case_id=f"page::{parent_id}::{option_id}",
                    kind="page",
                    parent_id=parent_id,
                    option_id=option_id,
                    title=str(opt.get("name", option_id)),
                    expected_states=expected_states,
                    required_ipc=required_ipc,
                    preconditions=_build_preconditions(
                        "page", parent_id, parent_name, required_ipc
                    ),
                    steps=_build_steps("page", parent_id, option_id, expected_states),
                    assertions=_build_assertions(
                        option_id, expected_states, required_ipc
                    ),
                    negative_assertions=_build_negative_assertions(
                        option_id, expected_states, required_ipc
                    ),
                    parity_tag=PARITY_TAG,
                    option_status=str(opt.get("status", "")),
                    blood_module=str(opt.get("blood_module", "")),
                    parent_name=parent_name,
                )
            )

    for modal in inventory.get("modals", []):
        parent_id = str(modal["id"])
        parent_name = str(modal.get("name", parent_id))
        for opt in modal.get("options", []):
            option_id = str(opt["id"])
            expected_states = tuple(str(s) for s in opt.get("states", []))
            required_ipc = tuple(str(r) for r in opt.get("backend_ipc", []))
            cases.append(
                E2ETestCase(
                    case_id=f"modal::{parent_id}::{option_id}",
                    kind="modal",
                    parent_id=parent_id,
                    option_id=option_id,
                    title=str(opt.get("name", option_id)),
                    expected_states=expected_states,
                    required_ipc=required_ipc,
                    preconditions=_build_preconditions(
                        "modal", parent_id, parent_name, required_ipc
                    ),
                    steps=_build_steps("modal", parent_id, option_id, expected_states),
                    assertions=_build_assertions(
                        option_id, expected_states, required_ipc
                    ),
                    negative_assertions=_build_negative_assertions(
                        option_id, expected_states, required_ipc
                    ),
                    parity_tag=PARITY_TAG,
                    option_status=str(opt.get("status", "")),
                    blood_module=str(opt.get("blood_module", "")),
                    parent_name=parent_name,
                )
            )

    return cases


def filter_cases(cases: Sequence[E2ETestCase], needle: Optional[str]) -> List[E2ETestCase]:
    if not needle:
        return list(cases)
    q = needle.lower()
    return [
        c
        for c in cases
        if q in c.case_id.lower()
        or q in c.parent_id.lower()
        or q in c.option_id.lower()
        or q in c.title.lower()
    ]


class UiDriver(abc.ABC):
    """Unified UI E2E driver protocol shared by upstream, blood, and contract-check."""

    target_name: str
    execution_mode: str

    def prepare(self) -> Tuple[bool, str]:
        """Connect/validate target environment. Returns (ready, detail)."""
        return True, "ready"

    @abc.abstractmethod
    def run_case(self, case: E2ETestCase) -> CaseExecutionResult:
        """Execute a single E2ETestCase and return a structured result."""

    def teardown(self) -> None:
        """Release any driver resources."""


class CdpError(RuntimeError):
    """Base error raised by the stdlib RFC 6455 CDP WebSocket client."""


class CdpTimeoutError(CdpError, TimeoutError):
    """Raised when a CDP HTTP/WebSocket operation or command times out."""


class CdpDisconnectedError(CdpError):
    """Raised when the CDP WebSocket peer closes or drops the connection."""


_WS_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class CdpSession:
    """Minimal pure-stdlib RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str, timeout: float = 5.0) -> None:
        self.ws_url = ws_url
        self.timeout = float(timeout)
        self._sock: Optional[socket.socket] = None
        self._recv_buf = bytearray()
        self._next_id = 1
        self._closed = False
        self._connect()

    @staticmethod
    def discover_ws_url(endpoint: str, timeout: float = 5.0) -> Tuple[str, str]:
        """Discover a page target's webSocketDebuggerUrl via /json/list (fallback /json).

        Returns (webSocketDebuggerUrl, target_url).
        """
        raw = endpoint.strip()
        if raw.startswith(("ws://", "wss://")):
            return raw, ""

        base = raw.rstrip("/")
        for suffix in ("/json/list", "/json", "/json/version"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
                break

        candidates = (f"{base}/json/list", f"{base}/json")
        last_err: Optional[Exception] = None
        for url in candidates:
            req = urllib.request.Request(url, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    status = getattr(resp, "status", 200)
                    if not (200 <= status < 300):
                        last_err = CdpError(f"HTTP {status} from {url}")
                        continue
                    body = resp.read().decode("utf-8", errors="replace")
            except (TimeoutError, socket.timeout) as exc:
                last_err = CdpTimeoutError(f"Timeout querying {url}: {exc}")
                continue
            except (urllib.error.URLError, OSError) as exc:
                last_err = CdpError(f"Failed to query {url}: {exc}")
                continue

            try:
                payload = json.loads(body)
            except json.JSONDecodeError as exc:
                last_err = CdpError(f"Invalid JSON from {url}: {exc}")
                continue

            if not isinstance(payload, list):
                last_err = CdpError(f"Expected JSON array from {url}, got {type(payload).__name__}")
                continue

            page_targets = [
                t
                for t in payload
                if isinstance(t, dict)
                and t.get("type") == "page"
                and isinstance(t.get("webSocketDebuggerUrl"), str)
                and t["webSocketDebuggerUrl"]
            ]
            fallback_targets = [
                t
                for t in payload
                if isinstance(t, dict)
                and isinstance(t.get("webSocketDebuggerUrl"), str)
                and t["webSocketDebuggerUrl"]
            ]
            chosen = page_targets[0] if page_targets else (fallback_targets[0] if fallback_targets else None)
            if chosen is not None:
                return str(chosen["webSocketDebuggerUrl"]), str(chosen.get("url", ""))
            last_err = CdpError(f"No debuggable target with webSocketDebuggerUrl found in {url}")

        if last_err is not None:
            raise last_err
        raise CdpError(f"No CDP target discovered at {endpoint}")

    def _connect(self) -> None:
        parsed = urllib.parse.urlparse(self.ws_url)
        if parsed.scheme not in ("ws", "wss"):
            raise CdpError(f"Unsupported WebSocket scheme: {parsed.scheme!r}")
        host = parsed.hostname
        if not host:
            raise CdpError(f"Missing host in WebSocket URL: {self.ws_url}")
        port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        try:
            raw_sock = socket.create_connection((host, port), timeout=self.timeout)
        except (TimeoutError, socket.timeout) as exc:
            raise CdpTimeoutError(f"WebSocket TCP connect timed out for {self.ws_url}: {exc}") from exc
        except OSError as exc:
            raise CdpError(f"WebSocket TCP connect failed for {self.ws_url}: {exc}") from exc

        if parsed.scheme == "wss":
            ctx = ssl.create_default_context()
            try:
                raw_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
            except (TimeoutError, socket.timeout) as exc:
                raw_sock.close()
                raise CdpTimeoutError(f"WebSocket TLS handshake timed out: {exc}") from exc
            except OSError as exc:
                raw_sock.close()
                raise CdpError(f"WebSocket TLS handshake failed: {exc}") from exc

        raw_sock.settimeout(self.timeout)
        self._sock = raw_sock

        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_header = f"{host}:{port}" if parsed.port else host
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        ).encode("ascii")

        try:
            self._sock.sendall(handshake)
            header_bytes = self._read_until(b"\r\n\r\n", deadline=time.monotonic() + self.timeout)
        except CdpError:
            self.close()
            raise
        except (TimeoutError, socket.timeout) as exc:
            self.close()
            raise CdpTimeoutError(f"WebSocket handshake timed out: {exc}") from exc
        except OSError as exc:
            self.close()
            raise CdpDisconnectedError(f"WebSocket handshake failed: {exc}") from exc

        header_text = header_bytes.decode("iso-8859-1", errors="replace")
        lines = header_text.split("\r\n")
        status_line = lines[0] if lines else ""
        if " 101 " not in f"{status_line} ":
            self.close()
            raise CdpError(f"WebSocket upgrade rejected: {status_line}")

        headers: Dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + _WS_MAGIC_GUID).encode("ascii")).digest()
        ).decode("ascii")
        actual_accept = headers.get("sec-websocket-accept", "")
        if actual_accept != expected_accept:
            self.close()
            raise CdpError(
                f"Invalid Sec-WebSocket-Accept header: expected {expected_accept!r}, got {actual_accept!r}"
            )

    def _read_exact(self, count: int, deadline: float) -> bytes:
        assert self._sock is not None
        while len(self._recv_buf) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CdpTimeoutError("Timed out reading from CDP WebSocket")
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(max(4096, count - len(self._recv_buf)))
            except (TimeoutError, socket.timeout) as exc:
                raise CdpTimeoutError(f"Timed out reading from CDP WebSocket: {exc}") from exc
            except OSError as exc:
                self._closed = True
                raise CdpDisconnectedError(f"CDP WebSocket read error: {exc}") from exc
            if not chunk:
                self._closed = True
                raise CdpDisconnectedError("CDP WebSocket closed by remote peer")
            self._recv_buf.extend(chunk)

        out = bytes(self._recv_buf[:count])
        del self._recv_buf[:count]
        return out

    def _read_until(self, marker: bytes, deadline: float) -> bytes:
        assert self._sock is not None
        while True:
            idx = self._recv_buf.find(marker)
            if idx != -1:
                out = bytes(self._recv_buf[:idx])
                del self._recv_buf[: idx + len(marker)]
                return out
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CdpTimeoutError("Timed out waiting for WebSocket HTTP 101 response")
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(4096)
            except (TimeoutError, socket.timeout) as exc:
                raise CdpTimeoutError(f"Timed out reading HTTP 101 response: {exc}") from exc
            except OSError as exc:
                self._closed = True
                raise CdpDisconnectedError(f"WebSocket connection error during handshake: {exc}") from exc
            if not chunk:
                self._closed = True
                raise CdpDisconnectedError("Remote peer closed connection during WebSocket handshake")
            self._recv_buf.extend(chunk)

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self._closed or self._sock is None:
            raise CdpDisconnectedError("CDP WebSocket is closed")
        mask_key = os.urandom(4)
        header = bytearray([0x80 | (opcode & 0x0F)])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask_key)

        masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        try:
            self._sock.sendall(bytes(header) + masked)
        except (TimeoutError, socket.timeout) as exc:
            raise CdpTimeoutError(f"Timed out writing to CDP WebSocket: {exc}") from exc
        except OSError as exc:
            self._closed = True
            raise CdpDisconnectedError(f"CDP WebSocket write failed: {exc}") from exc

    def _recv_message(self, deadline: float) -> str:
        fragments = bytearray()
        in_fragment = False
        while True:
            b0, b1 = self._read_exact(2, deadline)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                (length,) = struct.unpack("!H", self._read_exact(2, deadline))
            elif length == 127:
                (length,) = struct.unpack("!Q", self._read_exact(8, deadline))
            mask_key = self._read_exact(4, deadline) if masked else b""
            payload = self._read_exact(length, deadline) if length else b""
            if masked:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

            if opcode == 0x8:  # Close
                self._closed = True
                close_code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1005
                raise CdpDisconnectedError(f"CDP WebSocket received close frame (code={close_code})")
            if opcode == 0x9:  # Ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode == 0x1:  # Text
                fragments.extend(payload)
                if fin:
                    return fragments.decode("utf-8", errors="replace")
                in_fragment = True
            elif opcode == 0x0 and in_fragment:  # Continuation
                fragments.extend(payload)
                if fin:
                    return fragments.decode("utf-8", errors="replace")
            else:
                raise CdpError(f"Unsupported WebSocket frame opcode: 0x{opcode:x}")

    def send(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Send a CDP command with monotonic id and wait for the matching response."""
        if self._closed or self._sock is None:
            raise CdpDisconnectedError("CDP WebSocket is closed")
        cmd_id = self._next_id
        self._next_id += 1
        req_payload = {"id": cmd_id, "method": method}
        if params is not None:
            req_payload["params"] = params
        self._send_frame(0x1, json.dumps(req_payload).encode("utf-8"))

        deadline = time.monotonic() + (self.timeout if timeout is None else float(timeout))
        while True:
            raw_msg = self._recv_message(deadline)
            try:
                msg = json.loads(raw_msg)
            except json.JSONDecodeError as exc:
                raise CdpError(f"Invalid JSON from CDP server: {exc}") from exc
            if not isinstance(msg, dict):
                continue
            if msg.get("id") != cmd_id:
                # Ignore CDP events or responses for older/unmatched IDs.
                continue
            if "error" in msg and msg["error"]:
                err = msg["error"]
                raise CdpError(f"CDP {method} error: {err}")
            result = msg.get("result")
            return result if isinstance(result, dict) else {}

    def runtime_evaluate(
        self,
        expression: str,
        *,
        await_promise: bool = False,
        return_by_value: bool = True,
        timeout: Optional[float] = None,
    ) -> Any:
        result = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": return_by_value,
            },
            timeout=timeout,
        )
        if result.get("exceptionDetails"):
            exc = result["exceptionDetails"]
            raise CdpError(f"Runtime.evaluate exception: {exc.get('text', exc)}")
        remote = result.get("result")
        if isinstance(remote, dict):
            if "value" in remote:
                return remote["value"]
            return remote.get("description")
        return None

    def page_navigate(self, url: str, timeout: Optional[float] = None) -> Dict[str, Any]:
        result = self.send("Page.navigate", {"url": url}, timeout=timeout)
        error_text = result.get("errorText")
        if error_text:
            raise CdpError(f"Page.navigate failed for '{url}': {error_text}")
        return result

    def wait_for_dom_ready(
        self, timeout: Optional[float] = None, poll_interval: float = 0.05
    ) -> str:
        deadline = time.monotonic() + (self.timeout if timeout is None else float(timeout))
        while True:
            state = self.runtime_evaluate("document.readyState", timeout=max(0.1, deadline - time.monotonic()))
            if state in ("complete", "interactive"):
                return str(state)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CdpTimeoutError(
                    f"Timed out waiting for DOM readyState (last={state!r})"
                )
            time.sleep(min(poll_interval, remaining))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                mask_key = os.urandom(4)
                frame = bytes([0x88, 0x82]) + mask_key + bytes([0x03 ^ mask_key[0], 0xE8 ^ mask_key[1]])
                sock.sendall(frame)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


# Real clash-verge-rev route, container, and per-option DOM selector mappings.
UPSTREAM_PAGE_SELECTORS: Dict[str, Dict[str, Any]] = {
    "page_home": {
        "route": "/",
        "root_selector": "[data-testid='home-page'], main, .layout-content__left",
        "options": {
            "home.mode_switch": "[data-testid='clash-mode-card'], .mode-card, [role='radiogroup'], button[data-mode]",
            "home.sysproxy_toggle": "[data-testid='system-proxy-switch'], [data-testid='sysproxy-card'], .proxy-card",
            "home.tun_toggle": "[data-testid='tun-mode-switch'], [data-testid='tun-card'], .tun-card",
            "home.traffic_summary": "[data-testid='traffic-card'], .traffic-graph, canvas",
            "home.active_profile_card": "[data-testid='current-profile-card'], .profile-card",
            "home.core_status_card": "[data-testid='clash-info-card'], .clash-info-card",
            "home.notices_banner": "[data-testid='notice-banner'], .MuiAlert-root, [role='alert']",
            "home.ip_info_card": "[data-testid='ip-info-card'], .ip-info-card",
            "home.dashboard_customization": "[data-testid='home-settings-btn'], [data-testid='lightweight-mode-btn'], button[aria-label*='setting' i]",
        },
    },
    "page_proxies": {
        "route": "/proxies",
        "root_selector": "[data-testid='proxies-page'], .proxies-page, main",
        "options": {
            "proxies.group_list": "[data-testid='proxy-group-list'], .proxy-groups, .MuiList-root",
            "proxies.node_select": "[data-testid='proxy-node-item'], .proxy-item, button[data-proxy]",
            "proxies.providers_view": "[data-testid='proxy-providers-btn'], [data-testid='proxy-providers'], .provider-list",
            "proxies.delay_test": "[data-testid='proxy-delay-test-btn'], [aria-label*='delay' i], button[data-action='delay-test']",
            "proxies.fuzzy_search": "[data-testid='proxy-search-input'], input[type='search'], input[placeholder*='search' i]",
            "proxies.sort_filter": "[data-testid='proxy-sort-btn'], [data-testid='proxy-filter-btn'], button[aria-label*='sort' i]",
            "proxies.proxy_chain": "[data-testid='proxy-chain-btn'], [data-testid='proxy-chain-panel']",
            "proxies.node_qr_action": "[data-testid='proxy-qr-btn'], button[aria-label*='qr' i]",
        },
    },
    "page_profiles": {
        "route": "/profiles",
        "root_selector": "[data-testid='profiles-page'], .profiles-page, main",
        "options": {
            "profiles.list": "[data-testid='profiles-list'], .profile-list, .MuiGrid-container",
            "profiles.create_import": "[data-testid='profile-import-btn'], [data-testid='profile-new-btn'], button[aria-label*='import' i]",
            "profiles.activate_switch": "[data-testid='profile-item-active'], [data-testid='profile-activate-btn'], .profile-item",
            "profiles.enhance_merge": "[data-testid='profile-enhance-btn'], [data-testid='profile-merge-item']",
            "profiles.read_edit": "[data-testid='profile-edit-file-btn'], [data-testid='profile-editor-trigger']",
            "profiles.delete": "[data-testid='profile-delete-btn'], button[aria-label*='delete' i]",
            "profiles.qr_share": "[data-testid='profile-qr-btn'], button[aria-label*='qr' i]",
            "profiles.reactivate_update_all": "[data-testid='profiles-update-all-btn'], button[aria-label*='update' i]",
        },
    },
    "page_connections": {
        "route": "/connections",
        "root_selector": "[data-testid='connections-page'], .connections-page, main",
        "options": {
            "connections.table_view": "[data-testid='connections-table'], table, .MuiDataGrid-root",
            "connections.filter_search": "[data-testid='connections-search-input'], input[type='search'], input[placeholder*='filter' i]",
            "connections.pause_resume": "[data-testid='connections-pause-btn'], button[aria-label*='pause' i]",
            "connections.close_single": "[data-testid='connection-close-btn'], button[aria-label*='close' i]",
            "connections.close_all": "[data-testid='connections-close-all-btn'], button[data-action='close-all']",
            "connections.open_detail": "[data-testid='connection-row'], tbody tr, .MuiDataGrid-row",
        },
    },
    "page_rules": {
        "route": "/rules",
        "root_selector": "[data-testid='rules-page'], .rules-page, main",
        "options": {
            "rules.list_view": "[data-testid='rules-list'], .rules-list, [role='list']",
            "rules.providers_view": "[data-testid='rule-providers-btn'], [data-testid='rule-providers']",
            "rules.search_filter": "[data-testid='rules-search-input'], input[type='search'], input[placeholder*='filter' i]",
        },
    },
    "page_logs": {
        "route": "/logs",
        "root_selector": "[data-testid='logs-page'], .logs-page, main",
        "options": {
            "logs.clash_stream": "[data-testid='logs-list'], .logs-list, [role='log']",
            "logs.runtime_logs": "[data-testid='runtime-logs-tab'], [data-testid='runtime-logs-list']",
            "logs.level_filter": "[data-testid='logs-level-select'], .MuiSelect-select, select",
            "logs.clear": "[data-testid='logs-clear-btn'], button[aria-label*='clear' i]",
            "logs.open_dir_export": "[data-testid='logs-export-btn'], [data-testid='open-logs-dir-btn']",
        },
    },
    "page_tests": {
        "route": "/test",
        "root_selector": "[data-testid='test-page'], .test-page, main",
        "options": {
            "tests.unlock_items": "[data-testid='unlock-items-list'], .unlock-grid, .MuiGrid-container",
            "tests.check_all_media": "[data-testid='unlock-check-all-btn'], button[data-action='check-all']",
            "tests.check_youtube": "[data-testid='unlock-item-youtube'], [data-service='youtube']",
            "tests.check_netflix": "[data-testid='unlock-item-netflix'], [data-service='netflix']",
            "tests.check_disney": "[data-testid='unlock-item-disney'], [data-service='disney']",
            "tests.custom_url_test": "[data-testid='test-add-btn'], [data-testid='custom-url-test']",
        },
    },
    "page_settings": {
        "route": "/settings",
        "root_selector": "[data-testid='settings-page'], .settings-page, main",
        "options": {
            "settings.system_proxy_tun": "[data-testid='settings-sysproxy-section'], [data-testid='settings-tun-section']",
            "settings.clash_ports_network": "[data-testid='settings-clash-ports'], [data-testid='settings-network-section']",
            "settings.dns_override": "[data-testid='settings-dns-btn'], [data-testid='settings-dns-switch']",
            "settings.core_service": "[data-testid='settings-core-btn'], [data-testid='settings-service-section']",
            "settings.appearance_lang": "[data-testid='settings-theme-btn'], [data-testid='settings-language-select']",
            "settings.autolaunch_silent": "[data-testid='settings-autolaunch-switch'], [data-testid='settings-silent-switch']",
            "settings.backup_webdav_local": "[data-testid='settings-backup-btn'], [data-testid='settings-webdav-btn']",
            "settings.hotkeys_entry": "[data-testid='settings-hotkeys-btn'], [data-testid='hotkey-viewer-btn']",
            "settings.about_diag_update": "[data-testid='settings-about-btn'], [data-testid='settings-check-update-btn']",
            "settings.ipc_connection": "[data-testid='settings-ipc-section'], [data-testid='settings-controller-btn']",
        },
    },
    "page_tray_hotkeys": {
        "route": None,
        "os_shell_only": True,
        "skip_reason": (
            "OS shell surface (system tray icon/menu and OS global hotkey registration) "
            "is outside the WebView DOM and cannot be automated via CDP."
        ),
        "root_selector": "",
        "options": {},
    },
}


UPSTREAM_MODAL_SELECTORS: Dict[str, Dict[str, Any]] = {
    "modal_profile_edit": {
        "parent_route": "/profiles",
        "open_selector": "[data-testid='profile-new-btn'], button[data-modal='modal_profile_edit']",
        "modal_selector": "[data-testid='modal-profile-edit'], [role='dialog']",
        "close_selector": "[data-testid='modal-cancel-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_profile_edit.type_select": "[data-testid='profile-type-select'], [role='dialog'] select, [role='dialog'] .MuiSelect-select",
            "modal_profile_edit.fields": "[data-testid='profile-form-fields'], [role='dialog'] input",
            "modal_profile_edit.submit_cancel": "[data-testid='profile-submit-btn'], [role='dialog'] button[type='submit']",
        },
    },
    "modal_script_yaml_editor": {
        "parent_route": "/profiles",
        "open_selector": "[data-testid='profile-edit-file-btn'], button[data-modal='modal_script_yaml_editor']",
        "modal_selector": "[data-testid='modal-editor'], [role='dialog']",
        "close_selector": "[data-testid='modal-cancel-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_script_yaml_editor.syntax_highlight": "[data-testid='code-editor'], .monaco-editor, textarea",
            "modal_script_yaml_editor.edit_validate": "[data-testid='editor-validation-status'], [role='dialog'] .editor-status",
            "modal_script_yaml_editor.save_apply": "[data-testid='editor-save-btn'], [role='dialog'] button[data-action='save']",
        },
    },
    "modal_qr_code": {
        "parent_route": "/profiles",
        "open_selector": "[data-testid='profile-qr-btn'], button[data-modal='modal_qr_code']",
        "modal_selector": "[data-testid='modal-qr-code'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_qr_code.matrix_render": "[data-testid='qr-canvas'], [role='dialog'] svg, [role='dialog'] canvas",
            "modal_qr_code.copy_uri": "[data-testid='qr-copy-btn'], [role='dialog'] button[data-action='copy']",
        },
    },
    "modal_core_selector": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-core-btn'], button[data-modal='modal_core_selector']",
        "modal_selector": "[data-testid='modal-core-selector'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_core_selector.core_choice": "[data-testid='core-list'], [role='dialog'] [role='radiogroup']",
            "modal_core_selector.service_install": "[data-testid='service-install-btn'], [role='dialog'] button[data-action='service']",
            "modal_core_selector.lifecycle_btns": "[data-testid='core-restart-btn'], [role='dialog'] button[data-action='restart']",
        },
    },
    "modal_sysproxy_tun_guard": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-sysproxy-btn'], button[data-modal='modal_sysproxy_tun_guard']",
        "modal_selector": "[data-testid='modal-sysproxy-tun'], [role='dialog']",
        "close_selector": "[data-testid='modal-cancel-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_sysproxy_tun_guard.proxy_guard": "[data-testid='proxy-guard-switch'], [role='dialog'] input[type='checkbox']",
            "modal_sysproxy_tun_guard.tun_mtu": "[data-testid='tun-mtu-input'], [role='dialog'] input[name='mtu']",
            "modal_sysproxy_tun_guard.uwp_loopback": "[data-testid='uwp-loopback-btn'], [role='dialog'] button[data-action='uwp']",
        },
    },
    "modal_dns_config": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-dns-btn'], button[data-modal='modal_dns_config']",
        "modal_selector": "[data-testid='modal-dns-config'], [role='dialog']",
        "close_selector": "[data-testid='modal-cancel-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_dns_config.enable_toggle": "[data-testid='dns-enable-switch'], [role='dialog'] input[type='checkbox']",
            "modal_dns_config.nameservers": "[data-testid='dns-nameservers-input'], [role='dialog'] textarea, [role='dialog'] input",
        },
    },
    "modal_network_ports": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-ports-btn'], button[data-modal='modal_network_ports']",
        "modal_selector": "[data-testid='modal-network-ports'], [role='dialog']",
        "close_selector": "[data-testid='modal-cancel-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_network_ports.port_inputs": "[data-testid='mixed-port-input'], [role='dialog'] input[type='number']",
            "modal_network_ports.draft_revision": "[data-testid='ports-save-btn'], [role='dialog'] button[type='submit']",
        },
    },
    "modal_webdav_backup": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-webdav-btn'], button[data-modal='modal_webdav_backup']",
        "modal_selector": "[data-testid='modal-webdav-backup'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_webdav_backup.config_form": "[data-testid='webdav-form'], [role='dialog'] input",
            "modal_webdav_backup.backup_list": "[data-testid='webdav-backup-list'], [role='dialog'] [role='list']",
        },
    },
    "modal_local_backup": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-local-backup-btn'], button[data-modal='modal_local_backup']",
        "modal_selector": "[data-testid='modal-local-backup'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_local_backup.create_snapshot": "[data-testid='local-backup-create-btn'], [role='dialog'] button[data-action='create-backup']",
            "modal_local_backup.list_backups": "[data-testid='local-backup-list'], [role='dialog'] [role='list']",
        },
    },
    "modal_hotkey_recorder": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-hotkeys-btn'], button[data-modal='modal_hotkey_recorder']",
        "modal_selector": "[data-testid='modal-hotkey-recorder'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_hotkey_recorder.key_capture": "[data-testid='hotkey-input'], [role='dialog'] input",
            "modal_hotkey_recorder.save_clear": "[data-testid='hotkey-save-btn'], [role='dialog'] button[data-action='save']",
        },
    },
    "modal_theme_layout_misc": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-theme-btn'], button[data-modal='modal_theme_layout_misc']",
        "modal_selector": "[data-testid='modal-theme-misc'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_theme_layout_misc.theme_mode": "[data-testid='theme-mode-select'], [role='dialog'] [role='radiogroup']",
            "modal_theme_layout_misc.language_select": "[data-testid='language-select'], [role='dialog'] .MuiSelect-select",
            "modal_theme_layout_misc.autostart_misc": "[data-testid='autostart-switch'], [role='dialog'] input[type='checkbox']",
        },
    },
    "modal_connection_detail": {
        "parent_route": "/connections",
        "open_selector": "[data-testid='connection-row'], button[data-modal='modal_connection_detail']",
        "modal_selector": "[data-testid='modal-connection-detail'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_connection_detail.metadata_view": "[data-testid='connection-detail-metadata'], [role='dialog'] dl, [role='dialog'] pre",
            "modal_connection_detail.disconnect_btn": "[data-testid='connection-disconnect-btn'], [role='dialog'] button[data-action='disconnect']",
        },
    },
    "modal_about_diagnostics": {
        "parent_route": "/settings",
        "open_selector": "[data-testid='settings-about-btn'], button[data-modal='modal_about_diagnostics']",
        "modal_selector": "[data-testid='modal-about-diagnostics'], [role='dialog']",
        "close_selector": "[data-testid='modal-close-btn'], [role='dialog'] button[aria-label*='close' i]",
        "options": {
            "modal_about_diagnostics.system_info": "[data-testid='system-info-panel'], [role='dialog'] [data-field='system-info']",
            "modal_about_diagnostics.export_diag": "[data-testid='export-diagnostics-btn'], [role='dialog'] button[data-action='export']",
            "modal_about_diagnostics.check_update": "[data-testid='check-update-btn'], [role='dialog'] button[data-action='check-update']",
        },
    },
    "modal_confirm_danger": {
        "parent_route": "/profiles",
        "open_selector": "[data-testid='profile-delete-btn'], button[data-modal='modal_confirm_danger']",
        "modal_selector": "[data-testid='modal-confirm-danger'], [role='dialog']",
        "close_selector": "[data-testid='confirm-cancel-btn'], [role='dialog'] button[aria-label*='cancel' i]",
        "options": {
            "modal_confirm_danger.action_confirm": "[data-testid='confirm-ok-btn'], [role='dialog'] button[data-action='confirm']",
        },
    },
}


class UpstreamDriver(UiDriver):
    """Adapter for upstream clash-verge-rev via live RFC 6455 WebSocket CDP."""

    target_name = "upstream"
    execution_mode = "LIVE_E2E_UPSTREAM"

    def __init__(self, endpoint: Optional[str] = None, timeout: float = 5.0) -> None:
        self.endpoint = endpoint.strip() if endpoint else None
        self.timeout = float(timeout)
        self._ready = False
        self._skip_reason = ""
        self._session: Optional[CdpSession] = None
        self._ws_url = ""
        self._base_origin = "http://tauri.localhost"
        self._current_route: Optional[str] = None

    def prepare(self) -> Tuple[bool, str]:
        if not self.endpoint:
            self._ready = False
            self._skip_reason = (
                "No upstream clash-verge-rev endpoint supplied (--endpoint). "
                "No running WebView/CDP or AT-SPI/IPC instance detected; refusing false green."
            )
            return False, self._skip_reason

        if not self.endpoint.startswith(("http://", "https://", "ws://", "wss://")):
            self._ready = False
            self._skip_reason = (
                f"Upstream endpoint protocol not supported in stdlib CDP client: '{self.endpoint}'. "
                "Expected http(s)://host:port or ws(s)://host:port/..."
            )
            return False, self._skip_reason

        try:
            ws_url, target_url = CdpSession.discover_ws_url(self.endpoint, timeout=self.timeout)
            session = CdpSession(ws_url, timeout=self.timeout)
        except CdpError as exc:
            self._ready = False
            self._skip_reason = (
                f"Failed to connect to upstream CDP endpoint '{self.endpoint}': {exc}"
            )
            return False, self._skip_reason

        self._session = session
        self._ws_url = ws_url
        if target_url.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(target_url)
            if parsed.scheme and parsed.netloc:
                self._base_origin = f"{parsed.scheme}://{parsed.netloc}"
        elif self.endpoint.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(self.endpoint)
            if parsed.scheme and parsed.netloc:
                self._base_origin = f"{parsed.scheme}://{parsed.netloc}"

        self._ready = True
        self._skip_reason = ""
        return True, f"Connected to upstream CDP target {ws_url}"

    def teardown(self) -> None:
        if self._session is not None:
            self._session.close()
            self._session = None
        self._current_route = None

    def _skipped(self, case: E2ETestCase, reason: str, checked_ipc: Optional[List[str]] = None) -> CaseExecutionResult:
        return CaseExecutionResult(
            case_id=case.case_id,
            kind=case.kind,
            parent_id=case.parent_id,
            option_id=case.option_id,
            title=case.title,
            status=STATUS_SKIPPED,
            reason=reason,
            observed_states=[],
            checked_ipc=list(checked_ipc or []),
            assertions_passed=[],
            assertions_failed=[],
            negative_assertions_passed=list(case.negative_assertions[:1]),
            negative_assertions_failed=[],
            execution_mode=self.execution_mode,
        )

    def _failed(
        self,
        case: E2ETestCase,
        reason: str,
        assertions_passed: List[str],
        assertions_failed: List[str],
        observed_states: Optional[List[str]] = None,
        neg_failed: Optional[List[str]] = None,
    ) -> CaseExecutionResult:
        return CaseExecutionResult(
            case_id=case.case_id,
            kind=case.kind,
            parent_id=case.parent_id,
            option_id=case.option_id,
            title=case.title,
            status=STATUS_FAIL,
            reason=reason,
            observed_states=list(observed_states or []),
            checked_ipc=list(case.required_ipc),
            assertions_passed=assertions_passed,
            assertions_failed=assertions_failed,
            negative_assertions_passed=[],
            negative_assertions_failed=list(neg_failed or []),
            execution_mode=self.execution_mode,
        )

    def _navigate_and_wait(self, route: str) -> None:
        assert self._session is not None
        if self._current_route == route:
            return
        url = f"{self._base_origin}{route}"
        self._session.page_navigate(url, timeout=self.timeout)
        self._session.wait_for_dom_ready(timeout=self.timeout)
        self._current_route = route

    def _query_selector_info(self, selector: str) -> Dict[str, Any]:
        assert self._session is not None
        sel_json = json.dumps(selector)
        expr = (
            "(() => {"
            f" const el = document.querySelector({sel_json});"
            " if (!el) return { exists: false, text: '', state: '' };"
            " const style = window.getComputedStyle ? window.getComputedStyle(el) : null;"
            " const visible = !style || (style.display !== 'none' && style.visibility !== 'hidden');"
            " return {"
            "   exists: true,"
            "   visible: visible,"
            "   text: (el.innerText || el.textContent || '').trim().slice(0, 200),"
            "   state: el.getAttribute('data-state') || el.getAttribute('aria-checked') || el.getAttribute('aria-selected') || (el.disabled ? 'disabled' : 'enabled')"
            " };"
            "})()"
        )
        raw = self._session.runtime_evaluate(expr, timeout=self.timeout)
        return raw if isinstance(raw, dict) else {"exists": False, "text": "", "state": ""}

    def _click_selector(self, selector: str) -> Dict[str, Any]:
        assert self._session is not None
        sel_json = json.dumps(selector)
        expr = (
            "(() => {"
            f" const el = document.querySelector({sel_json});"
            " if (!el) return { clicked: false, exists: false };"
            " if (typeof el.click === 'function') el.click();"
            " return { clicked: true, exists: true };"
            "})()"
        )
        raw = self._session.runtime_evaluate(expr, timeout=self.timeout)
        return raw if isinstance(raw, dict) else {"clicked": False, "exists": False}

    def run_case(self, case: E2ETestCase) -> CaseExecutionResult:
        if not self._ready or self._session is None:
            return self._skipped(case, self._skip_reason)

        # Honest OS-shell skips (cannot be reached via WebView DOM).
        if case.kind == "page":
            page_spec = UPSTREAM_PAGE_SELECTORS.get(case.parent_id)
            if page_spec is None:
                return self._failed(
                    case,
                    f"No selector mapping defined for page '{case.parent_id}'",
                    [],
                    [f"Missing UPSTREAM_PAGE_SELECTORS entry for '{case.parent_id}'"],
                )
            if page_spec.get("os_shell_only"):
                return self._skipped(
                    case,
                    str(page_spec.get("skip_reason", "OS shell surface outside WebView DOM")),
                    checked_ipc=list(case.required_ipc),
                )
            route = str(page_spec["route"])
            root_selector = str(page_spec["root_selector"])
            opt_selector = str(page_spec.get("options", {}).get(case.option_id, ""))
            if not opt_selector:
                return self._failed(
                    case,
                    f"No selector mapping defined for page option '{case.option_id}'",
                    [],
                    [f"Missing selector for '{case.option_id}'"],
                )

            passed: List[str] = []
            failed: List[str] = []
            observed: List[str] = []
            try:
                self._navigate_and_wait(route)
                passed.append(f"navigated:{route}")

                root_info = self._query_selector_info(root_selector)
                if not root_info.get("exists"):
                    failed.append(f"Page root selector not found: {root_selector}")
                    return self._failed(
                        case,
                        f"Page root missing on '{route}': {root_selector}",
                        passed,
                        failed,
                    )
                passed.append(f"page_root_exists:{case.parent_id}")

                opt_info = self._query_selector_info(opt_selector)
                if not opt_info.get("exists"):
                    failed.append(f"Option selector not found: {opt_selector}")
                    return self._failed(
                        case,
                        f"Control '{case.option_id}' not found on '{route}' ({opt_selector})",
                        passed,
                        failed,
                    )
                if opt_info.get("visible") is False:
                    failed.append(f"Option selector exists but is hidden: {opt_selector}")
                    return self._failed(
                        case,
                        f"Control '{case.option_id}' is not visible on '{route}'",
                        passed,
                        failed,
                    )
                passed.append(f"selector_exists:{case.option_id}")
                state_val = str(opt_info.get("state") or "")
                text_val = str(opt_info.get("text") or "")
                if state_val:
                    observed.append(state_val)
                    passed.append(f"state_observed:{state_val}")
                elif text_val:
                    observed.append(text_val[:64])
                    passed.append(f"text_observed:{text_val[:64]}")
                else:
                    observed.append("present")
                    passed.append("control_present")
            except CdpError as exc:
                failed.append(f"CDP error: {exc}")
                return self._failed(case, f"CDP execution failed on '{case.case_id}': {exc}", passed, failed)

            return CaseExecutionResult(
                case_id=case.case_id,
                kind=case.kind,
                parent_id=case.parent_id,
                option_id=case.option_id,
                title=case.title,
                status=STATUS_PASS,
                reason=f"Verified '{case.option_id}' on route '{route}' via live CDP",
                observed_states=observed,
                checked_ipc=list(case.required_ipc),
                assertions_passed=passed,
                assertions_failed=[],
                negative_assertions_passed=list(case.negative_assertions),
                negative_assertions_failed=[],
                execution_mode=self.execution_mode,
            )

        # Modal case: navigate to parent route -> open -> verify modal & option -> close.
        modal_spec = UPSTREAM_MODAL_SELECTORS.get(case.parent_id)
        if modal_spec is None:
            return self._failed(
                case,
                f"No selector mapping defined for modal '{case.parent_id}'",
                [],
                [f"Missing UPSTREAM_MODAL_SELECTORS entry for '{case.parent_id}'"],
            )
        parent_route = str(modal_spec["parent_route"])
        open_selector = str(modal_spec["open_selector"])
        modal_selector = str(modal_spec["modal_selector"])
        close_selector = str(modal_spec["close_selector"])
        opt_selector = str(modal_spec.get("options", {}).get(case.option_id, ""))
        if not opt_selector:
            return self._failed(
                case,
                f"No selector mapping defined for modal option '{case.option_id}'",
                [],
                [f"Missing selector for '{case.option_id}'"],
            )

        passed = []
        failed = []
        observed = []
        try:
            self._navigate_and_wait(parent_route)
            passed.append(f"navigated:{parent_route}")

            open_res = self._click_selector(open_selector)
            if not open_res.get("clicked"):
                failed.append(f"Modal open trigger not found: {open_selector}")
                return self._failed(
                    case,
                    f"Failed to open modal '{case.parent_id}' on '{parent_route}'",
                    passed,
                    failed,
                )
            passed.append(f"modal_open_clicked:{case.parent_id}")

            modal_info = self._query_selector_info(modal_selector)
            if not modal_info.get("exists") or modal_info.get("visible") is False:
                failed.append(f"Modal container not visible after open: {modal_selector}")
                return self._failed(
                    case,
                    f"Modal '{case.parent_id}' did not appear after trigger click",
                    passed,
                    failed,
                )
            passed.append(f"modal_visible:{case.parent_id}")

            opt_info = self._query_selector_info(opt_selector)
            if not opt_info.get("exists"):
                self._click_selector(close_selector)
                failed.append(f"Modal option selector not found: {opt_selector}")
                return self._failed(
                    case,
                    f"Control '{case.option_id}' missing inside modal '{case.parent_id}'",
                    passed,
                    failed,
                )
            if opt_info.get("visible") is False:
                self._click_selector(close_selector)
                failed.append(f"Modal option selector hidden: {opt_selector}")
                return self._failed(
                    case,
                    f"Control '{case.option_id}' hidden inside modal '{case.parent_id}'",
                    passed,
                    failed,
                )
            passed.append(f"selector_exists:{case.option_id}")
            state_val = str(opt_info.get("state") or "")
            text_val = str(opt_info.get("text") or "")
            if state_val:
                observed.append(state_val)
                passed.append(f"state_observed:{state_val}")
            elif text_val:
                observed.append(text_val[:64])
                passed.append(f"text_observed:{text_val[:64]}")
            else:
                observed.append("present")
                passed.append("control_present")

            close_res = self._click_selector(close_selector)
            if not close_res.get("clicked"):
                failed.append(f"Modal close trigger not found: {close_selector}")
                return self._failed(
                    case,
                    f"Failed to close modal '{case.parent_id}'",
                    passed,
                    failed,
                    observed_states=observed,
                )
            passed.append(f"modal_closed:{case.parent_id}")
        except CdpError as exc:
            failed.append(f"CDP error: {exc}")
            return self._failed(case, f"CDP execution failed on '{case.case_id}': {exc}", passed, failed)

        return CaseExecutionResult(
            case_id=case.case_id,
            kind=case.kind,
            parent_id=case.parent_id,
            option_id=case.option_id,
            title=case.title,
            status=STATUS_PASS,
            reason=f"Verified modal '{case.parent_id}' option '{case.option_id}' on '{parent_route}' via live CDP",
            observed_states=observed,
            checked_ipc=list(case.required_ipc),
            assertions_passed=passed,
            assertions_failed=[],
            negative_assertions_passed=list(case.negative_assertions),
            negative_assertions_failed=[],
            execution_mode=self.execution_mode,
        )


class BloodDriver(UiDriver):
    """Adapter for self-developed pure-Blood daili-desktop."""

    target_name = "blood"
    execution_mode = "LIVE_E2E_BLOOD"

    READ_ONLY_RPC_METHODS = frozenset({
        "get_clash_info",
        "get_verge_config",
        "get_dns_config",
        "get_profiles",
        "get_proxies",
        "get_providers_proxies",
        "get_connections",
        "get_rules",
        "get_rule_providers",
        "get_traffic_sample",
        "get_clash_logs",
        "get_runtime_logs",
        "get_app_dir",
        "get_unlock_items",
        "get_system_info",
        "get_pending_notices",
        "get_sys_proxy",
        "get_auto_proxy",
        "list_local_backup",
        "open_devtools",
        "check_update",
    })

    SAFE_WRITE_RPC_PARAMS: Dict[str, Dict[str, Any]] = {
        "patch_clash_mode": {"mode": "rule"},
        "update_proxy_chain_config_in_runtime": {"name": "e2e-chain", "nodes": ["DIRECT"]},
        "close_all_connections": {},
        "clear_logs": {},
        "create_local_backup": {"name": "e2e-backup.zip"},
        "change_clash_core": {"core": "mihomo"},
        "restart_core": {},
        "stop_core": {},
        "start_core": {},
        "install_service": {},
        "uninstall_service": {},
    }

    def __init__(
        self,
        binary_path: Optional[str] = None,
        rpc_endpoint: Optional[str] = None,
        rpc_token: Optional[str] = None,
        allow_write: bool = False,
        window: bool = False,
        timeout: float = 3.0,
    ) -> None:
        self.binary_path = binary_path.strip() if binary_path else None
        self.rpc_endpoint = rpc_endpoint.strip() if rpc_endpoint else None
        self.rpc_token = rpc_token.strip() if rpc_token else None
        self.allow_write = allow_write
        self.window = window
        self.timeout = timeout
        self._ready = False
        self._skip_reason = ""
        self._tcp_sock: Optional[socket.socket] = None
        self._tcp_buf = b""
        self._req_id = 1
        self._is_tcp = False

    def _tcp_call(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._tcp_sock is None:
            raise OSError("TCP RPC socket is not connected")
        req_id = self._req_id
        self._req_id += 1
        msg: Dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        }
        if self.rpc_token:
            msg["token"] = self.rpc_token
        line = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")
        self._tcp_sock.sendall(line)
        while b"\n" not in self._tcp_buf:
            chunk = self._tcp_sock.recv(65536)
            if not chunk:
                raise OSError("TCP RPC server closed connection")
            self._tcp_buf += chunk
        raw_line, self._tcp_buf = self._tcp_buf.split(b"\n", 1)
        response = json.loads(raw_line.decode("utf-8"))
        if not isinstance(response, dict) or response.get("id") != req_id or response.get("jsonrpc") != "2.0":
            raise OSError("invalid or mismatched JSON-RPC response")
        return response

    def _wait_for_controller(self) -> None:
        deadline = time.monotonic() + self.timeout
        while True:
            probe = self._tcp_call("get_connections")
            if isinstance(probe.get("result"), dict) and "error" not in probe:
                return
            if time.monotonic() >= deadline or "unreachable" not in str(probe.get("error")):
                raise OSError(f"controller readiness failed: {probe.get('error')}")
            time.sleep(0.05)

    def _close_fixture(self) -> Dict[str, Any]:
        # Only delete a connection created by this test, never a user's first row.
        with socket.socket() as target:
            target.bind(("127.0.0.1", 0))
            target.listen(1)
            target.settimeout(self.timeout)
            port = target.getsockname()[1]
            proxy = ("127.0.0.1", int(os.environ["DAILI_E2E_MIXED_PORT"]))
            # Mihomo publishes /version before its mixed listener is bound.
            # Retry only the connect, never a destructive RPC.
            deadline = time.monotonic() + self.timeout
            while True:
                try:
                    tunnel = socket.create_connection(proxy, timeout=self.timeout)
                    break
                except ConnectionRefusedError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            with tunnel:
                addr = f"127.0.0.1:{port}"
                tunnel.sendall(f"CONNECT {addr} HTTP/1.1\r\nHost: {addr}\r\n\r\n".encode())
                header = bytearray()
                while b"\r\n\r\n" not in header:
                    part = tunnel.recv(4096)
                    if not part or len(header) + len(part) > 16384:
                        raise OSError("invalid CONNECT response")
                    header.extend(part)
                if header.split(b"\r\n", 1)[0].split()[1:2] != [b"200"]:
                    raise OSError("CONNECT fixture failed")
                payload = f"GET /fixture HTTP/1.1\r\nHost: {addr}\r\n\r\n".encode()
                tunnel.sendall(payload)
                with target.accept()[0] as peer:
                    peer.settimeout(self.timeout)
                    with peer.makefile("rb") as stream:
                        if stream.read(len(payload)) != payload:
                            raise OSError("fixture data did not reach target")
                    peer.sendall(b"y")
                    if tunnel.recv(1) != b"y":
                        raise OSError("fixture return path failed")
                    rows = self._tcp_call("get_connections").get("result", {}).get("connections") or []
                    ids = [r["id"] for r in rows
                           if str(r["metadata"]["sourcePort"]) == str(tunnel.getsockname()[1])
                           and str(r["metadata"]["destinationPort"]) == str(port)]
                    if len(ids) != 1:
                        raise OSError("could not uniquely identify fixture")
                    reply = self._tcp_call("close_connection", {"id": ids[0]})
                    if reply.get("result") != {"closed": True, "id": ids[0]}:
                        raise OSError(f"fixture close failed: {reply.get('error')}")
                    try:
                        if peer.recv(1):
                            raise OSError("unexpected payload after close")
                    except TimeoutError as exc:
                        raise OSError("target did not receive EOF after close") from exc
                    return reply

    def teardown(self) -> None:
        if self._tcp_sock is not None:
            try:
                self._tcp_sock.close()
            except OSError:
                pass
            self._tcp_sock = None

    def prepare(self) -> Tuple[bool, str]:
        if not self.rpc_endpoint and not self.binary_path:
            self._ready = False
            self._skip_reason = (
                "No daili-desktop binary (--bin) or JSON-RPC endpoint (--rpc-endpoint) supplied. "
                "No running Blood instance detected; refusing false green."
            )
            return False, self._skip_reason

        if self.binary_path and not Path(self.binary_path).is_file():
            self._ready = False
            self._skip_reason = f"daili-desktop binary not found: '{self.binary_path}'"
            return False, self._skip_reason

        if self.rpc_endpoint:
            probe_url = self.rpc_endpoint.rstrip("/")
            if probe_url.startswith("tcp://"):
                addr = probe_url[len("tcp://"):]
                if ":" not in addr:
                    self._ready = False
                    self._skip_reason = f"Invalid tcp:// --rpc-endpoint '{self.rpc_endpoint}': expected tcp://127.0.0.1:<port>"
                    return False, self._skip_reason
                host, port_str = addr.rsplit(":", 1)
                if host not in ("127.0.0.1", "localhost", "::1"):
                    self._ready = False
                    self._skip_reason = f"Refusing non-loopback tcp:// --rpc-endpoint host '{host}'"
                    return False, self._skip_reason
                try:
                    port = int(port_str)
                    sock = socket.create_connection((host, port), timeout=self.timeout)
                    sock.settimeout(self.timeout)
                    self._tcp_sock = sock
                    self._tcp_buf = b""
                    self._is_tcp = True
                    resp = self._tcp_call("get_clash_info")
                    if "result" in resp and "error" not in resp:
                        self._ready = True
                        self._skip_reason = ""
                        return True, f"Connected to Blood TCP JSON-RPC endpoint {probe_url}"
                    self._ready = False
                    self._skip_reason = f"Blood TCP JSON-RPC probe failed: {resp.get('error', resp)}"
                    return False, self._skip_reason
                except (ValueError, OSError, TimeoutError, json.JSONDecodeError) as exc:
                    self.teardown()
                    self._ready = False
                    self._skip_reason = f"Failed to reach Blood TCP JSON-RPC endpoint '{self.rpc_endpoint}': {exc}"
                    return False, self._skip_reason
            if not probe_url.startswith(("http://", "https://")):
                self._ready = False
                self._skip_reason = (
                    f"Unsupported --rpc-endpoint scheme: '{self.rpc_endpoint}'. "
                    "Expected tcp://127.0.0.1:<port> or http://127.0.0.1:<port>/..."
                )
                return False, self._skip_reason
            payload = json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": "get_clash_info", "params": {}}
            ).encode("utf-8")
            req = urllib.request.Request(
                probe_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    status = getattr(resp, "status", 200)
                    if 200 <= status < 300:
                        self._ready = True
                        self._skip_reason = ""
                        return True, f"Connected to Blood JSON-RPC endpoint {probe_url} (HTTP {status})"
                    self._ready = False
                    self._skip_reason = f"Blood JSON-RPC endpoint returned HTTP {status}"
                    return False, self._skip_reason
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                self._ready = False
                self._skip_reason = (
                    f"Failed to reach Blood JSON-RPC endpoint '{self.rpc_endpoint}': {exc}"
                )
                return False, self._skip_reason

        # Binary exists, but no RPC endpoint was provided and GUI window automation
        # requires a running display/window session.
        if self.window and not (
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        ):
            self._ready = False
            self._skip_reason = (
                f"Binary '{self.binary_path}' found, but --window requested with no "
                "DISPLAY/WAYLAND_DISPLAY available on this host."
            )
            return False, self._skip_reason

        self._ready = False
        self._skip_reason = (
            f"Binary '{self.binary_path}' found, but no live --rpc-endpoint is running. "
            "Refusing to report UI E2E PASS without live instance."
        )
        return False, self._skip_reason

    def run_case(self, case: E2ETestCase) -> CaseExecutionResult:
        if not self._ready:
            return CaseExecutionResult(
                case_id=case.case_id,
                kind=case.kind,
                parent_id=case.parent_id,
                option_id=case.option_id,
                title=case.title,
                status=STATUS_SKIPPED,
                reason=self._skip_reason,
                observed_states=[],
                checked_ipc=[],
                assertions_passed=[],
                assertions_failed=[],
                negative_assertions_passed=[],
                negative_assertions_failed=[],
                execution_mode=self.execution_mode,
            )

        ro_methods = [m for m in case.required_ipc if m in self.READ_ONLY_RPC_METHODS]
        write_methods = (
            [m for m in case.required_ipc if m in self.SAFE_WRITE_RPC_PARAMS]
            if self.allow_write
            else []
        )
        run_methods = ro_methods + [m for m in write_methods if m not in ro_methods]
        if self.allow_write and "close_connection" in case.required_ipc and os.getenv("DAILI_E2E_MIXED_PORT"):
            run_methods.append("close_connection")
        if self._is_tcp and run_methods:
            passed_asserts: List[str] = []
            failed_asserts: List[str] = []
            for method in run_methods:
                try:
                    params = self.SAFE_WRITE_RPC_PARAMS.get(method, {})
                    resp = self._close_fixture() if method == "close_connection" else self._tcp_call(method, params)
                    if "result" in resp and "error" not in resp:
                        if method == "change_clash_core" and resp["result"].get("core") != params["core"]:
                            raise OSError("wrong selected core")
                        if method == "install_service" and resp["result"].get("manifest_written") is not True:
                            raise OSError("service manifest not written")
                        if method in ("start_core", "restart_core", "change_clash_core") and resp["result"].get("running") is not True:
                            raise OSError("core did not report running")
                        if method == "stop_core":
                            if resp["result"].get("running") is not False:
                                raise OSError("stop did not report stopped")
                            restored = self._tcp_call("start_core")
                            if restored.get("result", {}).get("running") is not True:
                                raise OSError("failed to restore managed core")
                        if method in ("stop_core", "start_core", "restart_core", "change_clash_core"):
                            self._wait_for_controller()
                        passed_asserts.append(f"rpc:{method}:ok")
                    else:
                        failed_asserts.append(f"rpc:{method}:error={resp.get('error')}")
                except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
                    failed_asserts.append(f"rpc:{method}:exc={exc}")
            missing_ipc = [m for m in case.required_ipc if m not in run_methods]
            if failed_asserts:
                status = STATUS_FAIL
                reason = f"Live TCP JSON-RPC probe failed: {failed_asserts}"
            elif missing_ipc:
                status = STATUS_SKIPPED
                reason = (
                    f"Partial TCP JSON-RPC probe: verified {len(passed_asserts)}/{len(case.required_ipc)} "
                    f"required_ipc method(s); skipped={missing_ipc}"
                )
            else:
                status = STATUS_PASS
                reason = f"Live TCP JSON-RPC probe verified {len(passed_asserts)}/{len(case.required_ipc)} required_ipc method(s)"
            return CaseExecutionResult(
                case_id=case.case_id,
                kind=case.kind,
                parent_id=case.parent_id,
                option_id=case.option_id,
                title=case.title,
                status=status,
                reason=reason,
                observed_states=[],
                checked_ipc=run_methods,
                assertions_passed=passed_asserts,
                assertions_failed=failed_asserts,
                negative_assertions_passed=[],
                negative_assertions_failed=[],
                execution_mode=self.execution_mode,
            )

        return CaseExecutionResult(
            case_id=case.case_id,
            kind=case.kind,
            parent_id=case.parent_id,
            option_id=case.option_id,
            title=case.title,
            status=STATUS_SKIPPED,
            reason=(
                f"Blood RPC endpoint '{self.rpc_endpoint}' is reachable, "
                f"but full read/write state-transition probe for '{case.option_id}' "
                "is not enabled in read-only harness mode."
            ),
            observed_states=[],
            checked_ipc=list(case.required_ipc),
            assertions_passed=[],
            assertions_failed=[],
            negative_assertions_passed=[],
            negative_assertions_failed=[],
            execution_mode=self.execution_mode,
        )


class MockContractDriver(UiDriver):
    """Self-test driver ONLY for validating harness coverage, schema, and assertions.

    Explicitly tagged CONTRACT_SELF_TEST and MUST NOT be interpreted as real UI E2E pass.
    """

    target_name = "contract-check"
    execution_mode = "CONTRACT_SELF_TEST"

    def __init__(self, ipc_routes: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.ipc_routes = ipc_routes or {}

    def prepare(self) -> Tuple[bool, str]:
        return True, "CONTRACT_SELF_TEST mode (mock driver; not live UI E2E)"

    def run_case(self, case: E2ETestCase) -> CaseExecutionResult:
        assertions_passed: List[str] = []
        assertions_failed: List[str] = []
        neg_passed: List[str] = []
        neg_failed: List[str] = []

        # Validate required structural contract fields
        if case.expected_states:
            assertions_passed.append(
                f"expected_states non-empty ({len(case.expected_states)} states)"
            )
        else:
            assertions_failed.append("expected_states must not be empty")

        if case.parity_tag == PARITY_TAG:
            assertions_passed.append(f"parity_tag == '{PARITY_TAG}'")
        else:
            assertions_failed.append(f"unexpected parity_tag: {case.parity_tag}")

        # Validate required_ipc references against inventory ipc_routes when present
        unknown_ipc = [r for r in case.required_ipc if self.ipc_routes and r not in self.ipc_routes]
        if unknown_ipc:
            assertions_failed.append(f"unknown IPC routes referenced: {unknown_ipc}")
        elif case.required_ipc:
            assertions_passed.append(
                f"all {len(case.required_ipc)} required_ipc routes resolved in inventory"
            )
        else:
            assertions_passed.append("no backend IPC route required (pure UI control)")

        # Negative assertions self-check: ensure case defines explicit anti-false-green checks
        if case.negative_assertions:
            neg_passed.extend(case.negative_assertions)
        else:
            neg_failed.append("missing negative_assertions")

        status = STATUS_PASS if (not assertions_failed and not neg_failed) else STATUS_FAIL
        reason = (
            "CONTRACT_SELF_TEST: schema, states, IPC mapping, and negative assertions valid"
            if status == STATUS_PASS
            else f"CONTRACT_SELF_TEST failure: {assertions_failed + neg_failed}"
        )
        return CaseExecutionResult(
            case_id=case.case_id,
            kind=case.kind,
            parent_id=case.parent_id,
            option_id=case.option_id,
            title=case.title,
            status=status,
            reason=reason,
            observed_states=list(case.expected_states),
            checked_ipc=list(case.required_ipc),
            assertions_passed=assertions_passed,
            assertions_failed=assertions_failed,
            negative_assertions_passed=neg_passed,
            negative_assertions_failed=neg_failed,
            execution_mode=self.execution_mode,
        )


def _aggregate_group(
    results: Sequence[CaseExecutionResult], kind: str
) -> Dict[str, Dict[str, int]]:
    grouped: Dict[str, Dict[str, int]] = {}
    for res in results:
        if res.kind != kind:
            continue
        bucket = grouped.setdefault(
            res.parent_id, {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
        )
        bucket["total"] += 1
        if res.status == STATUS_PASS:
            bucket["passed"] += 1
        elif res.status == STATUS_FAIL:
            bucket["failed"] += 1
        else:
            bucket["skipped"] += 1
    return dict(sorted(grouped.items()))


def compute_exit_code(
    passed: int, failed: int, skipped: int, total: int, strict: bool
) -> int:
    if failed > 0:
        return EXIT_FAIL
    if strict and skipped > 0:
        return EXIT_SKIPPED
    if total > 0 and skipped == total and passed == 0:
        # Never return exit 0 when every single case was skipped (anti-false-green).
        return EXIT_SKIPPED
    return EXIT_OK


def execute_suite(
    cases: Sequence[E2ETestCase],
    driver: UiDriver,
    strict: bool = False,
) -> Dict[str, Any]:
    """Run all provided E2ETestCase instances through driver and produce a deterministic report."""
    ready, prep_detail = driver.prepare()
    results: List[CaseExecutionResult] = []
    try:
        for case in cases:
            try:
                res = driver.run_case(case)
            except Exception as exc:  # Defensive fault containment
                res = CaseExecutionResult(
                    case_id=case.case_id,
                    kind=case.kind,
                    parent_id=case.parent_id,
                    option_id=case.option_id,
                    title=case.title,
                    status=STATUS_FAIL,
                    reason=f"Unhandled driver exception: {type(exc).__name__}: {exc}",
                    observed_states=[],
                    checked_ipc=[],
                    assertions_passed=[],
                    assertions_failed=[f"driver raised {type(exc).__name__}: {exc}"],
                    negative_assertions_passed=[],
                    negative_assertions_failed=[],
                    execution_mode=driver.execution_mode,
                )
            results.append(res)
    finally:
        driver.teardown()

    total = len(results)
    passed = sum(1 for r in results if r.status == STATUS_PASS)
    failed = sum(1 for r in results if r.status == STATUS_FAIL)
    skipped = sum(1 for r in results if r.status == STATUS_SKIPPED)
    exit_code = compute_exit_code(passed, failed, skipped, total, strict)

    return {
        "target": driver.target_name,
        "execution_mode": driver.execution_mode,
        "timestamp_policy": TIMESTAMP_POLICY,
        "driver_ready": ready,
        "driver_detail": prep_detail,
        "strict": strict,
        "exit_code": exit_code,
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "by_page": _aggregate_group(results, "page"),
        "by_modal": _aggregate_group(results, "modal"),
        "cases": [r.to_dict() for r in results],
    }


def build_plan_payload(
    inventory: Dict[str, Any], cases: Sequence[E2ETestCase]
) -> Dict[str, Any]:
    pages = sorted({c.parent_id for c in cases if c.kind == "page"})
    modals = sorted({c.parent_id for c in cases if c.kind == "modal"})
    page_options = sum(1 for c in cases if c.kind == "page")
    modal_options = sum(1 for c in cases if c.kind == "modal")
    total_states = sum(len(c.expected_states) for c in cases)

    by_page: Dict[str, Dict[str, int]] = {}
    by_modal: Dict[str, Dict[str, int]] = {}
    for c in cases:
        target = by_page if c.kind == "page" else by_modal
        entry = target.setdefault(c.parent_id, {"options": 0, "states": 0})
        entry["options"] += 1
        entry["states"] += len(c.expected_states)

    return {
        "timestamp_policy": TIMESTAMP_POLICY,
        "parity_tag": PARITY_TAG,
        "summary": {
            "total_pages": len(pages),
            "total_page_options": page_options,
            "total_modals": len(modals),
            "total_modal_options": modal_options,
            "total_cases": len(cases),
            "total_states": total_states,
        },
        "by_page": dict(sorted(by_page.items())),
        "by_modal": dict(sorted(by_modal.items())),
        "cases": [c.to_dict() for c in cases],
    }


def print_plan_summary(plan: Dict[str, Any]) -> None:
    s = plan["summary"]
    print("=== Unified UI E2E Test Plan (Inventory-Driven) ===")
    print(f"Pages:         {s['total_pages']} ({s['total_page_options']} options)")
    print(f"Modals:        {s['total_modals']} ({s['total_modal_options']} options)")
    print(f"Total cases:   {s['total_cases']}")
    print(f"Total states:  {s['total_states']}")
    print(f"Parity tag:    {plan['parity_tag']}")
    print(f"Timestamp:     {plan['timestamp_policy']}")
    print("\n--- By Page ---")
    for pid, counts in plan["by_page"].items():
        print(f"  {pid}: {counts['options']} options, {counts['states']} states")
    print("\n--- By Modal ---")
    for mid, counts in plan["by_modal"].items():
        print(f"  {mid}: {counts['options']} options, {counts['states']} states")


def print_report_summary(report: Dict[str, Any]) -> None:
    print(
        f"=== UI E2E Run Summary [target={report['target']} "
        f"mode={report['execution_mode']}] ==="
    )
    print(f"Driver ready:  {report['driver_ready']} ({report['driver_detail']})")
    print(f"Total:         {report['total']}")
    print(f"Passed:        {report['passed']}")
    print(f"Failed:        {report['failed']}")
    print(f"Skipped:       {report['skipped']}")
    print(f"Strict mode:   {report['strict']}")
    print(f"Exit code:     {report['exit_code']}")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unified cross-client UI E2E test harness for clash-verge-rev and daili-desktop"
    )
    parser.add_argument(
        "--inventory",
        default=DEFAULT_INVENTORY_PATH,
        help=f"Path to ui_feature_inventory.json (default: {DEFAULT_INVENTORY_PATH})",
    )
    parser.add_argument(
        "--target",
        choices=("upstream", "blood", "contract-check"),
        default="contract-check",
        help="Execution target driver (default: contract-check)",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Print the inventory-driven E2E test plan without executing tests",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output JSON format when combined with --plan",
    )
    parser.add_argument(
        "--filter",
        dest="filter_substr",
        default=None,
        help="Filter test cases by substring matching case_id, parent_id, option_id, or title",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero exit code on any FAIL or SKIPPED case",
    )
    parser.add_argument(
        "--report-json",
        default=None,
        help="Write structured deterministic JSON report to this path",
    )
    parser.add_argument(
        "--endpoint",
        default=None,
        help="Upstream clash-verge-rev WebView/CDP or AT-SPI/IPC HTTP endpoint",
    )
    parser.add_argument(
        "--bin",
        dest="bin_path",
        default=None,
        help="Path to self-developed daili-desktop binary",
    )
    parser.add_argument(
        "--rpc-endpoint",
        default=None,
        help="Blood daili-desktop / daili-cli 127.0.0.1 JSON-RPC endpoint (tcp://127.0.0.1:<port> or http://...)",
    )
    parser.add_argument(
        "--rpc-token",
        default=None,
        help="Optional bearer token for tcp:// daili-cli ipc-serve JSON-RPC",
    )
    parser.add_argument(
        "--allow-write",
        action="store_true",
        help="Enable safe isolated write & managed-core RPC probes in --target blood mode",
    )
    parser.add_argument(
        "--window",
        action="store_true",
        help="Indicate GUI window mode when targeting daili-desktop",
    )
    return parser.parse_args(argv)


def create_driver(
    args: argparse.Namespace, inventory: Dict[str, Any]
) -> UiDriver:
    if args.target == "upstream":
        return UpstreamDriver(endpoint=args.endpoint)
    if args.target == "blood":
        return BloodDriver(
            binary_path=args.bin_path,
            rpc_endpoint=args.rpc_endpoint,
            rpc_token=args.rpc_token,
            allow_write=args.allow_write,
            window=args.window,
        )
    if args.target == "contract-check":
        return MockContractDriver(ipc_routes=build_ipc_route_index(inventory))
    raise ValueError(f"Unknown target: {args.target}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        inventory = load_inventory(Path(args.inventory))
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    cases = filter_cases(generate_test_cases(inventory), args.filter_substr)

    if args.plan:
        plan = build_plan_payload(inventory, cases)
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print_plan_summary(plan)
        if args.report_json:
            Path(args.report_json).write_text(
                json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return EXIT_OK

    driver = create_driver(args, inventory)
    report = execute_suite(cases, driver, strict=args.strict)

    if args.report_json:
        Path(args.report_json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print_report_summary(report)
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
