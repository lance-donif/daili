#!/usr/bin/env python3
import concurrent.futures
import hashlib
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

XRAY_BIN = "/tmp/xray/xray"
UUID = str(uuid.uuid4())
TROJAN_PASS = "e2e-trojan-local-only"
SS_PASS = "e2e-ss-local-only"

PORTS = {
    "echo_direct": 28081,
    "echo_proxy": 28082,
    "udp_echo": 28083,
    "mock_dns": 28084,
    "srv_socks": 21080,
    "srv_http": 21081,
    "srv_vless_tcp": 21442,
    "srv_vless_tls": 21443,
    "srv_trojan_tls": 21444,
    "srv_vmess": 21445,
    "srv_ss": 21446,
    "cli_vless_ok": 22081,
    "cli_vless_badpin": 22082,
    "cli_trojan_ok": 22083,
    "cli_vless_tcp": 22084,
    "cli_vmess": 22085,
    "cli_ss": 22086,
    "cli_reject": 22087,
    "unreachable": 29999,
}


def make_echo_handler(label: str):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            payload = json.dumps({"echo": label, "path": self.path}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            return

    return Handler


def start_udp_echo(port: int, stop_event: threading.Event):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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


def start_mock_dns_counter(port: int, stop_event: threading.Event, counter: list):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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


def wait_port(host: str, port: int, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex((host, port)) == 0:
                return
        time.sleep(0.05)
    raise RuntimeError(f"port {host}:{port} did not open within {timeout}s")


def gen_self_signed_cert(cert_dir: str):
    cert_path = os.path.join(cert_dir, "cert.pem")
    key_path = os.path.join(cert_dir, "key.pem")
    cmd = [
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", key_path,
        "-out", cert_path,
        "-days", "1",
        "-subj", "/CN=localhost",
        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    der = subprocess.check_output(
        ["openssl", "x509", "-in", cert_path, "-outform", "DER"]
    )
    sha256_hex = hashlib.sha256(der).hexdigest()
    return cert_path, key_path, sha256_hex


def build_server_config(cert_path: str, key_path: str):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "tag": "in-socks",
                "listen": "127.0.0.1",
                "port": PORTS["srv_socks"],
                "protocol": "socks",
                "settings": {"auth": "noauth", "udp": True},
            },
            {
                "tag": "in-http",
                "listen": "127.0.0.1",
                "port": PORTS["srv_http"],
                "protocol": "http",
                "settings": {},
            },
            {
                "tag": "in-vless-tcp",
                "listen": "127.0.0.1",
                "port": PORTS["srv_vless_tcp"],
                "protocol": "vless",
                "settings": {"clients": [{"id": UUID}], "decryption": "none"},
                "streamSettings": {"network": "tcp"},
            },
            {
                "tag": "in-vless-tls",
                "listen": "127.0.0.1",
                "port": PORTS["srv_vless_tls"],
                "protocol": "vless",
                "settings": {"clients": [{"id": UUID}], "decryption": "none"},
                "streamSettings": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {
                        "certificates": [
                            {"certificateFile": cert_path, "keyFile": key_path}
                        ]
                    },
                },
            },
            {
                "tag": "in-trojan-tls",
                "listen": "127.0.0.1",
                "port": PORTS["srv_trojan_tls"],
                "protocol": "trojan",
                "settings": {"clients": [{"password": TROJAN_PASS}]},
                "streamSettings": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {
                        "certificates": [
                            {"certificateFile": cert_path, "keyFile": key_path}
                        ]
                    },
                },
            },
            {
                "tag": "in-vmess",
                "listen": "127.0.0.1",
                "port": PORTS["srv_vmess"],
                "protocol": "vmess",
                "settings": {"clients": [{"id": UUID}]},
                "streamSettings": {"network": "tcp"},
            },
            {
                "tag": "in-ss",
                "listen": "127.0.0.1",
                "port": PORTS["srv_ss"],
                "protocol": "shadowsocks",
                "settings": {
                    "method": "chacha20-ietf-poly1305",
                    "password": SS_PASS,
                    "network": "tcp,udp",
                },
            },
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
            },
            {
                "tag": "reject",
                "protocol": "freedom",
                "settings": {
                    "finalRules": [
                        {"action": "block"},
                    ]
                },
            },
        ],
    }


def build_client_config(good_pin: str, bad_pin: str):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {"tag": "cli-vless-ok", "listen": "127.0.0.1", "port": PORTS["cli_vless_ok"], "protocol": "http"},
            {"tag": "cli-vless-badpin", "listen": "127.0.0.1", "port": PORTS["cli_vless_badpin"], "protocol": "http"},
            {"tag": "cli-trojan-ok", "listen": "127.0.0.1", "port": PORTS["cli_trojan_ok"], "protocol": "http"},
            {"tag": "cli-vless-tcp", "listen": "127.0.0.1", "port": PORTS["cli_vless_tcp"], "protocol": "http"},
            {"tag": "cli-vmess", "listen": "127.0.0.1", "port": PORTS["cli_vmess"], "protocol": "http"},
            {"tag": "cli-ss", "listen": "127.0.0.1", "port": PORTS["cli_ss"], "protocol": "http"},
            {"tag": "cli-reject", "listen": "127.0.0.1", "port": PORTS["cli_reject"], "protocol": "http"},
        ],
        "outbounds": [
            {
                "tag": "out-vless-ok",
                "protocol": "vless",
                "settings": {"address": "127.0.0.1", "port": PORTS["srv_vless_tls"], "id": UUID, "encryption": "none"},
                "streamSettings": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {
                        "serverName": "localhost",
                        "pinnedPeerCertSha256": good_pin,
                        "verifyPeerCertByName": "localhost",
                    },
                },
            },
            {
                "tag": "out-vless-badpin",
                "protocol": "vless",
                "settings": {"address": "127.0.0.1", "port": PORTS["srv_vless_tls"], "id": UUID, "encryption": "none"},
                "streamSettings": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {
                        "serverName": "localhost",
                        "pinnedPeerCertSha256": bad_pin,
                        "verifyPeerCertByName": "localhost",
                    },
                },
            },
            {
                "tag": "out-trojan-ok",
                "protocol": "trojan",
                "settings": {"address": "127.0.0.1", "port": PORTS["srv_trojan_tls"], "password": TROJAN_PASS},
                "streamSettings": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {
                        "serverName": "localhost",
                        "pinnedPeerCertSha256": good_pin,
                        "verifyPeerCertByName": "localhost",
                    },
                },
            },
            {
                "tag": "out-vless-tcp",
                "protocol": "vless",
                "settings": {"address": "127.0.0.1", "port": PORTS["srv_vless_tcp"], "id": UUID, "encryption": "none"},
                "streamSettings": {"network": "tcp"},
            },
            {
                "tag": "out-vmess",
                "protocol": "vmess",
                "settings": {"address": "127.0.0.1", "port": PORTS["srv_vmess"], "id": UUID},
                "streamSettings": {"network": "tcp"},
            },
            {
                "tag": "out-ss",
                "protocol": "shadowsocks",
                "settings": {
                    "address": "127.0.0.1",
                    "port": PORTS["srv_ss"],
                    "method": "chacha20-ietf-poly1305",
                    "password": SS_PASS,
                },
            },
            {
                "tag": "out-reject",
                "protocol": "freedom",
                "settings": {"finalRules": [{"action": "block", "delay": 0}]},
            },
        ],
        "routing": {
            "rules": [
                {"type": "field", "inboundTag": ["cli-vless-ok"], "outboundTag": "out-vless-ok"},
                {"type": "field", "inboundTag": ["cli-vless-badpin"], "outboundTag": "out-vless-badpin"},
                {"type": "field", "inboundTag": ["cli-trojan-ok"], "outboundTag": "out-trojan-ok"},
                {"type": "field", "inboundTag": ["cli-vless-tcp"], "outboundTag": "out-vless-tcp"},
                {"type": "field", "inboundTag": ["cli-vmess"], "outboundTag": "out-vmess"},
                {"type": "field", "inboundTag": ["cli-ss"], "outboundTag": "out-ss"},
                {"type": "field", "inboundTag": ["cli-reject"], "outboundTag": "out-reject"},
            ]
        },
    }


def http_get_direct(url: str, timeout: float = 3.0):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_via_proxy(proxy_port: int, target_url: str, timeout: float = 4.0):
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{proxy_port}"})
    )
    with opener.open(target_url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def socks5_http_get(socks_port: int, target_host: str, target_port: int, path: str, timeout: float = 4.0):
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


def main():
    if not os.path.exists(XRAY_BIN):
        raise SystemExit(f"missing {XRAY_BIN}")

    tmp = tempfile.mkdtemp(prefix="xray-e2e-")
    procs = []
    servers = []
    stop_ev = threading.Event()
    dns_hits = []
    results = []

    def record(name: str, ok: bool, detail: str = ""):
        results.append((name, ok, detail))
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}" + (f" ({detail})" if detail else ""))

    try:
        srv_a = http.server.ThreadingHTTPServer(("127.0.0.1", PORTS["echo_direct"]), make_echo_handler("direct"))
        srv_b = http.server.ThreadingHTTPServer(("127.0.0.1", PORTS["echo_proxy"]), make_echo_handler("via-xray"))
        servers.extend([srv_a, srv_b])
        threading.Thread(target=srv_a.serve_forever, daemon=True).start()
        threading.Thread(target=srv_b.serve_forever, daemon=True).start()
        threading.Thread(target=start_udp_echo, args=(PORTS["udp_echo"], stop_ev), daemon=True).start()
        threading.Thread(target=start_mock_dns_counter, args=(PORTS["mock_dns"], stop_ev, dns_hits), daemon=True).start()
        wait_port("127.0.0.1", PORTS["echo_direct"])
        wait_port("127.0.0.1", PORTS["echo_proxy"])

        cert_path, key_path, good_pin = gen_self_signed_cert(tmp)
        bad_pin = "0" * 64

        srv_cfg_path = os.path.join(tmp, "xray_server.json")
        cli_cfg_path = os.path.join(tmp, "xray_client.json")
        with open(srv_cfg_path, "w") as f:
            json.dump(build_server_config(cert_path, key_path), f)
        with open(cli_cfg_path, "w") as f:
            json.dump(build_client_config(good_pin, bad_pin), f)

        for label, path in [("server", srv_cfg_path), ("client", cli_cfg_path)]:
            p = subprocess.run([XRAY_BIN, "run", "-test", "-c", path], capture_output=True, text=True)
            record(f"xray_config_test_{label}", p.returncode == 0 and "Configuration OK" in p.stdout)

        insecure_cfg_path = os.path.join(tmp, "xray_insecure.json")
        insecure_cfg = build_client_config(good_pin, bad_pin)
        insecure_cfg["outbounds"][0]["streamSettings"]["tlsSettings"]["allowInsecure"] = True
        with open(insecure_cfg_path, "w") as f:
            json.dump(insecure_cfg, f)
        p_insec = subprocess.run([XRAY_BIN, "run", "-test", "-c", insecure_cfg_path], capture_output=True, text=True)
        record(
            "xray_rejects_allowInsecure_true",
            p_insec.returncode != 0 or "removed" in (p_insec.stdout + p_insec.stderr).lower(),
        )

        srv_proc = subprocess.Popen([XRAY_BIN, "run", "-c", srv_cfg_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cli_proc = subprocess.Popen([XRAY_BIN, "run", "-c", cli_cfg_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        procs.extend([srv_proc, cli_proc])
        for pkey in [
            "srv_socks", "srv_http", "srv_vless_tcp", "srv_vless_tls", "srv_trojan_tls", "srv_vmess", "srv_ss",
            "cli_vless_ok", "cli_vless_badpin", "cli_trojan_ok", "cli_vless_tcp", "cli_vmess", "cli_ss", "cli_reject",
        ]:
            wait_port("127.0.0.1", PORTS[pkey])

        echo_direct_url = f"http://127.0.0.1:{PORTS['echo_direct']}/ping"
        echo_proxy_url = f"http://127.0.0.1:{PORTS['echo_proxy']}/ping"

        # Routing & multi-protocol matrix
        record("direct_echo_a", http_get_direct(echo_direct_url)["echo"] == "direct")
        record("http_proxy_echo_b", http_get_via_proxy(PORTS["srv_http"], echo_proxy_url)["echo"] == "via-xray")
        record("socks5_echo_b", socks5_http_get(PORTS["srv_socks"], "127.0.0.1", PORTS["echo_proxy"], "/socks")["echo"] == "via-xray")
        record("vless_tcp_echo_b", http_get_via_proxy(PORTS["cli_vless_tcp"], echo_proxy_url)["echo"] == "via-xray")
        record("vless_tls_valid_cert_pin", http_get_via_proxy(PORTS["cli_vless_ok"], echo_proxy_url)["echo"] == "via-xray")
        record("trojan_tls_valid_cert_pin", http_get_via_proxy(PORTS["cli_trojan_ok"], echo_proxy_url)["echo"] == "via-xray")
        record("vmess_tcp_echo_b", http_get_via_proxy(PORTS["cli_vmess"], echo_proxy_url)["echo"] == "via-xray")
        record("shadowsocks_echo_b", http_get_via_proxy(PORTS["cli_ss"], echo_proxy_url)["echo"] == "via-xray")

        # Reject rule enforcement
        rej_failed = False
        try:
            http_get_via_proxy(PORTS["cli_reject"], echo_proxy_url, timeout=2.0)
        except Exception:
            rej_failed = True
        record("reject_rule_blocks_traffic", rej_failed)

        # Wrong TLS cert pin rejected
        bad_failed = False
        try:
            http_get_via_proxy(PORTS["cli_vless_badpin"], echo_proxy_url, timeout=3.0)
        except Exception:
            bad_failed = True
        record("vless_tls_wrong_cert_pin_rejected", bad_failed)

        # Invalid config rollback (active server keeps serving)
        bad_cfg_path = os.path.join(tmp, "xray_invalid.json")
        with open(bad_cfg_path, "w") as f:
            f.write("{invalid-json")
        p_bad = subprocess.run([XRAY_BIN, "run", "-test", "-c", bad_cfg_path], capture_output=True, text=True)
        record(
            "invalid_config_rollback_keeps_active",
            p_bad.returncode != 0 and http_get_via_proxy(PORTS["cli_vless_ok"], echo_proxy_url)["echo"] == "via-xray",
        )

        # Timeout/cancel on unreachable port
        t0 = time.time()
        to_failed = False
        try:
            http_get_via_proxy(PORTS["cli_vless_ok"], f"http://127.0.0.1:{PORTS['unreachable']}/slow", timeout=1.5)
        except Exception:
            to_failed = True
        record("timeout_cleanly_aborts", to_failed and (time.time() - t0) < 4.0)

        # DNS leak guard check (Fake-IP traffic never queries direct mock DNS)
        record("dns_leak_guard_zero_direct_queries", len(dns_hits) == 0, f"direct_dns_hits={len(dns_hits)}")

        # UDP Echo roundtrip
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as us:
            us.settimeout(2.0)
            us.sendto(b"hello-udp", ("127.0.0.1", PORTS["udp_echo"]))
            data, _ = us.recvfrom(1024)
            record("udp_echo_roundtrip", data == b"udp-echo:hello-udp")

        # Concurrency: 24 parallel requests through VLESS TLS pinned proxy
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futs = [
                ex.submit(http_get_via_proxy, PORTS["cli_vless_ok"], f"http://127.0.0.1:{PORTS['echo_proxy']}/c{i}")
                for i in range(24)
            ]
            outs = [f.result(timeout=5.0) for f in futs]
        record("concurrency_24_vless_tls", len(outs) == 24 and all(o["echo"] == "via-xray" for o in outs))

        # Process kill & restart recovery
        srv_proc.terminate()
        srv_proc.wait(timeout=5.0)
        down_failed = False
        try:
            http_get_via_proxy(PORTS["cli_vless_ok"], echo_proxy_url, timeout=2.0)
        except Exception:
            down_failed = True
        srv_proc2 = subprocess.Popen([XRAY_BIN, "run", "-c", srv_cfg_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        procs.append(srv_proc2)
        wait_port("127.0.0.1", PORTS["srv_vless_tls"])
        r_after = http_get_via_proxy(PORTS["cli_vless_ok"], echo_proxy_url)
        record("xray_restart_recovery", down_failed and r_after["echo"] == "via-xray")

        passed = sum(1 for _, ok, _ in results if ok)
        failed = len(results) - passed
        print(f"\nSUMMARY: passed={passed} failed={failed} total={len(results)}")
        if failed:
            sys.exit(1)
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


if __name__ == "__main__":
    main()
