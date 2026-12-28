"""Run the real native client with an empty private home.

Set DAILI_CLI_BIN to the native daili-cli executable (default: /tmp/daili-cli
for the Linux build, or pass e.g. C:/temp/daili-cli.exe on Windows).
All state lives in a fresh tempfile directory; ambient proxy variables are
cleared for the child process only and no network is used.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

CLI = os.environ.get("DAILI_CLI_BIN", "/tmp/daili-cli")
PROXY_VARS = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
)


def _clean_env(home: Path) -> dict:
    env = dict(os.environ)
    for key in PROXY_VARS:
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["DAILI_HOME"] = str(home)
    return env


def test_store():
    if not Path(CLI).is_file():
        raise SystemExit(f"daili-cli binary not found: {CLI} (set DAILI_CLI_BIN)")
    with tempfile.TemporaryDirectory(prefix="daili-local-store-") as tmp:
        base = Path(tmp)
        env = _clean_env(base / "配置 storage")
        root = Path(env["DAILI_HOME"])

        def run(*args, ok=True):
            p = subprocess.run([CLI, *args], env=env, text=True, capture_output=True, timeout=15)
            assert p.returncode == (0 if ok else 1), (args, p)
            return p.stdout

        run("init")
        settings = root / "settings.yaml"
        profile = root / "profile.yaml"
        assert "mixed_port: 7897" in run("settings")
        run("set", "mixed_port", "7898", ok=False)
        run("set", "mixed_port", "18446744073709551616", ok=False)
        assert "mixed_port: 18997" in run("set", "mixed_port", "18997")
        run("set", "language", "en\nfoo: true")
        assert "\nfoo:" not in settings.read_text()
        run("set", "language", "zh")
        run("init")
        assert "18997" in settings.read_text()
        sample = base / "a.yaml"
        sample.write_text("proxies: []\nrules: [MATCH,DIRECT]\n")
        run("profile-import", sample)
        snap = (settings.read_bytes(), profile.read_bytes())
        archive = base / "snapshot.zip"
        run("backup", archive)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert z.read("settings.yaml") == snap[0] and z.read("profile.yaml") == snap[1]
        run("set", "mixed_port", "19000")
        run("restore", archive)
        for bad in ["invalid", "mixed_port: 9999999999999999999999", "mixed_port: 7898"]:
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("settings.yaml", bad)
                z.writestr("profile.yaml", "proxies: []")
            run("restore", archive, ok=False)
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("../outside", "no")
            z.writestr("profile.yaml", "proxies: []")
        run("restore", archive, ok=False)
        assert not (base / "outside").exists()
        assert snap == (settings.read_bytes(), profile.read_bytes())
        assert "backup restored" in run("logs")
        (root / "events.log").write_bytes(b"x" * 1048576)
        with subprocess.Popen([CLI, "watch", "8"], env=env, stdout=subprocess.PIPE, text=True) as p:
            assert "reloaded" in p.stdout.readline()
            active = (root / "active.json").read_bytes()
            settings.write_text("mixed_port: abc\n")
            assert "rejected" in p.stdout.readline()
            assert active == (root / "active.json").read_bytes()
            settings.write_bytes(snap[0])
            assert "reloaded" in p.stdout.readline()
            assert p.wait(timeout=5) == 0
        assert (root / "events.log.1").stat().st_size == 1048576
        print("PASS settings, ZIP, restore, log rotation and live reload")


if __name__ == "__main__":
    test_store()
