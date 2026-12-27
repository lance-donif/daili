#!/usr/bin/env python3
"""
Local web dev server + live Blood/Mihomo/Xray bridge API for Clash Verge Rev UI.

Fixes browser dev-mode crash (missing `window.__TAURI_INTERNALS__`) by injecting
`/__blood/tauri-shim.js` into served `index.html` ONLY in HTTP web-dev mode,
leaving the Tauri desktop build completely untouched.

Usage:
  python3 scripts/dev-web-blood.py [--port 4173] [--dist /tmp/frontend-build/dist]
"""

import argparse
import functools
import http.server
import json
import os
import platform
import subprocess
import time
import urllib.parse

DAILI_CLI = os.environ.get("DAILI_CLI_BIN", "/tmp/daili-cli")
MIHOMO_BIN = os.environ.get("MIHOMO_BIN", "/tmp/mihomo/mihomo")
XRAY_BIN = os.environ.get("XRAY_BIN", "/tmp/xray/xray")
START_TIME = time.time()
CURRENT_MODE = {"value": "rule"}

TAURI_SHIM_JS = r"""
(function () {
  if (window.__TAURI_INTERNALS__) return;
  var cbId = 1;
  var callbacks = new Map();
  var listeners = new Map();

  function registerCallback(fn, once) {
    var id = cbId++;
    callbacks.set(id, function (data) {
      if (once) callbacks.delete(id);
      return fn && fn(data);
    });
    return id;
  }

  window.__TAURI_EVENT_PLUGIN_INTERNALS__ = {
    unregisterListener: function (event, eventId) {
      var list = listeners.get(event) || [];
      listeners.set(event, list.filter(function (x) { return x.id !== eventId; }));
    }
  };

  window.__TAURI_INTERNALS__ = {
    metadata: {
      currentWindow: { label: "main" },
      currentWebview: { label: "main", windowLabel: "main" }
    },
    transformCallback: registerCallback,
    convertFileSrc: function (filePath) { return filePath; },
    invoke: async function (cmd, args) {
      if (cmd === "plugin:event|listen") {
        var ev = (args && args.event) || "";
        var id = cbId++;
        var list = listeners.get(ev) || [];
        list.push({ id: id, handler: args && args.handler });
        listeners.set(ev, list);
        return id;
      }
      if (cmd === "plugin:event|unlisten" || cmd === "plugin:event|emit" || cmd === "plugin:event|emit_to") {
        return null;
      }
      if (cmd === "plugin:app|name") return "Clash Verge";
      if (cmd === "plugin:app|version") return "2.6.0-blood-dev";
      if (cmd === "plugin:window|label") return "main";
      if (cmd.startsWith("plugin:window|") || cmd.startsWith("plugin:webview|")) {
        if (cmd.endsWith("is_maximized") || cmd.endsWith("is_minimized") || cmd.endsWith("is_fullscreen")) return false;
        if (cmd.endsWith("is_visible") || cmd.endsWith("is_focused")) return true;
        if (cmd.endsWith("scale_factor")) return window.devicePixelRatio || 1;
        return null;
      }
      var res = await fetch("/__blood/invoke", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cmd: cmd, args: args || {} })
      });
      var data = await res.json();
      if (!data.ok) {
        throw new Error(data.error || ("command failed: " + cmd));
      }
      return data.result;
    }
  };
  console.log("[daili-blood] web dev shim active (window.__TAURI_INTERNALS__ -> /__blood/invoke)");
})();
"""


def run_cmd(cmd, timeout=5):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as e:
        return -1, "", str(e)


def handle_tauri_command(cmd, args):
    if cmd == "get_clash_mode":
        return True, CURRENT_MODE["value"], ""
    if cmd == "patch_clash_mode":
        raw_mode = str(args.get("mode", "rule"))
        rc, out, err = run_cmd([DAILI_CLI, "render-mode", raw_mode])
        if rc == 0 and out in ("rule", "global", "direct"):
            CURRENT_MODE["value"] = out
            return True, out, ""
        return False, None, err or f"invalid clash mode: {raw_mode}"
    if cmd == "get_verge_config":
        return True, {
            "language": "zh",
            "theme_mode": "system",
            "enable_system_proxy": False,
            "enable_tun_mode": False,
            "enable_auto_launch": False,
            "verge_mixed_port": 7897,
        }, ""
    if cmd == "get_clash_info":
        return True, {
            "mixed_port": 7897,
            "socks_port": 7898,
            "port": 7899,
            "server": "127.0.0.1:19097",
            "secret": "",
        }, ""
    if cmd == "get_profiles":
        return True, {"current": "default", "items": []}, ""
    if cmd == "get_runtime_state":
        return True, {"is_running": True, "core": "mihomo+blood", "mode": CURRENT_MODE["value"]}, ""
    if cmd == "get_runtime_config":
        return True, {"mode": CURRENT_MODE["value"], "mixed-port": 7897, "proxies": [], "rules": []}, ""
    if cmd == "get_runtime_yaml":
        return True, f"mode: {CURRENT_MODE['value']}\nmixed-port: 7897\n", ""
    if cmd == "get_proxy_view":
        return True, {"groups": [], "records": {}}, ""
    if cmd == "get_sys_proxy":
        return True, {"enable": False, "server": "127.0.0.1:7897", "bypass": ""}, ""
    if cmd == "get_auto_proxy":
        return True, {"enable": False, "url": ""}, ""
    if cmd == "get_app_dir":
        return True, os.getcwd(), ""
    if cmd == "get_app_uptime":
        return True, int(time.time() - START_TIME), ""
    if cmd == "get_system_hostname":
        return True, platform.node() or "daili-dev", ""
    if cmd == "get_system_info":
        return True, f"{platform.system()} {platform.release()} ({platform.machine()}) [daili-blood web-dev]", ""
    if cmd == "get_network_interfaces":
        return True, ["lo", "eth0"], ""
    if cmd == "get_pending_failures":
        return True, [], ""
    if cmd == "get_unlock_items":
        return True, [], ""
    if cmd == "get_core_startup_error" or cmd == "get_sidecar_failure":
        return True, None, ""
    if cmd in (
        "take_discarded_keys_notice",
        "take_dns_override_notice",
        "take_service_fallback_notice",
        "take_service_owner_notice",
        "take_service_repair_notice",
    ):
        return True, None, ""
    if cmd == "validate_dns_config":
        text = str(args.get("content", ""))
        rc, out, err = run_cmd([DAILI_CLI, "check-legacy", text])
        if rc == 1:
            return False, None, "forbidden legacy allowInsecure: true (blocked by daili-blood)"
        return True, True, ""
    if cmd == "route_decision":
        mode = str(args.get("mode", CURRENT_MODE["value"]))
        host = str(args.get("host", "example.com"))
        port = str(args.get("port", 443))
        rc, out, err = run_cmd([DAILI_CLI, "route", mode, host, port])
        return rc == 0, out, err
    if cmd == "blood_self_check":
        rc, out, err = run_cmd([DAILI_CLI, "self-check"])
        return rc == 0, out, err
    if cmd == "save_webdav_config":
        url = str(args.get("url", ""))
        rc, out, err = run_cmd([DAILI_CLI, "webdav-url", url])
        if rc != 0:
            return False, None, "invalid WebDAV URL (blocked by daili-blood)"
        return True, {"url": url, "status": out}, ""
    if cmd in ("delete_webdav_backup", "restore_webdav_backup"):
        filename = str(args.get("filename", ""))
        rc, out, err = run_cmd([DAILI_CLI, "webdav-name", filename])
        if rc != 0:
            return False, None, "invalid WebDAV backup filename (blocked by daili-blood)"
        return True, {"filename": filename, "status": out}, ""
    if cmd == "i18n_resolve":
        rc, out, err = run_cmd([DAILI_CLI, "i18n-resolve", str(args.get("tag", ""))])
        return rc == 0, out, err
    if cmd == "i18n_translate":
        rc, out, err = run_cmd([DAILI_CLI, "i18n-t", str(args.get("locale", "zh")), str(args.get("key", ""))])
        return rc == 0, out, err
    if cmd == "ipc_route":
        rc, out, err = run_cmd([DAILI_CLI, "ipc-route", str(args.get("cmd", ""))])
        return rc == 0, out, err
    if cmd == "check_script":
        rc, out, err = run_cmd([DAILI_CLI, "check-script", str(args.get("source", ""))])
        if rc == 1:
            return False, None, "unsafe script source (blocked by daili-blood)"
        return rc == 0, out, err
    if cmd == "check_path_safe":
        rc, out, err = run_cmd([DAILI_CLI, "path-safe", str(args.get("name", ""))])
        if rc == 1:
            return False, None, "unsafe relative path (blocked by daili-blood)"
        return rc == 0, out, err
    if cmd == "format_uptime":
        rc, out, err = run_cmd([DAILI_CLI, "uptime", str(args.get("seconds", 0))])
        return rc == 0, out, err
    if cmd == "core_backoff":
        rc, out, err = run_cmd([DAILI_CLI, "core-backoff", str(args.get("count", 0))])
        return rc == 0, int(out) if out.isdigit() else out, err
    if cmd == "core_allow":
        rc, out, err = run_cmd([DAILI_CLI, "core-allow", str(args.get("binary", ""))])
        if rc == 1:
            return False, None, "disallowed core binary (blocked by daili-blood)"
        return rc == 0, out, err
    if cmd == "validate_tun_mtu":
        rc, out, err = run_cmd([DAILI_CLI, "tun-mtu", str(args.get("mtu", 0))])
        if rc == 1:
            return False, None, "invalid TUN MTU range (expected 1280..=9000)"
        return rc == 0, out, err
    if cmd == "normalize_hotkey":
        rc, out, err = run_cmd([DAILI_CLI, "hotkey-norm", str(args.get("raw", ""))])
        return rc == 0, out, err
    if cmd == "auth_check":
        rc, out, err = run_cmd([
            DAILI_CLI, "auth-check",
            str(args.get("host", "")),
            str(args.get("expected_secret", "")),
            str(args.get("provided_secret", "")),
        ])
        if rc == 1:
            return False, None, "unauthorized controller request (blocked by daili-blood)"
        return rc == 0, out, err
    if cmd == "redact_subscription_url":
        rc, out, err = run_cmd([DAILI_CLI, "sub-redact", str(args.get("url", ""))])
        return rc == 0, out, err
    if cmd == "log_rotate":
        rc, out, err = run_cmd([
            DAILI_CLI, "log-rotate",
            str(args.get("current_bytes", 0)),
            str(args.get("max_bytes", 0)),
        ])
        return rc == 0, out == "ROTATE", err
    if cmd == "route_path":
        rc, out, err = run_cmd([DAILI_CLI, "route-path", str(args.get("path", ""))])
        if rc == 1:
            return False, None, "route denied by daili-blood"
        return rc == 0, out, err
    # Safe no-op default for desktop-only commands so UI pages render cleanly in browser
    return True, None, ""


class BloodDevHandler(http.server.SimpleHTTPRequestHandler):
    def _send_bytes(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload, status=200):
        self._send_bytes(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def do_OPTIONS(self):
        self._send_bytes(b"", "text/plain", 204)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/__blood/invoke":
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
            try:
                payload = json.loads(raw)
            except Exception as e:
                self._send_json({"ok": False, "error": f"invalid JSON: {e}"}, 400)
                return
            cmd = str(payload.get("cmd", ""))
            args = payload.get("args", {})
            if not isinstance(args, dict):
                args = {}
            ok, result, err = handle_tauri_command(cmd, args)
            self._send_json({"ok": ok, "cmd": cmd, "result": result, "error": err}, 200 if ok else 400)
            return
        self._send_json({"ok": False, "error": "not found"}, 404)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/__blood/tauri-shim.js":
            self._send_bytes(TAURI_SHIM_JS.encode("utf-8"), "application/javascript; charset=utf-8")
            return

        if path == "/__blood/health":
            rc_b, out_b, err_b = run_cmd([DAILI_CLI, "self-check"])
            rc_m, out_m, _ = run_cmd([MIHOMO_BIN, "-v"])
            rc_x, out_x, _ = run_cmd([XRAY_BIN, "version"])
            self._send_json(
                {
                    "ok": rc_b == 0,
                    "shim_enabled": True,
                    "blood": {"exit_code": rc_b, "output": out_b or err_b},
                    "mihomo": {"installed": rc_m == 0, "version": out_m.splitlines()[0] if out_m else ""},
                    "xray": {"installed": rc_x == 0, "version": out_x.splitlines()[0] if out_x else ""},
                }
            )
            return

        if path == "/__blood/route":
            mode = qs.get("mode", ["rule"])[0]
            host = qs.get("host", ["example.com"])[0]
            port = qs.get("port", ["443"])[0]
            rc, out, err = run_cmd([DAILI_CLI, "route", mode, host, port])
            self._send_json({"ok": rc == 0, "decision": out, "error": err}, 200 if rc == 0 else 400)
            return

        if path == "/__blood/fake-ip":
            slot = qs.get("slot", ["1"])[0]
            rc, out, err = run_cmd([DAILI_CLI, "fake-ip", slot])
            self._send_json({"ok": rc == 0, "fake_ip": out, "error": err}, 200 if rc == 0 else 400)
            return

        if path == "/__blood/check-legacy":
            text = qs.get("text", [""])[0]
            rc, out, err = run_cmd([DAILI_CLI, "check-legacy", text])
            self._send_json({"forbidden": rc == 1, "status": out, "exit_code": rc, "error": err})
            return

        if path == "/__blood/limiter":
            last = qs.get("last", ["0"])[0]
            period = qs.get("period", ["100"])[0]
            now = qs.get("now", ["1000"])[0]
            rc, out, err = run_cmd([DAILI_CLI, "limiter", last, period, now])
            self._send_json({"ok": rc == 0, "result": out, "error": err}, 200 if rc == 0 else 400)
            return

        if path == "/__blood/backoff":
            attempt = qs.get("attempt", ["0"])[0]
            base = qs.get("base", ["100"])[0]
            max_ms = qs.get("max", ["1000"])[0]
            rc, out, err = run_cmd([DAILI_CLI, "backoff", attempt, base, max_ms])
            self._send_json({"ok": rc == 0, "delay_ms": out, "error": err}, 200 if rc == 0 else 400)
            return

        if path == "/__blood/prune":
            total = qs.get("total", ["5"])[0]
            keep = qs.get("keep", ["3"])[0]
            rc, out, err = run_cmd([DAILI_CLI, "prune", total, keep])
            self._send_json({"ok": rc == 0, "prune_count": out, "error": err}, 200 if rc == 0 else 400)
            return

        # Serve index.html with injected Tauri web-dev shim for browser access
        fs_path = self.translate_path(path)
        is_spa_html = path in ("/", "/index.html") or (not os.path.exists(fs_path) and "." not in os.path.basename(path))
        if is_spa_html:
            index_file = os.path.join(self.directory, "index.html")
            if os.path.isfile(index_file):
                with open(index_file, "r", encoding="utf-8", errors="replace") as f:
                    html = f.read()
                tag = '<script src="/__blood/tauri-shim.js"></script>'
                if tag not in html:
                    if "<head>" in html:
                        html = html.replace("<head>", "<head>\n    " + tag, 1)
                    else:
                        html = tag + "\n" + html
                self._send_bytes(html.encode("utf-8"), "text/html; charset=utf-8")
                return

        return super().do_GET()

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4173)
    parser.add_argument("--dist", default="/tmp/frontend-build/dist")
    args = parser.parse_args()

    handler = functools.partial(BloodDevHandler, directory=args.dist)
    server = http.server.ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Frontend + Blood Dev Server listening on http://{args.host}:{args.port}/")
    print(f"Tauri browser shim active -> POST http://{args.host}:{args.port}/__blood/invoke")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
