"""Use two local Mihomo releases and a failed launch to check process replacement."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.request import build_opener, ProxyHandler


class ManagedSwitch(unittest.TestCase):
    def test_two_versions_and_rollback(self):
        first = Path(os.environ.get("DAILI_TEST_MIHOMO", "/tmp/mihomo-bin/mihomo")).resolve()
        second = Path(os.environ.get("DAILI_TEST_MIHOMO_ALT", "/tmp/mihomo/mihomo")).resolve()
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            alt = root / "verge-mihomo"
            alt.symlink_to(second)
            broken = root / "verge-mihomo-alpha"
            broken.touch()  # exists, but must fail to execute
            with socket.socket() as reserve:
                reserve.bind(("127.0.0.1", 0))
                port = reserve.getsockname()[1]
            config = root / "config.yaml"
            config.write_text(f"external-controller: 127.0.0.1:{port}\nrules:\n  - MATCH,DIRECT\n")
            env = dict(os.environ, HOME=home, DAILI_HOME=home, DAILI_CONTROLLER_PORT=str(port),
                       DAILI_VERGE_MIHOMO_BIN=str(alt), DAILI_VERGE_MIHOMO_ALPHA_BIN=str(broken))
            http = build_opener(ProxyHandler({}))

            def version():
                with http.open(f"http://127.0.0.1:{port}/version", timeout=2) as response:
                    return json.load(response)["version"]

            args = [os.environ.get("DAILI_CLI_BIN", "/tmp/daili-cli-linux"), "ipc-serve",
                    "--port", "0", "--token", "fixture", "--mihomo", str(first), "--config", str(config)]
            with subprocess.Popen(args, env=env, stdout=subprocess.PIPE) as proc:
                try:
                    rpc_port = json.loads(proc.stdout.readline())["port"]
                    with socket.create_connection(("127.0.0.1", rpc_port), timeout=6) as sock, sock.makefile() as reader:
                        def rpc(method, **params):
                            line = dict(jsonrpc="2.0", id=1, token="fixture", method=method,
                                        params=params)
                            sock.sendall((json.dumps(line) + "\n").encode())
                            return json.loads(reader.readline())

                        def switch(core):
                            return rpc("change_clash_core", core=core)

                        for _ in range(50):
                            try:
                                original = version()
                                break
                            except OSError:
                                time.sleep(.05)
                        else:
                            self.fail("initial controller did not start")
                        def state():
                            return rpc("get_clash_info")["result"]["managed_core"]

                        initial = state()
                        self.assertTrue(initial["running"])
                        self.assertGreater(initial["pid"], 0)
                        self.assertEqual(initial["version"], original)
                        logs = rpc("get_clash_logs")["result"]
                        self.assertEqual(logs["source"], "managed-core")
                        self.assertIn(str(port), logs["content"])
                        self.assertIn("error", rpc("get_clash_logs", unknown=True))
                        self.assertTrue(rpc("clear_logs")["result"]["cleared"])
                        self.assertNotIn(str(port), rpc("get_clash_logs")["result"]["content"])
                        self.assertFalse(switch("mihomo")["result"]["changed"])
                        self.assertEqual(switch("../mihomo")["error"]["code"], -32602)
                        self.assertEqual(switch("xray")["error"]["code"], -32003)
                        self.assertTrue(switch("verge-mihomo")["result"]["changed"])
                        other = version()
                        self.assertEqual(state()["version"], other)
                        self.assertNotEqual(state()["pid"], initial["pid"])
                        self.assertIn(str(port), rpc("get_clash_logs")["result"]["content"])
                        self.assertNotEqual(original, other)
                        self.assertEqual(switch("verge-mihomo-alpha")["error"]["code"], -32603)
                        self.assertEqual(version(), other)
                        self.assertTrue(switch("mihomo")["result"]["changed"])
                        self.assertEqual(version(), original)
                        self.assertFalse(rpc("stop_core")["result"]["running"])
                        self.assertFalse(state()["running"])
                        self.assertEqual(state()["pid"], 0)
                        self.assertTrue(rpc("start_core")["result"]["running"])
                        fresh = state()
                        self.assertEqual(fresh["version"], original)
                        self.assertTrue(rpc("restart_core")["result"]["restarted"])
                        self.assertNotEqual(state()["pid"], fresh["pid"])
                        self.assertEqual(state()["version"], original)
                        print(f"{original} -> {other} -> failed launch -> {other} -> {original}")
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    if proc.poll() is None:
                        proc.terminate()


if __name__ == "__main__":
    unittest.main()
