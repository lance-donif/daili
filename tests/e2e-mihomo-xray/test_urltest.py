"""Exercise Blood's single and concurrent group URLTest with real loopback proxies."""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import unittest

from run_test import clean_env, direct_opener, free_ports, wait_port
from xraymock import start_xray


class Probe(http.server.BaseHTTPRequestHandler):
    def do_HEAD(self):
        with self.server.lock:
            self.server.active += 1
            self.server.peak = max(self.server.peak, self.server.active)
            self.server.paths.append(self.path)
        try:
            time.sleep(.15)
            self.send_response(204)
            self.end_headers()
        finally:
            with self.server.lock:
                self.server.active -= 1

    def log_message(self, *args):
        pass


@unittest.skipUnless(os.getenv("DAILI_E2E_XRAY_BIN") and os.getenv("DAILI_E2E_MIHOMO_BIN"),
                     "set both kernel paths for live URLTest")
class LiveURLTest(unittest.TestCase):
    def test_concurrent_group(self):
        with tempfile.TemporaryDirectory() as tmp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Probe) as echo:
            echo.lock = threading.Lock()
            echo.active = echo.peak = 0
            echo.paths = []
            threading.Thread(target=echo.serve_forever, daemon=True).start()
            ports = free_ports(["proxy", "controller"])
            config = Path(tmp) / "config.yaml"
            config.write_text(f"""external-controller: 127.0.0.1:{ports['controller']}
proxies:
  - {{name: local1, type: socks5, server: 127.0.0.1, port: {ports['proxy']}}}
  - {{name: local2, type: socks5, server: 127.0.0.1, port: {ports['proxy']}}}
proxy-groups:
  - {{name: Test Group, type: select, proxies: [local1, local2, REJECT]}}
rules:
  - MATCH,DIRECT
""")
            env = clean_env(dict(HOME=tmp, DAILI_HOME=tmp, DAILI_CONTROLLER_PORT=str(ports["controller"])))
            xray = start_xray(os.environ["DAILI_E2E_XRAY_BIN"], ports["proxy"], env)
            try:
                args = [os.environ.get("DAILI_CLI_BIN", "/tmp/daili-cli-linux"), "ipc-serve",
                        "--port", "0", "--token", "urltest", "--mihomo", os.environ["DAILI_E2E_MIHOMO_BIN"],
                        "--config", str(config)]
                with subprocess.Popen(args, stdout=subprocess.PIPE, env=env) as server:
                    try:
                        port = json.loads(server.stdout.readline())["port"]
                        with socket.create_connection(("127.0.0.1", port), timeout=6) as sock, sock.makefile() as reader:
                            self.assertTrue(wait_port("127.0.0.1", ports["controller"], proc=server))
                            # The controller can bind before its proxy groups are loaded.
                            controller = f"http://127.0.0.1:{ports['controller']}/proxies"
                            opener = direct_opener()
                            deadline = time.monotonic() + 5
                            while True:
                                with opener.open(controller, timeout=2) as response:
                                    proxies = json.load(response)["proxies"]
                                if "Test Group" in proxies:
                                    break
                                if time.monotonic() >= deadline:
                                    self.fail("Mihomo did not load Test Group")
                                time.sleep(.05)
                            url = f"http://127.0.0.1:{echo.server_port}/probe?a=1&b=2"

                            def test(**params):
                                req = dict(jsonrpc="2.0", token="urltest", id=1, method="proxy_delay_test",
                                           params=dict(url=url, timeout_ms=3000, **params))
                                sock.sendall((json.dumps(req) + "\n").encode())
                                response = json.loads(reader.readline())
                                self.assertNotIn("error", response)
                                return response["result"]

                            group = test(group="Test Group")
                            self.assertEqual(echo.peak, 2)
                            self.assertEqual(group["success_count"], 2)
                            self.assertTrue(group["ok"])
                            self.assertEqual(set(group["delays"]), {"local1", "local2"})
                            self.assertEqual(group["delay_ms"], min(group["delays"].values()))
                            node = test(name="local1")
                            self.assertTrue(node["ok"])
                            self.assertGreater(node["delay_ms"], 0)
                            self.assertEqual(echo.paths, ["/probe?a=1&b=2"] * 3)
                            print("Concurrent probes:", echo.peak, group["delays"], "single:", node["delay_ms"])
                        self.assertEqual(server.wait(timeout=5), 0)
                    finally:
                        if server.poll() is None:
                            server.terminate()
            finally:
                xray.terminate()
                xray.wait(timeout=5)
                echo.shutdown()


if __name__ == "__main__":
    unittest.main()
