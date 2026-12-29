#!/usr/bin/env python3
"""Offline integration tests for the native Windows executables (Wave 2).

Covered contracts (all loopback / local only, no external network):
  * daili-cli.exe sub-fetch <url> <out>
      - Clash YAML subscription (proxies/rules preserved by name)
      - base64-encoded v2ray subscription (node names preserved)
      - subscription with a `subscription-userinfo` response header
      - HTTP 404 must fail with a non-zero exit code
  * daili-cli.exe ipc-serve --port 0
      - first stdout line is JSON {"port": int, "token": str}
      - newline-delimited JSON-RPC 2.0 over 127.0.0.1:<port> (token attached
        as a top-level "token" field on every request)
      - daili.ping -> "pong"
      - daili.routes.count -> current inventory count
      - get_verge_config -> structured object (not a bare `true` stub)
      - unknown method -> error.code == -32601
      - known-but-unimplemented route -> error or structured data, never bare `true`
  * daili-cli.exe profile-build <profile.yaml> <script.js|-> <out.yaml>
      - BloodJS `function main(config)` mutation is applied
      - "-" copies the profile unchanged
      - a corrupt script fails safely (no crash code, no truncated output)
  * daili-desktop.exe --check
      - exit code 0, stdout contains "ok", no window / no hang

Binary resolution: DAILI_CLI_BIN / DAILI_DESKTOP_BIN, else <repo>/dist/,
else an automatic frozen `blood build` into a private temp directory
(set DAILI_NO_AUTOBUILD=1 to disable auto-building).

Every test uses its own tempfile DAILI_HOME; proxy environment variables are
stripped from child processes only.  Run:  python tests/test_wave_integration.py
"""
import atexit
import base64
import http.server
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOOD_DIR = ROOT / "daili-blood"
PROXY_VARS = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
)

CLI = None
DESKTOP = None
_SERVER = None
_PORT = None
_BUILD_DIR = None
_BUILD_DB = None
_BUILD_LOCK = threading.Lock()

CLASH_YAML = """mixed-port: 17890
mode: rule
log-level: info
proxies:
  - name: hk-edge
    type: ss
    server: 127.0.0.1
    port: 18388
    cipher: aes-256-gcm
    password: local-only-password
  - name: sg-edge
    type: vmess
    server: 127.0.0.1
    port: 18389
    uuid: 11111111-2222-3333-4444-555555555555
    alterId: 0
    cipher: auto
proxy-groups:
  - name: PROXY
    type: select
    proxies:
      - hk-edge
      - sg-edge
rules:
  - DOMAIN-SUFFIX,example.com,PROXY
  - IP-CIDR,127.0.0.1/32,DIRECT,no-resolve
  - MATCH,DIRECT
"""

V2RAY_VMESS = "vmess://" + base64.b64encode(json.dumps({
    "v": "2",
    "ps": "v2-hk",
    "add": "127.0.0.1",
    "port": "18443",
    "id": "11111111-2222-3333-4444-555555555555",
    "aid": "0",
    "scy": "auto",
    "net": "tcp",
    "type": "none",
    "host": "",
    "path": "",
    "tls": "",
}).encode("utf-8")).decode("ascii")
V2RAY_VLESS = (
    "vless://11111111-2222-3333-4444-555555555555@127.0.0.1:18444"
    "?encryption=none&security=none&type=tcp#v2-sg"
)
V2RAY_BODY = base64.b64encode((V2RAY_VMESS + "\n" + V2RAY_VLESS + "\n").encode("utf-8"))


class _SubHandler(http.server.BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        entry = self.routes.get(path)
        if entry is None:
            body = b"not found"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        ctype, body, headers = entry
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


def clean_env(home: Path) -> dict:
    env = dict(os.environ)
    for key in PROXY_VARS:
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["DAILI_HOME"] = str(home)
    return env


def _find_clang() -> str:
    cands = []
    if os.environ.get("BLOOD_CC"):
        cands.append(Path(os.environ["BLOOD_CC"]))
        which_cc = shutil.which(os.environ["BLOOD_CC"])
        if which_cc:
            cands.append(Path(which_cc))
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        if base:
            cands.append(Path(base) / "LLVM" / "bin" / "clang.exe")
    for name in ("clang.exe", "clang"):
        found = shutil.which(name)
        if found:
            cands.append(Path(found))
    for cand in cands:
        if cand.is_file():
            return str(cand)
    raise RuntimeError(
        "cannot auto-build: no clang found (set BLOOD_CC or DAILI_CLI_BIN / DAILI_DESKTOP_BIN)"
    )


def _find_blood() -> str:
    for name in ("blood.exe", "blood"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("cannot auto-build: blood CLI not found on PATH")


def _auto_build(app: str, entry: str) -> str:
    global _BUILD_DIR, _BUILD_DB
    with _BUILD_LOCK:
        if _BUILD_DIR is None:
            _BUILD_DIR = Path(tempfile.mkdtemp(prefix="daili-wave-it-"))
            atexit.register(shutil.rmtree, _BUILD_DIR, True)
            _BUILD_DB = _BUILD_DIR / "db"
        out = _BUILD_DIR / f"daili-{app}.exe"
        if out.is_file():
            return str(out)
        if not BLOOD_DIR.is_dir():
            raise RuntimeError(f"daili-blood workspace not found: {BLOOD_DIR}")
        blood = _find_blood()
        clang = _find_clang()
        env = dict(os.environ)
        for key in PROXY_VARS:
            env.pop(key, None)
        env["NO_PROXY"] = "127.0.0.1,localhost"
        env["BLOOD_CC"] = clang
        print(f"[wave2-it] auto-building {entry} (set DAILI_{app.upper()}_BIN to skip)", flush=True)
        p = subprocess.run(
            [blood, "--db", str(_BUILD_DB), "build", entry, "--frozen", "-o", str(out)],
            cwd=str(BLOOD_DIR), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=900,
        )
        if p.returncode != 0 or not out.is_file():
            raise RuntimeError(
                f"auto-build of {entry} failed (exit {p.returncode})\n"
                f"stdout: {p.stdout[-2000:]}\nstderr: {p.stderr[-2000:]}"
            )
        return str(out)


def resolve_binary(app: str, env_name: str, entry: str) -> str:
    override = os.environ.get(env_name)
    if override:
        path = Path(override)
        if not path.is_file():
            raise RuntimeError(f"{env_name} does not point to an existing file: {override}")
        return str(path)
    for cand in (ROOT / "dist" / f"daili-{app}.exe", ROOT / "dist" / f"daili-{app}",
                 ROOT / f"daili-{app}.exe"):
        if cand.is_file():
            return str(cand)
    if os.environ.get("DAILI_NO_AUTOBUILD") == "1":
        raise RuntimeError(
            f"daili-{app} binary not found; set {env_name} or unset DAILI_NO_AUTOBUILD"
        )
    return _auto_build(app, entry)


def setUpModule():
    global CLI, DESKTOP, _SERVER, _PORT
    CLI = resolve_binary("cli", "DAILI_CLI_BIN", "daili_cli.main")
    DESKTOP = resolve_binary("desktop", "DAILI_DESKTOP_BIN", "daili_desktop.main")
    print(f"[wave2-it] cli={CLI}\n[wave2-it] desktop={DESKTOP}", flush=True)
    _SubHandler.routes = {
        "/clash": ("text/yaml; charset=utf-8", CLASH_YAML.encode("utf-8"), {}),
        "/v2ray": ("text/plain; charset=utf-8", V2RAY_BODY, {}),
        "/userinfo": (
            "text/yaml; charset=utf-8",
            CLASH_YAML.encode("utf-8"),
            {"subscription-userinfo": "upload=1234; download=5678; total=104857600; expire=4102444800"},
        ),
    }
    _SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SubHandler)
    _SERVER.daemon_threads = True
    _PORT = _SERVER.server_address[1]
    threading.Thread(target=_SERVER.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()


def tearDownModule():
    if _SERVER is not None:
        _SERVER.shutdown()
        _SERVER.server_close()


def _run_cli(args, cwd: Path, home: Path, timeout: int = 25):
    return subprocess.run(
        [CLI, *args], cwd=str(cwd), env=clean_env(home),
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )


def _detail(p) -> str:
    return f"exit={p.returncode} stdout={p.stdout[:1200]!r} stderr={p.stderr[:1200]!r}"


def _has_mode(text: str, value: str) -> bool:
    return re.search(rf"""mode["']?\s*[:=]\s*["']?{value}\b""", text) is not None


class SubFetchTests(unittest.TestCase):
    def _fetch(self, path: str, name: str = "sub-out.txt"):
        tmp = tempfile.TemporaryDirectory(prefix="daili-sub-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        home = base / "home"
        out = base / name
        url = f"http://127.0.0.1:{_PORT}{path}"
        p = _run_cli(["sub-fetch", url, str(out)], base, home)
        return p, out

    def test_clash_yaml_subscription(self):
        p, out = self._fetch("/clash", "clash-out.yaml")
        self.assertEqual(p.returncode, 0, "sub-fetch is missing or failed for Clash YAML: " + _detail(p))
        self.assertTrue(out.is_file(), f"sub-fetch did not write {out}: {_detail(p)}")
        text = out.read_text(encoding="utf-8", errors="replace")
        self.assertTrue(text.strip(), "sub-fetch produced an empty output file")
        self.assertIn("hk-edge", text, "parsed Clash output lost proxy name hk-edge")
        self.assertIn("sg-edge", text, "parsed Clash output lost proxy name sg-edge")
        self.assertIn("proxies", text, "parsed Clash output has no proxies section")

    def test_base64_v2ray_subscription(self):
        p, out = self._fetch("/v2ray", "v2ray-out.yaml")
        self.assertEqual(p.returncode, 0, "sub-fetch failed for base64 v2ray subscription: " + _detail(p))
        self.assertTrue(out.is_file(), f"sub-fetch did not write {out}: {_detail(p)}")
        text = out.read_text(encoding="utf-8", errors="replace")
        self.assertTrue(text.strip(), "sub-fetch produced an empty output file")
        self.assertIn("v2-hk", text, "vmess node name v2-hk missing from parsed output")
        self.assertIn("v2-sg", text, "vless node name v2-sg missing from parsed output")

    def test_subscription_userinfo_header(self):
        p, out = self._fetch("/userinfo", "userinfo-out.yaml")
        self.assertEqual(p.returncode, 0, "sub-fetch failed with subscription-userinfo header: " + _detail(p))
        self.assertTrue(out.is_file(), f"sub-fetch did not write {out}: {_detail(p)}")
        text = out.read_text(encoding="utf-8", errors="replace")
        self.assertIn("hk-edge", text)

    def test_http_error_is_rejected(self):
        p, out = self._fetch("/missing-subscription", "missing-out.yaml")
        self.assertEqual(p.returncode, 1,
                         "sub-fetch must fail with exit code 1 on HTTP 404: " + _detail(p))
        self.assertFalse(out.exists() and out.stat().st_size > 0,
                         "sub-fetch must not leave a non-empty output after HTTP error")


class _IpcClient:
    def __init__(self, port: int, token: str):
        self.port = port
        self.token = token
        self.sock = None
        self.rfile = None
        self.next_id = 0

    def _connect(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.settimeout(20)
        self.sock = sock
        self.rfile = sock.makefile("rb")

    def request(self, method: str, params=None) -> dict:
        if self.sock is None:
            self._connect()
        self.next_id += 1
        req_id = self.next_id
        payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "token": self.token}
        if params is not None:
            payload["params"] = params
        wire = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        raw = b""
        for attempt in (1, 2):
            try:
                self.sock.sendall(wire)
                raw = self.rfile.readline()
            except OSError:
                raw = b""
            if raw:
                break
            if attempt == 1:
                self.close()
                self._connect()
        if not raw:
            raise AssertionError(f"ipc-serve returned no response for {method!r}")
        try:
            resp = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise AssertionError(f"non-JSON response for {method!r}: {raw[:400]!r}") from exc
        if not isinstance(resp, dict):
            raise AssertionError(f"JSON-RPC response is not an object for {method!r}: {resp!r}")
        return resp

    def close(self):
        try:
            if self.rfile is not None:
                self.rfile.close()
        except OSError:
            pass
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass
        self.rfile = None
        self.sock = None


class IpcServeTests(unittest.TestCase):
    proc = None
    client = None
    tmp = None
    handshake_line = None

    @classmethod
    def _cleanup(cls):
        if cls.client is not None:
            cls.client.close()
            cls.client = None
        p = cls.proc
        if p is not None:
            try:
                if p.stdin:
                    p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=2)
            for stream in (p.stdout, p.stderr):
                try:
                    if stream:
                        stream.close()
                except OSError:
                    pass
            cls.proc = None
        if cls.tmp is not None:
            cls.tmp.cleanup()
            cls.tmp = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="daili-ipc-")
        home = Path(cls.tmp.name) / "home"
        try:
            # Give ipc-serve a valid, isolated DAILI_HOME so config routes have real data.
            try:
                _run_cli(["init"], Path(cls.tmp.name), home, timeout=15)
            except (OSError, subprocess.TimeoutExpired):
                pass
            cls.proc = subprocess.Popen(
                [CLI, "ipc-serve", "--port", "0"], cwd=cls.tmp.name, env=clean_env(home),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            lines: queue.Queue = queue.Queue()

            def _reader():
                try:
                    lines.put(cls.proc.stdout.readline())
                except Exception as exc:  # pragma: no cover - defensive
                    lines.put(exc)

            threading.Thread(target=_reader, daemon=True).start()
            try:
                first = lines.get(timeout=20)
            except queue.Empty:
                rc = cls.proc.poll()
                err = ""
                if rc is not None and cls.proc.stderr:
                    err = cls.proc.stderr.read()
                raise AssertionError(
                    "ipc-serve did not print its JSON handshake line within 20s"
                    + (f" (exited {rc}: {err[:1000]!r})" if rc is not None else "")
                )
            if isinstance(first, Exception):
                raise AssertionError(f"failed reading ipc-serve handshake: {first!r}")
            if not first.strip():
                if cls.proc.poll() is None:
                    try:
                        cls.proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
                rc = cls.proc.poll()
                err = ""
                if rc is not None and cls.proc.stderr:
                    err = cls.proc.stderr.read()
                raise AssertionError(
                    f"ipc-serve exited without handshake (exit {rc}): {err[:1000]!r}"
                )
            cls.handshake_line = first.strip()
            try:
                hello = json.loads(cls.handshake_line)
            except ValueError as exc:
                raise AssertionError(
                    f"ipc-serve first stdout line is not JSON: {cls.handshake_line!r}"
                ) from exc
            if not isinstance(hello, dict):
                raise AssertionError(f"ipc-serve handshake is not an object: {hello!r}")
            port = hello.get("port")
            token = hello.get("token")
            if type(port) is not int or not (1 <= port <= 65535):
                raise AssertionError(f"ipc-serve handshake has invalid port: {hello!r}")
            if not isinstance(token, str):
                raise AssertionError(f"ipc-serve handshake has no string token: {hello!r}")
            cls.client = _IpcClient(port, token)
        except BaseException:
            cls._cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        cls._cleanup()

    def _rpc(self, method: str, params=None) -> dict:
        return self.client.request(method, params)

    def test_get_verge_config_returns_structured_config(self):
        resp = self._rpc("get_verge_config")
        self.assertNotIn("error", resp, f"get_verge_config returned error: {resp!r}")
        result = resp.get("result")
        self.assertIsInstance(result, dict,
                              f"get_verge_config must return a structured config object, got {result!r}")
        self.assertGreaterEqual(len(result), 1, "get_verge_config returned an empty object")

    def test_tun_mtu_roundtrip_and_rejection(self):
        original = self._rpc("get_verge_config")["result"]
        self.assertEqual(original["tun_mtu"], 1500)
        try:
            for mtu in (1280, 9000, 1432):
                reply = self._rpc("patch_verge_config", {"tun_mtu": mtu})
                self.assertEqual(reply["result"]["tun_mtu"], mtu)
                current = self._rpc("get_verge_config")["result"]
                self.assertEqual(current["tun_mtu"], mtu)
                self.assertEqual(current["enable_tun"], original["enable_tun"])
            for invalid in (1279, 9001, "bad", False, -1):
                reply = self._rpc("patch_verge_config", {"tun_mtu": invalid})
                self.assertEqual(reply["error"]["code"], -32602)
                self.assertEqual(self._rpc("get_verge_config")["result"]["tun_mtu"], 1432)
        finally:
            self._rpc("patch_verge_config", {"tun_mtu": original["tun_mtu"]})

    def test_known_unimplemented_route_is_not_a_bare_true_stub(self):
        resp = self._rpc("get_clash_info")
        if "error" in resp:
            err = resp["error"]
            self.assertIsInstance(err, dict, f"malformed JSON-RPC error: {resp!r}")
            self.assertIsInstance(err.get("code"), int, f"error has no integer code: {resp!r}")
        else:
            self.assertIn("result", resp, f"response has neither result nor error: {resp!r}")
            result = resp["result"]
            self.assertNotIsInstance(result, bool,
                                     f"known route returned bare boolean stub: {resp!r}")

    def test_ping_returns_pong(self):
        resp = self._rpc("daili.ping")
        self.assertNotIn("error", resp, f"daili.ping returned error: {resp!r}")
        self.assertEqual(resp.get("result"), "pong", f"unexpected daili.ping result: {resp!r}")

    def test_routes_count_matches_inventory(self):
        resp = self._rpc("daili.routes.count")
        self.assertNotIn("error", resp, f"daili.routes.count returned error: {resp!r}")
        result = resp.get("result")
        self.assertIs(type(result), int, f"daili.routes.count must be an integer, got {result!r}")
        inventory = Path(__file__).resolve().parents[1] / "scripts" / "ui_feature_inventory.json"
        expected = len(json.loads(inventory.read_text(encoding="utf-8"))["ipc_routes"])
        self.assertEqual(result, expected)

    def test_unknown_method_returns_32601(self):
        resp = self._rpc("daili.definitely.unknown.method")
        err = resp.get("error")
        self.assertIsInstance(err, dict, f"unknown method must return a JSON-RPC error: {resp!r}")
        self.assertEqual(err.get("code"), -32601,
                         f"unknown method error code must be -32601: {resp!r}")


class ProfileBuildTests(unittest.TestCase):
    PROFILE = """mixed-port: 17890
mode: rule
log-level: info
proxies:
  - name: hk-edge
    type: ss
    server: 127.0.0.1
    port: 18388
    cipher: aes-256-gcm
    password: local-only-password
rules:
  - MATCH,DIRECT
"""
    GOOD_SCRIPT = "function main(config) {\n  config.mode = 'direct';\n  return config;\n}\n"

    def _setup(self):
        tmp = tempfile.TemporaryDirectory(prefix="daili-profile-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        profile = base / "profile.yaml"
        profile.write_text(self.PROFILE, encoding="utf-8")
        return base, profile

    def test_bloodjs_script_modifies_profile(self):
        base, profile = self._setup()
        script = base / "script.js"
        script.write_text(self.GOOD_SCRIPT, encoding="utf-8")
        out = base / "built.yaml"
        before = profile.read_bytes()
        p = _run_cli(["profile-build", str(profile), str(script), str(out)], base, base / "home")
        self.assertEqual(p.returncode, 0, "profile-build failed: " + _detail(p))
        self.assertEqual(profile.read_bytes(), before, "profile-build must not modify its input")
        self.assertTrue(out.is_file(), f"profile-build did not write {out}: {_detail(p)}")
        text = out.read_text(encoding="utf-8", errors="replace")
        self.assertTrue(_has_mode(text, "direct"),
                        f"script mutation mode=direct not applied; output:\n{text[:800]}")
        self.assertIn("hk-edge", text, "profile-build dropped existing proxies")

    def test_dash_script_keeps_profile(self):
        base, profile = self._setup()
        out = base / "built.yaml"
        p = _run_cli(["profile-build", str(profile), "-", str(out)], base, base / "home")
        self.assertEqual(p.returncode, 0, "profile-build with '-' failed: " + _detail(p))
        self.assertTrue(out.is_file(), f"profile-build did not write {out}: {_detail(p)}")
        text = out.read_text(encoding="utf-8", errors="replace")
        self.assertTrue(_has_mode(text, "rule"), f"passthrough lost original mode rule:\n{text[:800]}")
        self.assertIn("hk-edge", text)

    def test_corrupt_script_falls_back_or_errors_safely(self):
        base, profile = self._setup()
        script = base / "broken.js"
        script.write_text("function main(config) { this (( is not valid javascript\n", encoding="utf-8")
        out = base / "built.yaml"
        before = profile.read_bytes()
        p = _run_cli(["profile-build", str(profile), str(script), str(out)], base, base / "home")
        self.assertIn(p.returncode, (0, 1),
                      "corrupt script must not crash the process: " + _detail(p))
        self.assertEqual(profile.read_bytes(), before, "corrupt script must not modify input profile")
        if p.returncode == 0:
            self.assertTrue(out.is_file(), "fallback succeeded but wrote no output file")
            text = out.read_text(encoding="utf-8", errors="replace")
            self.assertTrue(_has_mode(text, "rule"),
                            f"corrupt script fallback must keep original config:\n{text[:800]}")
            self.assertIn("hk-edge", text)
        elif out.exists() and out.stat().st_size > 0:
            text = out.read_text(encoding="utf-8", errors="replace")
            self.assertIn("hk-edge", text, "failed profile-build left a truncated output file")


class DesktopCheckTests(unittest.TestCase):
    def test_service_option_rejected(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(
                [DESKTOP, "--service", "--system"], cwd=home, env=clean_env(Path(home)),
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("Unknown service action", result.stderr)

    @unittest.skipIf(os.name == "nt", "Linux/macOS UWP degradation")
    def test_desktop_clear_and_uwp(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            env = clean_env(root)
            (root / "logs").mkdir(exist_ok=True)
            log = root / "logs" / "runtime.log"
            log.write_text("fixture")
            with subprocess.Popen([CLI, "ipc-serve", "--clients", "4", "--port", "0"],
                                  env=env, cwd=home, stdout=subprocess.PIPE, text=True) as proc:
                try:
                    hello = json.loads(proc.stdout.readline())
                    def action(method):
                        return subprocess.run(
                            [DESKTOP, "--action", str(hello["port"]), hello["token"], method],
                            env=env, cwd=home, capture_output=True, text=True, timeout=10,
                        )
                    result = subprocess.run(
                        [DESKTOP, "--action", str(hello["port"]), hello["token"], "save_mtu", "1444"],
                        env=env, cwd=home, capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertIn('"tun_mtu":1444', action("get_verge_config").stdout)
                    self.assertIn("tun_mtu: 1444", (root / "settings.yaml").read_text())
                    result = action("invoke_uwp_tool")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("unsupported_os", result.stdout)
                    self.assertEqual(log.read_text(), "fixture")
                    result = action("clear_logs")
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertEqual(log.read_text(), "")
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_desktop_check_mode(self):
        tmp = tempfile.TemporaryDirectory(prefix="daili-desktop-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        try:
            p = subprocess.run(
                [DESKTOP, "--check"], cwd=str(base), env=clean_env(base / "home"),
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=20,
            )
        except subprocess.TimeoutExpired:
            self.fail("daili-desktop.exe --check hung (must not open a window or block)")
        self.assertEqual(p.returncode, 0, "daili-desktop.exe --check failed: " + _detail(p))
        self.assertIn("ok", p.stdout.lower(),
                      f"--check stdout must contain 'ok': {p.stdout!r} {p.stderr!r}")


if __name__ == "__main__":
    names = [name for name in sys.argv[1:] if not name.startswith("-")]
    verbosity = 2
    if names:
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromNames(names)
    else:
        suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    ok = result.wasSuccessful()
    print(f"{'PASS' if ok else 'FAIL'} wave integration: run={result.testsRun} "
          f"failures={len(result.failures)} errors={len(result.errors)} skipped={len(result.skipped)}")
    sys.exit(0 if ok else 1)
