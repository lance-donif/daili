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
from collections import deque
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
    ("enhance/", 2, 338, "core/profile", [
        ("src_re", r"std\.json\.encode|yaml\.|daili_enhance_engine|config_to_json", "no YAML/JSON bridge into the script engine in src"),
    ]),
    ("platform/win32", 0, 0, "platform/win32", [
        ("ffi_all_bound", True, "not all declared Win32 FFI symbols are bound in src"),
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


def is_test_source(src_dir, f):
    rel_parts = f.relative_to(src_dir).parts
    return f.name.endswith("_tests.blood") or f.stem == "tests" or "tests" in rel_parts


def collect_package(rel):
    d = DAILI_BLOOD / rel
    manifest_path = d / "package.blood"
    if not manifest_path.is_file():
        return {"rel": rel, "present": False}
    manifest = parse_manifest(manifest_path.read_text(encoding="utf-8", errors="replace"))
    src_dir = d / "src"
    files = sorted(src_dir.rglob("*.blood")) if src_dir.is_dir() else []
    prod_text = []
    prod_file_entries = []
    test_text = []
    prod_files = 0
    for f in files:
        txt = f.read_text(encoding="utf-8", errors="replace")
        if is_test_source(src_dir, f):
            test_text.append(txt)
        else:
            prod_files += 1
            prod_text.append(txt)
            prod_file_entries.append((f.relative_to(DAILI_BLOOD).as_posix(), txt))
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
        "prod_file_entries": prod_file_entries,
        "loc": sum(len(t.splitlines()) for t in prod_text + test_text),
        "pub_fns": len(re.findall(r"^\s*pub\s+fn\s+", prod, re.M)),
        "pub_types": len(re.findall(r"^\s*pub\s+(?:struct|enum|const|type)\s+", prod, re.M)),
        "tests": len(re.findall(r'^\s*test\s+"', all_text, re.M)),
        "prod": prod,
        "test": "\n".join(test_text),
        "namespaces": namespaces,
        "extern_bound": set(re.findall(r'=\s*"([A-Za-z0-9_@?]+)"', prod)),
        "external_refs": 0,
        "bfs_reachable": 0,
        "bfs_total_pub": 0,
    }


def _strip_comments_and_strings(text):
    """Remove // and /* */ comments and non-interpolated string text, keeping ${...}."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        if c == '"':
            i += 1
            out.append(" ")
            while i < n:
                ch = text[i]
                if ch == "\\":
                    i += 2
                    continue
                if ch == '"':
                    i += 1
                    out.append(" ")
                    break
                if ch == "$" and i + 1 < n and text[i + 1] == "{":
                    i += 2
                    depth = 1
                    out.append(" ")
                    while i < n and depth > 0:
                        if text[i] == "{":
                            depth += 1
                        elif text[i] == "}":
                            depth -= 1
                            if depth == 0:
                                i += 1
                                break
                        out.append(text[i])
                        i += 1
                    out.append(" ")
                    continue
                if ch == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _find_matching_brace(text, open_pos):
    depth = 0
    for i in range(open_pos, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _extract_fn_definitions(clean_text):
    """Extract top-level (pub/priv)? fn bodies, skipping extern service declarations."""
    defs = []
    pos = 0
    n = len(clean_text)
    fn_re = re.compile(r"^[ \t]*(pub\s+|priv\s+)?fn\s+([A-Za-z0-9_]+)\s*\(", re.M)
    for m in fn_re.finditer(clean_text):
        if m.start() < pos:
            continue
        is_pub = bool(m.group(1) and m.group(1).strip() == "pub")
        name = m.group(2)
        # Advance past parameter list (...)
        paren_depth = 0
        i = m.end() - 1
        while i < n:
            if clean_text[i] == "(":
                paren_depth += 1
            elif clean_text[i] == ")":
                paren_depth -= 1
                if paren_depth == 0:
                    i += 1
                    break
            i += 1
        # Advance to function body `{`, skipping `needs { ... }` and `fails { ... }`
        body_open = -1
        while i < n:
            ch = clean_text[i]
            if ch == "\n" and i > 0:
                # If a top-level declaration has no body (e.g. extern), bail on `=`
                pass
            if ch == "=":
                # extern binding or signature without body
                break
            if ch == "{":
                prefix = clean_text[max(0, i - 16):i]
                prev_word = re.findall(r"([A-Za-z0-9_]+)\s*$", prefix)
                if prev_word and prev_word[-1] in ("needs", "fails"):
                    close_meta = _find_matching_brace(clean_text, i)
                    if close_meta == -1:
                        break
                    i = close_meta + 1
                    continue
                body_open = i
                break
            i += 1
        if body_open == -1:
            continue
        body_close = _find_matching_brace(clean_text, body_open)
        if body_close == -1:
            continue
        defs.append((name, is_pub, clean_text[body_open + 1:body_close]))
        pos = body_close + 1
    return defs


def build_symbol_bfs_reachability(index):
    """Build symbol-level call graph from production sources and run BFS from main()."""
    sym_table = {}  # (ns, fn_name) -> {pkg, file, is_pub, body}
    for rel, info in index.items():
        if not info.get("present") or rel.startswith("vendor/"):
            continue
        for file_rel, raw_txt in info.get("prod_file_entries", []):
            ns_match = re.search(r"^\s*namespace\s+([A-Za-z0-9_]+)", raw_txt, re.M)
            if not ns_match:
                continue
            ns = ns_match.group(1)
            clean = _strip_comments_and_strings(raw_txt)
            for fn_name, is_pub, body in _extract_fn_definitions(clean):
                sym_table[(ns, fn_name)] = {
                    "pkg": rel,
                    "file": file_rel,
                    "is_pub": is_pub,
                    "body": body,
                }

    qual_call_re = re.compile(r"\b([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\s*\(")
    unqual_call_re = re.compile(r"(?<![.\w])([A-Za-z0-9_]+)\s*\(")
    call_graph = {sym: set() for sym in sym_table}
    for (ns, fn_name), meta in sym_table.items():
        body = meta["body"]
        for m in qual_call_re.finditer(body):
            target = (m.group(1), m.group(2))
            if target in sym_table:
                call_graph[(ns, fn_name)].add(target)
        for m in unqual_call_re.finditer(body):
            target = (ns, m.group(1))
            if target in sym_table and target != (ns, fn_name):
                call_graph[(ns, fn_name)].add(target)
        # Function pointers passed as callbacks (e.g. ui.run(..., app_root_draw, app_root_update)).
        cb_arg_re = re.compile(r"\b(?:ui\.run|runner\.next|runner\.send)\s*\(([^;]*?)\)")
        ident_re = re.compile(r"(?<![.\w])([A-Za-z_][A-Za-z0-9_]*)\b")
        for cm in cb_arg_re.finditer(body):
            for im in ident_re.finditer(cm.group(1)):
                target = (ns, im.group(1))
                if target in sym_table and target != (ns, fn_name):
                    call_graph[(ns, fn_name)].add(target)

    # Production entry roots: main() in non-test files.
    roots = sorted(sym for sym in sym_table if sym[1] == "main")
    reachable = set()
    q = deque(roots)
    while q:
        cur = q.popleft()
        if cur in reachable:
            continue
        reachable.add(cur)
        for nxt in call_graph.get(cur, ()):
            if nxt not in reachable:
                q.append(nxt)

    # Populate per-package BFS counts (pub fn level).
    for rel, info in index.items():
        if not info.get("present"):
            continue
        pkg_pubs = [sym for sym, meta in sym_table.items() if meta["pkg"] == rel and meta["is_pub"]]
        info["bfs_total_pub"] = len(pkg_pubs)
        info["bfs_reachable"] = sum(1 for sym in pkg_pubs if sym in reachable)

    # Build per-file reachability summary.
    file_stats = {}
    for sym, meta in sym_table.items():
        if not meta["is_pub"]:
            continue
        f_rel = meta["file"]
        st = file_stats.setdefault(f_rel, {"total_pub": 0, "reachable_pub": 0, "unreachable_fns": []})
        st["total_pub"] += 1
        if sym in reachable:
            st["reachable_pub"] += 1
        else:
            st["unreachable_fns"].append(sym[1])

    orphan_files = sorted(
        (f_rel, st["total_pub"])
        for f_rel, st in file_stats.items()
        if st["total_pub"] > 0 and st["reachable_pub"] == 0
    )
    return {
        "roots": [f"{ns}.{fn} ({sym_table[(ns, fn)]['file']})" for ns, fn in roots],
        "total_syms": len(sym_table),
        "reachable_syms": len(reachable),
        "total_pub": sum(1 for m in sym_table.values() if m["is_pub"]),
        "reachable_pub": sum(1 for s, m in sym_table.items() if m["is_pub"] and s in reachable),
        "file_stats": file_stats,
        "orphan_files": orphan_files,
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
    bfs_report = build_symbol_bfs_reachability(index)
    return members, index, bfs_report


def _strip_comments(text):
    """Remove // and /* */ comments while preserving string literals intact."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        if c == '"':
            out.append(c)
            i += 1
            while i < n:
                ch = text[i]
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                i += 1
                if ch == '"':
                    break
            continue
        out.append(c)
        i += 1
    return "".join(out)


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
        ok = re.search(arg, _strip_comments(info["prod"]), re.I | re.M) is not None
    elif kind == "tests_min":
        ok = info["tests"] >= arg
    elif kind == "external_refs_min":
        ok = info["external_refs"] >= arg
    elif kind == "ffi_used_min":
        used = [s for s in info["ffi_symbols"] if s in info["extern_bound"]]
        ok = len(used) >= arg
    elif kind == "ffi_all_bound":
        total = len(info["ffi_symbols"])
        used = [s for s in info["ffi_symbols"] if s in info["extern_bound"]]
        ok = (total > 0 and len(used) == total) if arg else True
        if not ok and total > 0:
            note = f"{total - len(used)}/{total} Win32 FFI symbols unbound in src (ffi_used={len(used)}/{total})"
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
    parser.add_argument("--require-complete", action="store_true", help="Alias for --strict-parity: exit 1 if any gap or orphan production file remains")
    parser.add_argument("--purity-only", action="store_true", help="Check purity only and exit 0 when purity passes even if parity gaps remain")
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

    members, index, bfs_report = build_index()
    print(f"\n=== 2. BLOOD WORKSPACE ===\nMembers in daili-blood/workspace.blood: {len(members)}")
    missing_members = [m for m in members if not index.get(m, {}).get("present")]
    if missing_members:
        print("  MISSING member dirs: " + ", ".join(missing_members))
    else:
        print("  all declared members have a package.blood on disk")
    untracked = [r for r, i in index.items() if i.get("present") and not i.get("in_workspace")]
    if untracked:
        print("  packages on disk not listed in workspace.blood: " + ", ".join(untracked))

    incomplete_items = []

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
                f"xcallers={info.get('external_refs', 0)} "
                f"bfs_reachable={info.get('bfs_reachable', 0)}/{info.get('bfs_total_pub', 0)}"
            )
            if info.get("present") and info.get("win_libs"):
                used = sum(1 for s in info["ffi_symbols"] if s in info["extern_bound"])
                facts += f" ffi_used={used}/{len(info['ffi_symbols'])}"
            print(f"  [{status:10s}] {label:34s} -> {rel:22s} ({facts})")
            for p in problems:
                print(f"               GAP: {p}")
            if problems:
                gap_entries += 1
                incomplete_items.append({"target": label, "pkg": rel, "gaps": problems})
        return total, gap_entries

    total_c, gaps_c = report_group(
        "3. UPSTREAM CRATE PARITY (verified from disk; status is heuristic)",
        [(crate, rel, probes) for crate, rel, probes in UPSTREAM_CRATES],
    )
    total_d, gaps_d = report_group(
        "4. SRC-TAURI DOMAIN PARITY (verified from disk; upstream LOC figures are historical)",
        [(str(domain), rel, probes) for domain, _uf, _ul, rel, probes in SRC_TAURI_DOMAINS],
    )

    print("\n=== 5. SYMBOL-LEVEL BFS REACHABILITY (from production main()) ===")
    print("  entry roots: " + ", ".join(bfs_report["roots"]))
    print(
        f"  reachable pub fn: {bfs_report['reachable_pub']}/{bfs_report['total_pub']} "
        f"(all fn: {bfs_report['reachable_syms']}/{bfs_report['total_syms']})"
    )
    print(f"  orphan production files ({len(bfs_report['orphan_files'])}/{len(bfs_report['file_stats'])} files with 0 reachable pub fn):")
    for f_rel, total_p in bfs_report["orphan_files"]:
        print(f"    - {f_rel} (bfs_reachable=0/{total_p})")

    is_incomplete = bool(gaps_c > 0 or gaps_d > 0 or missing_members or bfs_report["orphan_files"])
    gate_state = "INCOMPLETE" if is_incomplete else "COMPLETE"
    print(
        f"\nSUMMARY: purity={'PASS' if not violations else 'FAIL'}, "
        f"GATE={gate_state}, "
        f"workspace_members={len(members)}, "
        f"crates_with_gaps={gaps_c}/{total_c}, domains_with_gaps={gaps_d}/{total_d}, "
        f"bfs_reachable={bfs_report['reachable_pub']}/{bfs_report['total_pub']}, "
        f"orphan_files={len(bfs_report['orphan_files'])}"
    )
    if is_incomplete:
        print(f"INCOMPLETE: {len(incomplete_items)} crate/domain entries with gaps, {len(bfs_report['orphan_files'])} orphan production files (use --strict-parity / --require-complete to fail CI)")
    print("NOTE: parity status and gaps are heuristic and recomputed from disk on every run.")

    if violations:
        return 1
    if args.purity_only:
        return 0
    if (args.strict_parity or args.require_complete) and is_incomplete:
        print("FAIL (--strict-parity/--require-complete): runtime parity gaps or orphan production files still remain (see GAP / orphan lines above)")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
