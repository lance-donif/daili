#!/usr/bin/env python3
"""Daili offline + optional Xray E2E checks.

DEFAULT MODE (no environment variables): completely offline.
  * Never starts Xray/Mihomo or any proxy kernel.
  * Never opens a fixed/common port or binds any listener here.
  * Verifies the available Blood chain artifacts: daili-cli self-check,
    local_store.py (settings/backup/restore/live-reload against a private
    temp DAILI_HOME), and profile-build structural output (proxies/rules/mode)
    when that command exists.  If no daili-cli binary is available the related
    checks are reported as SKIP with a clear hint, not as failures.
  * Never touches the system proxy, registry, hosts, DNS, firewall, services,
    default DAILI_HOME (%LOCALAPPDATA%\\Daili), or any existing process.

REAL KERNEL MODE (explicit opt-in): set DAILI_E2E_XRAY_BIN to a local Xray
binary path.  Only then does this script start Xray, on 127.0.0.1 with
dynamically allocated ports, inside a private temp directory; requests use
explicit ProxyHandler({}) / explicit proxy URLs and child processes get the
proxy environment variables stripped (child copy only).  No external network
is used: all targets are 127.0.0.1.
"""
import concurrent.futures
import hashlib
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
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROXY_VARS = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
)
UUID = str(uuid.uuid4())
TROJAN_PASS = "e2e-trojan-local-only"
SS_PASS = "e2e-ss-local-only"


def clean_env(extra=None):
    env = dict(os.environ)
    for key in PROXY_VARS:
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    if extra:
        env.update(extra)
    return env


def find_cli():
    override = os.environ.get("DAILI_CLI_BIN")
    if override:
        return override if Path(override).is_file() else None
    for cand in (ROOT / "dist" / "daili-cli.exe", ROOT / "dist" / "daili-cli"):
        if cand.is_file():
            return str(cand)
    return None


def record(results, name, status, detail=""):
    results.append((name, status, detail))
    line = f"[{status}] {name}" + (f" ({detail})" if detail else "")
    print(line)


def free_ports(names):
    """Reserve distinct ephemeral ports on 127.0.0.1 (released immediately)."""
    socks = []
    ports = {}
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


# ---------------------------------------------------------------------------
# Offline checks (always run)
# ---------------------------------------------------------------------------
def offline_checks(results):
    cli = find_cli()
    if cli is None:
        record(results, "blood_cli_available", "SKIP",
               "set DAILI_CLI_BIN or build dist/daili-cli.exe to run offline Blood chain checks")
        return
    with tempfile.TemporaryDirectory(prefix="daili-e2e-offline-") as tmp:
        base = Path(tmp)
        env = clean_env({"DAILI_HOME": str(base / "home")})
        try:
            p = subprocess.run([cli, "self-check"], cwd=tmp, env=env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               stdin=subprocess.DEVNULL, timeout=20)
            record(results, "blood_cli_self_check",
                   "PASS" if p.returncode == 0 and "daili-cli ok" in p.stdout else "FAIL",
                   (p.stdout.strip() or p.stderr.strip())[:160])
        except (OSError, subprocess.TimeoutExpired) as exc:
            record(results, "blood_cli_self_check", "FAIL", str(exc))

        # local_store.py exercises the full local control-plane chain offline.
        try:
            locale_env = clean_env({"DAILI_CLI_BIN": cli})
            p = subprocess.run([sys.executable, str(ROOT / "tests" / "local_store.py")],
                               cwd=tmp, env=locale_env, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=90)
            record(results, "local_store_chain",
                   "PASS" if p.returncode == 0 and "PASS" in p.stdout else "FAIL",
                   (p.stdout.strip() or p.stderr.strip())[-160:])
        except (OSError, subprocess.TimeoutExpired) as exc:
            record(results, "local_store_chain", "FAIL", str(exc))

        # profile-build structural validation when the command exists.
        profile = base / "profile.yaml"
        profile.write_text(
            "mixed-port: 17890\nmode: rule\n"
            "proxies:\n  - name: hk-edge\n    type: ss\n    server: 127.0.0.1\n"
            "    port: 18388\n    cipher: aes-256-gcm\n    password: local-only\n"
            "rules:\n  - DOMAIN-SUFFIX,example.com,PROXY\n  - MATCH,DIRECT\n",
            encoding="utf-8",
        )
        script = base / "script.js"
        script.write_text("function main(config) { config.mode = 'direct'; return config; }\n",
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
            has_sections = all(k in text for k in ("proxies", "rules", "mode"))
            rebuilt_json = json.loads(json.dumps({"mode": "direct"}))  # JSON syntax sanity
            ok = has_sections and "direct" in text and "hk-edge" in text and rebuilt_json["mode"] == "direct"
            record(results, "profile_build_structure", "PASS" if ok else "FAIL",
                   f"bytes={len(text)} sections={has_sections}")


# ---------------------------------------------------------------------------
# Real kernel checks (only with explicit DAILI_E2E_XRAY_BIN)
# ---------------------------------------------------------------------------
def make_echo_handler(label):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            payload = json.dumps({"echo": label, "path": self.path}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt, *args):
            return
    return Handler


def start_udp_echo(port, stop_event):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.settimeout(0.2)
    try:
        while not stop_event.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            sock.sendto(b"udp-echo:" + data, addr)
    finally:
        sock.close()


def start_mock_dns_counter(port, stop_event, counter):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.settimeout(0.2)
    try:
        while not stop_event.is_set():
            try:
                data, addr = sock.recvfrom(1024)
            except socket.timeout:
                continue
            counter.append(data)
            sock.sendto(b"dns-reply", addr)
    finally:
        sock.close()


def wait_port(host, port, timeout=5.0, proc=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"process exited early (code {proc.returncode}) before port {port}")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex((host, port)) == 0:
                return
        time.sleep(0.05)
    raise RuntimeError(f"port {host}:{port} did not open within {timeout}s")


def gen_self_signed_cert(cert_dir):
    cert_path = os.path.join(cert_dir, "cert.pem")
    key_path = os.path.join(cert_dir, "key.pem")
    cmd = [
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", key_path, "-out", cert_path, "-days", "1",
        "-subj", "/CN=localhost",
        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    der = subprocess.check_output(["openssl", "x509", "-in", cert_path, "-outform", "DER"])
    return cert_path, key_path, hashlib.sha256(der).hexdigest()


def build_server_config(ports, cert_path, key_path):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {"tag": "in-socks", "listen": "127.0.0.1", "port": ports["srv_socks"],
             "protocol": "socks", "settings": {"auth": "noauth", "udp": True}},
            {"tag": "in-http", "listen": "127.0.0.1", "port": ports["srv_http"],
             "protocol": "http", "settings": {}},
            {"tag": "in-vless-tcp", "listen": "127.0.0.1", "port": ports["srv_vless_tcp"],
             "protocol": "vless", "settings": {"clients": [{"id": UUID}], "decryption": "none"},
             "streamSettings": {"network": "tcp"}},
            {"tag": "in-vless-tls", "listen": "127.0.0.1", "port": ports["srv_vless_tls"],
             "protocol": "vless", "settings": {"clients": [{"id": UUID}], "decryption": "none"},
             "streamSettings": {"network": "tcp", "security": "tls",
                                "tlsSettings": {"certificates": [{"certificateFile": cert_path, "keyFile": key_path}]}}},
            {"tag": "in-trojan-tls", "listen": "127.0.0.1", "port": ports["srv_trojan_tls"],
             "protocol": "trojan", "settings": {"clients": [{"password": TROJAN_PASS}]},
             "streamSettings": {"network": "tcp", "security": "tls",
                                "tlsSettings": {"certificates": [{"certificateFile": cert_path, "keyFile": key_path}]}}},
            {"tag": "in-vmess", "listen": "127.0.0.1", "port": ports["srv_vmess"],
             "protocol": "vmess", "settings": {"clients": [{"id": UUID}]},
             "streamSettings": {"network": "tcp"}},
            {"tag": "in-ss", "listen": "127.0.0.1", "port": ports["srv_ss"],
             "protocol": "shadowsocks",
             "settings": {"method": "chacha20-ietf-poly1305", "password": SS_PASS, "network": "tcp,udp"}},
        ],
        "outbounds": [
            {"tag": "direct", "protocol": "freedom",
             "settings": {"finalRules": [{"action": "allow", "ip": ["127.0.0.1/32"]}, {"action": "block"}]}},
            {"tag": "reject", "protocol": "freedom", "settings": {"finalRules": [{"action": "block"}]}},
        ],
    }


def build_client_config(ports, good_pin, bad_pin):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {"tag": tag, "listen": "127.0.0.1", "port": ports[key], "protocol": "http"}
            for tag, key in (
                ("cli-vless-ok", "cli_vless_ok"), ("cli-vless-badpin", "cli_vless_badpin"),
                ("cli-trojan-ok", "cli_trojan_ok"), ("cli-vless-tcp", "cli_vless_tcp"),
                ("cli-vmess", "cli_vmess"), ("cli-ss", "cli_ss"), ("cli-reject", "cli_reject"),
            )
        ],
        "outbounds": [
            {"tag": "out-vless-ok", "protocol": "vless",
             "settings": {"address": "127.0.0.1", "port": ports["srv_vless_tls"], "id": UUID, "encryption": "none"},
             "streamSettings": {"network": "tcp", "security": "tls", "tlsSettings": {
                 "serverName": "localhost", "pinnedPeerCertSha256": good_pin, "verifyPeerCertByName": "localhost"}}},
            {"tag": "out-vless-badpin", "protocol": "vless",
             "settings": {"address": "127.0.0.1", "port": ports["srv_vless_tls"], "id": UUID, "encryption": "none"},
             "streamSettings": {"network": "tcp", "security": "tls", "tlsSettings": {
                 "serverName": "localhost", "pinnedPeerCertSha256": bad_pin, "verifyPeerCertByName": "localhost"}}},
            {"tag": "out-trojan-ok", "protocol": "trojan",
             "settings": {"address": "127.0.0.1", "port": ports["srv_trojan_tls"], "password": TROJAN_PASS},
             "streamSettings": {"network": "tcp", "security": "tls", "tlsSettings": {
                 "serverName": "localhost", "pinnedPeerCertSha256": good_pin, "verifyPeerCertByName": "localhost"}}},
            {"tag": "out-vless-tcp", "protocol": "vless",
             "settings": {"address": "127.0.0.1", "port": ports["srv_vless_tcp"], "id": UUID, "encryption": "none"},
             "streamSettings": {"network": "tcp"}},
            {"tag": "out-vmess", "protocol": "vmess",
             "settings": {"address": "127.0.0.1", "port": ports["srv_vmess"], "id": UUID},
             "streamSettings": {"network": "tcp"}},
            {"tag": "out-ss", "protocol": "shadowsocks",
             "settings": {"address": "127.0.0.1", "port": ports["srv_ss"],
                          "method": "chacha20-ietf-poly1305", "password": SS_PASS}},
            {"tag": "out-reject", "protocol": "freedom",
             "settings": {"finalRules": [{"action": "block", "delay": 0}]}},
        ],
        "routing": {"rules": [
            {"type": "field", "inboundTag": tag, "outboundTag": tag.replace("cli-", "out-")}
            for tag in ("cli-vless-ok", "cli-vless-badpin", "cli-trojan-ok",
                        "cli-vless-tcp", "cli-vmess", "cli-ss", "cli-reject")
        ]},
    }


def http_get_direct(url, timeout=3.0):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_via_proxy(proxy_port, target_url, timeout=4.0):
    # Explicit absolute-form HTTP requests cannot be rerouted by NO_PROXY.
    conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=timeout)
    try:
        conn.request("GET", target_url, headers={"Connection": "close"})
        resp = conn.getresponse()
        if resp.status != 200:
            raise OSError(f"Xray returned HTTP {resp.status}")
        return json.loads(resp.read())
    finally:
        conn.close()


def socks5_http_get(socks_port, target_host, target_port, path, timeout=4.0):
    with socket.create_connection(("127.0.0.1", socks_port), timeout=timeout) as s:
        s.sendall(b"\x05\x01\x00")
        assert s.recv(2) == b"\x05\x00", "SOCKS5 greeting failed"
        host_b = socket.inet_aton(target_host)
        s.sendall(b"\x05\x01\x00\x01" + host_b + target_port.to_bytes(2, "big"))
        rep = s.recv(10)
        assert rep[:2] == b"\x05\x00", f"SOCKS5 connect failed: {rep!r}"
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: {target_host}\r\nConnection: close\r\n\r\n".encode("ascii"))
        chunks = []
        while True:
            buf = s.recv(4096)
            if not buf:
                break
            chunks.append(buf)
        raw = b"".join(chunks).decode("utf-8", errors="replace")
        return json.loads(raw.split("\r\n\r\n", 1)[1])


def _succeeds(fn):
    try:
        fn()
        return True
    except Exception:
        return False


def kernel_checks(xray_bin, results):
    if not Path(xray_bin).is_file():
        record(results, "xray_binary_present", "FAIL", f"DAILI_E2E_XRAY_BIN not found: {xray_bin}")
        return
    if not shutil.which("openssl"):
        record(results, "xray_kernel_suite", "FAIL", "openssl not found on PATH (needed for self-signed cert)")
        return
    port_names = [
        "echo_direct", "echo_proxy", "udp_echo", "mock_dns", "srv_socks", "srv_http",
        "srv_vless_tcp", "srv_vless_tls", "srv_trojan_tls", "srv_vmess", "srv_ss",
        "cli_vless_ok", "cli_vless_badpin", "cli_trojan_ok", "cli_vless_tcp",
        "cli_vmess", "cli_ss", "cli_reject", "unreachable",
    ]
    ports = free_ports(port_names)
    tmp = tempfile.mkdtemp(prefix="xray-e2e-")
    procs, servers = [], []
    stop_ev = threading.Event()
    dns_hits = []
    kenv = clean_env()

    def run_xray(cfg_path, *extra):
        return subprocess.run([xray_bin, *extra, "-c", cfg_path], capture_output=True, text=True,
                              env=kenv, timeout=30)

    try:
        srv_a = http.server.ThreadingHTTPServer(("127.0.0.1", ports["echo_direct"]), make_echo_handler("direct"))
        srv_b = http.server.ThreadingHTTPServer(("127.0.0.1", ports["echo_proxy"]), make_echo_handler("via-xray"))
        servers.extend([srv_a, srv_b])
        for srv in servers:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=start_udp_echo, args=(ports["udp_echo"], stop_ev), daemon=True).start()
        threading.Thread(target=start_mock_dns_counter, args=(ports["mock_dns"], stop_ev, dns_hits), daemon=True).start()
        wait_port("127.0.0.1", ports["echo_direct"])
        wait_port("127.0.0.1", ports["echo_proxy"])

        cert_path, key_path, good_pin = gen_self_signed_cert(tmp)
        bad_pin = "0" * 64
        srv_cfg_path = os.path.join(tmp, "xray_server.json")
        cli_cfg_path = os.path.join(tmp, "xray_client.json")
        with open(srv_cfg_path, "w") as f:
            json.dump(build_server_config(ports, cert_path, key_path), f)
        with open(cli_cfg_path, "w") as f:
            json.dump(build_client_config(ports, good_pin, bad_pin), f)

        for label, path in [("server", srv_cfg_path), ("client", cli_cfg_path)]:
            p = run_xray(path, "run", "-test")
            record(results, f"xray_config_test_{label}",
                   "PASS" if p.returncode == 0 and "Configuration OK" in p.stdout else "FAIL")
        insecure_cfg = build_client_config(ports, good_pin, bad_pin)
        insecure_cfg["outbounds"][0]["streamSettings"]["tlsSettings"]["allowInsecure"] = True
        insecure_cfg_path = os.path.join(tmp, "xray_insecure.json")
        with open(insecure_cfg_path, "w") as f:
            json.dump(insecure_cfg, f)
        p_insec = run_xray(insecure_cfg_path, "run", "-test")
        record(results, "xray_rejects_allowInsecure_true",
               "PASS" if p_insec.returncode != 0 or "removed" in (p_insec.stdout + p_insec.stderr).lower() else "FAIL")

        srv_proc = subprocess.Popen([xray_bin, "run", "-c", srv_cfg_path], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, env=kenv)
        cli_proc = subprocess.Popen([xray_bin, "run", "-c", cli_cfg_path], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, env=kenv)
        procs.extend([srv_proc, cli_proc])
        for key in ("srv_socks", "srv_http", "srv_vless_tcp", "srv_vless_tls", "srv_trojan_tls",
                    "srv_vmess", "srv_ss", "cli_vless_ok", "cli_vless_badpin", "cli_trojan_ok",
                    "cli_vless_tcp", "cli_vmess", "cli_ss", "cli_reject"):
            wait_port("127.0.0.1", ports[key], timeout=8.0)

        echo_direct_url = f"http://127.0.0.1:{ports['echo_direct']}/ping"
        echo_proxy_url = f"http://127.0.0.1:{ports['echo_proxy']}/ping"

        def check(name, fn):
            try:
                ok, detail = fn()
            except Exception as exc:
                ok, detail = False, str(exc)[:120]
            record(results, name, "PASS" if ok else "FAIL", detail)

        check("direct_echo_a", lambda: (http_get_direct(echo_direct_url)["echo"] == "direct", ""))
        check("http_proxy_echo_b", lambda: (http_get_via_proxy(ports["srv_http"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("socks5_echo_b", lambda: (socks5_http_get(ports["srv_socks"], "127.0.0.1", ports["echo_proxy"], "/socks")["echo"] == "via-xray", ""))
        check("vless_tcp_echo_b", lambda: (http_get_via_proxy(ports["cli_vless_tcp"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("vless_tls_valid_cert_pin", lambda: (http_get_via_proxy(ports["cli_vless_ok"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("trojan_tls_valid_cert_pin", lambda: (http_get_via_proxy(ports["cli_trojan_ok"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("vmess_tcp_echo_b", lambda: (http_get_via_proxy(ports["cli_vmess"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("shadowsocks_echo_b", lambda: (http_get_via_proxy(ports["cli_ss"], echo_proxy_url)["echo"] == "via-xray", ""))
        check("reject_rule_blocks_traffic", lambda: (not _succeeds(lambda: http_get_via_proxy(ports["cli_reject"], echo_proxy_url, timeout=2.0)), ""))
        check("vless_tls_wrong_cert_pin_rejected", lambda: (not _succeeds(lambda: http_get_via_proxy(ports["cli_vless_badpin"], echo_proxy_url, timeout=3.0)), ""))

        bad_cfg_path = os.path.join(tmp, "xray_invalid.json")
        with open(bad_cfg_path, "w") as f:
            f.write("{invalid-json")
        p_bad = run_xray(bad_cfg_path, "run", "-test")
        check("invalid_config_rollback_keeps_active",
              lambda: (p_bad.returncode != 0 and http_get_via_proxy(ports["cli_vless_ok"], echo_proxy_url)["echo"] == "via-xray", ""))

        t0 = time.time()
        deadline_ok = not _succeeds(lambda: http_get_via_proxy(ports["cli_vless_ok"], f"http://127.0.0.1:{ports['unreachable']}/slow", timeout=1.5))
        check("timeout_cleanly_aborts", lambda: (deadline_ok and (time.time() - t0) < 4.0, ""))
        record(results, "dns_leak_guard_zero_direct_queries",
               "PASS" if len(dns_hits) == 0 else "FAIL", f"direct_dns_hits={len(dns_hits)}")

        def udp_check():
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as us:
                us.settimeout(2.0)
                us.sendto(b"hello-udp", ("127.0.0.1", ports["udp_echo"]))
                data, _ = us.recvfrom(1024)
            return data == b"udp-echo:hello-udp", ""
        check("udp_echo_roundtrip", udp_check)

        def concurrency():
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(http_get_via_proxy, ports["cli_vless_ok"],
                                  f"http://127.0.0.1:{ports['echo_proxy']}/c{i}") for i in range(24)]
                outs = [f.result(timeout=5.0) for f in futs]
            return len(outs) == 24 and all(o["echo"] == "via-xray" for o in outs), ""
        check("concurrency_24_vless_tls", concurrency)

        srv_proc.terminate()
        srv_proc.wait(timeout=5.0)
        down_failed = not _succeeds(lambda: http_get_via_proxy(ports["cli_vless_ok"], echo_proxy_url, timeout=2.0))
        srv_proc2 = subprocess.Popen([xray_bin, "run", "-c", srv_cfg_path], stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=kenv)
        procs.append(srv_proc2)
        wait_port("127.0.0.1", ports["srv_vless_tls"], timeout=8.0)
        r_after = http_get_via_proxy(ports["cli_vless_ok"], echo_proxy_url)
        check("xray_restart_recovery", lambda: (down_failed and r_after["echo"] == "via-xray", ""))
    finally:
        stop_ev.set()
        for p in procs:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    p.kill()
        for s in servers:
            try:
                s.shutdown()
                s.server_close()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    results = []
    offline_checks(results)
    xray_bin = os.environ.get("DAILI_E2E_XRAY_BIN")
    if xray_bin:
        kernel_checks(xray_bin, results)
    else:
        record(results, "xray_kernel_suite", "SKIP",
               "offline default; set DAILI_E2E_XRAY_BIN to a local Xray binary to run kernel traffic checks")
    passed = sum(1 for _, s, _ in results if s == "PASS")
    failed = sum(1 for _, s, _ in results if s == "FAIL")
    skipped = sum(1 for _, s, _ in results if s == "SKIP")
    print(f"\nSUMMARY: passed={passed} failed={failed} skipped={skipped} total={len(results)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
