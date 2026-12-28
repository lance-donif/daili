#!/usr/bin/env python3
"""Daili Mihomo + Xray E2E checks.

DEFAULT MODE (no environment variables): completely offline.
  * Never starts Mihomo or Xray and never binds a listener.
  * Runs the available Blood chain artifacts: daili-cli self-check and a
    structural profile-build check (proxies / proxy-groups / rules / mode) when
    those commands exist; otherwise reports SKIP with a clear hint.
  * Never touches the system proxy, registry, hosts, DNS, firewall, services,
    the default DAILI_HOME (%LOCALAPPDATA%\\Daili) or any existing process.

REAL KERNEL MODE (explicit opt-in): set BOTH DAILI_E2E_MIHOMO_BIN and
DAILI_E2E_XRAY_BIN to local binaries.  Only then are Mihomo and Xray started,
on 127.0.0.1 with dynamically allocated ephemeral ports inside a private temp
directory.  All HTTP calls use ProxyHandler({}) or an explicit proxy URL;
child processes get proxy environment variables stripped (child copy only).
No external network is used: every target is 127.0.0.1.
"""
import http.client
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from xraymock import start_xray

ROOT = Path(__file__).resolve().parents[2]
PROXY_VARS = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
)


class EchoHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"ok": True, "path": self.path, "engine": "mihomo+xray"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def clean_env(extra=None):
    env = dict(os.environ)
    for key in PROXY_VARS:
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    if extra:
        env.update(extra)
    return env


def direct_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def resolve_cli():
    override = os.environ.get("DAILI_CLI_BIN")
    if override:
        return override if Path(override).is_file() else None
    for cand in (ROOT / "dist" / "daili-cli.exe", ROOT / "dist" / "daili-cli"):
        if cand.is_file():
            return str(cand)
    return None


def record(results, name, status, detail=""):
    results.append((name, status, detail))
    print(f"[{status}] {name}" + (f" ({detail})" if detail else ""))


def free_ports(names):
    socks, ports = [], {}
    try:
        for name in names:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            socks.append(s)
            ports[name] = s.getsockname()[1]
    finally:
        for s in socks:
            s.close()
    return ports


def wait_port(host, port, timeout=10.0, proc=None):
    end = time.time() + timeout
    while time.time() < end:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


# ---------------------------------------------------------------------------
# Offline checks
# ---------------------------------------------------------------------------
def offline_checks(results):
    cli = resolve_cli()
    if cli is None:
        record(results, "blood_cli_available", "SKIP",
               "set DAILI_CLI_BIN or build dist/daili-cli.exe to run offline checks")
        return
    with tempfile.TemporaryDirectory(prefix="daili-mihomo-offline-") as tmp:
        base = Path(tmp)
        env = clean_env({"DAILI_HOME": str(base / "home")})
        try:
            p = subprocess.run([cli, "self-check"], cwd=tmp, env=env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               stdin=subprocess.DEVNULL, timeout=20)
            record(results, "blood_daili_cli_self_check",
                   "PASS" if p.returncode == 0 and "daili-cli ok" in p.stdout else "FAIL",
                   (p.stdout.strip() or p.stderr.strip())[:160])
        except (OSError, subprocess.TimeoutExpired) as exc:
            record(results, "blood_daili_cli_self_check", "FAIL", str(exc))

        profile = base / "profile.yaml"
        profile.write_text(
            "mixed-port: 17897\nmode: rule\n"
            "proxies:\n  - name: xray-local\n    type: socks5\n    server: 127.0.0.1\n    port: 18390\n"
            "proxy-groups:\n  - name: PROXY\n    type: select\n    proxies:\n      - xray-local\n      - DIRECT\n"
            "rules:\n  - IP-CIDR,127.0.0.1/32,PROXY\n  - MATCH,DIRECT\n",
            encoding="utf-8",
        )
        script = base / "script.js"
        script.write_text("function main(config) { config.mode = 'global'; return config; }\n",
                          encoding="utf-8")
        out = base / "rendered.yaml"
        try:
            p = subprocess.run([cli, "profile-build", str(profile), str(script), str(out)],
                               cwd=tmp, env=env, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                               timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            record(results, "profile_build_structure", "FAIL", str(exc))
            return
        if p.returncode == 2 and "unknown command" in (p.stderr or "").lower():
            record(results, "profile_build_structure", "SKIP",
                   "profile-build not present in this daili-cli build")
        elif p.returncode != 0 or not out.is_file():
            record(results, "profile_build_structure", "FAIL", (p.stderr or p.stdout)[:160])
        else:
            text = out.read_text(encoding="utf-8", errors="replace")
            ok = all(k in text for k in ("proxies", "proxy-groups", "rules")) \
                and "global" in text and "xray-local" in text
            record(results, "profile_build_structure", "PASS" if ok else "FAIL",
                   f"bytes={len(text)}")


# ---------------------------------------------------------------------------
# Real kernel checks (only with DAILI_E2E_MIHOMO_BIN and DAILI_E2E_XRAY_BIN)
# ---------------------------------------------------------------------------
def kernel_checks(mihomo_bin, xray_bin, results):
    for label, path in (("mihomo", mihomo_bin), ("xray", xray_bin)):
        if not Path(path).is_file():
            record(results, f"{label}_binary_present", "FAIL", f"binary not found: {path}")
            return
    ports = free_ports(["xray_socks", "mihomo_mixed", "mihomo_ctrl"])
    tmp = tempfile.mkdtemp(prefix="daili-mihomo-e2e-")
    procs, server = [], None
    kenv = clean_env()

    def check(name, cond, detail=""):
        record(results, name, "PASS" if cond else "FAIL", detail)

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), EchoHandler)
        echo_port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        check("echo_server_ready", wait_port("127.0.0.1", echo_port), f"127.0.0.1:{echo_port}")

        xray_proc = start_xray(xray_bin, ports["xray_socks"], kenv)
        procs.append(xray_proc)
        check("xray_server_ready", wait_port("127.0.0.1", ports["xray_socks"], proc=xray_proc),
              f"127.0.0.1:{ports['xray_socks']}")

        mihomo_cfg = f"""
mixed-port: {ports['mihomo_mixed']}
allow-lan: false
mode: rule
log-level: info
external-controller: 127.0.0.1:{ports['mihomo_ctrl']}
proxies:
  - name: xray-local
    type: socks5
    server: 127.0.0.1
    port: {ports['xray_socks']}
proxy-groups:
  - name: PROXY
    type: select
    proxies:
      - xray-local
      - DIRECT
rules:
  - IP-CIDR,127.0.0.1/32,PROXY
  - MATCH,DIRECT
"""
        mihomo_cfg_path = os.path.join(tmp, "config.yaml")
        with open(mihomo_cfg_path, "w") as f:
            f.write(mihomo_cfg)
        data_dir = os.path.join(tmp, "mihomo-data")
        os.makedirs(data_dir, exist_ok=True)
        mihomo_proc = subprocess.Popen([mihomo_bin, "-d", data_dir, "-f", mihomo_cfg_path],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=kenv)
        procs.append(mihomo_proc)
        check("mihomo_ctrl_ready", wait_port("127.0.0.1", ports["mihomo_ctrl"], proc=mihomo_proc),
              f"127.0.0.1:{ports['mihomo_ctrl']}")
        check("mihomo_mixed_ready", wait_port("127.0.0.1", ports["mihomo_mixed"], proc=mihomo_proc),
              f"127.0.0.1:{ports['mihomo_mixed']}")
        if mihomo_proc.poll() is not None:
            record(results, "mihomo_running", "FAIL", "mihomo exited early")
            return

        opener = direct_opener()
        with opener.open(f"http://127.0.0.1:{ports['mihomo_ctrl']}/version", timeout=5) as r:
            ver = json.loads(r.read().decode())
        check("mihomo_api_version", bool(ver.get("version")), str(ver))

        with opener.open(f"http://127.0.0.1:{ports['mihomo_ctrl']}/proxies", timeout=5) as r:
            proxies = json.loads(r.read().decode()).get("proxies", {})
        check("mihomo_api_proxies", "xray-local" in proxies and "PROXY" in proxies, f"count={len(proxies)}")

        for mode in ("global", "rule"):
            req = urllib.request.Request(
                f"http://127.0.0.1:{ports['mihomo_ctrl']}/configs",
                data=json.dumps({"mode": mode}).encode(),
                headers={"Content-Type": "application/json"}, method="PATCH",
            )
            with opener.open(req, timeout=5) as r:
                assert r.status in (200, 204)
        with opener.open(f"http://127.0.0.1:{ports['mihomo_ctrl']}/configs", timeout=5) as r:
            cur_mode = json.loads(r.read().decode()).get("mode")
        check("mihomo_mode_switch", cur_mode == "rule", f"mode={cur_mode}")

        # Connect explicitly so the host's NO_PROXY cannot bypass either core.
        def through_mihomo():
            conn = http.client.HTTPConnection("127.0.0.1", ports["mihomo_mixed"], timeout=5)
            try:
                conn.request("GET", f"http://127.0.0.1:{echo_port}/blood-mihomo-xray-check",
                             headers={"Connection": "close"})
                response = conn.getresponse()
                if response.status != 200:
                    raise OSError(f"Mihomo returned HTTP {response.status}")
                return json.loads(response.read())
            finally:
                conn.close()

        data = through_mihomo()
        check("traffic_mihomo_to_xray_to_echo",
              data.get("ok") is True and data.get("path") == "/blood-mihomo-xray-check", str(data))
        # A successful echo with Xray stopped would be a direct-route false positive.
        xray_proc.terminate()
        xray_proc.wait(timeout=5)
        try:
            through_mihomo()
        except (OSError, http.client.HTTPException):
            check("xray_outage_blocks_echo", mihomo_proc.poll() is None, "Mihomo still running")
        else:
            check("xray_outage_blocks_echo", False, "echo bypassed Xray")
    except Exception as exc:
        record(results, "mihomo_xray_kernel_suite", "FAIL", f"{type(exc).__name__}: {exc}")
    finally:
        for p in procs:
            try:
                if p.poll() is None:
                    p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    results = []
    offline_checks(results)
    mihomo_bin = os.environ.get("DAILI_E2E_MIHOMO_BIN")
    xray_bin = os.environ.get("DAILI_E2E_XRAY_BIN")
    if mihomo_bin and xray_bin:
        kernel_checks(mihomo_bin, xray_bin, results)
    else:
        record(results, "mihomo_xray_kernel_suite", "SKIP",
               "offline default; set DAILI_E2E_MIHOMO_BIN and DAILI_E2E_XRAY_BIN to local binaries "
               "to run real kernel traffic checks")
    passed = sum(1 for _, s, _ in results if s == "PASS")
    failed = sum(1 for _, s, _ in results if s == "FAIL")
    skipped = sum(1 for _, s, _ in results if s == "SKIP")
    print(f"\nSUMMARY: passed={passed} failed={failed} skipped={skipped} total={len(results)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
