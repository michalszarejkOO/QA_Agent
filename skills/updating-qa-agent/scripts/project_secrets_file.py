#!/usr/bin/env python3
"""Renames a product's secrets file from <workDir>/.env.local to
<workDir>/.env.project.<product> (migration 033). Never prints a value: every
report names variables only, and values are moved inside this script.

Why: the user's own file is ~/.claude/environments/.env.local, so the same
name on two levels made it easy to put a personal token into the product's
file, which then went to the team's 1Password item. The new name says whose
file it is, and `project` in the middle keeps it apart from the tested app's
own .env.local or .env.<mode> when the workDir is also the app's repo.

Usage:
  project_secrets_file.py scan
      one block per working directory of the product configs: the new file
      name, whether the old .env.local and the new file exist, whose the old
      file looks like (qa-agent, mixed, unknown), names that look personal,
      names that differ when both files exist, the .gitignore line, and the
      product's files that still mention .env.local; exit 1 when any
      working directory still needs the migration
  project_secrets_file.py apply --workdir DIR [--rename | --only-known | --app-file]
                                [--prefer-old NAME]... [--prefer-new NAME]...
                                [--move-personal [--replace-user NAME]...] [--gitignore] [--dry-run]
      --rename        moves the whole old file to the new name (mode 600); when
                      the new file exists too, adds the names it lacks and
                      deletes the old file. A name holding different values in
                      the two files needs --prefer-old NAME or --prefer-new NAME
      --only-known    moves only the names the product's configs or setup.md
                      know into the new file and leaves the rest of the old
                      file (the app's own variables) where it is
      --app-file      the old file is the app's: leaves it and creates the
                      empty new file, so the scripts stop pointing at it
      --move-personal moves personal names (env_secrets.py "Personal names")
                      from the new file to ~/.claude/environments/.env.local;
                      one your own file holds with another value stays unless
                      --replace-user NAME
      --gitignore     adds `.env.project.*` (relative to the repo root) to the
                      .gitignore of the git repo the workDir is in, unless
                      already ignored

Exit codes: 0 done (scan: nothing left to do), 1 usage problem or (scan)
something left to do, 3 a decision is needed (nothing written).
Stdlib only, works on macOS system Python 3.9.
"""
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS.parent.parent / "configure-project" / "scripts"))
import env_secrets  # noqa: E402

env_secrets.NOTE_OLD_FILE = False   # this script reports the old file itself

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_DECISION = 3

QA_AGENT_HEADERS = ("# Secrets for QA_Agent", "# Project secrets for QA_Agent")
MENTION_FOLDERS = ("testing-knowledge", "skills")
MENTION_SUFFIXES = {".md", ".py", ".sh", ".txt", ".json", ".js", ".ts"}
SKIPPED_FOLDERS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


@dataclass
class Workdir:
    """What the migration needs to know about one working directory, names only."""
    path: Path
    product: str
    new: Path
    old: Path
    old_names: List[str] = field(default_factory=list)
    new_names: List[str] = field(default_factory=list)
    known: List[str] = field(default_factory=list)
    unknown: List[str] = field(default_factory=list)
    owner: str = ""
    personal: Dict[str, str] = field(default_factory=dict)
    differing: List[str] = field(default_factory=list)
    repo_root: Optional[Path] = None
    ignore_line: Optional[str] = None
    ignored: bool = True
    mentions: List[str] = field(default_factory=list)

    def needs_file_step(self):
        return self.old.is_file() and not self.new.exists()

    def needs_merge(self):
        return self.old.is_file() and self.new.is_file() and bool(set(self.old_names) - set(self.new_names))


def workdirs():
    """Every distinct working directory of the product configs, as (path, product or error)."""
    seen = {}
    for path in sorted(env_secrets.environments_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("workDir"), str):
            continue
        resolved = str(Path(data["workDir"]).expanduser().resolve())
        seen.setdefault(resolved, data["workDir"])
    return [Path(original).expanduser() for original in seen.values()]


def has_qa_agent_header(text):
    """True when the file starts with the header env_secrets.py or project_secrets.py writes."""
    for line in text.splitlines()[:3]:
        if line.startswith(QA_AGENT_HEADERS):
            return True
    return False


def git(workdir, *arguments):
    return subprocess.run(["git", "-C", str(workdir)] + list(arguments), capture_output=True, text=True)


def gitignore_state(workdir, new_name):
    """(repo root, line to add, already ignored) for the workDir; (None, None, True) outside a git repo."""
    if not workdir.is_dir():
        return None, None, True
    top = git(workdir, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return None, None, True
    root = Path(top.stdout.strip())
    ignored = git(workdir, "check-ignore", "-q", new_name).returncode == 0
    relative = workdir.resolve().relative_to(root.resolve())
    if str(relative) in ("", "."):
        line = "/.env.project.*"
    else:
        line = f"{relative.as_posix()}/.env.project.*"
    return root, line, ignored


# A line that names the product's own file the old way: {workDir}/.env.local,
# <workDir>/.env.local, {WORK_DIR}/.env.local, "the product .env.local",
# "project `.env.local`". Not the user's own file, another repo's (an app's
# ucp-automation-tests/.env.local, "this repo's .env.local") or prose about
# the old name: those stay as they are.
PRODUCT_FILE_MENTION = re.compile(
    r"(?:\{workDir\}|<workDir>|\{WORK_DIR\}|\bWORKDIR)/\.env\.local"
    r"|\b(?:product|project)(?:'s)?\s+`?\.env\.local",
    re.IGNORECASE,
)
# History: a log keeps the name it had when the line was written.
HISTORY_FILE_NAMES = {"log.md"}


def mentions_of_old_name(workdir):
    """file:line of the product's knowledge and skill files that still name the product's file .env.local."""
    found = []
    for folder_name in MENTION_FOLDERS:
        folder = workdir / folder_name
        if not folder.is_dir():
            continue
        for root, folders, files in os.walk(folder):
            folders[:] = [name for name in folders if name not in SKIPPED_FOLDERS]
            for file_name in files:
                path = Path(root) / file_name
                if path.suffix not in MENTION_SUFFIXES or path.is_symlink() \
                        or path.name in HISTORY_FILE_NAMES:
                    continue
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except (OSError, UnicodeDecodeError):
                    continue
                for number, line in enumerate(lines, 1):
                    if PRODUCT_FILE_MENTION.search(line):
                        found.append(f"{path.relative_to(workdir)}:{number}")
    return found


def inspect(workdir):
    """A Workdir with everything scan shows; raises ProductNotFound when the configs name no product."""
    product = env_secrets.product_of(workdir)
    info = Workdir(path=workdir, product=product, new=env_secrets.project_file(workdir),
                   old=env_secrets.old_project_file(workdir))
    old_text = info.old.read_text(encoding="utf-8") if info.old.is_file() else ""
    old_values = env_secrets.parse_text(old_text)
    new_values = env_secrets.parse(info.new)
    info.old_names = sorted(old_values)
    info.new_names = sorted(new_values)
    expected = {name for name, _level in env_secrets.setup_rows(workdir) or []}
    expected |= {name for name, _where in env_secrets.config_login_names(workdir)}
    info.known = [name for name in info.old_names if name in expected]
    info.unknown = [name for name in info.old_names if name not in expected]
    if not info.old.is_file():
        info.owner = ""
    elif has_qa_agent_header(old_text) or (info.old_names and not info.unknown):
        info.owner = "qa-agent"
    elif info.known:
        info.owner = "mixed"
    else:
        info.owner = "unknown"
    info.personal = env_secrets.personal_names(set(old_values) | set(new_values), workdir)
    info.differing = sorted(name for name in set(old_values) & set(new_values)
                            if old_values[name] and new_values[name] and old_values[name] != new_values[name])
    info.repo_root, info.ignore_line, info.ignored = gitignore_state(workdir, info.new.name)
    info.mentions = mentions_of_old_name(workdir)
    return info


def mode_of(path):
    return oct(path.stat().st_mode & 0o777)[2:] if path.exists() else "-"


def print_block(info):
    print(f"{info.path}  (product {info.product})")
    print(f"  new file: {info.new.name}  {'exists, mode ' + mode_of(info.new) if info.new.exists() else 'not there yet'}")
    if info.old.is_file():
        print(f"  old file: .env.local  exists, mode {mode_of(info.old)}, {len(info.old_names)} name(s), looks {info.owner}")
        print(f"    known from the configs or setup.md: {', '.join(info.known) or 'none'}")
        print(f"    not known: {', '.join(info.unknown) or 'none'}")
    else:
        print("  old file: .env.local  not there")
    if info.old.is_file() and info.new.is_file():
        only_old = sorted(set(info.old_names) - set(info.new_names))
        print(f"    only in the old file: {', '.join(only_old) or 'none'}")
        print(f"    different values in the two files: {', '.join(info.differing) or 'none'}")
    for name, why in sorted(info.personal.items()):
        print(f"  personal: {name} ({why})")
    if info.repo_root is None:
        print("  git: not inside a git repo")
    elif info.ignored:
        print(f"  git: {info.new.name} is ignored in {info.repo_root}")
    else:
        print(f"  git: NOT ignored; add to {info.repo_root / '.gitignore'}: {info.ignore_line}")
    for mention in info.mentions:
        print(f"  mentions .env.local: {mention}")


def command_scan():
    left = False
    folders = workdirs()
    if not folders:
        print("no product configs with a workDir")
        return EXIT_OK
    for workdir in folders:
        try:
            info = inspect(workdir)
        except env_secrets.ProductNotFound as error:
            print(f"{workdir}\n  {error}")
            left = True
            continue
        print_block(info)
        new_personal = env_secrets.personal_names(info.new_names, workdir)
        if info.needs_file_step() or info.needs_merge() or new_personal or not info.ignored or info.mentions:
            left = True
        print()
    print("something left to do" if left else "nothing left to do")
    return EXIT_USAGE if left else EXIT_OK


def write_like(path, text):
    """Writes a secrets file readable only by its owner."""
    env_secrets.write_private(path, text)


def do_rename(info, prefer_old, prefer_new, dry_run):
    """The old file into the new name, merging when the new one exists; returns a report line."""
    if not info.old.is_file():
        return "no old .env.local: nothing to rename"
    if not info.new.exists():
        if dry_run:
            return f"would rename .env.local to {info.new.name} (mode 600)"
        os.replace(info.old, info.new)
        os.chmod(info.new, 0o600)
        return f"renamed .env.local to {info.new.name} (mode {mode_of(info.new)})"
    undecided = [name for name in info.differing if name not in prefer_old and name not in prefer_new]
    if undecided:
        raise Decision(f"different values in .env.local and {info.new.name}: {', '.join(undecided)}; ask which "
                       "one works, then pass --prefer-old NAME or --prefer-new NAME for each")
    old_values = env_secrets.parse(info.old)
    new_text = info.new.read_text(encoding="utf-8")
    new_values = env_secrets.parse_text(new_text)
    changes = {}
    for name, value in old_values.items():
        if name not in new_values or (not new_values[name] and value):
            changes[name] = value
        elif name in prefer_old:
            changes[name] = value
    if dry_run:
        return f"would add {len(changes)} name(s) from .env.local to {info.new.name} and delete .env.local"
    write_like(info.new, env_secrets.replace_values(new_text, changes))
    merged = env_secrets.parse(info.new)
    for name, value in old_values.items():
        if value and name not in prefer_new and merged.get(name) != value:
            raise SystemExit(f"{name} doesn't read back the same from {info.new.name}; .env.local was kept")
    info.old.unlink()
    return f"added {', '.join(sorted(changes)) or 'nothing'} to {info.new.name}; deleted .env.local"


def do_only_known(info, dry_run):
    """Only the names QA_Agent knows move to the new file; the old file keeps the rest."""
    if not info.old.is_file() or not info.known:
        return "no known names in .env.local: nothing moved"
    old_text = info.old.read_text(encoding="utf-8")
    old_values = env_secrets.parse_text(old_text)
    new_text = info.new.read_text(encoding="utf-8") if info.new.is_file() else env_secrets.HEADER
    new_values = env_secrets.parse_text(new_text)
    clashing = [name for name in info.known
                if new_values.get(name) and old_values[name] and new_values[name] != old_values[name]]
    if clashing:
        raise Decision(f"different values in .env.local and {info.new.name}: {', '.join(clashing)}; fix one "
                       "file by hand first (env_secrets.py edit --workdir DIR)")
    if dry_run:
        return f"would move {', '.join(info.known)} to {info.new.name}; the rest stays in .env.local"
    mode = info.old.stat().st_mode & 0o777
    write_like(info.new, env_secrets.replace_values(new_text, {name: old_values[name] for name in info.known}))
    remaining = env_secrets.replace_values(old_text, {name: None for name in info.known})
    info.old.write_text(remaining, encoding="utf-8")
    os.chmod(info.old, mode)
    return f"moved {', '.join(info.known)} to {info.new.name}; the app's names stay in .env.local"


def do_app_file(info, dry_run):
    if info.new.exists():
        return f"{info.new.name} already exists; .env.local left as the app's"
    if dry_run:
        return f"would create an empty {info.new.name}; .env.local left as the app's"
    env_secrets.create_private(info.new)
    return f"created an empty {info.new.name}; .env.local left as the app's"


def do_move_personal(info, replace, dry_run):
    if dry_run:
        names = sorted(info.personal)
        if not names:
            return ["no personal names"]
        return [f"would move to {env_secrets.user_file()}: {', '.join(names)}"]
    names = sorted(env_secrets.personal_names(env_secrets.parse(info.new), info.path))
    if not names:
        return [f"no personal names in {info.new.name}"]
    lines = []
    moved, conflicts, _absent = env_secrets.move_to_user(names, info.path)
    if moved:
        lines.append(f"moved to {env_secrets.user_file()}: {', '.join(moved)}")
    for name in conflicts:
        if name in replace:
            env_secrets.move_to_user([name], info.path, replace=True)
            lines.append(f"moved to {env_secrets.user_file()}, replacing your value: {name}")
        else:
            lines.append(f"not moved: {name} (your own file holds another value; ask which one works, then "
                         f"--replace-user {name}, or delete the line from {info.new.name})")
    return lines


def do_gitignore(info, dry_run):
    if info.repo_root is None:
        return "not in a git repo: no .gitignore needed"
    if info.ignored:
        return f"{info.new.name} already ignored"
    gitignore = info.repo_root / ".gitignore"
    if dry_run:
        return f"would add to {gitignore}: {info.ignore_line}"
    text = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    if text and not text.endswith("\n"):
        text += "\n"
    gitignore.write_text(text + info.ignore_line + "\n", encoding="utf-8")
    ignored = git(info.path, "check-ignore", "-q", info.new.name).returncode == 0
    return f"added to {gitignore}: {info.ignore_line} ({'ignored now' if ignored else 'STILL NOT IGNORED, check it'})"


class Decision(Exception):
    """A choice the user has to make before anything is written."""


def values_after(arguments, flag):
    found = set()
    for position, argument in enumerate(arguments[:-1]):
        if argument == flag:
            found.add(arguments[position + 1])
    return found


def command_apply(arguments):
    if "--workdir" not in arguments or arguments.index("--workdir") + 1 >= len(arguments):
        print("apply needs --workdir DIR", file=sys.stderr)
        return EXIT_USAGE
    workdir = Path(arguments[arguments.index("--workdir") + 1]).expanduser()
    modes = [flag for flag in ("--rename", "--only-known", "--app-file") if flag in arguments]
    if len(modes) > 1:
        print("pick one of --rename, --only-known, --app-file", file=sys.stderr)
        return EXIT_USAGE
    dry_run = "--dry-run" in arguments
    info = inspect(workdir)
    report = []
    try:
        if "--rename" in modes:
            report.append(do_rename(info, values_after(arguments, "--prefer-old"),
                                    values_after(arguments, "--prefer-new"), dry_run))
        elif "--only-known" in modes:
            report.append(do_only_known(info, dry_run))
        elif "--app-file" in modes:
            report.append(do_app_file(info, dry_run))
    except Decision as decision:
        print(f"decision needed, nothing written: {decision}")
        return EXIT_DECISION
    if "--move-personal" in arguments:
        report += do_move_personal(info, values_after(arguments, "--replace-user"), dry_run)
    if "--gitignore" in arguments:
        report.append(do_gitignore(info, dry_run))
    print(f"{info.path}  (product {info.product})")
    for line in report:
        print(f"  {line}")
    if dry_run:
        print("dry run: nothing written")
    else:
        env_secrets.print_fill_in(info.path)
    return EXIT_OK


def main(arguments):
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return EXIT_OK
    try:
        if arguments[0] == "scan":
            return command_scan()
        if arguments[0] == "apply":
            return command_apply(arguments[1:])
    except env_secrets.ProductNotFound as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE
    print(f"unknown command: {arguments[0]} (scan, apply)", file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
