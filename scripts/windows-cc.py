#!/usr/bin/env python3
"""Keep Blood's Windows object generation, use MinGW-w64 for the final link."""
import os
import sys
from pathlib import Path

cc = os.environ["DAILI_CLANG"]
args = sys.argv[1:]
if args and args[0].startswith("@") and "--target=x86_64-pc-windows-msvc" in args:
    if args[1:2] != ["-o"]:
        sys.exit("Unsupported Blood link invocation")
    root = Path(os.environ["DAILI_MINGW"])
    gcc = root / "lib/gcc/x86_64-w64-mingw32/12-win32"
    # MinGW supplies startup and UCRT. Preserve other package libraries and
    # resources (manifest/version info) from the compiler's response file.
    crt = {"-llegacy_stdio_definitions", "-lmsvcrt", "-lucrt", "-lvcruntime"}
    libs = [arg for arg in args[3:] if arg.startswith(("-l", "-L")) and arg not in crt]
    flags = ["--gc-sections", "--no-insert-timestamp", "--nxcompat", "--dynamicbase"]
    for arg in args:
        if arg.startswith("-Wl,/STACK:"):
            flags.extend(["--stack", arg.split(":")[1]])
        elif arg == "-Wl,/SUBSYSTEM:WINDOWS":
            flags.extend(["--subsystem", "windows"])
    args = [
        *args[:3], "--target=x86_64-w64-windows-gnu", "-fuse-ld=lld",
        f"--sysroot={root}/x86_64-w64-mingw32", f"-L{gcc}",
        "-Wl," + ",".join(flags), os.environ["DAILI_CRT"], *libs, "-lucrtbase",
    ]
os.execv(cc, [cc, *args])

