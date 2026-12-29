#!/usr/bin/env python3
"""Pure-Python unit checks for scripts/windows-bundle.py PE validation.

No external tools (objdump/file), no network, no system changes.  Run:
    python tests/test_windows_bundle.py
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_PATH = ROOT / "scripts" / "windows-bundle.py"


def load_bundle():
    spec = importlib.util.spec_from_file_location("windows_bundle", BUNDLE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bundle = load_bundle()


class WhitelistTests(unittest.TestCase):
    def test_accepts_known_system_dlls(self):
        for name in (
            "kernel32.dll", "user32.dll", "gdi32.dll", "d3d11.dll", "d3d12.dll", "dxgi.dll",
            "dwrite.dll", "dcomp.dll", "uiautomationcore.dll",
            "dwmapi.dll", "ole32.dll", "oleaut32.dll", "comctl32.dll", "uxtheme.dll",
            "shlwapi.dll", "winmm.dll", "imm32.dll", "version.dll", "ws2_32.dll",
            "bcrypt.dll", "secur32.dll", "crypt32.dll", "iphlpapi.dll", "ntdll.dll",
            "userenv.dll", "wtsapi32.dll", "ucrtbase.dll", "vcruntime140.dll",
            "api-ms-win-crt-runtime-l1-1-0.dll", "api-ms-win-core-synch-l1-2-0.dll",
        ):
            self.assertTrue(bundle.is_allowed_dll(name), name)

    def test_rejects_unknown_or_malformed_dlls(self):
        for name in (
            "evil.dll", "kernel32.dll ", " kernel32.dll", "KERNEL32.DLL", "",
            "api-ms-win-crt-.dll", "api-ms-win-crt-foo/bar.dll",
            "api-ms-win-core-unknown-l1-1-0.dll", "xapi-ms-win-crt-heap-l1-1-0.dll",
            "vcruntime140.dll.exe", "mihomo.exe", "wintun.dll",
        ):
            self.assertFalse(bundle.is_allowed_dll(name), name)

    def test_bundled_core_files_and_portable_flag_exposed(self):
        self.assertIn("mihomo.exe", bundle.BUNDLED_CORE_FILES)
        self.assertIn("wintun.dll", bundle.BUNDLED_CORE_FILES)
        self.assertIn("xray.exe", bundle.BUNDLED_CORE_FILES)
        src = BUNDLE_PATH.read_text(encoding="utf-8")
        self.assertIn("--core-dir", src)
        self.assertIn("--portable", src)
        self.assertIn(".portable", src)


class PeParserTests(unittest.TestCase):
    def test_rejects_non_pe_garbage(self):
        for data in (b"", b"MZ", b"MZ" + b"\0" * 62, b"\x7fELF" + b"\0" * 128,
                     b"MZ" + b"\0" * 58 + (64).to_bytes(4, "little") + b"XX\0\0"):
            with self.assertRaises(bundle.BundleError):
                bundle.parse_pe(data)

    def test_existing_exe_is_validated_without_objdump(self):
        # Reuse an already-built binary when present; does not build anything.
        import os
        candidates = []
        env_cli = os.environ.get("DAILI_CLI_BIN")
        if env_cli:
            candidates.append(Path(env_cli))
        candidates += [ROOT / "dist" / "daili-cli.exe", ROOT / "dist" / "daili-cli"]
        exe = next((p for p in candidates if p.is_file()), None)
        if exe is None:
            self.skipTest("no built daili-cli binary available (set DAILI_CLI_BIN)")
        info = bundle.validate_executable(exe, "CUI")
        self.assertEqual(info["machine"], 0x8664)
        self.assertEqual(info["subsystem"], 3)
        self.assertIn("kernel32.dll", info["imports"])
        self.assertTrue(all(bundle.is_allowed_dll(d) for d in info["imports"]))
        with self.assertRaises(bundle.BundleError):
            bundle.validate_executable(exe, "GUI")

    def test_bundle_cli_rejects_missing_binaries(self):
        with tempfile.TemporaryDirectory(prefix="daili-bundle-") as tmp:
            base = Path(tmp)
            stage = base / "stage"
            stage.mkdir()
            (stage / "daili-cli.exe").write_bytes(b"not a pe file")
            (stage / "daili-desktop.exe").write_bytes(b"not a pe file")
            p = subprocess.run(
                [sys.executable, str(BUNDLE_PATH), str(stage), "--out", str(base / "out")],
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(p.returncode, 0, "bundle must reject invalid executables")
            self.assertIn("error", (p.stderr + p.stdout).lower())
            self.assertFalse((base / "out" / "daili-windows-x64.zip").exists(),
                             "no archive may be written for invalid inputs")


if __name__ == "__main__":
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    ok = result.wasSuccessful()
    print(f"{'PASS' if ok else 'FAIL'} windows bundle unit: run={result.testsRun} "
          f"failures={len(result.failures)} errors={len(result.errors)} skipped={len(result.skipped)}")
    sys.exit(0 if ok else 1)
