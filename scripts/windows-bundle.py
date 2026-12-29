#!/usr/bin/env python3
"""Validate native PE executables and package the two known entry points.

Pure-Python PE inspection (no objdump / `file` dependency):
  DOS header -> PE signature -> COFF header -> PE32+ OptionalHeader
  -> DataDirectory[IMPORT] / DataDirectory[DELAY_IMPORT] -> DLL names.

Checks performed for every bundled executable:
  * PE32+ (magic 0x20b), Machine x86-64 (0x8664), executable image (not a DLL)
  * subsystem matches the entry point: cli = CUI (3), desktop = GUI (2)
  * non-zero entry point inside the image, sane section table
  * every imported DLL (lower-cased) is in the strict system DLL whitelist

Usage:
  python scripts/windows-bundle.py STAGE OUT [--licenses DIR]
  python scripts/windows-bundle.py STAGE LICENSES OUT   # legacy positional form
  python scripts/windows-bundle.py STAGE --out DIR [--licenses DIR]

Output: OUT/daili-windows-x64.zip containing daili-cli.exe, daili-desktop.exe,
README.txt, SHA256SUMS and (only when a licenses directory is supplied and
exists) licenses/*.  The previous archive is replaced atomically only after
the new ZIP has been re-opened and verified byte-for-byte.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

# ---------------------------------------------------------------------------
# Strict import whitelist (lower-case).  Only Windows OS components, the
# standard MSVC/UCRT runtime that Blood's Windows target links, and the Win32
# libraries that Blood's official `ui` / `ui.desktop` packages use.
# ---------------------------------------------------------------------------
SYSTEM_DLLS = frozenset({
    # Windows core / kernel
    "kernel32.dll",
    "kernelbase.dll",
    "ntdll.dll",
    "advapi32.dll",
    "userenv.dll",
    "wtsapi32.dll",
    "secur32.dll",
    "bcrypt.dll",
    "crypt32.dll",
    "iphlpapi.dll",
    "ws2_32.dll",
    "wininet.dll",
    "winhttp.dll",
    # User interface / GDI / common controls
    "user32.dll",
    "gdi32.dll",
    "gdi32full.dll",
    "shell32.dll",
    "shlwapi.dll",
    "shcore.dll",
    "ole32.dll",
    "oleaut32.dll",
    "comctl32.dll",
    "comdlg32.dll",
    "uxtheme.dll",
    "dwmapi.dll",
    "imm32.dll",
    "winmm.dll",
    "version.dll",
    "propsys.dll",
    "msimg32.dll",
    # Graphics / UI stack used by Blood `ui` (D3D12 + DirectWrite + DComp + UIA)
    "d3d11.dll",
    "d3d12.dll",
    "dwrite.dll",
    "dcomp.dll",
    "uiautomationcore.dll",
    "dxgi.dll",
    "d3dcompiler_47.dll",
    "opengl32.dll",
    # MSVC / UCRT runtime linked by Blood's Windows target
    "ucrtbase.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcrt.dll",
    # Stable Windows API sets observed in Blood output
    "api-ms-win-core-synch-l1-2-0.dll",
    "api-ms-win-core-synch-l1-1-0.dll",
})

# UCRT API-set forwarders (api-ms-win-crt-<component>.dll).  They are thin
# OS-supplied forwarders to ucrtbase.dll and the component list varies with
# whatever C runtime objects Clang emits, so they are accepted by a tight
# pattern instead of an exhaustive literal list.
UCRT_API_SET_PREFIX = "api-ms-win-crt-"
_UCRT_REST = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")


def is_allowed_dll(name: str) -> bool:
    if name in SYSTEM_DLLS:
        return True
    if name.startswith(UCRT_API_SET_PREFIX) and name.endswith(".dll"):
        stem = name[len(UCRT_API_SET_PREFIX):-len(".dll")]
        return bool(stem) and all(ch in _UCRT_REST for ch in stem)
    return False


class BundleError(Exception):
    pass


# ---------------------------------------------------------------------------
# Minimal PE32+ parser
# ---------------------------------------------------------------------------
def _u16(data: bytes, off: int) -> int:
    if off < 0 or off + 2 > len(data):
        raise BundleError("truncated PE (u16 out of range)")
    return struct.unpack_from("<H", data, off)[0]


def _u32(data: bytes, off: int) -> int:
    if off < 0 or off + 4 > len(data):
        raise BundleError("truncated PE (u32 out of range)")
    return struct.unpack_from("<I", data, off)[0]


def _u64(data: bytes, off: int) -> int:
    if off < 0 or off + 8 > len(data):
        raise BundleError("truncated PE (u64 out of range)")
    return struct.unpack_from("<Q", data, off)[0]


def parse_pe(data: bytes) -> dict:
    """Parse the headers and imported DLL names of a PE32+ x86-64 image."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise BundleError("not a PE file (missing MZ header)")
    pe = _u32(data, 0x3C)
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise BundleError("not a PE file (missing PE signature)")
    coff = pe + 4
    machine = _u16(data, coff)
    nsec = _u16(data, coff + 2)
    opt_size = _u16(data, coff + 16)
    characteristics = _u16(data, coff + 18)
    opt = coff + 20
    if opt_size < 112 or opt + opt_size > len(data):
        raise BundleError("optional header missing or truncated")
    magic = _u16(data, opt)
    if magic != 0x20B:
        raise BundleError(f"unsupported optional header magic 0x{magic:x} (need PE32+)")
    if machine != 0x8664:
        raise BundleError(f"unsupported machine 0x{machine:04x} (need x86-64)")
    if characteristics & 0x2000:
        raise BundleError("file is a DLL, expected an executable")
    if not characteristics & 0x0002:
        raise BundleError("IMAGE_FILE_EXECUTABLE_IMAGE is not set")
    entry_rva = _u32(data, opt + 16)
    image_base = _u64(data, opt + 24)
    size_of_image = _u32(data, opt + 56)
    size_of_headers = _u32(data, opt + 60)
    subsystem = _u16(data, opt + 68)
    dll_characteristics = _u16(data, opt + 70)
    num_dirs = _u32(data, opt + 108)
    dirs_off = opt + 112
    if not (0 < nsec <= 96):
        raise BundleError(f"unsupported section count {nsec}")
    if not (0 < size_of_image <= 512 * 1024 * 1024):
        raise BundleError(f"implausible SizeOfImage {size_of_image}")
    if not (0 < size_of_headers <= len(data)):
        raise BundleError("invalid SizeOfHeaders")
    if entry_rva == 0 or entry_rva >= size_of_image:
        raise BundleError("missing or out-of-range entry point")

    sections = []
    sec_off = opt + opt_size
    if sec_off + nsec * 40 > len(data):
        raise BundleError("truncated section table")
    for i in range(nsec):
        base = sec_off + i * 40
        name = data[base:base + 8].split(b"\0", 1)[0].decode("ascii", "replace")
        vsize, va, raw_size, raw_ptr = struct.unpack_from("<IIII", data, base + 8)
        if raw_size and raw_ptr + raw_size > len(data):
            raise BundleError(f"section {name!r} raw data out of file bounds")
        sections.append((name, va, vsize, raw_size, raw_ptr))

    def rva_to_off(rva: int) -> int:
        if rva < size_of_headers and rva < len(data):
            return rva
        for _name, va, vsize, raw_size, raw_ptr in sections:
            span = max(vsize, raw_size)
            if va <= rva < va + span:
                delta = rva - va
                if delta >= raw_size:
                    break
                off = raw_ptr + delta
                if off >= len(data):
                    break
                return off
        raise BundleError(f"RVA 0x{rva:x} does not map to file data")

    def read_cstr(rva: int) -> str:
        off = rva_to_off(rva)
        end = data.find(b"\0", off, min(len(data), off + 256))
        if end <= off:
            raise BundleError(f"unterminated string at RVA 0x{rva:x}")
        raw = data[off:end]
        if any(b < 0x20 or b > 0x7E for b in raw):
            raise BundleError(f"non-ASCII import name at RVA 0x{rva:x}")
        return raw.decode("ascii")

    def read_dir(index: int):
        if index >= num_dirs:
            return 0, 0
        off = dirs_off + index * 8
        if off + 8 > opt + opt_size:
            return 0, 0
        return _u32(data, off), _u32(data, off + 4)

    dlls = []

    imp_rva, imp_size = read_dir(1)  # IMAGE_DIRECTORY_ENTRY_IMPORT
    if imp_rva:
        off = rva_to_off(imp_rva)
        for _ in range(4096):  # hard cap against malformed tables
            if off + 20 > len(data):
                raise BundleError("truncated import directory")
            oft, ts, fwd, name_rva, ft = struct.unpack_from("<IIIII", data, off)
            if oft == 0 and ts == 0 and fwd == 0 and name_rva == 0 and ft == 0:
                break
            if name_rva == 0:
                raise BundleError("import descriptor without DLL name")
            dlls.append(read_cstr(name_rva))
            off += 20
        else:
            raise BundleError("import directory did not terminate")
        _ = imp_size

    # Delay-load imports also pull DLLs in at runtime; validate them too.
    delay_rva, _delay_size = read_dir(13)  # IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT
    if delay_rva:
        off = rva_to_off(delay_rva)
        for _ in range(4096):
            if off + 32 > len(data):
                raise BundleError("truncated delay-import directory")
            attrs, name_rva, _hmod, _iat, _int, _bound, _unload, _ts = struct.unpack_from(
                "<IIIIIIII", data, off
            )
            if attrs == 0 and name_rva == 0:
                break
            if attrs & 1:  # descriptors use virtual addresses, not RVAs
                if name_rva < image_base:
                    raise BundleError("delay-import name address below image base")
                name_rva -= image_base
            if name_rva == 0:
                raise BundleError("delay-import descriptor without DLL name")
            dlls.append(read_cstr(name_rva))
            off += 32
        else:
            raise BundleError("delay-import directory did not terminate")

    return {
        "machine": machine,
        "magic": magic,
        "subsystem": subsystem,
        "entry_rva": entry_rva,
        "size_of_image": size_of_image,
        "dll_characteristics": dll_characteristics,
        "sections": [s[0] for s in sections],
        "imports": sorted({d.lower() for d in dlls}),
    }


SUBSYSTEM_NAMES = {2: "GUI", 3: "CUI"}


def validate_executable(path: Path, expected_subsystem: str) -> dict:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise BundleError(f"cannot read {path.name}: {exc}") from exc
    info = parse_pe(data)
    sub_name = SUBSYSTEM_NAMES.get(info["subsystem"], f"unknown({info['subsystem']})")
    if sub_name != expected_subsystem:
        raise BundleError(
            f"{path.name}: subsystem is {sub_name}, expected {expected_subsystem}"
        )
    imports = info["imports"]
    if "kernel32.dll" not in imports:
        raise BundleError(f"{path.name}: kernel32.dll is not imported")
    rejected = [dll for dll in imports if not is_allowed_dll(dll)]
    if rejected:
        raise BundleError(f"{path.name}: DLLs outside whitelist: {rejected}")
    return info


README = """Daili · Windows 10/11 x64 绿色便携版（未签名）

本包由仓库脚本使用 Blood 0.0.26 工具链构建，未做代码签名。

daili-cli.exe      命令行程序（CUI）。
  .\\daili-cli.exe self-check
  .\\daili-cli.exe --help
daili-desktop.exe  桌面端（GUI，官方 pkg/ui D3D12 + DirectWrite）。
  .\\daili-desktop.exe --check   无窗口自检，打印 ok 后退出
  直接运行会打开桌面窗口（含 .portable 标记时数据保存在同目录 config/）。

包内容说明：
- 本包为绿色便携 ZIP；若构建时传入 --core-dir，则已内置 mihomo.exe、wintun.dll（及可选 xray.exe）。
- 未内置任何代理节点或订阅。
- 运行需要 Windows 10/11 x64 与系统自带 UCRT / VCRUNTIME140.dll。
- SHA256SUMS 列出包内每个文件的 SHA-256。
- licenses/ 目录仅在打包时提供了许可证目录才会出现。
"""


BUNDLED_CORE_FILES = ("mihomo.exe", "verge-mihomo.exe", "verge-mihomo-alpha.exe", "xray.exe", "wintun.dll")


def build_file_map(stage: Path, licenses: Path | None, core_dir: Path | None = None, portable: bool = False):
    if not stage.is_dir():
        raise BundleError(f"staging directory not found: {stage}")
    files = {}
    for app, subsystem in (("cli", "CUI"), ("desktop", "GUI")):
        exe = stage / f"daili-{app}.exe"
        info = validate_executable(exe, subsystem)
        print(f"{exe.name} {subsystem} {info['imports']}")
        files[exe.name] = exe.read_bytes()
    if core_dir is not None:
        if not core_dir.is_dir():
            raise BundleError(f"core-dir not found: {core_dir}")
        bundled = []
        for fname in BUNDLED_CORE_FILES:
            fpath = core_dir / fname
            if fpath.is_file():
                files[fname] = fpath.read_bytes()
                bundled.append(fname)
        print(f"core-dir: bundled {bundled}")
    if portable:
        files[".portable"] = b"1\n"
    files["README.txt"] = README.replace("\n", "\r\n").encode("utf-8-sig")
    if licenses is not None and licenses.is_dir():
        for path in sorted(licenses.iterdir()):
            if not path.is_file():
                raise BundleError(f"licenses entry is not a file: {path}")
            files[f"licenses/{path.name}"] = path.read_bytes()
        print(f"licenses: {sum(1 for k in files if k.startswith('licenses/'))} file(s) from {licenses}")
    elif licenses is not None:
        print(f"licenses: {licenses} not found, omitting licenses/ from package")
    else:
        print("licenses: none supplied, omitting licenses/ from package")
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
    ).encode()
    return files


def write_archive(out: Path, files: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "daili-windows-x64.zip"
    # Do not replace the previous build until every new file has been verified.
    with TemporaryDirectory(dir=out, prefix=".bundle-") as tmp:
        candidate = Path(tmp) / archive.name
        with ZipFile(candidate, "w") as z:
            for name, data in files.items():
                z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        with ZipFile(candidate) as z:
            bad = z.testzip()
            if bad is not None:
                raise BundleError(f"ZIP CRC check failed for {bad}")
            if set(z.namelist()) != set(files) or any(z.read(k) != v for k, v in files.items()):
                raise BundleError("Archive validation failed")
            sums = z.read("SHA256SUMS").decode("utf-8")
        expected = "".join(
            f"{hashlib.sha256(data).hexdigest()}  {name}\n"
            for name, data in files.items()
            if name != "SHA256SUMS"
        )
        if sums != expected:
            raise BundleError("SHA256SUMS mismatch inside archive")
        candidate.replace(archive)
    return archive


def parse_cli(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", type=Path, help="directory containing daili-cli.exe and daili-desktop.exe")
    p.add_argument("rest", nargs="*", type=Path, help="OUT, or legacy LICENSES OUT")
    p.add_argument("--licenses", type=Path, default=None, help="optional licenses directory")
    p.add_argument("--core-dir", type=Path, default=None, help="optional directory containing mihomo.exe/wintun.dll/xray.exe to bundle")
    p.add_argument("--portable", action="store_true", help="include .portable marker for green portable ZIP")
    p.add_argument("--out", type=Path, default=None, help="output directory (default: ./dist)")
    args = p.parse_args(argv)
    licenses = args.licenses
    if args.out is not None:
        if args.rest:
            raise SystemExit("windows-bundle.py: unexpected positional arguments with --out")
        out = args.out
    elif len(args.rest) == 1:
        out = args.rest[0]
    elif len(args.rest) == 2 and licenses is None:
        licenses, out = args.rest[0], args.rest[1]
    elif len(args.rest) == 0:
        out = Path("dist")
    else:
        raise SystemExit("windows-bundle.py: expected OUT, or LICENSES OUT")
    return args.stage, licenses, out, args.core_dir, args.portable


def main(argv=None) -> int:
    stage, licenses, out, core_dir, portable = parse_cli(sys.argv[1:] if argv is None else argv)
    try:
        files = build_file_map(stage, licenses, core_dir=core_dir, portable=portable)
        archive = write_archive(out, files)
    except BundleError as exc:
        print(f"windows-bundle.py: error: {exc}", file=sys.stderr)
        return 1
    print(hashlib.sha256(archive.read_bytes()).hexdigest(), archive)
    return 0


if __name__ == "__main__":
    sys.exit(main())
