#!/usr/bin/env python3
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

ECHO_PORT = 28080
XRAY_PORT = 28081
MIHOMO_MIXED = 17897
MIHOMO_CTRL = 19097
MIHOMO_BIN = "/tmp/mihomo/mihomo"
XRAY_BIN = "/tmp/xray/xray"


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


def wait_port(host, port, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def main():
    tmp = tempfile.mkdtemp(prefix="daili-mihomo-e2e-")
    procs = []
    server = None
    results = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        status = "PASS" if cond else "FAIL"
        print(f"[{status}] {name}" + (f" ({detail})" if detail else ""))

    try:
        # 1. Start local HTTP echo server
        server = http.server.ThreadingHTTPServer(("127.0.0.1", ECHO_PORT), EchoHandler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        check("echo_server_ready", wait_port("127.0.0.1", ECHO_PORT), f"127.0.0.1:{ECHO_PORT}")

        # 2. Start Xray v26.12.22 local SOCKS5 server with loopback allowed
        xray_cfg = {
            "log": {"loglevel": "warning"},
            "inbounds": [
                {
                    "tag": "socks-in",
                    "listen": "127.0.0.1",
                    "port": XRAY_PORT,
                    "protocol": "socks",
                    "settings": {"auth": "noauth", "udp": False},
                }
            ],
            "outbounds": [
                {
                    "tag": "direct",
                    "protocol": "freedom",
                    "settings": {
                        "finalRules": [
                            {"action": "allow", "ip": ["127.0.0.1/32"]},
                            {"action": "block"},
                        ]
                    },
                }
            ],
        }
        xray_cfg_path = os.path.join(tmp, "xray.json")
        with open(xray_cfg_path, "w") as f:
            json.dump(xray_cfg, f)
        xray_proc = subprocess.Popen(
            [XRAY_BIN, "run", "-c", xray_cfg_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        procs.append(xray_proc)
        check("xray_server_ready", wait_port("127.0.0.1", XRAY_PORT), f"127.0.0.1:{XRAY_PORT}")

        # 3. Start Mihomo v1.19.36 pointing its proxy group to local Xray
        mihomo_cfg = f"""
mixed-port: {MIHOMO_MIXED}
allow-lan: false
mode: rule
log-level: info
external-controller: 127.0.0.1:{MIHOMO_CTRL}
proxies:
  - name: xray-local
    type: socks5
    server: 127.0.0.1
    port: {XRAY_PORT}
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
        mihomo_proc = subprocess.Popen(
            [MIHOMO_BIN, "-d", tmp, "-f", mihomo_cfg_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        procs.append(mihomo_proc)
        check("mihomo_ctrl_ready", wait_port("127.0.0.1", MIHOMO_CTRL), f"127.0.0.1:{MIHOMO_CTRL}")
        check("mihomo_mixed_ready", wait_port("127.0.0.1", MIHOMO_MIXED), f"127.0.0.1:{MIHOMO_MIXED}")

        # 4. Query Mihomo controller /version
        with urllib.request.urlopen(f"http://127.0.0.1:{MIHOMO_CTRL}/version", timeout=5) as r:
            ver = json.loads(r.read().decode())
        check("mihomo_api_version", "v1.19.36" in ver.get("version", ""), str(ver))

        # 5. Query Mihomo controller /proxies
        with urllib.request.urlopen(f"http://127.0.0.1:{MIHOMO_CTRL}/proxies", timeout=5) as r:
            proxies = json.loads(r.read().decode()).get("proxies", {})
        check("mihomo_api_proxies", "xray-local" in proxies and "PROXY" in proxies, f"count={len(proxies)}")

        # 6. Switch mode via PATCH /configs (rule -> global -> rule)
        for mode in ("global", "rule"):
            req = urllib.request.Request(
                f"http://127.0.0.1:{MIHOMO_CTRL}/configs",
                data=json.dumps({"mode": mode}).encode(),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                assert r.status in (200, 204)
        with urllib.request.urlopen(f"http://127.0.0.1:{MIHOMO_CTRL}/configs", timeout=5) as r:
            cur_mode = json.loads(r.read().decode()).get("mode")
        check("mihomo_mode_switch", cur_mode == "rule", f"mode={cur_mode}")

        # 7. Real HTTP traffic through Mihomo mixed-port -> Xray SOCKS5 -> Echo server
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(
                {"http": f"http://127.0.0.1:{MIHOMO_MIXED}"}
            )
        )
        with opener.open(f"http://127.0.0.1:{ECHO_PORT}/blood-mihomo-xray-check", timeout=5) as r:
            data = json.loads(r.read().decode())
        check(
            "traffic_mihomo_to_xray_to_echo",
            data.get("ok") is True and data.get("path") == "/blood-mihomo-xray-check",
            str(data),
        )

        # 8. Query Blood CLI availability check
        daili_cli = "/tmp/daili-cli"
        cli_ok = False
        cli_detail = ""
        if os.path.exists(daili_cli):
            try:
                out = subprocess.run([daili_cli, "self-check"], capture_output=True, text=True, timeout=5)
                cli_ok = out.returncode == 0 and "daili-cli ok" in out.stdout
                cli_detail = (out.stdout or out.stderr).strip()
            except Exception as e:
                cli_detail = str(e)
        else:
            cli_detail = "missing /tmp/daili-cli"
        check("blood_daili_cli_self_check", cli_ok, cli_detail)

        passed = sum(1 for _, ok, _ in results if ok)
        total = len(results)
        print(f"\nSUMMARY: passed={passed} failed={total - passed} total={total}")
        return 0 if passed == total else 1
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        if server:
            server.shutdown()
            server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
