#!/usr/bin/env python3
"""Run an isolated SOCKS test endpoint backed by the actual Xray-core binary."""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time


def start_xray(binary, port, env):
    config = {
        "log": {"loglevel": "warning"},
        "inbounds": [{
            "tag": "socks-in", "listen": "127.0.0.1", "port": port,
            "protocol": "socks", "settings": {"auth": "noauth", "udp": False},
        }],
        "outbounds": [{
            "tag": "direct", "protocol": "freedom",
            "settings": {"finalRules": [
                {"action": "allow", "ip": ["127.0.0.1/32"]}, {"action": "block"},
            ]},
        }],
    }
    proc = subprocess.Popen([binary, "run", "-format", "json", "-c", "stdin:"],
                            env=env, stdin=subprocess.PIPE, stdout=sys.stderr)
    try:
        with proc.stdin:
            proc.stdin.write(json.dumps(config).encode())
        end = time.monotonic() + 5
        while proc.poll() is None and time.monotonic() < end:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.5) as conn:
                    conn.sendall(b"\x05\x01\x00")
                    if conn.recv(2, socket.MSG_WAITALL) == b"\x05\x00":
                        return proc
            except OSError:
                time.sleep(.05)
        raise RuntimeError("Xray did not complete its SOCKS5 handshake")
    except BaseException:
        proc.kill()
        proc.wait()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xray", default=os.environ.get("DAILI_E2E_XRAY_BIN") or shutil.which("xray") or "/tmp/xray/xray")
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = start_xray(args.xray, port, os.environ.copy())
    try:
        print(json.dumps({"host": "127.0.0.1", "port": port, "pid": proc.pid}), flush=True)
        return proc.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
