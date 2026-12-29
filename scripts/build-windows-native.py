#!/usr/bin/env python3
"""Build Daili natively on Windows and produce dist/daili-windows-x64.zip.

What it does (all offline, nothing installed and no system setting touched):
  1. Locates a local Clang (``--clang``, ``$BLOOD_CC``, ``C:/Program Files/LLVM/bin/clang.exe``,
     then ``clang`` on PATH) and the ``blood`` CLI on PATH.
  2. Runs ``blood --db <temp-db> check --frozen`` inside ``daili-blood/``.
  3. Builds ``daili_cli.main`` and ``daili_desktop.main`` into a private staging
     directory under ``%TEMP%`` so the source tree is never polluted.
  4. Calls ``scripts/windows-bundle.py`` to validate both PE32+ x86-64 images
     (subsystem + strict DLL whitelist) and atomically write
     ``<out>/daili-windows-x64.zip``.

This script never touches the registry, the system proxy, network settings,
services, scheduled tasks, or the user's default DAILI_HOME; it only reads the
repository and writes to the temporary staging directory plus ``--out``.

Examples:
  python scripts/build-windows-native.py
  python scripts/build-windows-native.py --out C:/Users/me/AppData/Local/Temp/daili-dist
  python scripts/build-windows-native.py --skip-check --licenses ./licenses
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOOD_DIR = ROOT / "daili-blood"
BUNDLE_SCRIPT = ROOT / "scripts" / "windows-bundle.py"
EXPECTED_BLOOD = "0.0.26"

# Environment variables cleared only for child processes so a frozen offline
# build never picks up an ambient proxy configuration.
PROXY_VARS = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
)


class BuildError(Exception):
    pass


def child_env(clang: Path) -> dict:
    env = dict(os.environ)
    for name in PROXY_VARS:
        env.pop(name, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["BLOOD_CC"] = str(clang)
    return env


def _version_ok(exe, args=("--version",)) -> str | None:
    try:
        p = subprocess.run(
            [str(exe), *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return (p.stdout or p.stderr).strip()


def find_clang(args) -> Path:
    if args.clang:
        cand = Path(args.clang)
        ver = _version_ok(cand) if cand.is_file() else None
        if not ver:
            raise BuildError(f"--clang is not a working compiler: {cand}")
        print(f"[build] clang: {cand} ({ver.splitlines()[0]})")
        return cand
    candidates = []
    env_cc = os.environ.get("BLOOD_CC")
    if env_cc:
        candidates.append(Path(env_cc))
        found = shutil.which(env_cc)
        if found:
            candidates.append(Path(found))
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        if base:
            candidates.append(Path(base) / "LLVM" / "bin" / "clang.exe")
    for name in ("clang.exe", "clang"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    tried = []
    for cand in candidates:
        tried.append(str(cand))
        if not cand.is_file():
            continue
        ver = _version_ok(cand)
        if ver:
            print(f"[build] clang: {cand} ({ver.splitlines()[0]})")
            return cand
    raise BuildError(
        "no working Clang found; pass --clang PATH or set BLOOD_CC.\nTried: "
        + ", ".join(tried)
    )


def find_blood(args) -> tuple[Path, str]:
    if args.blood:
        cand = Path(args.blood)
        ver = _version_ok(cand) if cand.is_file() else None
        if not ver or not ver.lower().startswith("blood "):
            raise BuildError(f"--blood is not a working blood CLI: {cand}")
        print(f"[build] blood: {cand} ({ver.splitlines()[0]})")
        if f"blood {EXPECTED_BLOOD}" not in ver:
            print(f"[build] warning: workspace pins Blood {EXPECTED_BLOOD}; continuing with {ver.splitlines()[0]}")
        return cand, ver
    candidates = []
    found = shutil.which("blood.exe") or shutil.which("blood")
    if found:
        candidates.append(Path(found))
    for cand in candidates:
        if not cand.is_file():
            continue
        ver = _version_ok(cand)
        if ver and ver.lower().startswith("blood "):
            print(f"[build] blood: {cand} ({ver.splitlines()[0]})")
            if f"blood {EXPECTED_BLOOD}" not in ver:
                print(f"[build] warning: workspace pins Blood {EXPECTED_BLOOD}; continuing with {ver.splitlines()[0]}")
            return cand, ver
    raise BuildError("no working `blood` CLI found on PATH; pass --blood PATH")


def run_step(label: str, cmd, cwd: Path, env: dict, timeout: int, verbose: bool) -> None:
    print(f"[build] {label}: {' '.join(str(c) for c in cmd)}")
    started = time.time()
    try:
        p = subprocess.run(
            [str(c) for c in cmd], cwd=str(cwd), env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise BuildError(f"{label} timed out after {timeout}s") from exc
    except OSError as exc:
        raise BuildError(f"{label} could not start: {exc}") from exc
    dt = time.time() - started
    if verbose and p.stdout:
        print(p.stdout.rstrip())
    if p.returncode != 0:
        detail = "\n".join(x for x in (p.stdout.strip(), p.stderr.strip()) if x)
        raise BuildError(f"{label} failed (exit {p.returncode}, {dt:.1f}s)\n{detail}")
    print(f"[build] {label}: ok ({dt:.1f}s)")


def build(args) -> Path:
    if not BLOOD_DIR.is_dir():
        raise BuildError(f"workspace directory missing: {BLOOD_DIR}")
    if not BUNDLE_SCRIPT.is_file():
        raise BuildError(f"bundler script missing: {BUNDLE_SCRIPT}")
    out = Path(args.out).expanduser().resolve() if args.out else ROOT / "dist"
    licenses = Path(args.licenses).expanduser().resolve() if args.licenses else None
    if licenses is not None and not licenses.is_dir():
        raise BuildError(f"--licenses directory does not exist: {licenses}")

    clang = find_clang(args)
    blood, _ = find_blood(args)
    env = child_env(clang)

    staging_root = Path(tempfile.mkdtemp(prefix="daili-win-build-"))
    db = staging_root / "db"
    stage = staging_root / "stage"
    stage.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try:
        if not args.skip_check:
            run_step("blood check", [blood, "--db", db, "check", "--frozen"],
                     BLOOD_DIR, env, args.timeout, args.verbose)
        for app in ("cli", "desktop"):
            dest = stage / f"daili-{app}.exe"
            run_step(
                f"blood build daili_{app}.main",
                [blood, "--db", db, "build", f"daili_{app}.main", "--frozen", "-o", dest],
                BLOOD_DIR, env, args.timeout, args.verbose,
            )
            if not dest.is_file() or dest.stat().st_size == 0:
                raise BuildError(f"blood reported success but did not produce {dest}")
        if args.smoke:
            exe = stage / "daili-cli.exe"
            smoke_env = child_env(clang)
            smoke_env["DAILI_HOME"] = str(staging_root / "daili-home")
            p = subprocess.run(
                [str(exe), "self-check"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=30, env=smoke_env,
            )
            if p.returncode != 0 or "daili-cli ok" not in p.stdout:
                raise BuildError(f"smoke self-check failed (exit {p.returncode}): {p.stdout!r} {p.stderr!r}")
            print("[build] smoke: daili-cli.exe self-check ok")
            desktop_exe = stage / "daili-desktop.exe"
            dp = subprocess.run(
                [str(desktop_exe), "--check"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=30, env=smoke_env,
            )
            if dp.returncode != 0 or "ok" not in dp.stdout:
                raise BuildError(f"smoke desktop --check failed (exit {dp.returncode}): {dp.stdout!r} {dp.stderr!r}")
            print("[build] smoke: daili-desktop.exe --check ok")

        cmd = [sys.executable, BUNDLE_SCRIPT, stage, "--out", out]
        if licenses is not None:
            cmd += ["--licenses", licenses]
        run_step("windows-bundle", cmd, ROOT, env, 300, True)
        archive = out / "daili-windows-x64.zip"
        if not archive.is_file():
            raise BuildError(f"bundle step did not create {archive}")
        print(f"[build] done in {time.time() - started:.1f}s -> {archive}")
        return archive
    finally:
        if args.keep_staging:
            print(f"[build] staging kept for inspection: {staging_root}")
        else:
            shutil.rmtree(staging_root, ignore_errors=True)


def parse_args(argv):
    p = argparse.ArgumentParser(
        description="Build Daili natively on Windows and package dist/daili-windows-x64.zip",
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--out", default=None, help="output directory (default: <repo>/dist)")
    p.add_argument("--licenses", default=None, help="optional licenses directory to embed")
    p.add_argument("--clang", default=None, help="path to clang.exe (default: auto-detect / $BLOOD_CC)")
    p.add_argument("--blood", default=None, help="path to blood.exe (default: PATH)")
    p.add_argument("--skip-check", action="store_true", help="skip `blood check --frozen`")
    p.add_argument("--smoke", action="store_true", help="run built daili-cli.exe self-check with an isolated DAILI_HOME")
    p.add_argument("--keep-staging", action="store_true", help="keep temp staging directory")
    p.add_argument("--verbose", action="store_true", help="stream full command output")
    p.add_argument("--timeout", type=int, default=900, help="per-command timeout in seconds (default 900)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        build(args)
    except BuildError as exc:
        print(f"build-windows-native: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
