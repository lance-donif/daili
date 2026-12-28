"""Validate native PE imports and package only the two known entry points."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

SYSTEM = {"kernel32.dll", "api-ms-win-core-synch-l1-2-0.dll", "ucrtbase.dll",
          "user32.dll", "advapi32.dll", "shell32.dll", "wininet.dll",
          "ws2_32.dll", "bcrypt.dll"}
README = """Daili • Windows 10/11 x64

解压后双击 daili-desktop.exe 查看默认配置。窗口只读，不会启动代理或修改系统设置。
如需验证命令行程序，在解压目录打开 PowerShell，运行
.\\daili-cli.exe self-check
.\\daili-cli.exe --help

本版为本地构建预览，未签名。未包含 Mihomo、Xray 或 TUN 驱动。
"""


def inspect(exe, subsystem):
    info = subprocess.check_output(["objdump", "-p", exe], text=True)
    if "file format pei-x86-64" not in info or f"(Windows {subsystem})" not in info:
        raise SystemExit(f"Unexpected architecture or subsystem: {exe.name}")
    libs = {x.lower() for x in re.findall(r"DLL Name:\s*(\S+)", info)}
    if "kernel32.dll" not in libs or libs - SYSTEM:
        raise SystemExit(f"Unexpected imports: {sorted(libs)}")
    if subsystem == "GUI" and "MessageBoxW" not in info:
        raise SystemExit("Windows preview entry point is missing")
    print(exe.name, subsystem, sorted(libs))


def main():
    stage, licenses, out = map(Path, sys.argv[1:])
    files = {}
    for app, subsystem in (("cli", "CUI"), ("desktop", "GUI")):
        exe = stage / f"daili-{app}.exe"
        inspect(exe, subsystem)
        files[exe.name] = exe.read_bytes()
    files["README.txt"] = README.replace("\n", "\r\n").encode("utf-8-sig")
    for path in sorted(licenses.iterdir()):
        files[f"licenses/{path.name}"] = path.read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
    ).encode()
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "daili-windows-x64.zip"
    # Do not replace the previous build until every new file has been verified.
    with TemporaryDirectory(dir=out) as tmp:
        candidate = Path(tmp) / archive.name
        with ZipFile(candidate, "w") as z:
            for name, data in files.items():
                z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        with ZipFile(candidate) as z:
            if set(z.namelist()) != set(files) or any(z.read(k) != v for k, v in files.items()):
                raise SystemExit("Archive validation failed")
        candidate.replace(archive)
    print(hashlib.sha256(archive.read_bytes()).hexdigest(), archive)


if __name__ == "__main__":
    main()

