#!/usr/bin/env python3
"""
Pre-commit purity gate & evidence-based parity report for the 100% Blood `daili` rewrite.

1. Purity Gate (exit code 1 if ANY upstream code / Rust / JS / Tauri artifact exists):
   - No `.rs`, `.ts`, `.tsx`, `.jsx`, `.js`, `.mjs`, `.cjs`, `.css`, `.scss`, `.vue` files.
   - No `blood-bridge`, `frontend`, `upstream`, `src-tauri` directories anywhere in the repo.
   - No `clash-verge-rev/clash-verge-rev`, `dtolnay/rust-toolchain`, `pnpm/action-setup`,
     `tauri build` or `wire-upstream.ps1` tokens in `.github/workflows/*.yml` (when present).
   - No `__TAURI_INTERNALS__` or `clash_verge_` tokens in `scripts/` or `daili-blood/`.

2. Parity Report (HEURISTIC, derived from disk + manifests; no hand-written status prose):
   - Maps upstream `clash-verge-rev` crates and `src-tauri` domains to workspace packages.
   - Every status is computed from verifiable facts: directory + package.blood presence,
     membership in workspace.blood, `caps`/`deps` declared in the manifest, exported
     functions/types, test cases, cross-package references, and FFI symbols actually
     bound in `extern` blocks.
   - Every gap is an objective probe (required dep / cap / source pattern / test count /
     cross-package caller count) that is currently NOT satisfied.
   - `--strict-parity` makes the exit code 1 when any crate/domain package is missing,
     untested, unreferenced, or fails a probe. The default run enforces purity only.

Usage:
  python3 scripts/check_parity_and_purity.py                 # purity gate + report; exit 1 only on purity violations
  python3 scripts/check_parity_and_purity.py --strict-parity # also exit 1 while any parity gap remains
"""

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAILI_BLOOD = ROOT / "daili-blood"

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".workbuddy"}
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

# ---------------------------------------------------------------------------
# Mapping tables: ONLY upstream name -> Blood package relpath + objective probes.
# Status is never written here; it is derived from the files on disk.

# Each entry: (upstream_crate, blood_pkg_relpath, [probes])
UPSTREAM_CRATES = [
    ("clash-verge-limiter", "core/limiter", []),
    ("clash-verge-signal", "core/task", [
        ("src_re", r"SetConsoleCtrlHandler|SIGTERM|ctrl_c|signal_handler", "no OS signal / Ctrl-C host hook in src"),
    ]),
    ("clash-verge-backup-archive", "core/backup", [
        ("dep_any", ["zip"], "archive package does not depend on the `zip` package"),
    ]),
    ("clash-verge-i18n", "core/i18n-v2", []),
    ("clash-verge-subscription", "core/subscription", [
        ("src_re", r"std\.sys\.Net\.connect|http\.", "no live HTTP fetch implementation in src"),
        ("dep_any", ["http.tls", "tls"], "no HTTPS/TLS package dependency"),
        ("src_re", r"https?://|TlsUnavailable", "no remote URL handling in src"),
    ]),
    ("clash-verge-draft", "core/draft", [
        ("src_re", r"Mutex|Notify|async|await|std\.task", "no async mutex/notify runtime usage in src"),
    ]),
    ("clash-verge-proxy-view", "core/proxy-view", [
        ("src_re", r"std\.sys\.Net|http\.|/proxies|/delay", "no live controller (Mihomo/Xray API) client in src"),
    ]),
    ("clash-verge-runtime-bundle", "core/runtime-bundle", [
        ("src_re", r"std\.sys\.Process|Process\.run|CreateProcess|spawn_process", "no process spawner / bundle writer in src"),
    ]),
    ("clash-verge-task", "core/task", [
        ("src_re", r"std\.time\.|Timer|Scheduler|sleep_ms|Deadline", "no timer/scheduler implementation in src"),
    ]),
    ("clash-verge-logging", "core/logging", [
        ("dep_any", ["log"], "logging does not depend on the `log` package"),
    ]),
    ("clash-verge-profile", "core/profile", [
        ("src_re", r"schedule|interval|Timer|std\.time\.", "no remote profile sync timer in src"),
    ]),
    ("clash-verge-media-unlock", "core/media-unlock", [
        ("src_re", r"std\.sys\.Net|http\.", "no live HTTP unlock probes in src"),
    ]),
    ("clash-verge-config-render", "core/config-render", [
        ("dep_any", ["yaml"], "config-render does not depend on the `yaml` package"),
    ]),
    ("clash-verge-profile-script", "core/enhance-engine", [
        ("dep_any", ["bloodjs"], "enhance-engine does not depend on `bloodjs`"),
    ]),
    ("tauri-plugin-clash-verge-sysinfo", "core/sysinfo-paths", [
        ("src_re", r"GetAdapters|GetSystemInfo|GetTickCount|GetComputerName|sysinfo_ffi", "no OS sysinfo FFI in src"),
    ]),
]

# Each entry: (src_tauri_domain, upstream_files, upstream_loc, blood_pkg_relpath, [probes])
# upstream_files/upstream_loc are the last recorded upstream measurements (informational only;
# the upstream tree is intentionally absent from this repository).
SRC_TAURI_DOMAINS = [
    ("core/", 34, 17828, "core/core-lifecycle", [
        ("src_re", r"std\.sys\.Process|Process\.run|CreateProcess|spawn", "no live process spawn/supervision in src"),
        ("caps_all", ["Process"], "package lacks the .Process capability"),
    ]),
    ("utils/", 24, 5114, "core/runtime-utils", [
        ("src_re", r"CreateMutex|singleton|http\.Server|listen", "no OS singleton mutex / embedded HTTP server in src"),
    ]),
    ("config/", 13, 3988, "core/config-store", [
        ("dep_any", ["yaml"], "config-store does not depend on the `yaml` package"),
    ]),
    ("feat/", 17, 3558, "core/feat-actions", [
        ("src_re", r"InternetSetOption|ShellExecute|sysproxy|RegisterHotKey", "no live OS action wiring in src"),
    ]),
    ("cmd/", 18, 2155, "core/ipc-router", [
        ("dep_any", ["jsonrpc"], "ipc-router does not depend on `jsonrpc`"),
        ("src_re", r"http\.Server|listen|ConnectNamedPipe|websocket|WebSocket", "no IPC transport listener in src"),
    ]),
    ("enhance/", 2, 338, "core/enhance", [
        ("src_re", r"std\.json\.encode|yaml\.|daili_enhance_engine", "no YAML/JSON bridge into the script engine in src"),
    ]),
    ("platform/win32", 0, 0, "platform/win32", [
        ("ffi_used_min", 1, "no Win32 FFI symbol bound and used in src"),
        ("windows_link", True, "no Windows import libraries linked in package.blood"),
    ]),
    ("ui/desktop", 0, 0, "ui/desktop", [
        ("src_re", r"CreateWindowExW|RegisterClassExW|ui\.app|ui\.desktop|CreateWindow", "no native window creation (Win32 or ui.app) in src"),
    ]),
]


def scan_purity():
    violations = []

    for p in sorted(ROOT.rglob("*")):
        rel_parts = p.relative_to(ROOT).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if p.is_dir() and p.name in FORBIDDEN_DIRS:
            violations.append(f"forbidden directory exists: {p.relative_to(ROOT).as_posix()}/")
        if p.is_file() and p.suffix.lower() in FORBIDDEN_EXTS:
            violations.append(f"forbidden non-Blood source file: {p.relative_to(ROOT).as_posix()}")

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
    m = re.search(r"members\s*:\s*\[(.*?)\]", txt, re.S)
    if not m:
        return []
    return re.findall(r'"([^"]+)"', m.group(1))


def parse_manifest(text):
    """Extract package-level name, caps, deps and ffi symbols from a package.blood."""
    info = {"name": "", "caps": [], "deps": [], "ffi_symbols": [], "win_libs": []}
    m = re.search(r'name\s*:\s*"([^"]+)"', text)
    if m:
        info["name"] = m.group(1)
    # Package-level caps appear before `deps:` / `ffi:` / `windows:` blocks.
    head = re.split(r"\bdeps\s*:|\bffi\s*:|\bwindows\s*:|\btest_deps\s*:", text, maxsplit=1)[0]
    m = re.search(r"caps\s*:\s*\[([^\]]*)\]", head, re.S)
    if m:
        info["caps"] = [c.strip().lstrip(".") for c in m.group(1).split(",") if c.strip()]
    dep_region = text.split("deps:", 1)[1] if "deps:" in text else ""
    dep_region = re.split(r"\btest_deps\s*:|\bffi\s*:|\bwindows\s*:|\bgrants\s*:", dep_region, maxsplit=1)[0]
    info["deps"] = re.findall(r'Dep\s*\{[^}]*?name\s*:\s*"([^"]+)"', dep_region, re.S)
    sym_region = text.split("symbols:", 1)[1] if "symbols:" in text else ""
    sym_region = sym_region.split("]", 1)[0]
    info["ffi_symbols"] = re.findall(r'"([^"]+)"', sym_region)
    lib_region = text.split("libs:", 1)[1] if "libs:" in text else ""
    lib_region = lib_region.split("]", 1)[0]
    info["win_libs"] = re.findall(r'"([^"]+)"', lib_region)
    return info


def collect_package(rel):
    d = DAILI_BLOOD / rel
    manifest_path = d / "package.blood"
    if not manifest_path.is_file():
        return {"rel": rel, "present": False}
    manifest = parse_manifest(manifest_path.read_text(encoding="utf-8", errors="replace"))
    src_dir = d / "src"
    files = sorted(src_dir.rglob("*.blood")) if src_dir.is_dir() else []
    prod_text = []
    test_text = []
    prod_files = 0
    for f in files:
        txt = f.read_text(encoding="utf-8", errors="replace")
        if f.name.endswith("_tests.blood") or f.stem == "tests":
            test_text.append(txt)
        else:
            prod_files += 1
            prod_text.append(txt)
    prod = "\n".join(prod_text)
    all_text = prod + "\n" + "\n".join(test_text)
    namespaces = re.findall(r"^\s*namespace\s+([A-Za-z0-9_]+)", prod, re.M)
    return {
        "rel": rel,
        "present": True,
        "readme": (d / "README.md").is_file(),
        "name": manifest["name"],
        "caps": manifest["caps"],
        "deps": manifest["deps"],
        "ffi_symbols": manifest["ffi_symbols"],
        "win_libs": manifest["win_libs"],
        "src_files": len(files),
        "prod_files": prod_files,
        "loc": sum(len(t.splitlines()) for t in prod_text + test_text),
        "pub_fns": len(re.findall(r"^\s*pub\s+fn\s+", prod, re.M)),
        "pub_types": len(re.findall(r"^\s*pub\s+(?:struct|enum|const|type)\s+", prod, re.M)),
        "tests": len(re.findall(r'^\s*test\s+"', all_text, re.M)),
        "prod": prod,
        "test": "\n".join(test_text),
        "namespaces": namespaces,
        "extern_bound": set(re.findall(r'=\s*"([A-Za-z0-9_@?]+)"', prod)),
        "external_refs": 0,
    }


def build_index():
    members = load_workspace_members()
    candidates = set(members)
    if DAILI_BLOOD.is_dir():
        for m in DAILI_BLOOD.rglob("package.blood"):
            candidates.add(m.parent.relative_to(DAILI_BLOOD).as_posix())
    index = {rel: collect_package(rel) for rel in sorted(candidates)}
    member_set = set(members)
    for rel, info in index.items():
        if not info.get("present"):
            continue
        info["in_workspace"] = rel in member_set
        info["external_refs"] = 0
        info["external_callers"] = []
        for other_rel, other in index.items():
            if other_rel == rel or not other.get("present"):
                continue
            other_prod = other["prod"]
            hits = 0
            for ns in info["namespaces"]:
                hits += len(re.findall(r"\b" + re.escape(ns) + r"\.", other_prod))
            if hits:
                info["external_refs"] += hits
                info["external_callers"].append(other_rel)
    return members, index


def run_probe(info, probe):
    kind, arg = probe[0], probe[1]
    note = probe[2] if len(probe) > 2 else ""
    ok = False
    if kind == "dep_any":
        ok = any(d in info["deps"] for d in arg)
    elif kind == "dep_all":
        ok = all(d in info["deps"] for d in arg)
    elif kind == "caps_all":
        ok = all(c in info["caps"] for c in arg)
    elif kind == "src_re":
        ok = re.search(arg, info["prod"], re.I | re.M) is not None
    elif kind == "tests_min":
        ok = info["tests"] >= arg
    elif kind == "external_refs_min":
        ok = info["external_refs"] >= arg
    elif kind == "ffi_used_min":
        used = [s for s in info["ffi_symbols"] if s in info["extern_bound"]]
        ok = len(used) >= arg
    elif kind == "windows_link":
        ok = bool(info["win_libs"]) == bool(arg)
    else:
        ok = False
        note = f"unknown probe kind {kind}"
    return ok, note


def classify(info):
    """Heuristic status label derived only from disk/manifest facts."""
    if not info.get("present"):
        return "MISSING"
    if not info.get("in_workspace"):
        return "NOT-MEMBER"
    if info["pub_fns"] == 0:
        return "STUB"
    if info["tests"] == 0:
        return "UNTESTED"
    if info["external_refs"] == 0:
        return "ISOLATED"
    return "WIRED"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict-parity", action="store_true", help="Exit 1 if any crate/domain package has parity gaps")
    args = parser.parse_args()

    violations = scan_purity()
    print("=== 1. PURITY GATE (100% Blood, Zero Upstream Code) ===")
    if violations:
        print(f"FAIL: {len(violations)} purity violation(s) found:")
        for v in violations:
            print(f"  - {v}")
    else:
        wf = ROOT / ".github" / "workflows"
        wf_note = "workflows checked" if wf.is_dir() else "no .github/workflows directory"
        print(f"PASS: 0 forbidden dirs, 0 .rs/.ts/.js/.css files, 0 terminal-token hits; {wf_note}")

    members, index = build_index()
    print(f"\n=== 2. BLOOD WORKSPACE ===\nMembers in daili-blood/workspace.blood: {len(members)}")
    missing_members = [m for m in members if not index.get(m, {}).get("present")]
    if missing_members:
        print("  MISSING member dirs: " + ", ".join(missing_members))
    else:
        print("  all declared members have a package.blood on disk")
    untracked = [r for r, i in index.items() if i.get("present") and not i.get("in_workspace")]
    if untracked:
        print("  packages on disk not listed in workspace.blood: " + ", ".join(untracked))

    def report_group(title, rows):
        print(f"\n=== {title} ===")
        gap_entries = 0
        total = 0
        for label, rel, probes in rows:
            total += 1
            info = index.get(rel)
            if info is None:
                info = {"rel": rel, "present": False}
            status = classify(info)
            problems = []
            if not info.get("present"):
                problems.append("package directory or package.blood missing")
            else:
                if not info.get("in_workspace"):
                    problems.append("not listed in workspace.blood")
                if info["pub_fns"] == 0:
                    problems.append("no exported functions (pub fn)")
                if info["tests"] == 0:
                    problems.append("no test cases in src")
                if info["external_refs"] == 0:
                    problems.append("no cross-package production callers (heuristic: namespace never referenced elsewhere)")
                for probe in probes:
                    ok, note = run_probe(info, probe)
                    if not ok:
                        problems.append(note or f"probe {probe[0]} {probe[1]} failed")
            facts = (
                f"caps={info.get('caps', [])} deps={len(info.get('deps', []))} "
                f"pub={info.get('pub_fns', 0)} tests={info.get('tests', 0)} "
                f"xcallers={info.get('external_refs', 0)}"
            )
            if info.get("present") and info.get("win_libs"):
                used = sum(1 for s in info["ffi_symbols"] if s in info["extern_bound"])
                facts += f" ffi_used={used}/{len(info['ffi_symbols'])}"
            print(f"  [{status:10s}] {label:34s} -> {rel:22s} ({facts})")
            for p in problems:
                print(f"               GAP: {p}")
            if problems:
                gap_entries += 1
        return total, gap_entries

    total_c, gaps_c = report_group(
        "3. UPSTREAM CRATE PARITY (verified from disk; status is heuristic)",
        [(crate, rel, probes) for crate, rel, probes in UPSTREAM_CRATES],
    )
    total_d, gaps_d = report_group(
        "4. SRC-TAURI DOMAIN PARITY (verified from disk; upstream LOC figures are historical)",
        [(str(domain), rel, probes) for domain, _uf, _ul, rel, probes in SRC_TAURI_DOMAINS],
    )

    print(
        f"\nSUMMARY: purity={'PASS' if not violations else 'FAIL'}, "
        f"workspace_members={len(members)}, "
        f"crates_with_gaps={gaps_c}/{total_c}, domains_with_gaps={gaps_d}/{total_d}"
    )
    print("NOTE: parity status and gaps are heuristic and recomputed from disk on every run.")

    if violations:
        return 1
    if args.strict_parity and (gaps_c > 0 or gaps_d > 0 or missing_members):
        print("FAIL (--strict-parity): runtime parity gaps still remain (see GAP lines above)")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
