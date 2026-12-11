#!/usr/bin/env python3
"""The shared QA projects repo on this machine: one company repo, one branch
for the QA agent (e.g. `qa-agent`), one top-level folder per project
(takamol-ucp/, emtethal/, ...). Each folder is a product's working directory.

Settings: ~/.claude/environments/project-repo.json (or under $CLAUDE_CONFIG_DIR),
shape in environments.example/project-repo.example.json:
  remote     the repo's clone URL
  branch     the QA agent's branch
  path       where the checkout lives on this machine
  pull       auto | ask | notify | manual   how colleagues' changes arrive (auto suggested)
  pushWhen   task-end | next-day | manual   when Claude offers to push yours (always asks)
  ignoredProjects  folders the user said not to set up on this machine

Usage:
  project_repo.py show                         settings in effect (JSON)
  project_repo.py branches <remote>            branches on the remote and its default branch
  project_repo.py connect --remote URL --branch NAME --path DIR
                          [--create orphan|from-default] [--pull MODE] [--push-when WHEN]
      Clones the branch into DIR (or records an existing checkout of it) and
      writes the settings. With --create, the branch doesn't exist on the
      remote yet: `orphan` starts it empty (only QA projects on it, suggested),
      `from-default` starts it from the default branch's files. A new branch is
      created locally only; `publish-branch` pushes it after the user's yes.
  project_repo.py publish-branch               pushes a branch `connect --create` made, and sets its upstream
  project_repo.py set [--pull MODE] [--push-when WHEN] [--ignore FOLDER] [--unignore FOLDER]
  project_repo.py project-json <workDir>       the shared, secret-free project.json for a folder (preview)
  project_repo.py add <workDir> --gitignore FILE [--folder NAME] [--skills absorb|flat|separate]
                          [--commit-skill-changes] [--max-mb 5]
      Moves a project folder of this machine into the checkout (old path stays
      a link), repoints configs, ~/.claude links and additionalDirectories,
      writes .gitignore and project.json, commits (size and secret gate). No push.
  project_repo.py init <folder> [--update]      a product folder created inside the checkout: .gitignore,
                                               project.json (--update rewrites it from local configs), commit
  project_repo.py commit [FOLDER ...] [-m MSG]  commit through the same gate, no push
  project_repo.py join <folder> [--env ENV ...] a colleague's project: config/ from project.json with
                                               REPLACE_ME for personal fields, links, clone commands
  project_repo.py compare <folder> --local-workdir DIR [--json]
                                               the repo's project against the same product set up locally
  project_repo.py merge-local <folder> --local-workdir DIR
                                               after every difference is decided: move what the repo
                                               lacks into it, keep the rest in DIR-before-shared
  project_repo.py projects [--json]            project folders in the checkout and whether this machine has them configured
  project_repo.py status [--fetch] [--json]    branch, upstream, behind/ahead, uncommitted changes

Hosts: GitHub, Bitbucket Cloud and Bitbucket Server / Data Center, through
plain git only (no host API or CLI is needed). SSH and HTTPS URLs of the same
repo count as the same remote.

Never pushes without `publish-branch` and never force-pushes. Stdlib only,
works on macOS system Python 3.9.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
ENV_DIR = CLAUDE_DIR / "environments"
SETTINGS = ENV_DIR / "project-repo.json"
PULL_MODES = ("auto", "ask", "notify", "manual")
PUSH_WHEN = ("task-end", "next-day", "manual")
DEFAULTS = {"pull": "auto", "pushWhen": "task-end", "ignoredProjects": []}
META = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json", "qa-agent-migrations.json",
        "qa-agent-updates.json", "qa-agent-preferences.json", "project-repo.json"}
BRANCH_README = """# QA projects

The QA agent's branch: one folder per project, each a QA_Agent working
directory (project.json, the project skill, notes and the text state of every
ticket). Evidence (videos, screenshots, data) stays in Jira and on each
tester's machine; credentials never come here (config/ is gitignored).

Set up and kept in sync by QA_Agent's sharing-qa-projects skill.
"""


def git(cwd, *args, timeout=60, check=False):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r


def load_settings():
    try:
        data = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return None
    out = dict(DEFAULTS)
    out.update(data)
    return out


def save_settings(data):
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    keep = {k: data[k] for k in ("remote", "branch", "path", "pull", "pushWhen", "ignoredProjects") if k in data}
    keep["notes"] = ("The shared QA projects repo (sharing-qa-projects skill). pull: how colleagues' changes "
                     "arrive (auto / ask / notify / manual). pushWhen: when Claude offers to push your changes, "
                     "always asking first (task-end / next-day / manual).")
    SETTINGS.write_text(json.dumps(keep, indent=2) + "\n")


def checkout_path(settings):
    return Path(os.path.expanduser(settings["path"]))


def current_ssh_host(url):
    """Bitbucket Cloud moved SSH from bitbucket.org to ssh.bitbucket.org; the old host
    refuses connections. Rewrite the SSH forms of a bitbucket.org URL, leave the rest."""
    u = (url or "").strip()
    u = re.sub(r"^([\w.-]+@)bitbucket\.org:", r"\1ssh.bitbucket.org:", u)
    return re.sub(r"^ssh://([\w.-]+@)bitbucket\.org([:/])", r"ssh://\1ssh.bitbucket.org\2", u)


def use_current_host(url):
    new = current_ssh_host(url)
    if new != url:
        print(f"note: Bitbucket's SSH host is now ssh.bitbucket.org; using {new}", file=sys.stderr)
    return new


def remote_branches(remote):
    r = subprocess.run(["git", "ls-remote", "--symref", remote, "HEAD", "refs/heads/*"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise SystemExit(f"can't read {remote}: {r.stderr.strip()}\nhint: {ACCESS_HINT[host_kind(remote)]}")
    default, branches = None, []
    for line in r.stdout.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            default = line.split()[1].replace("refs/heads/", "")
        elif "\trefs/heads/" in line:
            branches.append(line.split("\trefs/heads/", 1)[1])
    return default, sorted(branches)


def remote_key(url):
    """host/path of a clone URL, the same for its SSH and HTTPS forms, on GitHub,
    Bitbucket Cloud and Bitbucket Server / Data Center:
      git@github.com:org/repo.git, https://github.com/org/repo
      git@bitbucket.org:ws/repo.git, git@ssh.bitbucket.org:ws/repo.git,
      https://user@bitbucket.org/ws/repo.git
      ssh://git@bitbucket.example.com:7999/proj/repo.git,
      https://bitbucket.example.com/scm/proj/repo.git
    """
    u = (url or "").strip().rstrip("/")
    u = u[:-4] if u.endswith(".git") else u
    m = re.match(r"^[a-z+]+://", u)
    if m:
        u = u[m.end():]
        hostpart, _, path = u.partition("/")
    else:  # scp-like: [user@]host:path
        hostpart, _, path = u.partition(":")
    host = hostpart.rsplit("@", 1)[-1].split(":", 1)[0].lower()
    if host == "ssh.bitbucket.org":
        host = "bitbucket.org"
    if path.startswith("scm/"):  # Bitbucket Server HTTPS
        path = path[4:]
    return f"{host}/{path.lower()}"


def same_remote(a, b):
    return remote_key(a) == remote_key(b)


def host_kind(url):
    """github, bitbucket-cloud, bitbucket-server or other (for hints only; all use plain git)."""
    key = remote_key(url)
    host = key.split("/", 1)[0]
    if host == "github.com" or host.endswith(".ghe.com"):
        return "github"
    if host == "bitbucket.org":
        return "bitbucket-cloud"
    if "bitbucket" in host or re.search(r"(^|/)scm/", url or "") or re.search(r":7999/", url or ""):
        return "bitbucket-server"
    return "other"


ACCESS_HINT = {
    "github": "check that your SSH key is added to your GitHub account (Settings > SSH and GPG keys), "
              "or for HTTPS sign in with a personal access token (e.g. `gh auth login`), and that you "
              "have access to the repo",
    "bitbucket-cloud": "check that your SSH key is added to Bitbucket (Personal settings > SSH keys), or for "
                       "HTTPS use your Atlassian account email with an API token, and that your workspace "
                       "gives you access to the repo",
    "bitbucket-server": "check that your SSH key is added to your Bitbucket profile (SSH keys), or for HTTPS "
                        "an HTTP access token, and that the project gives you access; SSH often uses port 7999",
    "other": "check your SSH key or HTTPS credentials for this host and your access to the repo",
}
PUSH_HINT = {
    "github": "a branch ruleset or protection may block pushes to this branch; ask a repo admin",
    "bitbucket-cloud": "branch restrictions (Repository settings > Branch restrictions) may block this branch; "
                       "ask a repo admin. Pushes with a file of 100 MB or more are rejected",
    "bitbucket-server": "branch permissions may block this branch; ask a project admin",
    "other": "the server may restrict pushes to this branch; ask a repo admin",
}


def cmd_connect(args):
    args.remote = use_current_host(args.remote)
    path = Path(os.path.expanduser(args.path))
    default, branches = remote_branches(args.remote)
    exists_remote = args.branch in branches
    if path.exists() and any(path.iterdir()):
        top = git(path, "rev-parse", "--show-toplevel")
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != path.resolve():
            raise SystemExit(f"{path} exists, isn't empty and isn't a git checkout; choose another folder")
        url = git(path, "remote", "get-url", "origin").stdout.strip()
        if not same_remote(url, args.remote):
            raise SystemExit(f"{path} is a checkout of {url}, not {args.remote}")
        current = git(path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if current != args.branch:
            raise SystemExit(f"{path} is on branch {current}, not {args.branch}; switch it first")
        print(f"recorded: existing checkout {path} ({args.branch})")
    elif exists_remote:
        path.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", "clone", "--branch", args.branch, args.remote, str(path)],
                           capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise SystemExit(f"clone failed: {r.stderr.strip()}")
        print(f"cloned: {args.remote} ({args.branch}) -> {path}")
    elif not args.create:
        raise SystemExit(f"branch {args.branch} doesn't exist on the remote; pass --create orphan|from-default "
                         f"(existing: {', '.join(branches) or 'none'}; default: {default or 'none'})")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", "clone", args.remote, str(path)], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise SystemExit(f"clone failed: {r.stderr.strip()}")
        if args.create == "orphan" or not default:
            git(path, "switch", "--orphan", args.branch, check=True)
            (path / "README.md").write_text(BRANCH_README)
            git(path, "add", "README.md", check=True)
            git(path, "commit", "-m", f"Start {args.branch}: shared QA projects", check=True)
            print(f"created: empty branch {args.branch} in {path} (local only; publish-branch pushes it)")
        else:
            git(path, "switch", "-c", args.branch, check=True)
            print(f"created: branch {args.branch} from {default} in {path} (local only; publish-branch pushes it)")
    settings = load_settings() or dict(DEFAULTS)
    settings.update({"remote": args.remote, "branch": args.branch, "path": args.path})
    if args.pull:
        settings["pull"] = args.pull
    if args.push_when:
        settings["pushWhen"] = args.push_when
    save_settings(settings)
    print(f"wrote: {SETTINGS}")
    return 0


def require_settings():
    s = load_settings()
    if not s or not s.get("remote") or not s.get("path"):
        raise SystemExit(f"no shared QA projects repo on this machine ({SETTINGS} missing); run connect first")
    return s


def cmd_publish_branch(_args):
    s = require_settings()
    path = checkout_path(s)
    if git(path, "rev-parse", "--abbrev-ref", "@{u}").returncode == 0:
        print(f"ok: {s['branch']} already tracks its remote branch")
        return 0
    r = git(path, "push", "--set-upstream", "origin", s["branch"], timeout=120)
    if r.returncode != 0:
        raise SystemExit(f"push failed: {r.stderr.strip()}\nhint: {PUSH_HINT[host_kind(s['remote'])]}")
    print(f"pushed: {s['branch']} to origin, upstream set")
    return 0


def cmd_set(args):
    s = load_settings() or dict(DEFAULTS)
    if args.pull:
        s["pull"] = args.pull
    if args.push_when:
        s["pushWhen"] = args.push_when
    ignored = set(s.get("ignoredProjects") or [])
    ignored |= set(args.ignore or [])
    ignored -= set(args.unignore or [])
    s["ignoredProjects"] = sorted(ignored)
    save_settings(s)
    print(json.dumps(load_settings(), indent=2))
    return 0


def local_products():
    """Product configs on this machine: [{product, prefixes, workDir}]."""
    out = []
    for f in ENV_DIR.glob("*.json"):
        if f.name in META:
            continue
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("workDir"):
            continue
        out.append({"product": (data.get("product") or "").lower(),
                    "prefixes": {p.upper() for p in data.get("ticketPrefixes") or []},
                    "workDir": Path(os.path.expanduser(data["workDir"])).resolve()})
    return out


def match_local(folder, products, local):
    """configured (this folder is the workDir), elsewhere (the same product or a
    ticket prefix is set up in another folder: join means merging, see SKILL.md),
    or none."""
    if any(l["workDir"] == folder.resolve() for l in local):
        return "configured", None
    names = {(p.get("product") or "").lower() for p in products} - {""}
    prefixes = {x.upper() for p in products for x in p.get("ticketPrefixes") or []}
    for l in local:
        if l["product"] in names or l["prefixes"] & prefixes:
            return "elsewhere", str(l["workDir"])
    return "none", None


def list_projects(s):
    path = checkout_path(s)
    local = local_products()
    ignored = set(s.get("ignoredProjects") or [])
    out = []
    if not path.is_dir():
        return out
    for d in sorted(p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")):
        pj = d / "project.json"
        if not pj.exists():
            continue
        try:
            data = json.loads(pj.read_text())
        except (OSError, ValueError):
            data = {}
        last = git(path, "log", "-1", "--format=%an|%as", "--", d.name).stdout.strip().split("|")
        products = data.get("products", [])
        state, local_dir = match_local(d, products, local)
        out.append({"folder": d.name, "products": [p.get("product") for p in products],
                    "configured": state == "configured", "localWorkDir": local_dir,
                    "ignored": d.name in ignored,
                    "lastChangeBy": last[0] if last and last[0] else None,
                    "lastChangeOn": last[1] if len(last) > 1 else None})
    return out


def cmd_projects(args):
    s = require_settings()
    projects = list_projects(s)
    if args.json:
        print(json.dumps(projects, indent=1))
        return 0
    if not projects:
        print(f"no project folders with project.json in {checkout_path(s)} yet")
    for p in projects:
        if p["configured"]:
            state = "configured here"
        elif p["localWorkDir"]:
            state = f"ALSO set up locally in {p['localWorkDir']} (join = merge)"
        else:
            state = "ignored" if p["ignored"] else "NOT configured here"
        who = f", last change {p['lastChangeBy']} {p['lastChangeOn']}" if p["lastChangeBy"] else ""
        print(f"{p['folder']}: {', '.join(filter(None, p['products'])) or '?'} — {state}{who}")
    return 0


def repo_status(s, fetch):
    path = checkout_path(s)
    st = {"path": str(path), "branch": None, "upstream": None, "behind": None, "ahead": None,
          "uncommitted": [], "fetched": False}
    if git(path, "rev-parse", "--git-dir").returncode != 0:
        st["error"] = "not a git checkout"
        return st
    st["branch"] = git(path, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    up = git(path, "rev-parse", "--abbrev-ref", "@{u}")
    if up.returncode == 0:
        st["upstream"] = up.stdout.strip()
        if fetch:
            try:
                st["fetched"] = git(path, "fetch", "--quiet", "origin", timeout=15).returncode == 0
            except subprocess.TimeoutExpired:
                st["fetched"] = False
        counts = git(path, "rev-list", "--left-right", "--count", "HEAD...@{u}").stdout.split()
        if len(counts) == 2:
            st["ahead"], st["behind"] = int(counts[0]), int(counts[1])
    st["uncommitted"] = [l[3:] for l in git(path, "status", "--porcelain").stdout.splitlines()]
    return st


def cmd_status(args):
    s = require_settings()
    st = repo_status(s, args.fetch)
    if args.json:
        print(json.dumps(st, indent=1))
        return 0
    if st.get("error"):
        print(f"{st['path']}: {st['error']}")
        return 1
    print(f"{st['path']} on {st['branch']}" + (f", tracking {st['upstream']}" if st["upstream"] else ", no upstream"))
    if st["upstream"]:
        print(f"behind {st['behind']}, ahead {st['ahead']}" + ("" if st["fetched"] or not args.fetch
                                                               else " (fetch failed; last known)"))
    print(f"uncommitted: {len(st['uncommitted'])} path(s)")
    return 0


# --- project.json: the shared, secret-free part of a project's product configs ---

# Keys never shared: credentials (matched by name, anywhere in the config) and
# this machine's own paths. `login.method`, `role` and every `notes` stay.
SECRET_KEY = re.compile(r"pass(word)?$|token|secret|api_?key|^key$|username|email|nationalids?|otp|cookie",
                        re.I)
LOCAL_KEYS = {"workDir", "legacyFileKeywords"}
WORKDIR_TOKEN = "{workDir}"


def home_form(path):
    """~/... for a path under the home folder (how configs write paths), else absolute."""
    p = str(Path(os.path.expanduser(str(path))).resolve())
    home = str(Path.home().resolve())
    return "~" + p[len(home):] if p == home or p.startswith(home + os.sep) else p


def under(path_str, root):
    """Relative path of path_str inside root, or None."""
    try:
        p = Path(os.path.expanduser(path_str)).resolve()
        return p.relative_to(Path(os.path.expanduser(str(root))).resolve())
    except (ValueError, OSError):
        return None


def strip_config(obj, workdir, personal=None, at=""):
    """A product config without credentials and with paths inside workDir as
    {workDir}/rel; paths outside it are this machine's only and are dropped.
    The dotted paths of what was dropped (names only, never values) go into
    `personal`, so a colleague joining is asked for exactly those."""
    personal = [] if personal is None else personal
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            here = f"{at}.{k}" if at else k
            if k in LOCAL_KEYS:
                continue
            if SECRET_KEY.search(k) and not isinstance(v, dict):
                personal.append(here)
                continue
            s = strip_config(v, workdir, personal, here)
            if s is not None and s != {}:
                out[k] = s
        return out
    if isinstance(obj, list):
        return [x for x in (strip_config(v, workdir, personal, f"{at}[]") for v in obj) if x is not None]
    if isinstance(obj, str) and obj.startswith(("/", "~")):
        rel = under(obj, workdir)
        if rel is None:
            personal.append(at)
            return None
        return WORKDIR_TOKEN if str(rel) == "." else f"{WORKDIR_TOKEN}/{rel}"
    return obj


def configs_of(workdir):
    """Product config files on this machine whose workDir is this folder: [(file, data)]."""
    root = Path(os.path.expanduser(str(workdir))).resolve()
    out = []
    for f in sorted(ENV_DIR.glob("*.json")):
        if f.name in META:
            continue
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("workDir") and \
                Path(os.path.expanduser(data["workDir"])).resolve() == root:
            out.append((f, data))
    return out


SKIP_FOR_REPOS = {"skills", "qa-evidence", "api-runs", "config", "worktrees", "node_modules", ".claude"}


def code_repos(workdir):
    """Code repos inside the folder (top level and one level down): {relative path: remote URL}."""
    root = Path(os.path.expanduser(str(workdir)))
    found = {}
    for d in sorted(root.iterdir()):
        if d.name in SKIP_FOR_REPOS:
            continue  # worktrees are QA_Agent's own checkouts of the repos below
        cands = [d] + (sorted(x for x in d.iterdir() if x.is_dir()) if d.is_dir() and not (d / ".git").exists()
                       and d.name not in SKIP_FOR_REPOS else [])
        for c in cands:
            if c.is_dir() and (c / ".git").exists():
                url = git(c, "remote", "get-url", "origin").stdout.strip()
                if url:
                    found[str(c.relative_to(root))] = current_ssh_host(url)
    return found


def build_project_json(workdir):
    products = {}
    for f, data in configs_of(workdir):
        name = data.get("product") or f.stem
        p = products.setdefault(name, {"product": name, "ticketPrefixes": [], "environments": {}})
        for x in data.get("ticketPrefixes") or []:
            if x not in p["ticketPrefixes"]:
                p["ticketPrefixes"].append(x)
        env = data.get("environment") or f.stem.split("-", 1)[-1]
        personal = []
        shared = strip_config({k: v for k, v in data.items()
                               if k not in ("product", "ticketPrefixes", "environment")}, workdir, personal)
        if personal:
            shared["personalFields"] = personal
        p["environments"][env] = shared
    return {
        "products": list(products.values()),
        "codeRepos": code_repos(workdir),
        "notes": ("Shared, secret-free product config of this project folder (sharing-qa-projects). "
                  "{workDir} is the folder on each machine. Credentials and personal paths stay in each "
                  "tester's local config/; project facts here are the team's."),
    }


def cmd_project_json(args):
    print(json.dumps(build_project_json(args.workdir), indent=2, ensure_ascii=False))
    return 0


# --- add: move a project folder of this machine into the checkout ---

def relink_paths(old, new):
    """After a move: point configs, ~/.claude/environments, ~/.claude/skills and
    additionalDirectories at the new folder. Returns what changed."""
    # Not resolved: the old path is a link to the new folder by now.
    old_r = Path(os.path.abspath(os.path.expanduser(str(old))))
    new_r = Path(new).resolve()
    home = str(Path.home())
    old_home = "~" + str(old_r)[len(home):] if str(old_r).startswith(home + os.sep) else str(old_r)
    forms = {str(old_r): str(new_r), old_home: home_form(new_r)}  # old_home not via home_form: it resolves the link
    changed = []

    def fix(s):
        for a, b in forms.items():
            if s == a or s.startswith(a + "/"):
                return b + s[len(a):]
        return s

    def fix_obj(o):
        if isinstance(o, dict):
            return {k: fix_obj(v) for k, v in o.items()}
        if isinstance(o, list):
            return [fix_obj(v) for v in o]
        return fix(o) if isinstance(o, str) else o

    # Config files in the moved folder (ENV_DIR links to them).
    for f in sorted((new_r / "config").glob("*.json")):
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        fixed = fix_obj(data)
        if fixed != data:
            f.write_text(json.dumps(fixed, indent=2, ensure_ascii=False) + "\n")
            changed.append(f"config: {f.name}")
    # Symlinks into the old folder.
    for d in (ENV_DIR, CLAUDE_DIR / "skills"):
        if not d.is_dir():
            continue
        for link in sorted(d.iterdir()):
            if not link.is_symlink():
                continue
            target = os.readlink(link)
            new_target = fix(target)
            if new_target != target:
                link.unlink()
                link.symlink_to(new_target)
                changed.append(f"link: {link} -> {new_target}")
    # Claude Code's permissions.additionalDirectories.
    settings = CLAUDE_DIR / "settings.json"
    try:
        data = json.loads(settings.read_text())
    except (OSError, ValueError):
        data = None
    dirs = (data or {}).get("permissions", {}).get("additionalDirectories")
    if isinstance(dirs, list):
        fixed = [fix(x) if isinstance(x, str) else x for x in dirs]
        if fixed != dirs:
            data["permissions"]["additionalDirectories"] = fixed
            tmp = settings.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            tmp.replace(settings)
            changed.append(f"settings: additionalDirectories in {settings}")
    return changed


def load_scan_workdir():
    import importlib.util
    spec = importlib.util.spec_from_file_location("scan_workdir", Path(__file__).with_name("scan_workdir.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def commit_gated(checkout, paths, message, max_mb=5):
    """Stage paths (the .gitignore decides what), refuse files over max_mb or
    flagged by the secret scan, then commit. Never pushes."""
    git(checkout, "add", "-A", "--", *paths, check=True)
    staged = [x for x in git(checkout, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z",
                             "--", *paths).stdout.split("\0") if x]
    scanner = load_scan_workdir()
    big = [x for x in staged if (checkout / x).is_file() and (checkout / x).stat().st_size > max_mb * 1024 * 1024]
    secret = [x for x in staged if (checkout / x).is_file() and scanner.has_secret(checkout / x)]
    if big or secret:
        git(checkout, "reset", "--quiet", "--", *paths)
        msg = ["stopped before the commit, nothing staged:"]
        if big:
            msg.append(f"  over {max_mb} MB (keep local: add to the project's .gitignore): " + ", ".join(big[:20]))
        if secret:
            msg.append("  looks like a password or token (values not shown; clean the file or keep it local): "
                       + ", ".join(secret[:20]))
        raise SystemExit("\n".join(msg))
    if git(checkout, "diff", "--cached", "--quiet").returncode == 0:
        print("nothing to commit")
        return 0
    git(checkout, "commit", "--quiet", "-m", message, check=True)
    size = sum((checkout / x).stat().st_size for x in staged if (checkout / x).is_file())
    print(f"committed: {len(staged)} files, {size / 1024 / 1024:.1f} MB ({message})")
    return len(staged)


def cmd_commit(args):
    s = require_settings()
    checkout = checkout_path(s)
    folders = args.folders or [p["folder"] for p in list_projects(s)]
    commit_gated(checkout, folders, args.message or f"QA notes: {', '.join(folders)}", args.max_mb)
    print("not pushed yet: sync_repo.py push, after the user's yes")
    return 0


def cmd_add(args):
    s = require_settings()
    checkout = checkout_path(s)
    src = Path(os.path.expanduser(args.workdir))
    if src.is_symlink() or not src.is_dir():
        raise SystemExit(f"{src} is not a folder (already moved? it's a link to {os.path.realpath(src)})"
                         if src.is_symlink() else f"{src} is not a folder")
    src = src.resolve()
    if under(str(src), checkout) is not None:
        raise SystemExit(f"{src} is already inside the checkout {checkout}")
    folder = args.folder or src.name
    if "/" in folder or folder.startswith("."):
        raise SystemExit(f"bad folder name {folder!r}: one plain name, e.g. {src.name}")
    target = checkout / folder
    if target.exists() or git(checkout, "cat-file", "-e", f"HEAD:{folder}").returncode == 0:
        raise SystemExit(f"{folder}/ already exists in the repo; choose another name (--folder)")
    up = git(checkout, "rev-parse", "--abbrev-ref", "@{u}")
    if up.returncode == 0:
        git(checkout, "fetch", "--quiet", "origin", timeout=30)
        if git(checkout, "cat-file", "-e", f"@{{u}}:{folder}").returncode == 0:
            raise SystemExit(f"a colleague already pushed {folder}/; pull first and join it instead "
                             f"(sharing-qa-projects, \"Joining a project you already have\")")
    if git(checkout, "diff", "--cached", "--quiet").returncode != 0:
        raise SystemExit(f"{checkout} has staged changes; commit or unstage them first")
    gitignore = Path(args.gitignore).read_text() if args.gitignore else None
    if gitignore is None:
        raise SystemExit("--gitignore FILE is required (scan_workdir.py gitignore output, after the user's yes)")
    skills = src / "skills"
    nested = (skills / ".git").exists()
    if nested and not args.skills:
        raise SystemExit("skills/ is its own git repo: pass --skills absorb|flat|separate (the user's choice)")
    if nested and args.skills == "absorb" and git(skills, "status", "--porcelain").stdout.strip():
        if not args.commit_skill_changes:
            raise SystemExit(f"{skills} has uncommitted changes:\n"
                             + git(skills, "status", "--short").stdout.rstrip()
                             + "\nAsk the user, then rerun with --commit-skill-changes (commits them there "
                               "first, so they come along with the history)")
        git(skills, "add", "-A", check=True)
        git(skills, "commit", "--quiet", "-m", "Changes before moving into the shared QA projects repo", check=True)
        print(f"committed: uncommitted changes in {skills} (its own repo, before absorbing)")

    project = build_project_json(src)
    if not project["products"]:
        raise SystemExit(f"no product config on this machine has workDir {home_form(src)}")
    if nested and args.skills == "absorb":
        git(checkout, "fetch", "--quiet", str(skills), "HEAD", check=True)
        skill_head = git(checkout, "rev-parse", "FETCH_HEAD", check=True).stdout.strip()

    # Move, then leave the old path as a link so anything pointing at it still works.
    import shutil
    shutil.move(str(src), str(target))
    src.symlink_to(target, target_is_directory=True)
    print(f"moved: {src} -> {target} (old path is now a link)")
    for line in relink_paths(src, target):
        print(f"updated: {line}")

    (target / ".gitignore").write_text(gitignore)
    if args.skills == "separate":
        with (target / ".gitignore").open("a") as fh:
            fh.write("/skills/\n")
    (target / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False) + "\n")
    if nested and args.skills in ("absorb", "flat"):
        keep = checkout / ".git" / "qa-agent-absorbed" / folder
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(target / "skills" / ".git"), str(keep))
        print(f"kept: the skill repo's old .git in {keep} (git ignores it)")
    if nested and args.skills == "absorb":
        git(checkout, "merge", "-s", "ours", "--no-commit", "--allow-unrelated-histories", skill_head, check=True)
        git(checkout, "read-tree", f"--prefix={folder}/skills/", skill_head, check=True)
        git(checkout, "commit", "--quiet", "-m", f"{folder}: project skill with its history", check=True)
        print(f"committed: {folder}/skills with its history")

    commit_gated(checkout, [folder], f"Add {folder}: shared QA project", args.max_mb)
    print("not pushed yet: sync_repo.py push, after the user's yes")
    return 0


# --- join: set up a colleague's project from its project.json ---

REPLACE = "REPLACE_ME"
WORK_SETTINGS = {"defaultEnvironment", "ticketEnvironment", "commentFormat", "jiraCommentFormat"}


def fill_workdir(obj, workdir_str):
    if isinstance(obj, dict):
        return {k: fill_workdir(v, workdir_str) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill_workdir(v, workdir_str) for v in obj]
    if isinstance(obj, str) and obj.startswith(WORKDIR_TOKEN):
        return workdir_str + obj[len(WORKDIR_TOKEN):]
    return obj


def set_dotted(obj, dotted, value):
    parts = dotted.split(".")
    for key in parts[:-1]:
        key = key.replace("[]", "")
        obj = obj.setdefault(key, {})
        if not isinstance(obj, dict):
            return
    last = parts[-1]
    if last.endswith("[]"):
        obj.setdefault(last[:-2], [value])
    else:
        obj.setdefault(last, value)


def read_project(checkout, folder):
    pj = checkout / folder / "project.json"
    try:
        return json.loads(pj.read_text())
    except (OSError, ValueError) as e:
        raise SystemExit(f"can't read {pj}: {e}")


def add_directory_permission(path_str):
    settings = CLAUDE_DIR / "settings.json"
    try:
        data = json.loads(settings.read_text()) if settings.exists() else {}
    except ValueError:
        return f"skipped: {settings} is not valid JSON; add {path_str} to additionalDirectories by hand"
    dirs = data.setdefault("permissions", {}).setdefault("additionalDirectories", [])
    if path_str in dirs or str(Path(os.path.expanduser(path_str))) in dirs:
        return None
    dirs.append(path_str)
    tmp = settings.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(settings)
    return f"settings: {path_str} added to additionalDirectories"


def cmd_join(args):
    s = require_settings()
    checkout = checkout_path(s)
    d = checkout / args.folder
    project = read_project(checkout, args.folder)
    wd = home_form(d)
    (d / "config").mkdir(exist_ok=True)
    todo, skills = [], set()
    for prod in project.get("products", []):
        for env, cfg in prod.get("environments", {}).items():
            if args.env and env not in args.env:
                continue
            f = d / "config" / f"{prod['product']}-{env}.json"
            link = ENV_DIR / f.name
            if f.exists():
                print(f"exists: {f.name} (kept as it is)")
            else:
                data = {"product": prod["product"], "environment": env, "workDir": wd,
                        "ticketPrefixes": prod.get("ticketPrefixes", [])}
                cfg = fill_workdir(dict(cfg), wd)
                personal = cfg.pop("personalFields", [])
                data.update(cfg)
                for field in personal:
                    set_dotted(data, field, REPLACE)
                f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
                print(f"wrote: {f}")
                todo += [f"{f.name}: {field}" for field in personal]
            if not link.exists() and not link.is_symlink():
                ENV_DIR.mkdir(parents=True, exist_ok=True)
                link.symlink_to(f)
                print(f"linked: {link}")
            elif link.is_symlink() and Path(os.path.realpath(link)) != f.resolve():
                print(f"CONFLICT: {link} points at {os.path.realpath(link)}, not {f} "
                      f"(the same product set up elsewhere: compare, see SKILL.md)")
            if isinstance(cfg.get("projectSkill"), str):
                skills.add(cfg["projectSkill"])
    for sk in sorted(skills):
        src = Path(os.path.expanduser(fill_workdir(sk, wd)))
        link = CLAUDE_DIR / "skills" / src.name
        if not src.is_dir():
            print(f"missing: project skill {src}")
        elif not link.exists() and not link.is_symlink():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(src)
            print(f"linked: {link} -> {src}")
        elif Path(os.path.realpath(link)) != src.resolve():
            print(f"CONFLICT: {link} points at {os.path.realpath(link)}, not {src}")
    msg = add_directory_permission(wd)
    if msg:
        print(f"updated: {msg}")
    for rel, url in sorted((project.get("codeRepos") or {}).items()):
        if not (d / rel / ".git").exists():
            print(f"clone: git clone {current_ssh_host(url)} {d / rel}")
    for prod in project.get("products", []):
        for env, cfg in prod.get("environments", {}).items():
            if args.env and env not in args.env:
                continue
            op_ = (cfg.get("api") or {}).get("publish", {}).get("onePassword")
            if op_:
                print(f"1password: {prod['product']}-{env}: vault {op_.get('vault')}, item {op_.get('item')}")
    for t in todo:
        print(f"ask: {t} = {REPLACE}")
    return 0


# --- compare: a project in the repo against the same product set up locally ---

def flatten(obj, at=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flatten(v, f"{at}.{k}" if at else k))
    else:
        out[at] = obj
    return out


SHAREABLE_EXT = {".md", ".txt", ".sql", ".py", ".js", ".ts", ".sh", ".html", ".yml", ".yaml"}  # scan_workdir TEXT_EXT


def files_of(root):
    root = Path(root)
    if not root.is_dir():
        return {}
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            if Path(f).suffix.lower() not in SHAREABLE_EXT:
                continue  # never shared (media, data, .DS_Store): nothing to merge
            p = Path(d) / f
            out[str(p.relative_to(root))] = p
    return out


def cmd_compare(args):
    s = require_settings()
    checkout = checkout_path(s)
    repo_dir = checkout / args.folder
    local_dir = Path(os.path.expanduser(args.local_workdir)).resolve()
    theirs = read_project(checkout, args.folder)
    mine = build_project_json(local_dir)
    diffs = []

    def per_env(pj):
        return {f"{p['product']}/{e}": dict(c, ticketPrefixes=p.get("ticketPrefixes"))
                for p in pj.get("products", []) for e, c in p.get("environments", {}).items()}

    a, b = per_env(theirs), per_env(mine)
    for key in sorted(set(a) | set(b)):
        if key not in b:
            diffs.append({"area": "config", "where": key, "field": None, "repo": "present", "local": "missing",
                          "kind": "project-fact"})
            continue
        if key not in a:
            diffs.append({"area": "config", "where": key, "field": None, "repo": "missing", "local": "present",
                          "kind": "project-fact"})
            continue
        fa, fb = flatten(a[key]), flatten(b[key])
        for field in sorted(set(fa) | set(fb)):
            if field.startswith("personalFields") or fa.get(field) == fb.get(field):
                continue
            leaf = field.rsplit(".", 1)[-1]
            diffs.append({"area": "config", "where": key, "field": field, "repo": fa.get(field),
                          "local": fb.get(field), "kind": "work-setting" if leaf in WORK_SETTINGS else "project-fact"})
    ra, rb = theirs.get("codeRepos") or {}, mine.get("codeRepos") or {}
    for rel in sorted(set(ra) | set(rb)):
        if ra.get(rel) != rb.get(rel) and ra.get(rel) and rb.get(rel) and not same_remote(ra[rel], rb[rel]):
            diffs.append({"area": "codeRepos", "where": rel, "field": "remote", "repo": ra.get(rel),
                          "local": rb.get(rel), "kind": "project-fact"})
    for area, sub in (("project-skill", "skills"), ("tickets", "qa-evidence"), ("notes", "notes")):
        fa, fb = files_of(repo_dir / sub), files_of(local_dir / sub)
        for rel in sorted(set(fa) | set(fb)):
            if rel in fa and rel in fb:
                try:
                    if fa[rel].read_bytes() == fb[rel].read_bytes():
                        continue
                except OSError:
                    continue
                state = "differs"
            else:
                state = "repo only" if rel in fa else "local only"
            if state == "repo only" or (area == "tickets" and state != "differs"):
                continue  # the repo's own files just arrive; a local-only ticket is simply kept
            who = git(checkout, "log", "-1", "--format=%an %as", "--", f"{args.folder}/{sub}/{rel}").stdout.strip()
            diffs.append({"area": area, "where": f"{sub}/{rel}", "field": None, "repo": state,
                          "local": None, "kind": "file", "lastRepoChange": who or None})
    if args.json:
        print(json.dumps(diffs, indent=1, ensure_ascii=False))
        return 0
    if not diffs:
        print("no differences")
    for x in diffs:
        if x["kind"] == "file":
            print(f"[{x['area']}] {x['where']}: {x['repo']}" + (f" (repo: {x['lastRepoChange']})"
                                                             if x.get("lastRepoChange") else ""))
        else:
            print(f"[{x['kind']}] {x['where']} {x['field'] or ''}: repo={json.dumps(x['repo'], ensure_ascii=False)}"
                  f" local={json.dumps(x['local'], ensure_ascii=False)}")
    return 0


def cmd_merge_local(args):
    """The same product is set up locally in another folder: after the user has
    decided every difference (compare), move what the repo folder lacks into it,
    keep the rest in <old>-before-shared, and point everything at the repo folder."""
    import shutil
    s = require_settings()
    checkout = checkout_path(s)
    target = checkout / args.folder
    local = Path(os.path.expanduser(args.local_workdir))
    if local.is_symlink() or not local.is_dir() or not target.is_dir():
        raise SystemExit(f"need a real local folder ({local}) and the repo folder ({target})")
    local = local.resolve()
    moved, kept = [], []

    def merge(src, dst):
        for item in sorted(src.iterdir()):
            if item.name in (".DS_Store",):
                continue
            there = dst / item.name
            if not there.exists() and not there.is_symlink():
                shutil.move(str(item), str(there))
                moved.append(str(there.relative_to(target)))
            elif item.is_dir() and there.is_dir() and not (item / ".git").exists():
                merge(item, there)
            else:
                try:
                    same = item.is_file() and there.is_file() and item.read_bytes() == there.read_bytes()
                except OSError:
                    same = False
                if not same:
                    kept.append(str(item.relative_to(local)))

    merge(local, target)
    backup = local.with_name(local.name + "-before-shared")
    if backup.exists():
        raise SystemExit(f"{backup} exists; rename it and run again (moved so far: {len(moved)})")
    local.rename(backup)
    local.symlink_to(target, target_is_directory=True)
    print(f"moved into {target}: {len(moved)} item(s)" + (f", e.g. {', '.join(moved[:5])}" if moved else ""))
    print(f"kept in {backup} (both sides had it and they differ; the repo's version is in use): "
          f"{len(kept)} item(s)" + (f", e.g. {', '.join(kept[:8])}" if kept else ""))
    for line in relink_paths(local, target):
        print(f"updated: {line}")
    print(f"link: {local} -> {target}")
    return 0


def cmd_init(args):
    """A new product whose workDir was created inside the checkout (configure-project):
    write its .gitignore and project.json and commit them. No move, no push."""
    s = require_settings()
    checkout = checkout_path(s)
    d = checkout / args.folder
    if not d.is_dir():
        raise SystemExit(f"{d} doesn't exist")
    project = build_project_json(d)
    if not project["products"]:
        raise SystemExit(f"no product config on this machine has workDir {home_form(d)}")
    if (d / "project.json").exists() and not args.update:
        raise SystemExit(f"{d / 'project.json'} exists; pass --update to rewrite it from the local configs")
    gi = d / ".gitignore"
    if not gi.exists():
        sw = load_scan_workdir()
        gi.write_text(sw.gitignore(sw.scan(d, args.max_mb), [], []))
        print(f"wrote: {gi}")
    (d / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote: {d / 'project.json'}")
    commit_gated(checkout, [args.folder], f"{args.folder}: project.json", args.max_mb)
    print("not pushed yet: sync_repo.py push, after the user's yes")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    b = sub.add_parser("branches")
    b.add_argument("remote")
    c = sub.add_parser("connect")
    c.add_argument("--remote", required=True)
    c.add_argument("--branch", required=True)
    c.add_argument("--path", required=True)
    c.add_argument("--create", choices=("orphan", "from-default"))
    c.add_argument("--pull", choices=PULL_MODES)
    c.add_argument("--push-when", choices=PUSH_WHEN)
    sub.add_parser("publish-branch")
    t = sub.add_parser("set")
    t.add_argument("--pull", choices=PULL_MODES)
    t.add_argument("--push-when", choices=PUSH_WHEN)
    t.add_argument("--ignore", nargs="*")
    t.add_argument("--unignore", nargs="*")
    j = sub.add_parser("project-json")
    j.add_argument("workdir")
    a = sub.add_parser("add")
    a.add_argument("workdir")
    a.add_argument("--folder")
    a.add_argument("--gitignore")
    a.add_argument("--skills", choices=("absorb", "flat", "separate"))
    a.add_argument("--max-mb", type=float, default=5)
    a.add_argument("--commit-skill-changes", action="store_true")
    cm = sub.add_parser("commit")
    cm.add_argument("folders", nargs="*")
    cm.add_argument("-m", "--message")
    cm.add_argument("--max-mb", type=float, default=5)
    jn = sub.add_parser("join")
    jn.add_argument("folder")
    jn.add_argument("--env", nargs="*")
    co = sub.add_parser("compare")
    co.add_argument("folder")
    co.add_argument("--local-workdir", required=True)
    co.add_argument("--json", action="store_true")
    it = sub.add_parser("init")
    it.add_argument("folder")
    it.add_argument("--update", action="store_true")
    it.add_argument("--max-mb", type=float, default=5)
    ml = sub.add_parser("merge-local")
    ml.add_argument("folder")
    ml.add_argument("--local-workdir", required=True)
    p = sub.add_parser("projects")
    p.add_argument("--json", action="store_true")
    st = sub.add_parser("status")
    st.add_argument("--fetch", action="store_true")
    st.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.cmd == "show":
        print(json.dumps(load_settings(), indent=2))
        return 0
    if args.cmd == "branches":
        args.remote = use_current_host(args.remote)
        default, branches = remote_branches(args.remote)
        print(json.dumps({"remote": args.remote, "host": host_kind(args.remote), "default": default, "branches": branches}, indent=1))
        return 0
    return {"connect": cmd_connect, "publish-branch": cmd_publish_branch, "set": cmd_set,
            "projects": cmd_projects, "status": cmd_status,
            "project-json": cmd_project_json, "add": cmd_add, "commit": cmd_commit,
            "join": cmd_join, "compare": cmd_compare,
            "merge-local": cmd_merge_local, "init": cmd_init}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
