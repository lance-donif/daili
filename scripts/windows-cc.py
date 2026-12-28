#!/usr/bin/env python3
"""Linux cross-build only: keep Blood's MSVC COFF objects, re-link with MinGW.

Used by scripts/package-windows.sh via BLOOD_CC (after the SDK checks), never on
the native Windows build path.  Blood invokes BLOOD_CC with an @response file
targeting x86_64-pc-windows-msvc; when linking we swap the MSVC link for a
Clang + lld MinGW-w64 link so the real MinGW startup files, UCRT import libs
and the x64 stack probe (___chkstk_ms) are used.  Compile-only invocations are
exec'd unchanged.  No network, registry or system state is touched.

Environment required for the link step:
  DAILI_CLANG  real clang executable
  DAILI_MINGW  SDK root (contains lib/gcc/x86_64-w64-mingw32/12-win32 and
               x86_64-w64-mingw32 sysroot)
  DAILI_CRT    object providing the /alternatename stack-probe alias + _fltused
"""
import os
import sys
from pathlib import Path


def die(msg: str):
    sys.exit(f"windows-cc.py: {msg}")


cc = os.environ.get("DAILI_CLANG")
if not cc:
    die("DAILI_CLANG is not set (run through scripts/package-windows.sh)")

args = sys.argv[1:]
if args and args[0].startswith("@") and "--target=x86_64-pc-windows-msvc" in args:
    if args[1:2] != ["-o"]:
        die("unsupported Blood link invocation (expected @rsp -o OUT)")
    for key in ("DAILI_MINGW", "DAILI_CRT"):
        if not os.environ.get(key):
            die(f"{key} is not set (run through scripts/package-windows.sh)")
    root = Path(os.environ["DAILI_MINGW"])
    gcc = root / "lib/gcc/x86_64-w64-mingw32/12-win32"
    if not (root / "x86_64-w64-mingw32").is_dir():
        die(f"MinGW sysroot missing under {root}")
    # MinGW supplies startup and UCRT. Preserve other package libraries and
    # resources (manifest/version info) from the compiler's response file.
    crt = {"-llegacy_stdio_definitions", "-lmsvcrt", "-lucrt", "-lvcruntime"}
    libs = [arg for arg in args[3:] if arg.startswith(("-l", "-L")) and arg not in crt]
    flags = ["--gc-sections", "--no-insert-timestamp", "--nxcompat", "--dynamicbase"]
    for arg in args:
        if arg.startswith("-Wl,/STACK:"):
            # lld-link: /STACK:reserve[,commit]; lld MinGW driver: --stack=<reserve>
            reserve = arg.split(":", 1)[1].split(",", 1)[0]
            if reserve.isdigit():
                flags.extend(["--stack", reserve])
        elif arg == "-Wl,/SUBSYSTEM:WINDOWS":
            flags.extend(["--subsystem", "windows"])
        elif arg == "-Wl,/SUBSYSTEM:CONSOLE":
            flags.extend(["--subsystem", "console"])
        elif arg.startswith("-Wl,/"):
            # Other MSVC linker switches (e.g. /OPT:REF, /DEBUG) have no MinGW
            # equivalent needed here: --gc-sections covers /OPT:REF and debug
            # info is already carried by the COFF objects.  Ignore explicitly.
            continue
    args = [
        *args[:3], "--target=x86_64-w64-windows-gnu", "-fuse-ld=lld",
        f"--sysroot={root}/x86_64-w64-mingw32", f"-L{gcc}",
        "-Wl," + ",".join(flags), os.environ["DAILI_CRT"], *libs, "-lucrtbase",
    ]
if not Path(cc).exists():
    die(f"DAILI_CLANG does not exist: {cc}")
os.execv(cc, [cc, *args])
