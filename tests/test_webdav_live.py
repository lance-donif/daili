"""Exercise the Blood RPC bridge against an isolated loopback WebDAV fixture."""
import json
import os
import socket
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class DavFixture(BaseHTTPRequestHandler):
    def reply(self, status, data=b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_PUT(self):
        self.server.files[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
        self.reply(201)

    def do_PROPFIND(self):
        rows = "".join(
            f"<D:response><D:href>{name}</D:href><D:propstat><D:prop>"
            f"<D:getcontentlength>{len(data)}</D:getcontentlength>"
            "</D:prop></D:propstat></D:response>"
            for name, data in self.server.files.items()
        )
        self.reply(207, f'<D:multistatus xmlns:D="DAV:">{rows}</D:multistatus>'.encode())

    def do_GET(self):
        if self.path in self.server.files:
            self.reply(200, self.server.files[self.path])
        else:
            self.reply(404)

    def do_DELETE(self):
        self.reply(204 if self.server.files.pop(self.path, None) else 404)


class WebDavLive(unittest.TestCase):
    def test_roundtrip(self):
        cli = os.environ.get("DAILI_CLI_BIN", "/tmp/daili-cli-linux")
        with tempfile.TemporaryDirectory() as home, HTTPServer(("127.0.0.1", 0), DavFixture) as dav:
            dav.files = {}
            threading.Thread(target=dav.serve_forever, daemon=True).start()
            with subprocess.Popen(
                [cli, "ipc-serve", "--port", "0", "--token", "fixture"],
                stdout=subprocess.PIPE, env=dict(os.environ, HOME=home, DAILI_HOME=home)
            ) as proc:
                try:
                    port = json.loads(proc.stdout.readline())["port"]
                    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock, sock.makefile() as reader:
                        def call(method, **params):
                            msg = dict(jsonrpc="2.0", token="fixture", id=1, method=method, params=params)
                            sock.sendall((json.dumps(msg) + "\n").encode())
                            response = json.loads(reader.readline())
                            self.assertNotIn("error", response)
                            return response["result"]

                        url = f"http://127.0.0.1:{dav.server_port}/dav"
                        self.assertTrue(call("save_webdav_config", url=url)["saved"])
                        originals = {"settings.yaml": "mode: rule\n", "profiles.json": "[]"}
                        for key, text in originals.items():
                            Path(home, key).write_text(text)
                        name = "fixture.zip"
                        self.assertTrue(call("create_webdav_backup", name=name)["uploaded"])
                        data = dav.files["/dav/" + name]
                        self.assertEqual(data[:2], b"PK")
                        self.assertEqual([x["name"] for x in call("list_webdav_backup")["backups"]], [name])
                        for key in originals:
                            Path(home, key).write_text("changed")
                        self.assertTrue(call("restore_webdav_backup", name=name)["restored"])
                        for key, text in originals.items():
                            self.assertEqual(Path(home, key).read_text(), text)
                        call("delete_webdav_backup", name=name)
                        self.assertFalse(dav.files)
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    dav.shutdown()
                    if proc.poll() is None:
                        proc.terminate()


if __name__ == "__main__":
    unittest.main()
