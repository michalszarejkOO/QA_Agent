#!/usr/bin/env python3
"""A product's link to its team knowledge repo: the product configs, the
sharedRepo block, products.json, project.json, the shared files and the
sync record. Used by team_repo.py and knowledge_sync.py; not run on its own.

The product config (every environment file of the same workDir carries the
same block, like `secrets`):

  "sharedRepo": {
    "url": "git@github.com:example-org/qa-knowledge.git",   any git remote
    "clone": "~/Projects/qa-knowledge",                       the local clone, one per repo
    "branch": "main",                                         the team branch
    "path": "acme",                                           the product's folder in the repo
    "folders": {"testing-knowledge": "testing"},              optional, when the repo names a folder differently
    "host": "gitlab"                                          optional, when the URL doesn't tell the host
  }

The sync record (what this machine last agreed with the team branch, per
file) lives outside every shared folder:
~/.claude/environments/knowledge-sync/<workDir name>-<hash>.json.

Design note: what a colleague's project.json may change without a question.
Everything in project.json reaches every tester's configs, and almost every
field decides something that matters: where data is sent (api.publish,
api.confluence, jira, secrets), which app or host the agent talks to (*Url,
api.defaultEnvironment), which saved secret is typed into it (*Env), what
runs (*Command, platform, installMode, repo paths). Naming the dangerous
fields one by one never ended: each review found another one. So the model
is the other way round. Every value from the team that differs from what
this machine uses is HELD: this machine keeps its value and the user is
asked (knowledge_sync.py team-change). Only the fields in TEAM_ALLOWED come
in without a question: free text and labels the agent reads but never sends,
runs or logs in with (notes, api.knownCaveats, login.role) and the
domainKnowledge choices (which tickets and how much code feed the domain
notes; read-only). A field added to the schema later is held until someone
adds it here on purpose, with the reason. A first join (no config here yet)
takes everything, and an environment that is new on this machine is asked
as one block (all its values at once) before its config is created.

Stdlib only, works on macOS system Python 3.9.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import git_hosts  # noqa: E402
from git_hosts import same_remote  # noqa: E402

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
ENV_DIR = CLAUDE_DIR / "environments"
SKILLS_DIR = CLAUDE_DIR / "skills"
SYNC_DIR = ENV_DIR / "knowledge-sync"
META_FILES = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json",
              "qa-agent-migrations.json", "qa-agent-updates.json", "qa-agent-preferences.json",
              "project-repo.json"}

KNOWLEDGE_FOLDERS = ("domain-knowledge", "testing-knowledge")
SKILLS_FOLDER = "skills"
PROJECT_JSON = "project.json"
PRODUCTS_JSON = "products.json"
WORKDIR_TOKEN = "{workDir}"
REPLACE_ME = "REPLACE_ME"

# Never copied, on either side: version control, caches, secrets files.
SKIPPED_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}
SKIPPED_NAMES = {".DS_Store"}

# Config keys that belong to this machine only and are never in project.json.
MACHINE_KEYS = {"workDir", "projectSkill", "sharedRepo"}
# Config values that differ per person although they aren't paths: the name of
# this machine's Atlassian connector.
PERSONAL_PATHS = {"jira.connector"}
# A key whose value would be a secret (passwordEnv, a variable name, is fine). The same
# names as testing-api's scan_secrets.py SECRET_NAME (plus otp), so a value the publish
# check would stop on never gets into project.json.
SECRET_KEY = re.compile(r"(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
                        r"authorization|cookie|session[_-]?id|otp)$", re.IGNORECASE)
# Login data lives in <workDir>/.env.project.<product>; a config names it with these keys.
LOGIN_ENV_KEYS = ("passwordEnv", "emailEnv", "usernameEnv")
# A plain e-mail or username in these blocks is login data an old config still
# holds (migration 023 moves it): never shared, listed as personal.
LOGIN_BLOCKS = {"login", "basicAuth"}


class LinkError(Exception):
    """A problem to report in one line."""


# ---------------------------------------------------------------- names and paths from the team repo
#
# products.json, project.json and the file names in the clone come from the
# team repo, so anyone who can get a change merged there writes them. A name
# that becomes part of a file name (product, environment, skill) must be a
# simple name, and every path built from the team repo must stay inside its
# folder with no symbolic link on the way.

SIMPLE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
# A code repo URL a colleague shares in project.json (codeRepos): https, ssh or scp form only.
CODE_REPO_URL = re.compile(r"(?:https://|ssh://|git@)[A-Za-z0-9._@:/~+%=-]+")


def simple_name_problem(text, what):
    """Why `text` can't be part of a file name (None when it can): letters, digits, '-' and '_' only."""
    if not isinstance(text, str) or SIMPLE_NAME.fullmatch(text) is None:
        return f"{what} {text!r} isn't a simple name (letters, digits, '-' and '_' only, no '/' or '..')"
    return None


# A character that could make one printed line look like two, or hide text:
# C0/C1 controls, DEL, the Unicode line and paragraph separators and the
# bidirectional overrides.
BIDI_CONTROLS = set("؜‎‏‪‫‬‭‮⁦⁧⁨⁩")


def is_control(character):
    """True for a character that never reaches the output raw (see BIDI_CONTROLS)."""
    code = ord(character)
    return (code < 0x20 or 0x7f <= code <= 0x9f or character in (" ", " ")
            or character in BIDI_CONTROLS)


def has_control(text):
    """True when a name from the team repo holds a line break or another control character."""
    return any(is_control(character) for character in str(text))


def escaped(character):
    """One control character as a visible escape (\\n, \\t, \\x1b, \\u2028)."""
    named = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}
    if character in named:
        return named[character]
    code = ord(character)
    if code <= 0xff:
        return f"\\x{code:02x}"
    return f"\\u{code:04x}"


def printable(text):
    """A string from the team repo or the host made safe to print in one line: every control character escaped."""
    return "".join(escaped(character) if is_control(character) else character for character in str(text))


class EscapingStream:
    """A text stream that escapes every control character except the line break and the tab.

    The scripts' own lines use line breaks on purpose; a string from the team
    repo goes through printable() first, so a line break in it never gets here
    raw. This catches the rest (a terminal escape sequence, a carriage return).
    """

    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        safe = "".join(escaped(character) if is_control(character) and character not in "\n\t" else character
                       for character in text)
        return self.stream.write(safe)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def guard_output():
    """Makes stdout and stderr escape control characters (once per process)."""
    if not isinstance(sys.stdout, EscapingStream):
        sys.stdout = EscapingStream(sys.stdout)
    if not isinstance(sys.stderr, EscapingStream):
        sys.stderr = EscapingStream(sys.stderr)


def is_inside(path, folder):
    """True when `path`, every symbolic link on the way followed, is `folder` or inside it."""
    real = os.path.realpath(str(path))
    base = os.path.realpath(str(folder))
    return real == base or real.startswith(base.rstrip(os.sep) + os.sep)


def unsafe_path(path, root):
    """Why `path` isn't a plain path inside `root` (None when it is): a '..' part, or a symbolic link on the way.

    `root` itself may be a link (the user's own setup); every part below it
    must be a real folder or file, so nothing is read or written through a
    link someone put into a shared folder.
    """
    path = Path(path)
    root = Path(root)
    try:
        relative = path.relative_to(root)
    except ValueError:
        return f"{path} is outside {root}"
    current = root
    for part in relative.parts:
        if part in ("", ".", ".."):
            return f"{path} goes outside {root}"
        current = current / part
        if current.is_symlink():
            return f"{current} is a symbolic link"
    if not is_inside(path, root):
        return f"{path} is outside {root}"
    return None


def write_atomic(path, text):
    """Writes text to a file in one step: to the real file behind a link, through a temporary file of its own.

    A link (a settings.json kept in a dotfiles repo) stays a link and its
    target gets the new content. The temporary file has a unique name in the
    target's folder, so two writers never share one; the file keeps its
    permissions (a new one gets the usual ones).
    """
    real = Path(os.path.realpath(str(path)))
    real.parent.mkdir(parents=True, exist_ok=True)
    if real.exists():
        mode = stat.S_IMODE(real.stat().st_mode)
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    descriptor, temporary = tempfile.mkstemp(dir=str(real.parent), prefix=f".{real.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, str(real))
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- small helpers

def expand(path_text):
    """A Path from a config path ("~/..." allowed)."""
    return Path(os.path.expanduser(str(path_text)))


def home_form(path):
    """~/... for a path under the home folder (how configs write paths), else absolute."""
    resolved = str(Path(os.path.expanduser(str(path))).resolve())
    home = str(Path.home().resolve())
    if resolved == home or resolved.startswith(home + os.sep):
        return "~" + resolved[len(home):]
    return resolved


def now_text():
    """The current time in UTC, ISO format, seconds."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha_of(data):
    """sha256 of bytes, hex."""
    return hashlib.sha256(data).hexdigest()


def canonical_json(data):
    """The one way project.json and products.json are written, so equal content gives equal bytes."""
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


# git subcommands that reach the team repo's server: they run with the network
# timeout and without hidden password prompts (git_hosts.run_network).
NETWORK_GIT_COMMANDS = {"fetch", "pull", "push", "clone", "ls-remote"}


def git(cwd, *args, timeout=None):
    """Runs git in a folder; the hooks of the clone are never run.

    A command that reaches the server (fetch, push, ...) waits at most the
    network timeout (`timeout` can only make it shorter) and raises
    git_hosts.NetworkTimeout when the server doesn't answer; a local command
    waits `timeout` or 120 s.
    """
    command = ["git", "-c", "core.hooksPath=/dev/null", "-C", str(cwd), *args]
    if args and args[0] in NETWORK_GIT_COMMANDS:
        return git_hosts.run_network(command, f"git {args[0]} in {cwd}", cwd=cwd, timeout=timeout)
    if timeout is None:
        timeout = 120
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def git_ok(cwd, *args, timeout=None):
    """Runs git and stops with its message when it fails; returns stdout."""
    result = git(cwd, *args, timeout=timeout)
    if result.returncode != 0:
        raise LinkError(f"git {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


# ---------------------------------------------------------------- product configs

def all_product_configs():
    """(path in environments/, data) of every product config on this machine."""
    found = []
    if not ENV_DIR.is_dir():
        return found
    for path in sorted(ENV_DIR.glob("*.json")):
        if path.name in META_FILES:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("workDir"), str):
            found.append((path, data))
    return found


def product_configs(workdir):
    """(path, data) of every product config whose workDir is this folder."""
    wanted = expand(workdir).resolve()
    return [(path, data) for path, data in all_product_configs()
            if expand(data["workDir"]).resolve() == wanted]


def login_env_names(workdir):
    """Every passwordEnv, emailEnv and usernameEnv name in the product's configs, in order."""
    names = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in LOGIN_ENV_KEYS and isinstance(value, str) and value not in names:
                    names.append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for _path, data in product_configs(workdir):
        walk(data)
    return names


def environment_config_files(workdir, environment):
    """[(link in environments/ or the file itself, the real file)] of one environment's configs."""
    found = []
    for path, data in product_configs(workdir):
        if environment_name(path, data) == environment:
            found.append((Path(path), Path(path).resolve()))
    return found


def workdirs():
    """Every product workDir on this machine, each once, resolved."""
    seen = []
    for _path, data in all_product_configs():
        folder = expand(data["workDir"]).resolve()
        if folder not in seen:
            seen.append(folder)
    return seen


def write_config(path, data):
    """Writes a product config to its real file (environments/ holds a link to it)."""
    write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def product_name(workdir):
    """The product's name from its configs, or the folder name."""
    configs = product_configs(workdir)
    if configs and configs[0][1].get("product"):
        return str(configs[0][1]["product"])
    return expand(workdir).name


# ---------------------------------------------------------------- the sharedRepo block

@dataclass
class SharedRepo:
    """Where one product's knowledge is shared."""
    url: str
    clone: Path
    branch: str
    path: str
    folders: Dict[str, str] = field(default_factory=dict)
    host: Optional[str] = None

    def product_root(self):
        """The product's folder in the clone."""
        if self.path in ("", "."):
            return self.clone
        return self.clone / self.path

    def folder_name(self, local_name):
        """The repo's name for one of the shared folders."""
        return self.folders.get(local_name, local_name)

    def as_block(self):
        """The block as written in the product config."""
        block = {"url": self.url, "clone": home_form(self.clone), "branch": self.branch, "path": self.path}
        if self.folders:
            block["folders"] = self.folders
        if self.host:
            block["host"] = self.host
        return block


def shared_repo_of(workdir):
    """The product's SharedRepo, or None when it isn't linked. Stops when its configs disagree."""
    configs = product_configs(workdir)
    blocks = []
    for _path, data in configs:
        block = data.get("sharedRepo")
        if isinstance(block, dict):
            blocks.append(json.dumps({k: v for k, v in block.items() if k != "notes"}, sort_keys=True))
    if not blocks:
        return None
    if len(set(blocks)) > 1:
        raise LinkError(f"the configs of {workdir} have different sharedRepo blocks; make them the same")
    block = json.loads(blocks[0])
    return SharedRepo(url=block["url"], clone=expand(block["clone"]), branch=block["branch"],
                      path=block.get("path", "."), folders=block.get("folders") or {}, host=block.get("host"))


def set_shared_repo(workdir, link):
    """Writes the sharedRepo block into every config of the workDir (None removes it). Returns the files."""
    written = []
    for path, data in product_configs(workdir):
        if link is None:
            data.pop("sharedRepo", None)
        else:
            data["sharedRepo"] = link.as_block()
        write_config(path, data)
        written.append(path)
    return written


def linked_products():
    """(workDir, SharedRepo) of every linked product on this machine."""
    found = []
    for folder in workdirs():
        try:
            link = shared_repo_of(folder)
        except LinkError:
            continue
        if link is not None:
            found.append((folder, link))
    return found


# ---------------------------------------------------------------- products.json

def read_products(clone):
    """The clone's products.json as a dict ({"version": 1, "products": []} when missing)."""
    path = Path(clone) / PRODUCTS_JSON
    if path.is_symlink():
        raise LinkError(f"{path} is a symbolic link in the team repo; QA_Agent never reads through one")
    if not path.is_file():
        return {"version": 1, "products": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise LinkError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("products"), list):
        raise LinkError(f"{path} has no 'products' list")
    data["products"] = [entry for entry in data["products"] if isinstance(entry, dict)]
    return data


def product_entry(clone, folder):
    """The products.json entry whose folder is `folder`, or None."""
    for entry in read_products(clone)["products"]:
        if entry.get("folder") == folder:
            return entry
    return None


def entry_skills(entry, problems=None):
    """The project skill names a products.json entry shares; a name that isn't simple is left out.

    `problems`, a list, gets one line per name left out ('..' or '/' would
    reach outside the skills folder).
    """
    if not entry or not isinstance(entry.get("skills") or [], list):
        return []
    names = []
    for name in entry.get("skills") or []:
        problem = simple_name_problem(name, "skill name in products.json")
        if problem:
            if problems is not None:
                problems.append(f"{problem}: left out, nothing copied for it")
            continue
        names.append(name)
    return names


def entry_folders(entry):
    """The repo's own names for the shared folders of a products.json entry ({} when it uses the standard ones)."""
    if not entry or not isinstance(entry.get("folders"), dict):
        return {}
    folders = {str(key): str(value) for key, value in entry["folders"].items()}
    for local_name, repo_name in folders.items():
        problem = repo_path_problem(repo_name, f"folders.{local_name} in products.json")
        if problem:
            raise LinkError(problem)
    return folders


# ---------------------------------------------------------------- the team repo's layout and .gitignore
#
# The team repo's .gitignore is an allowlist: everything is ignored except the
# repo's own files and, per product in products.json, its knowledge folders and
# project.json. Products may sit at any depth (`acme`, `team/acme`) and may name
# their folders differently (`folders`), so the product part is generated from
# products.json between two marker lines; lines outside the markers are the
# team's own and are kept. Git can't re-include a file whose parent folder is
# ignored, so every folder on the way to a product is re-included level by
# level: !/team/  /team/*  !/team/acme/  /team/acme/*  then the folders.

GITIGNORE = ".gitignore"
GITIGNORE_BEGIN = "# >>> QA_Agent product folders"
GITIGNORE_END = "# <<< QA_Agent product folders"
GITIGNORE_NOTE = ("# Generated from products.json by QA_Agent (knowledge_sync.py publish); "
                  "change products.json, not these lines.")
GITIGNORE_HEAD = ["/*", "!/.gitignore", "!/README.md", "!/" + PRODUCTS_JSON]
GITIGNORE_TAIL = [".env*", "*.local", ".DS_Store"]
# The first template's product lines (one folder on the first level, fixed folder names), replaced by the block.
OLD_TEMPLATE_LINES = ["!/*/", "/*/*", "!/*/domain-knowledge/", "!/*/testing-knowledge/", "!/*/skills/",
                      "!/*/project.json"]
SHARED_FOLDER_NAMES = KNOWLEDGE_FOLDERS + (SKILLS_FOLDER,)
# Characters a .gitignore pattern would read as wildcards or syntax; a repo path may not use them.
UNSAFE_PATH_CHARACTERS = re.compile(r"[*?\[\]\\!#\"]")


def repo_path_problem(text, what):
    """Why `text` can't be a path in the team repo (None when it can): relative, no '..', no wildcards."""
    if not isinstance(text, str) or not text.strip():
        return f"{what} is empty"
    if text.startswith("/") or text.endswith("/"):
        return f"{what} {text!r} must be a relative path without a leading or trailing '/'"
    for part in text.split("/"):
        if part in ("", ".", ".."):
            return f"{what} {text!r} may not contain empty, '.' or '..' parts"
        if part != part.strip():
            return f"{what} {text!r} may not have spaces at the start or end of a part"
        if UNSAFE_PATH_CHARACTERS.search(part):
            return f"{what} {text!r} may not contain * ? [ ] \\ ! # or quotes"
    return None


@dataclass
class TrackedPath:
    """One path the team repo tracks for a product: a folder (its whole content) or a file."""
    path: str
    is_folder: bool


def product_tracked_paths(entry):
    """The paths of one products.json entry that the team repo tracks, relative to the repo root."""
    folder = str(entry.get("folder") or "")
    problem = repo_path_problem(folder, f"product folder of {entry.get('name') or '?'}")
    if problem:
        raise LinkError(problem)
    names = entry_folders(entry)
    tracked = []
    for local_name in SHARED_FOLDER_NAMES:
        repo_name = names.get(local_name, local_name)
        problem = repo_path_problem(repo_name, f"folders.{local_name} of {folder}")
        if problem:
            raise LinkError(problem)
        tracked.append(TrackedPath(path=f"{folder}/{repo_name}", is_folder=True))
    unknown = sorted(set(names) - set(SHARED_FOLDER_NAMES))
    if unknown:
        raise LinkError(f"folders of {folder} names {', '.join(unknown)}; only {', '.join(SHARED_FOLDER_NAMES)} "
                        "can have another name")
    tracked.append(TrackedPath(path=f"{folder}/{PROJECT_JSON}", is_folder=False))
    paths = [item.path for item in tracked]
    for first in paths:
        for second in paths:
            if first != second and (first + "/").startswith(second + "/"):
                raise LinkError(f"{folder}: {second} and {first} overlap; give each shared folder its own name")
    if len(set(paths)) != len(paths):
        raise LinkError(f"{folder}: two shared folders have the same name")
    return tracked


def layout_problems(products):
    """Why the products' folders can't live in one repo together: the same folder twice, or one inside another."""
    problems = []
    folders = [str(entry.get("folder") or "") for entry in products]
    for position, first in enumerate(folders):
        for second in folders[position + 1:]:
            if first == second:
                problems.append(f"two products use the folder {first}")
            elif (first + "/").startswith(second + "/") or (second + "/").startswith(first + "/"):
                problems.append(f"product folders {first} and {second} are inside each other; "
                                "a product folder can't hold another product")
    for root_file in (PRODUCTS_JSON, "README.md", GITIGNORE):
        if root_file in folders:
            problems.append(f"{root_file} can't be a product folder")
    return problems


def gitignore_block(products):
    """The generated lines (markers included) that let in exactly the products' knowledge and project.json."""
    problems = layout_problems(products)
    if problems:
        raise LinkError("; ".join(problems))
    lines = [GITIGNORE_BEGIN, GITIGNORE_NOTE]
    opened = set()
    for entry in sorted(products, key=lambda item: str(item.get("folder") or "")):
        tracked = product_tracked_paths(entry)
        lines.append(f"# {entry.get('name') or entry.get('folder')}")
        folders_on_the_way = set()
        for item in tracked:
            parts = item.path.split("/")
            for depth in range(1, len(parts)):
                folders_on_the_way.add("/".join(parts[:depth]))
        for folder in sorted(folders_on_the_way, key=lambda text: (text.count("/"), text)):
            if folder in opened:
                continue
            opened.add(folder)
            lines.append(f"!/{folder}/")
            lines.append(f"/{folder}/*")
        for item in tracked:
            if item.is_folder:
                lines.append(f"!/{item.path}/")
            else:
                lines.append(f"!/{item.path}")
    lines.append(GITIGNORE_END)
    return lines


def updated_gitignore(current, products):
    """The team repo's .gitignore with the generated block for `products`; the team's own lines are kept.

    A file with the markers gets the part between them replaced. An older file
    without them (the first fixed template) loses that template's product lines
    and gets the block in their place. The generic lines (ignore everything at
    the top level except the repo's own files; never .env*, *.local, .DS_Store)
    are added when missing.
    """
    block = gitignore_block(products)
    lines = (current or "").splitlines()
    begins = [number for number, line in enumerate(lines) if line.strip() == GITIGNORE_BEGIN]
    ends = [number for number, line in enumerate(lines) if line.strip() == GITIGNORE_END]
    if begins or ends:
        if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
            raise LinkError(f"{GITIGNORE} has broken QA_Agent marker lines ({GITIGNORE_BEGIN!r} ... "
                            f"{GITIGNORE_END!r}); keep exactly one pair, the generated lines between them")
        lines = lines[:begins[0]] + block + lines[ends[0] + 1:]
    else:
        position = None
        kept = []
        for line in lines:
            if line.strip() in OLD_TEMPLATE_LINES:
                if position is None:
                    position = len(kept)
                continue
            kept.append(line)
        lines = kept
        if position is None:
            stripped = [line.strip() for line in lines]
            if "!/" + PRODUCTS_JSON in stripped:
                position = stripped.index("!/" + PRODUCTS_JSON) + 1
            else:
                position = len(lines)
        lines = lines[:position] + block + lines[position:]
    stripped = [line.strip() for line in lines]
    if "/*" in stripped:
        missing = [line for line in GITIGNORE_HEAD[1:] if line not in stripped]
        at = stripped.index("/*") + 1
        lines = lines[:at] + missing + lines[at:]
    else:
        at = 0
        while at < len(lines) and lines[at].startswith("#") and lines[at].strip() != GITIGNORE_BEGIN:
            at += 1
        missing = [line for line in GITIGNORE_HEAD if line not in stripped]
        lines = lines[:at] + missing + lines[at:]
    stripped = [line.strip() for line in lines]
    lines += [line for line in GITIGNORE_TAIL if line not in stripped]
    return "\n".join(lines) + "\n"


def tracked_files(clone, folder, links=None, odd=None):
    """{relative path: absolute path} of the files git tracks under one folder of the clone (skipped ones left out).

    The team's side of a shared file is what the team branch has, so a file that
    lies in the clone without being tracked (an ignored leftover, a copy by hand)
    never counts as the team's. A symbolic link (or a file behind one) is never
    the team's file: it is left out, and `links`, a list, gets its relative path.
    A name with a line break or another control character is left out too (it
    could print as a line of its own), and `odd`, a list, gets it.
    """
    found = {}
    clone = Path(clone)
    try:
        relative_folder = Path(folder).relative_to(clone).as_posix()
    except ValueError:
        return found
    if not Path(folder).is_dir():
        return found
    result = git(clone, "ls-files", "-z", "--", relative_folder if relative_folder != "." else ".")
    if result.returncode != 0:
        raise LinkError(f"git ls-files failed in {clone}: {result.stderr.strip()}")
    prefix = "" if relative_folder == "." else relative_folder + "/"
    for name in sorted(item for item in result.stdout.split("\0") if item):
        if not name.startswith(prefix):
            continue
        relative = name[len(prefix):]
        path = clone / name
        if is_skipped(relative):
            continue
        if has_control(relative):
            if odd is not None:
                odd.append(relative)
            continue
        if unsafe_path(path, clone):
            if links is not None:
                links.append(relative)
            continue
        if not path.is_file():
            continue
        found[relative] = path
    return found


def is_tracked(clone, path):
    """True when git tracks this file of the clone."""
    try:
        relative = Path(path).relative_to(Path(clone)).as_posix()
    except ValueError:
        return False
    return git(clone, "ls-files", "--error-unmatch", "--", relative).returncode == 0


# ---------------------------------------------------------------- the shared files

@dataclass
class Root:
    """One shared folder: where it is in the workDir and where in the clone."""
    key: str
    local: Path
    repo: Path


def local_skill_folder(workdir, skill):
    """The project skill's folder on this machine: projectSkill when it names this skill, else workDir/skills/<skill>.

    The skill name comes from products.json: one that isn't a simple name, or
    whose folder would end up outside workDir/skills, stops with LinkError.
    """
    problem = simple_name_problem(skill, "skill name")
    if problem:
        raise LinkError(problem)
    for _path, data in product_configs(workdir):
        configured = data.get("projectSkill")
        if isinstance(configured, str) and expand(configured).name == skill:
            return expand(configured)
    skills_root = expand(workdir) / SKILLS_FOLDER
    folder = skills_root / skill
    if not is_inside(folder, skills_root):
        raise LinkError(f"the skill folder {folder} leads outside {skills_root} (a symbolic link); "
                        "nothing is copied for it")
    return folder


def shared_roots(workdir, link, skills):
    """The shared folders of one product, as Roots keyed by their path in the repo's product folder."""
    roots = []
    product_root = link.product_root()
    for name in KNOWLEDGE_FOLDERS:
        roots.append(Root(key=link.folder_name(name), local=expand(workdir) / name,
                          repo=product_root / link.folder_name(name)))
    skills_name = link.folder_name(SKILLS_FOLDER)
    for skill in skills:
        roots.append(Root(key=f"{skills_name}/{skill}", local=local_skill_folder(workdir, skill),
                          repo=product_root / skills_name / skill))
    for root in roots:
        problem = unsafe_path(root.repo, link.clone)
        if problem:
            raise LinkError(f"the team repo's folder {root.key} can't be used: {problem}; QA_Agent never "
                            "reads or writes through a link in the team repo (ask the colleague to replace it)")
        if ".." in Path(root.key).parts:
            raise LinkError(f"{root.key} goes outside the product's folder")
    return roots


def is_skipped(relative):
    """True for files that are never shared (git data, caches, secrets files)."""
    parts = Path(relative).parts
    if any(part in SKIPPED_DIRS for part in parts):
        return True
    name = parts[-1]
    if name in SKIPPED_NAMES or name.endswith(".pyc"):
        return True
    return is_secrets_file(name)


def is_secrets_file(name):
    """.env, .env.anything and *.local files hold values and never leave the machine."""
    return name == ".env" or name.startswith(".env.") or name.endswith(".local")


def files_under(folder, links=None, odd=None):
    """{relative path: absolute path} of the shared files in one folder (skipped ones left out).

    A symbolic link inside the folder is never shared (it would send the file it
    points at): it is left out, and `links`, a list, gets its relative path. A
    name with a line break or another control character is left out the same
    way, into `odd`.
    """
    found = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder).as_posix()
        if is_skipped(relative):
            continue
        if has_control(relative):
            if odd is not None and (path.is_file() or path.is_symlink()):
                odd.append(relative)
            continue
        if path.is_symlink():
            if links is not None:
                links.append(relative)
            continue
        if not path.is_file() or unsafe_path(path, folder):
            continue
        found[relative] = path
    return found


def secrets_files_under(folder):
    """Relative paths of secrets files in a folder (reported as kept local, never copied)."""
    found = []
    if not folder.is_dir():
        return found
    for path in sorted(folder.rglob("*")):
        if path.is_file() and is_secrets_file(path.name) and ".git" not in path.parts:
            found.append(path.relative_to(folder).as_posix())
    return found


# ---------------------------------------------------------------- project.json

def strip_value(value, workdir, personal, code_repos, at):
    """A config value without secrets and this machine's paths; None when it is dropped.

    Paths inside the workDir become {workDir}/...; paths outside it and
    REPLACE_ME values are personal: their dotted path (never the value) goes
    into `personal`. A personal path that is a git checkout adds its remote to
    `code_repos`, so a colleague can clone it.
    """
    if isinstance(value, dict):
        stripped = {}
        for key, inner in value.items():
            here = f"{at}.{key}" if at else key
            if not at and key in MACHINE_KEYS:
                continue
            plain_value = not isinstance(inner, (dict, list))
            in_login_block = at.split(".")[-1] in LOGIN_BLOCKS and key in ("email", "username")
            if here in PERSONAL_PATHS or (plain_value and (SECRET_KEY.search(key) or in_login_block)):
                personal.add(here)
                continue
            result = strip_value(inner, workdir, personal, code_repos, here)
            if result is not None:
                stripped[key] = result
        return stripped
    if isinstance(value, list):
        items = []
        for inner in value:
            result = strip_value(inner, workdir, personal, code_repos, f"{at}[]")
            if result is not None:
                items.append(result)
        return items
    if value == REPLACE_ME:
        personal.add(at)
        return None
    if isinstance(value, str) and value.startswith(("/", "~")):
        return strip_path(value, workdir, personal, code_repos, at)
    return value


def strip_path(value, workdir, personal, code_repos, at):
    """{workDir}/relative for a path inside the workDir; otherwise personal (None)."""
    full = expand(value).resolve()
    root = expand(workdir).resolve()
    try:
        relative = full.relative_to(root)
    except ValueError:
        personal.add(at)
        if (full / ".git").exists():
            remote = git(full, "remote", "get-url", "origin")
            if remote.returncode == 0 and remote.stdout.strip():
                code_repos[at] = remote.stdout.strip()
        return None
    if str(relative) == ".":
        return WORKDIR_TOKEN
    return f"{WORKDIR_TOKEN}/{relative.as_posix()}"


def environment_name(path, data):
    """The environment of a config: its 'environment' field, else the part after the product in the file name."""
    if data.get("environment"):
        return str(data["environment"])
    stem = Path(path).stem
    product = str(data.get("product") or "")
    if product and stem.startswith(product + "-"):
        return stem[len(product) + 1:]
    return stem


def shared_part(workdir, data):
    """(shared body, personal dotted paths, code repo remotes) of one config, before the team's union."""
    personal = set()
    code_repos = {}
    body = {key: value for key, value in data.items() if key not in ("product", "environment")}
    shared = strip_value(body, workdir, personal, code_repos, "")
    return shared, personal, code_repos


def environment_fingerprints(workdir):
    """{environment: hash of what this machine would share of it}; changes when its config changes."""
    fingerprints = {}
    for path, data in product_configs(workdir):
        shared, personal, code_repos = shared_part(workdir, data)
        fingerprints[environment_name(path, data)] = sha_of(canonical_json(
            {"shared": shared, "personal": sorted(personal), "codeRepos": code_repos}))
    return fingerprints


def secrets_block(value):
    """A `secrets` block without its free-text notes (what is compared), or None when there is none."""
    if not isinstance(value, dict):
        return None
    return {key: inner for key, inner in value.items() if key != "notes"}


def same_secrets(first, second):
    """True when two `secrets` blocks name the same place (notes aside)."""
    return canonical_json(secrets_block(first)) == canonical_json(secrets_block(second))


# Fields a colleague's project.json changes on this machine without a question
# (see the design note at the top). Every other field is held and asked. A
# pattern is a dotted path where * stands for one key (a surface name); the
# key `notes` at any depth is free text. Keep this list short: add a field only
# when it can't send data anywhere, run anything, pick which credential is
# used or point the agent at another app or host.
TEAM_ALLOWED = (
    "**.notes",                       # free text for the reader, anywhere
    "api.knownCaveats",               # free-text hints about stateful test cases
    "surfaces.*.login.role",          # a label: whose account it is (the *Env names stay held)
    "domainKnowledge.tickets",        # which Jira tickets feed the domain notes (read-only)
    "domainKnowledge.passedStatuses",  # status names that mean "passed QA" (read-only)
    "domainKnowledge.code",           # how much code the domain notes read (read-only)
)
# The key that stands for a whole environment new on this machine in teamChanges.
WHOLE_ENVIRONMENT = "*"
# Keys of an environment body that aren't settings: who keeps what, and repos to clone (asked on their own).
NOT_SETTINGS = {"personalFields", "codeRepos"}
# A key with one of these can't be named by a dotted path, so it is refused in project.json.
UNNAMEABLE_KEY = re.compile(r"[.\[\]*]")
HELD_MEANING = {
    "secrets": "where the project secrets live (project_secrets.py push sends them there)",
    "jira": "which Jira site comments and bugs go to",
    "api.publish": "where the API collection with its environments is published",
    "api.confluence": "the Confluence page the API collection is published to",
}


def is_team_allowed(dotted):
    """True for a field on TEAM_ALLOWED: a colleague's change comes in without a question."""
    parts = dotted.split(".")
    for pattern in TEAM_ALLOWED:
        wanted = pattern.split(".")
        if wanted[0] == "**":
            if parts[-1] == wanted[-1]:
                return True
            continue
        if len(wanted) == len(parts) and all(want in ("*", part) for want, part in zip(wanted, parts)):
            return True
    return False


def held_meaning(dotted):
    """What a held field decides, in a few words, for the question to the user."""
    for block, meaning in HELD_MEANING.items():
        if dotted == block or dotted.startswith(block + "."):
            return meaning
    key = dotted.split(".")[-1]
    lowered = key.lower()
    if lowered.endswith("url"):
        return "an address the agent opens or sends requests to"
    if lowered.endswith("env"):
        return "the variable whose saved secret is typed in or sent"
    if lowered.endswith("command"):
        return "a command the agent runs"
    if dotted.startswith("api."):
        return "how the API collection is run"
    return "a product setting"


def setting_paths(body):
    """Dotted paths of every setting in an environment body: its leaves, a list or `secrets` as one.

    The keys that aren't settings (personalFields, codeRepos) and the ones a
    colleague never sets here (NEVER_FROM_TEAM) are left out.
    """
    found = set()

    def walk(node, at):
        for key, value in node.items():
            if not at and (key in NOT_SETTINGS or key in NEVER_FROM_TEAM):
                continue
            here = f"{at}.{key}" if at else key
            if here == "secrets" or not isinstance(value, dict) or not value:
                found.add(here)
            else:
                walk(value, here)

    if isinstance(body, dict):
        walk(body, "")
    return found


def flat_settings(body):
    """[(dotted path, value)] of an environment body's settings, sorted (for a new environment's question)."""
    return [(dotted, get_dotted(body, dotted)) for dotted in sorted(setting_paths(body))]


def without_notes(value):
    """A value with every free-text `notes` key left out (what a comparison looks at)."""
    if isinstance(value, dict):
        return {key: without_notes(inner) for key, inner in value.items() if key != "notes"}
    if isinstance(value, list):
        return [without_notes(inner) for inner in value]
    return value


def same_value(first, second):
    """True when two config values are the same, notes aside."""
    return canonical_json(without_notes(first)) == canonical_json(without_notes(second))


def describe_held(dotted, value):
    """A held field's value in words; team values are JSON-quoted, so a line break can't start a new line."""
    if dotted == "secrets":
        return describe_secrets(value)
    if value is None:
        return "nothing"
    text = json.dumps(without_notes(value), ensure_ascii=False, sort_keys=True)
    if len(text) > 200:
        text = text[:200] + "..."
    return printable(text)


def describe_secrets(block):
    """Where a `secrets` block keeps the project secrets, in words: names only, never a value.

    The names may come from the team repo, so they are shown JSON-quoted (a
    line break or control character in them can't start a new line).
    """
    block = secrets_block(block)
    if block is None:
        return "no secrets block"
    source = block.get("source")
    if source == "1password":
        one_password = block.get("onePassword") if isinstance(block.get("onePassword"), dict) else {}
        vault = json.dumps(str(one_password.get("vault") or ""), ensure_ascii=False)
        item = json.dumps(str(one_password.get("item") or ""), ensure_ascii=False)
        return printable(f"1Password vault {vault}, item {item}")
    if source == "manual":
        return "manual (a person hands the values over)"
    if source == "none":
        return "none (the product has no project secrets)"
    return printable(f"source {json.dumps(str(source), ensure_ascii=False)}")


def build_project_json(workdir, team_version=None, leave_out=None, held=None):
    """The product's secret-free config as shared in the repo.

    `team_version` is the repo's current project.json: its personalFields and
    codeRepos are kept (a union), so testers with different personal fields
    don't keep rewriting each other's file. `leave_out` ({environment:
    fingerprint}) names environments kept only on this machine: one is left
    out while its fingerprint is unchanged. `held` ({environment: {field:
    (this machine's value, the team's value)}}, SyncRecord.held_agreed)
    names fields a colleague changed while this machine keeps its own (every
    field off TEAM_ALLOWED): while the config still has that value, the
    team's one is shown instead, so the kept value counts as in step and is
    never sent back. An environment new here that waits for the user's
    answer (field WHOLE_ENVIRONMENT) is shown as the team has it, so it
    doesn't count as removed here. The product name is this machine's (knowledge_sync
    compares project.json without it and publishes the team's name).
    """
    configs = product_configs(workdir)
    if not configs:
        raise LinkError(f"no product config on this machine has workDir {workdir}")
    team_environments = {}
    if isinstance(team_version, dict):
        team_environments = team_version.get("environments") or {}
    leave_out = leave_out or {}
    fingerprints = environment_fingerprints(workdir) if leave_out else {}
    environments = {}
    for path, data in configs:
        name = environment_name(path, data)
        problem = simple_name_problem(name, f"environment of {Path(path).name}")
        if problem:
            raise LinkError(f"{problem}; colleagues' machines would refuse it, so it isn't shared. Rename the "
                            "environment (its 'environment' field and the file name)")
        if name in leave_out and leave_out[name] == fingerprints.get(name):
            continue
        shared, personal, code_repos = shared_part(workdir, data)
        odd_key = unnameable_key(shared)
        if odd_key is not None:
            raise LinkError(f"{Path(path).name} has the key {json.dumps(odd_key)} (empty, or with a dot, a bracket "
                            "or a *); colleagues' machines would refuse it, so it isn't shared. Rename the key")
        team_entry = team_environments.get(name) or {}
        personal |= set(team_entry.get("personalFields") or [])
        merged_repos = dict(team_entry.get("codeRepos") or {})
        merged_repos.update(code_repos)
        if personal:
            shared["personalFields"] = sorted(personal)
        if merged_repos:
            shared["codeRepos"] = merged_repos
        for dotted, (local, team) in ((held or {}).get(name) or {}).items():
            if dotted == WHOLE_ENVIRONMENT:
                continue
            # Kept here on purpose: the team's value is shown, so it is never sent back.
            if same_value(get_dotted(shared, dotted), local):
                if team is None:
                    delete_dotted(shared, dotted)
                else:
                    set_dotted(shared, dotted, team)
        environments[name] = shared
    for name, fields in (held or {}).items():
        whole = fields.get(WHOLE_ENVIRONMENT)
        if whole is not None and name not in environments and isinstance(whole[1], dict):
            # A colleague's environment not set up here yet: shown as the team has it, never sent back.
            environments[name] = whole[1]
    product = product_name(workdir)
    problem = simple_name_problem(product, "product name")
    if problem:
        raise LinkError(f"{problem}; colleagues' machines would refuse it, so it isn't shared. Use a short "
                        "name such as acme-mobile in the product configs' 'product' field")
    return {"version": 1, "product": product, "environments": environments}


def fill_workdir(value, workdir_text):
    """{workDir} tokens replaced by the workDir path."""
    if isinstance(value, dict):
        return {key: fill_workdir(inner, workdir_text) for key, inner in value.items()}
    if isinstance(value, list):
        return [fill_workdir(inner, workdir_text) for inner in value]
    if isinstance(value, str) and value.startswith(WORKDIR_TOKEN):
        return workdir_text + value[len(WORKDIR_TOKEN):]
    return value


def get_dotted(data, dotted):
    """The value at a dotted path (no list steps), or None."""
    current = data
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def set_dotted(data, dotted, value):
    """Sets a value at a dotted path, creating dicts on the way; list steps are skipped."""
    if "[]" in dotted:
        return
    parts = dotted.split(".")
    current = data
    for part in parts[:-1]:
        if not isinstance(current.get(part), dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = value


def delete_dotted(data, dotted):
    """Removes the value at a dotted path (no list steps); nothing when it isn't there."""
    parts = dotted.split(".")
    current = data
    for part in parts[:-1]:
        if not isinstance(current, dict) or not isinstance(current.get(part), dict):
            return
        current = current[part]
    if isinstance(current, dict):
        current.pop(parts[-1], None)


@dataclass
class AppliedConfig:
    """What applying project.json did to one environment's config."""
    environment: str
    path: Path
    created: bool
    asks: List[str]
    clones: Dict[str, str]
    notes: List[str] = field(default_factory=list)


def parse_project_json(data, where):
    """project.json from the team repo, parsed and checked; LinkError naming the file (and line) when it can't be used.

    Nothing on this machine changes when it stops: the product is skipped with
    the message, the other products go on.
    """
    try:
        project = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except UnicodeDecodeError as error:
        raise LinkError(f"{where} in the team repo isn't UTF-8 text ({error}); ask the colleague who changed it "
                        "to fix it. Nothing here was changed") from error
    except ValueError as error:
        line = getattr(error, "lineno", None)
        at = f":{line}" if line else ""
        raise LinkError(f"{where}{at} in the team repo isn't valid JSON ({getattr(error, 'msg', error)}); ask the "
                        "colleague who changed it to fix it. Nothing here was changed") from error
    problem = project_json_problem(project)
    if problem:
        raise LinkError(f"{where} in the team repo can't be used: {problem}; ask the colleague who changed it to "
                        "fix it. Nothing here was changed")
    return project


def control_key(value):
    """The first key, at any depth, with a line break or another control character (None when there is none)."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if has_control(key):
                return key
            found = control_key(inner)
            if found is not None:
                return found
    elif isinstance(value, list):
        for inner in value:
            found = control_key(inner)
            if found is not None:
                return found
    return None


def unnameable_key(value):
    """The first key, at any depth, that a dotted path can't name (empty, or with . [ ] *), or None."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if not key or UNNAMEABLE_KEY.search(key):
                return key
            found = unnameable_key(inner)
            if found is not None:
                return found
    elif isinstance(value, list):
        for inner in value:
            found = unnameable_key(inner)
            if found is not None:
                return found
    return None


def project_json_problem(project):
    """Why a parsed project.json can't be applied (None when it can): its shape, the product and environment names."""
    if not isinstance(project, dict):
        return "it isn't a JSON object"
    odd_key = control_key(project)
    if odd_key is not None:
        return f"the key {json.dumps(odd_key)} has a line break or another control character"
    product = project.get("product")
    if product is not None:
        problem = simple_name_problem(product, "product")
        if problem:
            return problem
    environments = project.get("environments")
    if environments is None:
        return None
    if not isinstance(environments, dict):
        return "'environments' isn't an object"
    for name, shared in environments.items():
        problem = simple_name_problem(name, "environment")
        if problem:
            return problem
        if not isinstance(shared, dict):
            return f"environment {name} isn't an object"
        odd_key = unnameable_key(shared)
        if odd_key is not None:
            return (f"environment {name}: the key {json.dumps(odd_key)} is empty or has a dot, a bracket or a * "
                    "(QA_Agent names every setting by its dotted path)")
        personal = shared.get("personalFields")
        if personal is not None and (not isinstance(personal, list)
                                     or not all(isinstance(item, str) and not has_control(item)
                                                for item in personal)):
            return f"environment {name}: personalFields isn't a list of names"
        repos = shared.get("codeRepos")
        if repos is not None and not isinstance(repos, dict):
            return f"environment {name}: codeRepos isn't an object"
    return None


# Keys a colleague's project.json never sets on this machine: where the
# product lives, which skill it loads and which product and environment a
# config is (taken from the file's own name and this machine).
NEVER_FROM_TEAM = MACHINE_KEYS | {"product", "environment"}


def team_paths_left_out(value, workdir_text, at, found):
    """`value` without paths that would point outside the workDir; their dotted paths go into `found`.

    A colleague's project.json only holds {workDir}/... paths (build_project_json
    drops every other one as personal), so an absolute path, a ~ path or a
    {workDir} path with '..' in it is never written into a config here.
    """
    if isinstance(value, dict):
        kept = {}
        for key, inner in value.items():
            here = f"{at}.{key}" if at else key
            result = team_paths_left_out(inner, workdir_text, here, found)
            if result is not None:
                kept[key] = result
        return kept
    if isinstance(value, list):
        items = []
        for inner in value:
            result = team_paths_left_out(inner, workdir_text, f"{at}[]", found)
            if result is not None:
                items.append(result)
        return items
    if isinstance(value, str):
        if value.startswith(("/", "~")):
            found.add(at)
            return None
        if value.startswith(WORKDIR_TOKEN) and ".." in value[len(WORKDIR_TOKEN):].replace("\\", "/").split("/"):
            found.add(at)
            return None
    return value


def default_project_skill(workdir, skills):
    """projectSkill for a new config: the first shared skill in workDir/skills/."""
    if skills:
        return home_form(expand(workdir) / SKILLS_FOLDER / skills[0])
    return None


def is_login_value(dotted):
    """True for a password anywhere and an e-mail or username in a login or basicAuth block."""
    keys = dotted.split(".")
    if keys[-1] == "password":
        return True
    return keys[-1] in ("email", "username") and len(keys) > 1 and keys[-2] in LOGIN_BLOCKS


def apply_project_json(workdir, project, link, skills):
    """Writes the team's project facts into this machine's configs; personal values stay.

    An environment with no config here gets a new one in <workDir>/config/
    (linked into environments/), its personal fields REPLACE_ME, listed as
    asks. An environment only this machine has is left as it is.

    project.json comes from the team repo: it is checked first (shape, simple
    product and environment names, every new file inside <workDir>/config),
    and on any problem nothing is written (LinkError). Keys that belong to this
    machine (workDir, projectSkill, sharedRepo, product, environment) are never
    taken from it: the product name comes from this machine's configs, and
    only a first join (no config here yet) takes the team's (or the folder's), a path pointing outside the workDir is treated as personal,
    and a code repo URL that isn't https, ssh or git@ is left out with a note.
    """
    problem = project_json_problem(project)
    if problem:
        raise LinkError(f"the team's {PROJECT_JSON} can't be used: {problem}; nothing here was changed")
    existing = {}
    for path, data in product_configs(workdir):
        existing[environment_name(path, data)] = (path, data)
    if existing:
        # The product name is this machine's: .env.project.<product> and every config file follow it.
        product = product_name(workdir)
    else:
        product = str(project.get("product") or expand(workdir).name)
    config_dir = expand(workdir) / "config"
    planned = {}
    for name in (project.get("environments") or {}):
        if name in existing:
            continue
        problem = simple_name_problem(product, "product name")
        if problem:
            raise LinkError(f"the team's {PROJECT_JSON} can't be used: {problem}; nothing here was changed")
        real = config_dir / f"{product}-{name}.json"
        if not is_inside(real, config_dir) or real.is_symlink():
            raise LinkError(f"the config for environment {name} would be written to {real}, outside "
                            f"{config_dir} (a symbolic link on the way); nothing here was changed")
        planned[name] = real
    workdir_text = home_form(workdir)
    results = []
    for name, shared in (project.get("environments") or {}).items():
        old_path, old = existing.get(name, (None, {}))
        notes = []
        left_out = set()
        body = {key: value for key, value in shared.items()
                if key not in ("personalFields", "codeRepos") and key not in NEVER_FROM_TEAM}
        ignored = sorted(key for key in shared if key in NEVER_FROM_TEAM)
        if ignored:
            notes.append(f"left out of the team's {PROJECT_JSON} for {name}: {', '.join(ignored)} (set on this "
                         "machine only)")
        body = team_paths_left_out(body, workdir_text, "", left_out)
        new = {"product": product, "environment": name, "workDir": workdir_text}
        skill = old.get("projectSkill") or default_project_skill(workdir, skills)
        if skill:
            new["projectSkill"] = skill
        new.update(fill_workdir(body, workdir_text))
        asks = []
        old_personal = set()
        strip_value({k: v for k, v in old.items() if k not in ("product", "environment")},
                    workdir, old_personal, {}, "")
        for dotted in sorted(left_out):
            notes.append(f"{name}: {dotted} in the team's {PROJECT_JSON} points outside the workDir; not taken "
                         "(a path outside the workDir is personal)")
        for dotted in sorted(set(shared.get("personalFields") or []) | old_personal | left_out):
            value = get_dotted(old, dotted)
            if value is not None:
                set_dotted(new, dotted, value)
            elif old_path is None and is_login_value(dotted):
                # A colleague's config still holds this login; here it goes to the project secrets file.
                asks.append(f"{dotted} (login data: save it in .env.project.<product> and name it here with "
                            f"{dotted.split('.')[-1]}Env)")
            elif old_path is None:
                set_dotted(new, dotted, REPLACE_ME)
                asks.append(dotted)
        clones = {}
        for dotted, url in (shared.get("codeRepos") or {}).items():
            if isinstance(url, str) and not url.startswith("-") and CODE_REPO_URL.fullmatch(url):
                clones[str(dotted)] = url
            else:
                notes.append(f"{name}: codeRepos {dotted} isn't an https, ssh or git@ URL; left out")
        if link is not None:
            new["sharedRepo"] = link.as_block()
        created = old_path is None
        if created:
            real = planned[name]
            write_config(real, new)
            ENV_DIR.mkdir(parents=True, exist_ok=True)
            link_path = ENV_DIR / real.name
            if link_path.is_symlink() and os.path.realpath(str(link_path)) != os.path.realpath(str(real)):
                target = printable(os.readlink(str(link_path)))
                notes.append(f"{link_path} already links to {target}; left as it is, link it "
                             f"to {real} by hand when that one is stale")
            elif link_path.exists() and not link_path.is_symlink():
                notes.append(f"{link_path} is already a file; left as it is (the new config is {real})")
            elif not link_path.is_symlink():
                link_path.symlink_to(real)
            old_path = link_path
        else:
            write_config(old_path, new)
        results.append(AppliedConfig(environment=name, path=old_path, created=created, asks=asks,
                                     clones=clones, notes=notes))
    return results


# ---------------------------------------------------------------- the sync record

@dataclass
class SyncRecord:
    """What this machine last agreed with the team branch for one product."""
    workdir: Path
    url: str = ""
    path: str = ""
    branch: str = ""
    commit: Optional[str] = None
    synced_at: Optional[str] = None
    files: Dict[str, Dict[str, str]] = field(default_factory=dict)
    published: List[dict] = field(default_factory=list)
    offered_on: Optional[str] = None
    pending_entry: Optional[dict] = None
    # Environments a colleague removed from the team repo that stay on this
    # machine: {name: {"fingerprint": ..., "decided": bool}}. Undecided ones
    # wait for the user's answer; both are left out of project.json while
    # their config is unchanged.
    local_only: Dict[str, dict] = field(default_factory=dict)
    # Fields a colleague changed in project.json while this machine keeps its own
    # value (every field off TEAM_ALLOWED; see the design note at the top):
    # {environment: {field: {"local": value, "team": value, "decided": bool}}}. The
    # field WHOLE_ENVIRONMENT ("*") is an environment new on this machine, its
    # "team" the whole body. Undecided ones wait for the user's answer; a decided
    # one (kept) isn't asked again until the team's value changes once more.
    team_changes: Dict[str, Dict[str, dict]] = field(default_factory=dict)

    def held_agreed(self):
        """{environment: {field: (this machine's value, the team's value)}} for build_project_json."""
        return {name: {dotted: (entry.get("local"), entry.get("team")) for dotted, entry in fields.items()}
                for name, fields in self.team_changes.items()}

    def undecided_changes(self):
        """[(environment, field)] of the colleagues' changes that still wait for the user's answer."""
        return sorted((name, dotted) for name, fields in self.team_changes.items()
                      for dotted, entry in fields.items() if not entry.get("decided"))

    def leave_out(self):
        """{environment: fingerprint} for build_project_json."""
        return {name: entry.get("fingerprint") for name, entry in self.local_only.items()}

    def undecided_environments(self):
        """Environments removed in the team repo that still wait for the user's answer."""
        return sorted(name for name, entry in self.local_only.items() if not entry.get("decided"))

    def knows(self):
        """True after a first sync on this machine."""
        return self.commit is not None

    def base_sha(self, key):
        """The agreed hash of one file, or None."""
        entry = self.files.get(key)
        if entry:
            return entry.get("sha")
        return None

    def published_sha(self, key):
        """The hash this machine last sent for a file in a pull request still waiting, or None."""
        for request in reversed(self.published):
            if key in request.get("files", {}):
                return request["files"][key]
        return None

    def request_for(self, key):
        """The waiting pull request that holds this file, or None."""
        for request in reversed(self.published):
            if key in request.get("files", {}):
                return request
        return None


def record_path(workdir):
    """The sync record file of one workDir."""
    resolved = str(expand(workdir).resolve())
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:10]
    return SYNC_DIR / f"{Path(resolved).name}-{digest}.json"


def load_record(workdir, link):
    """The product's sync record; an empty one when there is none or it was for another repo or folder."""
    path = record_path(workdir)
    empty = SyncRecord(workdir=expand(workdir))
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return empty
    if not same_remote(data.get("url", ""), link.url) or data.get("path") != link.path:
        return empty
    return SyncRecord(workdir=expand(workdir), url=data.get("url", ""), path=data.get("path", ""),
                      branch=data.get("branch", ""), commit=data.get("commit"), synced_at=data.get("syncedAt"),
                      files=data.get("files") or {}, published=data.get("published") or [],
                      offered_on=data.get("offeredOn"), pending_entry=data.get("pendingEntry"),
                      local_only=data.get("localOnly") or {},
                      team_changes=team_changes_of(data))


def team_changes_of(data):
    """The record's teamChanges; a record written before them keeps its secretsTargets as `secrets` changes."""
    changes = data.get("teamChanges")
    if not isinstance(changes, dict):
        changes = {}
    for name, entry in (data.get("secretsTargets") or {}).items():
        if isinstance(entry, dict):
            changes.setdefault(name, {}).setdefault("secrets", entry)
    return changes


def move_record(workdir, old, new):
    """Keeps the sync record when a product moves to another folder of the same repo (a renamed folder).

    The files keep their agreed hashes under the new folder's names, so a
    folder a colleague only renamed compares as in step, and nothing of this
    machine counts as removed. Pull requests sent to the old folder are
    forgotten. Returns True when a record was moved.
    """
    if old is None or not same_remote(old.url, new.url) or old.path == new.path:
        return False
    record = load_record(workdir, old)
    if not record.knows():
        return False
    names = {old.folder_name(name): new.folder_name(name) for name in SHARED_FOLDER_NAMES}
    head = clone_head(new.clone)
    files = {}
    for key, entry in record.files.items():
        first, slash, rest = key.partition("/")
        if slash and first in names:
            key = f"{names[first]}/{rest}"
        entry = dict(entry)
        team_file = new.product_root() / key
        if team_file.is_file():
            data = team_file.read_bytes()
            if key == PROJECT_JSON:
                try:
                    data = canonical_json(json.loads(data.decode("utf-8")))
                except ValueError:
                    pass
            if sha_of(data) == entry.get("sha"):
                entry["commit"] = head   # the agreed version is now found under the new folder
        files[key] = entry
    record.files = files
    record.published = []
    record.pending_entry = None
    save_record(record, new)
    return True


def save_record(record, link):
    """Writes the sync record (hashes and commits only, never file content)."""
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "workDir": str(record.workdir),
        "url": link.url,
        "path": link.path,
        "branch": link.branch,
        "commit": record.commit,
        "syncedAt": record.synced_at,
        "files": record.files,
        "published": record.published,
        "offeredOn": record.offered_on,
        "pendingEntry": record.pending_entry,
        "localOnly": record.local_only,
        "teamChanges": record.team_changes,
        "notes": "What this machine last agreed with the team knowledge repo (knowledge_sync.py). "
                 "files: the agreed sha256 of each shared file and the team commit it came from. "
                 "published: this machine's pull requests still waiting. pendingEntry: this product's "
                 "products.json entry, sent with the next publish until the team repo has it. "
                 "localOnly: environments a colleague removed from the team repo that stay here "
                 "(decided false: the user wasn't asked yet), left out of project.json while unchanged. "
                 "teamChanges: per environment, the settings a colleague changed in project.json while this "
                 "machine keeps its own value (every setting except notes and a few labels; \"*\" is a whole "
                 "environment not set up here yet; decided false: the user wasn't asked yet; true: kept for "
                 "that team value).",
    }
    write_atomic(record_path(record.workdir), json.dumps(data, indent=2) + "\n")


def clone_head(clone):
    """The commit the clone's checked-out branch points at."""
    return git_ok(clone, "rev-parse", "HEAD").strip()


def check_clone(link) -> Tuple[bool, str]:
    """(ok, why not) for the clone: it exists, is a git checkout, sits on the team branch."""
    if not (link.clone / ".git").exists():
        return False, f"{link.clone} is not a clone of the team repo"
    current = git(link.clone, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if current != link.branch:
        return False, f"{link.clone} is on branch {current}, not the team branch {link.branch}"
    return True, ""


def link_skill(skill_folder):
    """Links a project skill into ~/.claude/skills/ (an existing link or folder is left as it is)."""
    SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    target = SKILLS_DIR / skill_folder.name
    if target.exists() or target.is_symlink():
        return False
    target.symlink_to(skill_folder)
    return True
