#!/usr/bin/env python3
"""Looks at a product's working directory before it goes into the shared QA
projects repo, and proposes what is shared and what stays on this machine.

Read-only: it never moves, writes or deletes anything. The wizard
(sharing-qa-projects, "Adding a project") shows the proposal group by group,
with the reason and the risk of choosing otherwise, and acts only on a yes.

Usage:
  scan_workdir.py scan <workDir> [--json] [--max-mb 5]
      What the folder is (plain folder, a product code repo, already in a
      repo) and every top-level item sorted into groups, each with a proposal,
      the reason and the risk of the other choice, sizes and file counts.
  scan_workdir.py gitignore <workDir> [--max-mb 5] [--local PATH ...] [--share PATH ...]
      Prints the proposed .gitignore for the project folder. --local keeps an
      extra path (relative to workDir) on this machine; --share shares the text
      files of a path the proposal kept local (never config/, secrets or media).

Policy (agreed for QA_Agent): Jira is the source of truth for evidence, so
videos, screenshots and data dumps never go to git; only text is shared
(project skill, notes, handoff.md, test cases, bug drafts, small scripts and
CSV, project.json). The .gitignore is an allowlist: everything is ignored
unless it is a text file in a shared place, so a new kind of file can't leak.

Stdlib only, works on macOS system Python 3.9. Secret checks reuse
skills/testing-api/scripts/scan_secrets.py; values are never printed.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCAN_SECRETS = REPO / "skills" / "testing-api" / "scripts" / "scan_secrets.py"

TEXT_EXT = {".md", ".txt", ".sql", ".py", ".js", ".ts", ".sh", ".html", ".yml", ".yaml"}
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".mp4", ".webm", ".mov", ".m4v", ".avi",
             ".pdf", ".zip", ".har", ".trace"}
DATA_EXT = {".json", ".log", ".xml", ".ndjson", ".raw", ".csv", ".tsv", ".xlsx"}
TOOL_DIRS = {".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".playwright-mcp", ".upload-tmp",
             "published-collection", "playwright-mcp"}
TOOL_TOP = {"worktrees", "allure-results", "allure-report", "test-results"}
PERSONAL_TOP = {".claude", ".mcp.json", ".DS_Store", ".idea", ".vscode"}
# Folders QA_Agent itself writes into; their text is shared as it is.
QA_TOP = {"skills", "qa-evidence", "api-runs", "notes", "scripts", "reports"}
ALWAYS_LOCAL = {"config"}
SHARED_FILES = {"project.json", ".gitignore"}

# Reason / risk texts, one per group. English: Claude explains them to the user
# in the user's language, with this folder's numbers.
GROUPS = {
    "shared": ("share",
               "Text QA_Agent writes for a ticket or the project (notes, handoff.md, test cases, bug drafts, "
               "scripts, the project skill). This is what lets a colleague's Claude continue where you stopped.",
               "Kept local: a colleague starts the ticket from scratch and the project skill differs per person."),
    "custom": ("share-text",
               "A folder QA_Agent doesn't create itself. Its text files (plans, checklists) look useful to "
               "others; any data or media in it stays local by the rules below.",
               "Kept local: the colleague doesn't see these plans. Shared whole: environment files or data "
               "inside it would go along."),
    "config": ("local",
               "Product config with passwords and tokens. project.json carries the shared, secret-free part.",
               "Shared: credentials reach everyone with access to the repo and stay in git history for good. "
               "Not offered."),
    "secrets": ("local",
                "The secret scan found what looks like a password or token (values not shown).",
                "Shared: the secret reaches everyone with access to the repo and stays in git history even "
                "after it's deleted. Remove the secret first if the file should be shared."),
    "collections": ("local",
                    "API collections and environment files (environments hold tokens). The published package (with the environments' tokens) "
                    "lives in 1Password; project.json names the vault and item, so a colleague downloads it.",
                    "Shared: tokens from the environments land in git history, and the git copy drifts from "
                    "the 1Password one."),
    "media": ("local",
              "Videos, screenshots, PDFs and archives. The ones that matter are attached to the Jira ticket, "
              "and Claude can download them from there.",
              "Shared: every clone downloads all of it, the repo grows with every run, and git keeps deleted "
              "files in its history for good."),
    "data": ("local",
             "API responses, run logs, network captures and DB output (*.txt in api-runs/ and qa-evidence/), and data exports. They may hold tokens or personal data; the "
             "conclusions are in the notes next to them, and the scripts that produced them are shared.",
             "Shared: possible personal data or tokens in the repo, and large diffs on every run."),
    "large": ("local",
              "Files over the size limit, mostly data dumps.",
              "Shared: GitHub and Bitbucket Cloud reject pushes with a file of 100 MB or more, Bitbucket "
              "Cloud's Free plan allows 1 GB for the whole workspace, every clone gets slower, and git "
              "history keeps them for good."),
    "code-repos": ("local",
                   "Product code repositories. They have their own remotes; project.json records where to "
                   "clone them from.",
                   "Shared: git would add them as broken submodule links, or duplicate the product code."),
    "skill-repo": ("absorb-with-history",
                   "The project skill has its own git history. Absorbing it keeps who added what.",
                   "Absorb without history: earlier entries lose their author and date. Keep separate: the "
                   "colleague doesn't get the project skill."),
    "tool-output": ("local",
                    "Generated by tools (virtualenvs, caches, worktrees, raw test results); rebuilt on demand.",
                    "Shared: thousands of files nobody reads, and platform-specific binaries."),
    "personal": ("local",
                 "Personal Claude Code and editor settings for this machine.",
                 "Shared: your local permissions and MCP setup overwrite a colleague's."),
    "empty": ("local", "Empty files.", "None worth sharing."),
}


def load_scanner():
    try:
        spec = importlib.util.spec_from_file_location("scan_secrets", SCAN_SECRETS)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except (OSError, ImportError, AttributeError):
        return None


SCANNER = load_scanner()


def has_secret(path):
    if SCANNER is None or path.suffix.lower() not in (TEXT_EXT | {".json", ".env", ".yml", ".yaml", ""}):
        return False
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            return False
        findings = []
        SCANNER.scan_file(path.name, path.read_bytes(), findings)
        return bool(findings)
    except (OSError, ValueError):
        return False


def git(path, *args):
    try:
        r = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def folder_state(workdir):
    """What the folder is, for git: none, its own repo, inside another repo."""
    top = git(workdir, "rev-parse", "--show-toplevel")
    if not top:
        return {"kind": "plain", "detail": "not in a git repo"}
    top = Path(top).resolve()
    remote = git(top, "remote", "get-url", "origin")
    branch = git(top, "rev-parse", "--abbrev-ref", "HEAD")
    tracked = git(top, "ls-files") or ""
    code_like = any(Path(f).name in {"package.json", "pom.xml", "build.gradle", "go.mod", "Cargo.toml",
                                      "requirements.txt", "pyproject.toml", "Gemfile", "composer.json"}
                    for f in tracked.splitlines()[:5000])
    info = {"repoRoot": str(top), "remote": remote, "branch": branch}
    if top == workdir.resolve():
        info["kind"] = "product-code-repo" if code_like else "own-repo"
    else:
        info["kind"] = "inside-repo"
    return info


def classify_file(path, max_bytes):
    """Group of one file inside a shared or custom folder."""
    name = path.name
    ext = path.suffix.lower()
    try:
        size = path.stat().st_size
    except OSError:
        return "tool-output", 0
    if name == ".DS_Store":
        return "personal", size
    if ext == ".pyc":
        return "tool-output", size
    if size == 0:
        return "empty", size
    if name.endswith((".postman_environment.json", ".bru.env")) or name in {".env", "op.env"} \
            or "environments" in path.parts:
        return "collections", size
    if ext in MEDIA_EXT:
        return "media", size
    if ext == ".txt" and ("api-runs" in path.parts or "qa-evidence" in path.parts):
        return "data", size  # run logs, network captures, DB output: test IDs, personal data, tokens; the conclusions are in the notes
    if size > max_bytes:
        return "large", size
    if ext in DATA_EXT or name.endswith(".postman_collection.json"):
        return "data", size
    if ext in TEXT_EXT:
        return ("secrets" if has_secret(path) else "shared"), size
    return "data", size


def walk_files(root):
    for d, dirs, files in os.walk(root):
        dp = Path(d)
        keep = []
        for x in dirs:
            if x == ".git":
                continue
            if x in TOOL_DIRS:
                yield dp / x, "tool-dir"
                continue
            if (dp / x / ".git").exists():
                yield dp / x, "nested-repo"
                continue
            keep.append(x)
        dirs[:] = keep
        for f in files:
            yield dp / f, "file"


def dir_size(path):
    total = count = 0
    for d, dirs, files in os.walk(path):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            try:
                total += (Path(d) / f).stat().st_size
                count += 1
            except OSError:
                pass
    return total, count


def scan(workdir, max_mb):
    workdir = Path(workdir).expanduser()
    max_bytes = int(max_mb * 1024 * 1024)
    groups = {g: {"items": [], "bytes": 0, "files": 0} for g in GROUPS}

    def add(group, rel, size, files=1, extra=None):
        g = groups[group]
        item = {"path": rel, "bytes": size, "files": files}
        if extra:
            item.update(extra)
        g["items"].append(item)
        g["bytes"] += size
        g["files"] += files

    tools = {}
    for top in sorted(workdir.iterdir(), key=lambda p: p.name):
        rel = top.name
        if rel == ".git":
            continue
        if rel in SHARED_FILES:
            add("shared", rel, top.stat().st_size)
            continue
        if rel in PERSONAL_TOP:
            size, n = dir_size(top) if top.is_dir() else (top.stat().st_size, 1)
            add("personal", rel, size, n)
            continue
        if rel in ALWAYS_LOCAL:
            size, n = dir_size(top)
            add("config", rel, size, n)
            continue
        if top.is_dir() and (top / ".git").exists() and rel == "skills":
            add("skill-repo", rel + "/", *dir_size(top),
                extra={"remote": git(top, "remote", "get-url", "origin"),
                       "commits": git(top, "rev-list", "--count", "HEAD")})
            continue
        if top.is_dir() and (top / ".git").exists():
            add("code-repos", rel, 0, 0, {"remote": git(top, "remote", "get-url", "origin")})
            continue
        if top.is_dir() and (rel in TOOL_TOP or rel in TOOL_DIRS):
            size, n = dir_size(top)
            add("tool-output", rel, size, n)
            continue
        if top.is_dir() and rel in {"postman", "bruno", "insomnia", "collections"}:
            size, n = dir_size(top)
            add("collections", rel, size, n)
            continue
        if top.is_file():
            group, size = classify_file(top, max_bytes)
            add(group, rel, size)
            continue
        # A folder: QA_Agent's own, or one the user made (custom).
        custom = rel not in QA_TOP
        buckets = {}
        for path, kind in walk_files(top):
            r = str(path.relative_to(workdir))
            if kind == "tool-dir":
                # Summed per folder name (e.g. every run's published-collection/);
                # the .gitignore always excludes these names, wherever they are.
                size, n = dir_size(path)
                t = tools.setdefault(path.name, [0, 0, 0])
                t[0] += size
                t[1] += n
                t[2] += 1
            elif kind == "nested-repo":
                if rel == "skills":
                    add("skill-repo", r + "/", *dir_size(path),
                        extra={"remote": git(path, "remote", "get-url", "origin"),
                               "commits": git(path, "rev-list", "--count", "HEAD")})
                else:
                    add("code-repos", r + "/", 0, 0, {"remote": git(path, "remote", "get-url", "origin")})
            else:
                group, size = classify_file(path, max_bytes)
                if group == "shared" and custom:
                    group = "custom"
                if group in ("large", "secrets"):
                    add(group, r, size)  # listed one by one: the user may want to see each
                else:
                    b = buckets.setdefault(group, [0, 0])
                    b[0] += size
                    b[1] += 1
        for group, (size, n) in sorted(buckets.items()):
            # A summary of one kind of file under this folder; the .gitignore
            # handles it by file type, not by listing the folder.
            add(group, rel + "/", size, n, {"bucket": True})
    for name, (size, n, dirs) in sorted(tools.items()):
        add("tool-output", f"**/{name}/", size, n, {"bucket": True, "folders": dirs})

    result ={"workDir": str(workdir), "maxMb": max_mb, "state": folder_state(workdir), "groups": []}
    for name, (proposal, reason, risk) in GROUPS.items():
        g = groups[name]
        if not g["items"]:
            continue
        result["groups"].append({"group": name, "proposal": proposal, "reason": reason, "risk": risk,
                                 "bytes": g["bytes"], "files": g["files"], "items": g["items"]})
    return result


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def print_report(res):
    st = res["state"]
    print(f"Work dir: {res['workDir']}")
    print(f"Folder: {st['kind']}" + (f" (repo {st.get('repoRoot')}, remote {st.get('remote')}, "
                                     f"branch {st.get('branch')})" if st["kind"] != "plain" else ""))
    print(f"Size limit for shared files: {res['maxMb']} MB\n")
    for g in res["groups"]:
        print(f"[{g['group']}] proposal: {g['proposal']} — {human(g['bytes'])}, {g['files']} files")
        print(f"  why:  {g['reason']}")
        print(f"  risk: {g['risk']}")
        for it in g["items"][:40]:
            extra = ""
            if it.get("remote") is not None or "remote" in it:
                extra = f"  remote: {it.get('remote') or 'none'}"
            if it.get("commits"):
                extra += f", {it['commits']} commits"
            print(f"   - {it['path']}  {human(it['bytes'])}, {it['files']} files{extra}")
        if len(g["items"]) > 40:
            print(f"   ... and {len(g['items']) - 40} more (--json lists all)")
        print()


def ignore_path(workdir, rel):
    """A .gitignore line matching exactly this path (anchored, special characters escaped)."""
    esc = "".join("\\" + c if c in "*?[]!#\\" else c for c in rel)
    esc = esc.rstrip(" ") + ("\\ " if rel.endswith(" ") else "")
    return "/" + esc + ("/" if (workdir / rel).is_dir() else "")


def gitignore(res, local, share):
    """Allowlist .gitignore for the project folder (patterns relative to it)."""
    lines = [
        "# QA_Agent project folder: only text is shared; Jira holds the evidence.",
        "# Generated by sharing-qa-projects/scripts/scan_workdir.py. Allowlist: everything is",
        "# ignored unless it is a text file below; local-only paths come last and win.",
        "*",
        "!*/",
        "!/.gitignore",
        "!/project.json",
        "!/qa-evidence/*/owner",
    ] + [f"!*{ext}" for ext in sorted(TEXT_EXT)] + [
        "",
        "# Never shared",
        "/config/",
        "*.postman_environment.json",
        "**/environments/",
        ".env",
        "*.pyc",
        "/api-runs/**/*.txt",
        "/qa-evidence/**/*.txt",
        ".DS_Store",
    ] + [f"**/{d}/" for d in sorted(TOOL_DIRS)] + [""]
    keep_local = []
    share_set = {s.strip("/") for s in share}
    workdir = Path(res["workDir"])
    for g in res["groups"]:
        if g["group"] in ("shared", "custom", "config", "media", "data"):
            continue  # shared by type, or excluded by type (not in the allowlist) / the rules above
        for it in g["items"]:
            if it.get("bucket"):
                continue  # a summary; the type rules above already cover it
            p = it["path"].strip("/")
            if g["group"] == "skill-repo":
                continue  # absorbed or kept separate by the wizard, not by .gitignore
            if p in share_set and g["group"] == "tool-output":
                continue
            keep_local.append(p)
    keep_local += [p.strip("/") for p in local]
    keep_local = [ignore_path(workdir, p) for p in keep_local]
    lines.append("# Local only on this machine (from the folder scan)")
    seen = set()
    for p in keep_local:
        if p not in seen:
            seen.add(p)
            lines.append(p)
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("workdir")
    s.add_argument("--json", action="store_true")
    s.add_argument("--max-mb", type=float, default=5)
    g = sub.add_parser("gitignore")
    g.add_argument("workdir")
    g.add_argument("--max-mb", type=float, default=5)
    g.add_argument("--local", nargs="*", default=[])
    g.add_argument("--share", nargs="*", default=[])
    args = ap.parse_args()

    workdir = Path(args.workdir).expanduser()
    if not workdir.is_dir():
        print(f"not a folder: {workdir}", file=sys.stderr)
        return 2
    res = scan(workdir, args.max_mb)
    if args.cmd == "scan":
        if args.json:
            print(json.dumps(res, indent=1))
        else:
            print_report(res)
    else:
        sys.stdout.write(gitignore(res, args.local, args.share))
    return 0


if __name__ == "__main__":
    sys.exit(main())
