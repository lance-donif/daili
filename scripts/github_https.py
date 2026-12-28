#!/usr/bin/env python3
"""Minimal GitHub REST client for the `daili` repository sync workflow.

Standard library only (urllib).  Reads are always allowed (public API, or
authenticated when GITHUB_TOKEN is set).  Writes are dry-run by default and
require an explicit `--apply` plus `GITHUB_TOKEN` in the environment.

Safety properties:
  * Never hardcodes a token and never prints the token value.
  * Never calls Actions, Releases, Packages or any endpoint outside
    https://api.github.com/repos/<owner>/<name>/...
  * Refuses path segments that would address workflows / actions / releases.
  * Only commits to the branch you pass; never force-updates or deletes refs.

Usage:
  python scripts/github_https.py --help
  python scripts/github_https.py repo   --repo lance-donif/daili
  python scripts/github_https.py branch --repo lance-donif/daili --branch main
  python scripts/github_https.py commit --repo lance-donif/daili --ref main
  python scripts/github_https.py tree   --repo lance-donif/daili --ref main [--recursive]
  python scripts/github_https.py file   --repo lance-donif/daili --path README.md --ref main [--out FILE]
  python scripts/github_https.py create-branch --repo lance-donif/daili --branch feat/x --from main
  python scripts/github_https.py put-file --repo lance-donif/daili --path docs/a.md --file a.md \
      --branch feat/x --message "docs: add a.md" [--apply]
"""

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API_ROOT = "https://api.github.com"
USER_AGENT = "daili-github-https/1.0"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FORBIDDEN_SEGMENTS = {"actions", "releases", "workflows", "packages", "hooks", "keys"}


class ApiError(Exception):
    pass


def validate_repo(repo: str) -> str:
    if not REPO_RE.match(repo or ""):
        raise ApiError("invalid --repo (expected owner/name)")
    if any(part in {"..", "."} for part in repo.split("/")):
        raise ApiError("invalid --repo")
    return repo


def validate_repo_path(path: str) -> str:
    if not path or path.startswith("/") or "\\" in path:
        raise ApiError("invalid --path (must be a relative POSIX path)")
    parts = path.split("/")
    if any(p in {"", ".", ".."} for p in parts):
        raise ApiError("invalid --path (empty or dot segment)")
    lowered = {p.lower() for p in parts}
    if lowered & FORBIDDEN_SEGMENTS:
        raise ApiError("refusing to touch actions/workflows/releases/packages paths")
    return path


def token_from_env():
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    return tok or None


def request(method: str, url: str, payload=None, token=None, timeout: int = 30):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass
        raise ApiError(f"HTTP {exc.code} {method} {redact(url)}: {detail}")
    except urllib.error.URLError as exc:
        raise ApiError(f"network error {method} {redact(url)}: {exc.reason}")
    parsed = None
    if body:
        try:
            parsed = json.loads(body.decode("utf-8"))
        except ValueError:
            parsed = body.decode("utf-8", "replace")
    return status, parsed


def redact(url: str) -> str:
    # URLs never carry credentials; this keeps query strings out of logs.
    return url.split("?", 1)[0]


def repo_url(repo: str, suffix: str = "") -> str:
    return f"{API_ROOT}/repos/{validate_repo(repo)}{suffix}"


def ref_url(repo: str, ref: str) -> str:
    return repo_url(repo, "/commits/" + urllib.parse.quote(ref, safe=""))


# ---------------------------------------------------------------------------
# Read commands


def cmd_repo(args):
    _, data = request("GET", repo_url(args.repo), token=token_from_env())
    print(json.dumps({
        "full_name": data.get("full_name"),
        "default_branch": data.get("default_branch"),
        "private": data.get("private"),
        "html_url": data.get("html_url"),
        "pushed_at": data.get("pushed_at"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_branch(args):
    _, data = request(
        "GET",
        repo_url(args.repo, "/branches/" + urllib.parse.quote(args.branch, safe="")),
        token=token_from_env(),
    )
    commit = data.get("commit") or {}
    print(json.dumps({
        "name": data.get("name"),
        "sha": commit.get("sha"),
        "protected": data.get("protected"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_commit(args):
    _, data = request("GET", ref_url(args.repo, args.ref), token=token_from_env())
    commit = data.get("commit") or {}
    meta = commit.get("commit") or {}
    print(json.dumps({
        "sha": data.get("sha"),
        "date": (meta.get("committer") or {}).get("date"),
        "message": (meta.get("message") or "").splitlines()[0] if meta.get("message") else "",
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_tree(args):
    ref = args.ref
    if args.path:
        _, data = request("GET", repo_url(args.repo, "/contents/" + args.path), token=token_from_env())
        if isinstance(data, list):
            for item in data:
                print(f"{item.get('type', '?'):4s} {item.get('size', 0):8d} {item.get('path')}")
        else:
            print(f"{data.get('type', '?'):4s} {data.get('size', 0):8d} {data.get('path')}")
        return 0
    # Resolve ref -> tree sha, then list the tree.
    _, data = request("GET", ref_url(args.repo, ref), token=token_from_env())
    commit = data.get("commit") or {}
    tree_sha = (commit.get("tree") or {}).get("sha")
    if not tree_sha:
        raise ApiError("could not resolve tree sha for ref " + ref)
    suffix = f"/git/trees/{tree_sha}" + ("?recursive=1" if args.recursive else "")
    _, tree = request("GET", repo_url(args.repo, suffix), token=token_from_env())
    for item in tree.get("tree", []):
        print(f"{item.get('type', '?'):4s} {item.get('size', 0):8d} {item.get('path')}")
    if tree.get("truncated"):
        print("WARNING: tree response truncated by GitHub", file=sys.stderr)
    return 0


def cmd_file(args):
    validate_repo_path(args.path)
    suffix = "/contents/" + args.path
    if args.ref:
        suffix += "?ref=" + urllib.parse.quote(args.ref, safe="")
    _, data = request("GET", repo_url(args.repo, suffix), token=token_from_env())
    if isinstance(data, list):
        raise ApiError("--path points to a directory, use `tree` instead")
    encoding = data.get("encoding")
    content = data.get("content", "")
    if encoding == "base64":
        raw = base64.b64decode(content)
    else:
        raw = content.encode("utf-8")
    if args.out:
        with open(args.out, "wb") as fh:
            fh.write(raw)
        print(f"wrote {len(raw)} bytes to {args.out} (sha={data.get('sha')})")
    else:
        sys.stdout.buffer.write(raw)
        if not raw.endswith(b"\n"):
            sys.stdout.buffer.write(b"\n")
    return 0


# ---------------------------------------------------------------------------
# Write commands (dry-run unless --apply)


def require_apply_token(args, action: str):
    token = token_from_env()
    if not args.apply:
        print(f"[dry-run] would {action}")
        print(f"[dry-run] GITHUB_TOKEN present: {'yes' if token else 'no'}")
        print("[dry-run] no request sent; pass --apply (and set GITHUB_TOKEN) to perform it")
        return None
    if not token:
        raise ApiError("--apply requires the GITHUB_TOKEN environment variable")
    return token


def cmd_create_branch(args):
    validate_repo_path(args.branch)
    token = require_apply_token(args, f"create branch '{args.branch}' from '{args.from_ref}'")
    if token is None:
        return 0
    _, base = request("GET", ref_url(args.repo, args.from_ref), token=token)
    sha = base.get("sha")
    if not sha:
        raise ApiError("could not resolve base ref sha")
    payload = {"ref": "refs/heads/" + args.branch, "sha": sha}
    _, data = request("POST", repo_url(args.repo, "/git/refs"), payload=payload, token=token)
    print(json.dumps({"ref": data.get("ref"), "sha": (data.get("object") or {}).get("sha")}, indent=2))
    return 0


def cmd_put_file(args):
    validate_repo_path(args.path)
    if args.branch in ("main", "master") and not args.allow_default_branch:
        raise ApiError("refusing to commit directly to the default branch; pass --allow-default-branch to override")
    if not os.path.isfile(args.file):
        raise ApiError("local file not found: " + args.file)
    with open(args.file, "rb") as fh:
        raw = fh.read()
    action = f"PUT {args.path} on branch '{args.branch}' ({len(raw)} bytes)"
    token = require_apply_token(args, action)
    if token is None:
        return 0
    if not args.message.strip():
        raise ApiError("--message is required with --apply")
    payload = {
        "message": args.message,
        "content": base64.b64encode(raw).decode("ascii"),
        "branch": args.branch,
    }
    # Include the existing sha when updating, as the contents API requires it.
    existing = None
    try:
        _, existing = request(
            "GET",
            repo_url(args.repo, "/contents/" + args.path + "?ref=" + urllib.parse.quote(args.branch, safe="")),
            token=token,
        )
    except ApiError:
        existing = None
    if isinstance(existing, dict) and existing.get("sha"):
        payload["sha"] = existing["sha"]
    _, data = request("PUT", repo_url(args.repo, "/contents/" + args.path), payload=payload, token=token)
    commit = data.get("commit") or {}
    print(json.dumps({
        "path": args.path,
        "branch": args.branch,
        "commit_sha": commit.get("sha"),
        "html_url": (commit.get("html_url") or ""),
    }, indent=2))
    return 0


# ---------------------------------------------------------------------------


def build_parser():
    p = argparse.ArgumentParser(
        prog="github_https.py",
        description="GitHub REST helper for the daili repo. Reads are live; writes are dry-run unless --apply and GITHUB_TOKEN are set.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_common(sp):
        sp.add_argument("--repo", required=True, help="owner/name, e.g. lance-donif/daili")

    sp = sub.add_parser("repo", help="show repository metadata")
    add_common(sp)
    sp.set_defaults(func=cmd_repo)

    sp = sub.add_parser("branch", help="show a branch head")
    add_common(sp)
    sp.add_argument("--branch", required=True)
    sp.set_defaults(func=cmd_branch)

    sp = sub.add_parser("commit", help="show a commit/ref summary")
    add_common(sp)
    sp.add_argument("--ref", required=True, help="branch, tag or commit SHA")
    sp.set_defaults(func=cmd_commit)

    sp = sub.add_parser("tree", help="list repository tree at a ref (or a subdirectory)")
    add_common(sp)
    sp.add_argument("--ref", default="main")
    sp.add_argument("--path", default="", help="optional directory path")
    sp.add_argument("--recursive", action="store_true")
    sp.set_defaults(func=cmd_tree)

    sp = sub.add_parser("file", help="fetch a file's raw bytes (or save with --out)")
    add_common(sp)
    sp.add_argument("--path", required=True)
    sp.add_argument("--ref", default="main")
    sp.add_argument("--out", default="")
    sp.set_defaults(func=cmd_file)

    sp = sub.add_parser("create-branch", help="create a branch from a ref (dry-run unless --apply)")
    add_common(sp)
    sp.add_argument("--branch", required=True)
    sp.add_argument("--from", dest="from_ref", required=True)
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_create_branch)

    sp = sub.add_parser("put-file", help="create/update one file on a branch (dry-run unless --apply)")
    add_common(sp)
    sp.add_argument("--path", required=True)
    sp.add_argument("--file", required=True, help="local file to upload")
    sp.add_argument("--branch", required=True)
    sp.add_argument("--message", default="")
    sp.add_argument("--apply", action="store_true")
    sp.add_argument("--allow-default-branch", action="store_true")
    sp.set_defaults(func=cmd_put_file)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ApiError as exc:
        print(f"github_https.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
