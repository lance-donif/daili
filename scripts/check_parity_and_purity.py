#!/usr/bin/env python3
"""
Pre-commit purity & upstream-parity gate for the 100% Blood `daili` rewrite.

1. Purity Gate (fails with exit code 1 if ANY upstream code / Rust / JS / Tauri artifact exists):
   - No `.rs`, `.ts`, `.tsx`, `.jsx`, `.js`, `.mjs`, `.cjs`, `.css`, `.scss`, `.vue` files.
   - No forbidden directories: `blood-bridge`, `frontend`, `upstream`, `src-tauri`.
   - No `clash-verge-rev`, `tauri`, `pnpm`, or `dtolnay/rust-toolchain` references in `.github/workflows/*.yml`.
   - No `window.__TAURI_INTERNALS__` references in `scripts/` or `daili-blood/`.

2. Upstream Feature Parity Report (honest status checked against disk):
   - Maps all 15 upstream `clash-verge-rev v2.6.0` crates and core `src-tauri/src/` domains
     to actual pure-Blood packages inside `daili-blood/`, checking each directory and `package.blood`.
   - Lists real runtime gaps still unimplemented in Blood (GUI windowing, OS hooks, HTTP/TLS I/O, JS engine).

Usage:
  python3 scripts/check_parity_and_purity.py                 # Enforce purity, print parity report
  python3 scripts/check_parity_and_purity.py --strict-parity # Also fail if any runtime gap remains
"""

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAILI_BLOOD = ROOT / "daili-blood"

SKIP_DIRS = {".git", "__pycache__", "node_modules"}
FORBIDDEN_DIRS = {"blood-bridge", "frontend", "upstream", "src-tauri"}
FORBIDDEN_EXTS = {".rs", ".ts", ".tsx", ".jsx", ".js", ".mjs", ".cjs", ".css", ".scss", ".vue"}
WORKFLOW_FORBIDDEN_TOKENS = [
    "clash-verge-rev/clash-verge-rev",
    "dtolnay/rust-toolchain",
    "pnpm/action-setup",
    "tauri build",
    "wire-upstream.ps1",
]
CODE_FORBIDDEN_TOKENS = ["__TAURI_INTERNALS__", "clash_verge_"]

# (upstream_crate, blood_pkg_relpath, runtime_status, gap_note)
UPSTREAM_CRATES = [
    ("clash-verge-limiter", "core/limiter", "pure_logic_done", ""),
    ("clash-verge-signal", "core/task", "pure_logic_done", "OS SIGTERM/Ctrl-C host hook not wired"),
    ("clash-verge-backup-archive", "core/backup", "complete", ""),
    ("clash-verge-i18n", "core/i18n-v2", "complete", ""),
    ("clash-verge-subscription", "core/subscription", "pure_logic_done", "Live HTTPS subscription fetch & deep-link OS handler pending"),
    ("clash-verge-draft", "core/draft", "pure_logic_done", "Thread-safe async mutex/notify runtime pending"),
    ("clash-verge-proxy-view", "core/proxy-view", "pure_logic_done", "Live Mihomo/Xray controller polling pending"),
    ("clash-verge-runtime-bundle", "core/runtime-bundle", "pure_logic_done", "Runtime bundle disk writer/spawner pending"),
    ("clash-verge-task", "core/task-v2", "pure_logic_done", "Async executor/timer scheduler pending"),
    ("clash-verge-logging", "core/logging", "complete", ""),
    ("clash-verge-profile", "core/profile", "pure_logic_done", "Live remote profile sync timer pending"),
    ("clash-verge-media-unlock", "core/media-unlock", "pure_logic_done", "13-site live HTTP unlock probes pending"),
    ("clash-verge-config-render", "core/config-render", "pure_logic_done", "Full YAML AST/template renderer pending"),
    ("clash-verge-profile-script", "core/enhance-engine", "complete", ""),
    ("tauri-plugin-clash-verge-sysinfo", "core/sysinfo-paths", "partial", "Path/uptime logic only; OS umask/euid/NIC enum FFI missing"),
]

# (src_tauri_domain, upstream_files, upstream_loc, blood_pkg_relpath, gap_note)
SRC_TAURI_DOMAINS = [
    ("core/", 34, 17828, "core/core-lifecycle", "Live proxy core spawn/supervise/health loop & Win32 tray pending"),
    ("utils/", 24, 5114, "core/runtime-utils", "OS helpers, singleton mutex, embedded HTTP server pending"),
    ("config/", 13, 3988, "core/config-store", "Official YAML 1.2.2 parser wired; live watch & atomic save pending (M1)"),
    ("feat/", 17, 3558, "core/feat-actions", "Live OS actions (sysproxy, external TUN config toggle, backup, quit) pending"),
    ("cmd/", 18, 2155, "core/ipc-router", "54 routes + official jsonrpc.Server<H> wired; HTTP/Pipe transport listener pending (M3)"),
    ("enhance/", 2, 338, "core/enhance", "Patch chain + BloodJS sandbox wired in enhance-engine; full YAML-to-JSON bridge pending (M2)"),
    ("platform/win32", 0, 0, "platform/win32", "17 Win32 extern service FFI + NOTIFYICONDATAW(976B) ABI + UTF-16LE done & tested; Windows x64 live smoke test pending (M4)"),
    ("ui/desktop", 0, 0, "ui/desktop", "State machine + fuzzy/syntax/qr wired; official ui.app/ui.desktop 6-page native GUI shell pending (M5)"),
]


def scan_purity():
    violations = []

    for child in sorted(ROOT.iterdir()):
        if child.is_dir() and child.name in FORBIDDEN_DIRS:
            violations.append(f"forbidden directory exists: {child.relative_to(ROOT).as_posix()}/")

    for p in sorted(ROOT.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            rel = p.relative_to(ROOT).as_posix()
            if p.suffix.lower() in FORBIDDEN_EXTS:
                violations.append(f"forbidden non-Blood source file: {rel}")

    wf_dir = ROOT / ".github" / "workflows"
    if wf_dir.is_dir():
        for wf in sorted(wf_dir.glob("*.yml")):
            txt = wf.read_text(encoding="utf-8", errors="replace")
            rel = wf.relative_to(ROOT).as_posix()
            for tok in WORKFLOW_FORBIDDEN_TOKENS:
                if tok in txt:
                    violations.append(f"upstream CI reference '{tok}' in {rel}")

    for scan_dir in [ROOT / "scripts", DAILI_BLOOD]:
        if not scan_dir.is_dir():
            continue
        for p in sorted(scan_dir.rglob("*")):
            if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.name == "check_parity_and_purity.py":
                continue
            if p.suffix in {".blood", ".py", ".md", ".sh", ".ps1"}:
                txt = p.read_text(encoding="utf-8", errors="replace")
                rel = p.relative_to(ROOT).as_posix()
                for tok in CODE_FORBIDDEN_TOKENS:
                    if tok in txt:
                        violations.append(f"upstream token '{tok}' in {rel}")

    return violations


def load_workspace_members():
    ws = DAILI_BLOOD / "workspace.blood"
    if not ws.is_file():
        return []
    txt = ws.read_text(encoding="utf-8", errors="replace")
    return re.findall(r'"([^"]+)"', txt.split("toolchain")[0])


def pkg_present(rel_path: str):
    d = DAILI_BLOOD / rel_path
    if not (d / "package.blood").is_file():
        return False, 0, 0
    src_files = sorted((d / "src").glob("*.blood")) if (d / "src").is_dir() else []
    loc = sum(len(f.read_text(encoding="utf-8", errors="replace").splitlines()) for f in src_files)
    return True, len(src_files), loc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict-parity", action="store_true", help="Fail if any runtime parity gap remains")
    args = parser.parse_args()

    violations = scan_purity()
    print("=== 1. PURITY GATE (100% Blood, Zero Upstream Code) ===")
    if violations:
        print(f"FAIL: {len(violations)} purity violation(s) found:")
        for v in violations:
            print(f"  - {v}")
    else:
        print("PASS: 0 upstream directories, 0 .rs/.ts/.js/.css files, 0 upstream CI/IPC references")

    members = load_workspace_members()
    print(f"\n=== 2. BLOOD WORKSPACE ===\nMembers in daili-blood/workspace.blood: {len(members)}")

    print("\n=== 3. UPSTREAM CRATE PARITY (15 crates) ===")
    mapped = 0
    complete = 0
    gaps = 0
    for crate, rel, status, gap in UPSTREAM_CRATES:
        ok, nfiles, loc = pkg_present(rel)
        if ok:
            mapped += 1
        if status == "complete" and ok:
            complete += 1
        if gap:
            gaps += 1
        tag = "OK" if ok else "MISSING"
        extra = f" | GAP: {gap}" if gap else ""
        print(f"  [{tag:7s}] {crate:34s} -> {rel:22s} ({nfiles} files, {loc:4d} LOC) [{status}]{extra}")

    print("\n=== 4. SRC-TAURI DOMAIN PARITY ===")
    for domain, ufiles, uloc, rel, gap in SRC_TAURI_DOMAINS:
        ok, nfiles, loc = pkg_present(rel)
        tag = "OK" if ok else "MISSING"
        print(f"  [{tag:7s}] {domain:16s} (upstream {ufiles:2d}f/{uloc:5d} LOC) -> {rel:20s} ({nfiles}f/{loc:4d} LOC) | GAP: {gap}")

    print(
        f"\nSUMMARY: purity={'PASS' if not violations else 'FAIL'}, "
        f"crates_mapped={mapped}/{len(UPSTREAM_CRATES)}, "
        f"crates_fully_complete={complete}/{len(UPSTREAM_CRATES)}, "
        f"crates_with_runtime_gaps={gaps}/{len(UPSTREAM_CRATES)}"
    )

    if violations:
        return 1
    if args.strict_parity and (complete < len(UPSTREAM_CRATES) or gaps > 0):
        print("FAIL (--strict-parity): runtime parity gaps still remain")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
