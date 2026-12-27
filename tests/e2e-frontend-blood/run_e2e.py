#!/usr/bin/env python3
"""
End-to-end integration test proving the frontend (Clash Verge Rev SPA + Tauri web shim)
communicates end-to-end with the compiled Blood backend (`daili-cli`) via `/__blood/invoke`.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = 14173
BASE = f"http://127.0.0.1:{PORT}"
DIST_DIR = "/tmp/frontend-build/dist"


def get(path):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=5) as r:
        return r.status, r.read().decode("utf-8", errors="replace")


def invoke(cmd, args=None):
    payload = json.dumps({"cmd": cmd, "args": args or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE}/__blood/invoke",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def wait_ready(timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st, _ = get("/__blood/health")
            if st == 200:
                return True
        except Exception:
            time.sleep(0.1)
    return False


def main():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    server_script = os.path.join(repo_root, "scripts", "dev-web-blood.py")
    proc = subprocess.Popen(
        [sys.executable, server_script, "--port", str(PORT), "--dist", DIST_DIR],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"[PASS] {name}")
        else:
            failed += 1
            print(f"[FAIL] {name}: {detail}")

    try:
        check("server_ready", wait_ready(), "timed out waiting for /__blood/health")

        st, html = get("/")
        check("spa_index_injects_shim", st == 200 and "/__blood/tauri-shim.js" in html, f"status={st}")

        st, shim = get("/__blood/tauri-shim.js")
        check("tauri_shim_served", st == 200 and "__TAURI_INTERNALS__" in shim, f"status={st}")

        st, health_raw = get("/__blood/health")
        health = json.loads(health_raw)
        check("health_blood_ok", st == 200 and health.get("ok") is True and "daili-cli ok" in health["blood"]["output"], health_raw)

        st, d = invoke("blood_self_check")
        check("invoke_blood_self_check", st == 200 and "ipc_routes=54" in str(d.get("result", "")), d)

        st, d = invoke("patch_clash_mode", {"mode": "GLOBAL"})
        check("invoke_patch_clash_mode_global", st == 200 and d.get("result") == "global", d)

        st, d = invoke("get_clash_mode")
        check("invoke_get_clash_mode_updated", st == 200 and d.get("result") == "global", d)

        st, d = invoke("route_decision", {"mode": "rule", "host": "ads.blocked.test", "port": 443})
        check("invoke_route_decision_reject", st == 200 and d.get("result") == "REJECT", d)

        st, d = invoke("validate_dns_config", {"content": "allowInsecure: true"})
        check("invoke_validate_dns_blocks_legacy", st == 400 and d.get("ok") is False, d)

        st, d = invoke("i18n_resolve", {"tag": "ja_JP"})
        check("invoke_i18n_resolve_jp", st == 200 and d.get("result") == "jp", d)

        st, d = invoke("i18n_translate", {"locale": "zhtw", "key": "tray.exit"})
        check("invoke_i18n_translate_zhtw", st == 200 and d.get("result") == "離開", d)

        st, d = invoke("i18n_translate", {"locale": "en", "key": "tray.exit"})
        check("invoke_i18n_translate_en", st == 200 and d.get("result") == "Exit", d)

        st, d = invoke("ipc_route", {"cmd": "patch_clash_config"})
        check("invoke_ipc_route", st == 200 and "domain=config" in str(d.get("result", "")), d)

        st, d = invoke("check_script", {"source": "eval(1)"})
        check("invoke_check_script_rejects_eval", st == 400 and d.get("ok") is False, d)

        st, d = invoke("check_path_safe", {"name": "../etc/passwd"})
        check("invoke_path_safe_rejects_traversal", st == 400 and d.get("ok") is False, d)

        st, d = invoke("save_webdav_config", {"url": "https://dav.example.com/daili"})
        check("invoke_save_webdav_valid", st == 200 and d.get("ok") is True, d)

        st, d = invoke("save_webdav_config", {"url": "ftp://bad.example.com"})
        check("invoke_save_webdav_rejects_ftp", st == 400 and d.get("ok") is False, d)

        st, d = invoke("delete_webdav_backup", {"filename": "../evil.zip"})
        check("invoke_delete_webdav_rejects_traversal", st == 400 and d.get("ok") is False, d)

        st, d = invoke("validate_tun_mtu", {"mtu": 1500})
        check("invoke_tun_mtu_valid", st == 200 and d.get("result") == "VALID", d)

        st, d = invoke("validate_tun_mtu", {"mtu": 100})
        check("invoke_tun_mtu_invalid", st == 400 and d.get("ok") is False, d)

        st, d = invoke("normalize_hotkey", {"raw": "Ctrl + Shift + A"})
        check("invoke_normalize_hotkey", st == 200 and d.get("result") == "ctrl+shift+a", d)

        st, d = invoke("auth_check", {"host": "10.0.0.1", "expected_secret": "", "provided_secret": ""})
        check("invoke_auth_check_denies_remote_empty", st == 400 and d.get("ok") is False, d)

        st, d = invoke("redact_subscription_url", {"url": "https://sub.example.com/link?token=secret"})
        check("invoke_sub_redact", st == 200 and d.get("result") == "https://sub.example.com/link", d)

        st, d = invoke("format_uptime", {"seconds": 3661})
        check("invoke_format_uptime", st == 200 and d.get("result") == "01:01:01", d)

        st, d = invoke("core_allow", {"binary": "verge-mihomo"})
        check("invoke_core_allow_mihomo", st == 200 and d.get("result") == "ALLOW", d)

        st, d = invoke("core_allow", {"binary": "evil-bin"})
        check("invoke_core_allow_denies_evil", st == 400 and d.get("ok") is False, d)

        print(f"\nE2E Result: {passed}/{passed + failed} passed")
        return 0 if failed == 0 else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
