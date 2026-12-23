#!/usr/bin/env python3
"""Finds test-account logins (e-mails, usernames) written in plain text in a
product's shared knowledge and moves them into the product's project secrets
file (migration 034). Never prints a login or any other secret value: every
report names variables, files, lines and short ids only, and a line shown for
context has every login and every project secret masked.

Why: testing-knowledge/, domain-knowledge/ and the project skill go to the
team knowledge repo. A password was already only a variable name there, but
setup.md rows and account lists often kept the e-mail next to it. Now every
account's login is its own variable in <workDir>/.env.project.<product>, next
to its password (ACME_STAGE_AUDITOR_EMAIL with ACME_STAGE_AUDITOR_PASSWORD,
or _USERNAME for a username login), one pair per account even when two
accounts share a value, and the text names the variable.

Searched: testing-knowledge/, domain-knowledge/ and the project skill folder
(`projectSkill`) of every working directory in the product configs, text
files only. Found:
  - known: the value of a login variable the product already has (emailEnv,
    usernameEnv or passwordEnv in a config, or a setup.md row ending in
    _EMAIL, _USERNAME or _LOGIN) written in the text;
  - e-mail: any other e-mail address. It may be a login or not (a support
    address, a sample in a spec): the user decides, per id.
  - field: a `login` block with passwordEnv but no emailEnv or usernameEnv.

Usage:
  plain_logins.py scan [--product NAME]
      per working directory: each login found (id, known variable or the
      proposed one and why, every file:line, the masked line) and each login
      block without a login variable; exit 1 when anything is left to do
  plain_logins.py apply --workdir DIR --confirmed [--name ID=VARIABLE]... [--keep ID]...
                        [--add-fields] [--field FILE:FIELD=VARIABLE]... [--dry-run]
      known logins: the text gets the variable name in backticks instead.
      --name ID=VARIABLE: an e-mail the user said is a login: its value is
      saved under VARIABLE in the project file (stopped, exit 3, when VARIABLE
      already holds another value), then replaced in the text; a setup.md
      row is added for a new name. --keep ID: not a login, left as it is and
      not reported again (only a hash is kept, in
      ~/.claude/environments/plain-logins/kept.json). An e-mail with neither
      is left and reported. --add-fields: each login block without a login
      variable gets emailEnv (usernameEnv when its method says username) with
      the proposed name, or the one from --field, an empty line in the
      project file for the user to fill, and a setup.md row.

Ids are the first 8 hex digits of the value's SHA-256, so they stay the same
between scan and apply. Exit codes: 0 done (scan: nothing to do), 1 usage
problem or (scan) something to do, 3 a variable holds another value
(nothing written). Stdlib only, works on macOS system Python 3.9.
"""
import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent.parent / "configure-project" / "scripts"))
import config_passwords as cp  # noqa: E402
import env_secrets  # noqa: E402

EXIT_OK = 0
EXIT_TODO = 1
EXIT_USAGE = 1
EXIT_CONFLICT = 3

KNOWLEDGE_FOLDERS = ("testing-knowledge", "domain-knowledge")
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".sh", ".sql", ".yaml", ".yml", ".csv", ".js", ".ts", ".http"}
SKIPPED_FOLDERS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
IDENTITY_SUFFIXES = ("_EMAIL", "_USERNAME", "_LOGIN")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PASSWORD_NAME = re.compile(r"\b([A-Z][A-Z0-9_]*)_PASSWORD\b")
SHORTEST_VALUE = 3            # a known login shorter than this is too likely to match by chance
SHORTEST_MASKED_SECRET = 4
LONGEST_CONTEXT = 160
KEPT_FILE = Path("plain-logins") / "kept.json"   # a subfolder: top-level *.json files are product configs


@dataclass
class Workdir:
    """One working directory and what the scan needs from its configs (names, never values)."""
    path: Path
    product: str
    configs: List[Tuple[Path, dict]]
    environments: List[str]
    skill_dirs: List[Path]


@dataclass
class Login:
    """One login value found in the text (the value is never printed)."""
    id: str
    value: str
    known: Optional[str]                 # the variable already holding it
    proposed: Optional[str] = None       # for an e-mail without a variable
    reason: str = ""
    places: List[Tuple[Path, int]] = field(default_factory=list)
    contexts: List[str] = field(default_factory=list)


@dataclass
class MissingField:
    """A login block with passwordEnv but no emailEnv or usernameEnv."""
    config: Path
    path: List[str]                      # keys down to the login block
    key: str                             # emailEnv or usernameEnv
    proposed: str
    reason: str
    environment: str

    @property
    def label(self):
        return f"{self.config.name}:{'.'.join(self.path)}"


def login_id(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- where to look

def workdirs(product=None):
    """Every working directory of the product configs, one entry per folder."""
    found = {}
    for path in sorted(env_secrets.environments_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("workDir"), str) or not data["workDir"]:
            continue
        name, environment, workdir = cp.config_identity(path, data)
        if product and name.lower() != product.lower():
            continue
        key = str(workdir.resolve())
        entry = found.setdefault(key, Workdir(path=workdir, product=name, configs=[], environments=[], skill_dirs=[]))
        entry.configs.append((path, data))
        if environment not in entry.environments:
            entry.environments.append(environment)
        skill = data.get("projectSkill")
        if isinstance(skill, str) and skill:
            skill_dir = Path(skill).expanduser()
            if not skill_dir.is_absolute():
                skill_dir = workdir / skill_dir
            if skill_dir.is_dir() and skill_dir not in entry.skill_dirs:
                entry.skill_dirs.append(skill_dir)
    return list(found.values())


def text_files(workdir):
    """The text files of the shared knowledge folders and the project skill, sorted."""
    roots = [workdir.path / folder for folder in KNOWLEDGE_FOLDERS] + workdir.skill_dirs
    files = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if any(part in SKIPPED_FOLDERS for part in path.parts):
                continue
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and path not in files:
                files.append(path)
    return files


# ---------------------------------------------------------------- what is a login

def identity_names(workdir):
    """Login variables: emailEnv, usernameEnv and passwordEnv in configs, setup.md rows ending in _EMAIL etc.

    A password of a login variable written in the text is found too and replaced the same way.
    """
    names = []
    for _path, data in workdir.configs:
        for _dotted, name in env_secrets.login_variables(data):
            if name not in names:
                names.append(name)
    for name, _level in env_secrets.setup_rows(workdir.path) or []:
        if name.endswith(IDENTITY_SUFFIXES) and name not in names:
            names.append(name)
    return names


def project_values(workdir):
    try:
        return env_secrets.parse(env_secrets.project_file(workdir.path))
    except env_secrets.ProductNotFound:
        return {}


def known_logins(workdir, values):
    """{value: name} of the product's login variables that have a value."""
    known = {}
    for name in identity_names(workdir):
        value = (values.get(name) or "").strip()
        if len(value) >= SHORTEST_VALUE and value not in known:
            known[value] = name
    return known


def value_pattern(value):
    """The value as a whole word: not part of a longer e-mail, name or address."""
    return re.compile(r"(?<![\w.@+-])" + re.escape(value) + r"(?![\w@-]|\.\w)")


def masked(line, values):
    """The line with every given value replaced by <login ID> or <secret>, shortened."""
    text = line.strip()
    for value, label in sorted(values.items(), key=lambda item: -len(item[0])):
        text = text.replace(value, label)
    text = EMAIL.sub(lambda match: f"<login {login_id(match.group(0))}>", text)
    if len(text) > LONGEST_CONTEXT:
        text = text[:LONGEST_CONTEXT] + "..."
    return text


def kept_hashes(workdir):
    path = env_secrets.environments_dir() / KEPT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data.get(str(workdir.path.resolve()), []))


def save_kept(workdir, ids):
    path = env_secrets.environments_dir() / KEPT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(workdir.path.resolve())
    data[key] = sorted(set(data.get(key, [])) | set(ids))
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def propose_for_email(workdir, value, line):
    """(name, reason) for an e-mail with no variable, or (None, why it must be asked)."""
    password = PASSWORD_NAME.search(line)
    if password:
        return f"{password.group(1)}_EMAIL", f"the variable {password.group(1)}_PASSWORD on the same line"
    role = cp.role_from_identity(value)
    environment = None
    if len(workdir.environments) == 1:
        environment = workdir.environments[0]
    else:
        for candidate in workdir.environments:
            if re.search(r"\b" + re.escape(candidate) + r"\b", line, re.IGNORECASE):
                environment = candidate
                break
    if role and environment:
        name = cp.join_name(cp.variable_part(workdir.product), cp.variable_part(environment), role, "EMAIL")
        return name, f"the role {role} its e-mail names, environment {environment}"
    return None, "ask whose account it is and on which environment"


def find(workdir):
    """(logins, missing fields) for one working directory; values stay inside."""
    values = project_values(workdir)
    known = known_logins(workdir, values)
    kept = kept_hashes(workdir)
    masks = {value: f"<login {login_id(value)}>" for value in known}
    for name, value in values.items():
        if value and len(value) >= SHORTEST_MASKED_SECRET and value not in masks:
            masks[value] = "<secret>"
    patterns = {value: value_pattern(value) for value in known}
    logins: Dict[str, Login] = {}
    for path in text_files(workdir):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(lines, 1):
            seen_here = set()
            for value, name in known.items():
                if patterns[value].search(line):
                    login = logins.setdefault(value, Login(id=login_id(value), value=value, known=name))
                    login.places.append((path, number))
                    login.contexts.append(masked(line, masks))
                    seen_here.add(value)
            for match in EMAIL.finditer(line):
                value = match.group(0)
                if value in seen_here or value in known or login_id(value) in kept:
                    continue
                seen_here.add(value)
                login = logins.get(value)
                if login is None:
                    proposed, reason = propose_for_email(workdir, value, line)
                    login = Login(id=login_id(value), value=value, known=None, proposed=proposed, reason=reason)
                    logins[value] = login
                login.places.append((path, number))
                login.contexts.append(masked(line, masks))
    return list(logins.values()), missing_fields(workdir)


def login_blocks(node, path=()):
    """(path, block) of every dict under a "login" key."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "login" and isinstance(value, dict):
                found.append((list(path) + [key], value))
            elif isinstance(value, (dict, list)):
                found += login_blocks(value, tuple(path) + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += login_blocks(value, tuple(path) + (str(index),))
    return found


def missing_fields(workdir):
    found = []
    for config, data in workdir.configs:
        _name, environment, _workdir = cp.config_identity(config, data)
        for path, block in login_blocks(data):
            password = block.get("passwordEnv")
            if not isinstance(password, str) or "emailEnv" in block or "usernameEnv" in block:
                continue
            method = str(block.get("method") or "").lower()
            key, what = ("usernameEnv", "USERNAME") if "username" in method else ("emailEnv", "EMAIL")
            base = password[:-len("_PASSWORD")] if password.endswith("_PASSWORD") else password
            found.append(MissingField(config=config, path=path, key=key, proposed=f"{base}_{what}",
                                      reason=f"next to passwordEnv {password}", environment=environment))
    return found


# ---------------------------------------------------------------- scan

def relative(workdir, path):
    try:
        return str(path.relative_to(workdir.path))
    except ValueError:
        return str(path)


def describe(workdir, logins, fields):
    print(f"workDir: {workdir.path} (product {workdir.product})")
    try:
        print(f"  project file: {env_secrets.project_file(workdir.path)}")
    except env_secrets.ProductNotFound:
        pass
    if not logins and not fields:
        print("  nothing found: no login in plain text, every login block names its login variable")
        return
    for login in logins:
        places = ", ".join(f"{relative(workdir, path)}:{line}" for path, line in login.places)
        if login.known:
            print(f"  {login.id}  known: the value of {login.known}; replace with `{login.known}` in "
                  f"{len(login.places)} place(s): {places}")
        else:
            proposal = f"proposed {login.proposed} ({login.reason})" if login.proposed else login.reason
            print(f"  {login.id}  e-mail with no variable, {len(login.places)} place(s): {places}; {proposal}")
        for context in login.contexts[:3]:
            print(f"      | {context}")
    for missing in fields:
        print(f"  field  {missing.label} has passwordEnv but no login variable: add {missing.key} = "
              f"{missing.proposed} ({missing.reason})")


def command_scan(product):
    todo = False
    found_any = False
    for workdir in workdirs(product):
        found_any = True
        logins, fields = find(workdir)
        describe(workdir, logins, fields)
        todo = todo or bool(logins or fields)
    if not found_any:
        print("no product config with a workDir: nothing to scan")
    return EXIT_TODO if todo else EXIT_OK


# ---------------------------------------------------------------- apply

def replace_in_text(text, value, name):
    """The text with the value as `NAME` (a value already in backticks keeps one pair)."""
    pattern = value_pattern(value)
    text = re.sub(r"`" + re.escape(value) + r"`", f"`{name}`", text)
    return pattern.sub(f"`{name}`", text)


def setup_row(name, environment, what):
    return f"| `{name}` | project | {environment} | {what} | Ask the team (1Password item, or the account owner) | - |"


def parse_pairs(items, flag):
    pairs = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"{flag} needs ID=VARIABLE, got {item!r}")
        left, right = item.split("=", 1)
        if not env_secrets.VALID_NAME.match(right):
            raise SystemExit(f"{flag}: {right!r} is not a valid variable name")
        pairs[left.strip()] = right.strip()
    return pairs


def environment_of(workdir, name):
    for environment in workdir.environments:
        if f"_{cp.variable_part(environment)}_" in f"_{name}_":
            return environment
    return workdir.environments[0] if len(workdir.environments) == 1 else "all"


def command_apply(arguments):
    if not arguments.confirmed:
        return cp.not_confirmed("apply")
    target = Path(arguments.workdir).expanduser().resolve()
    matches = [workdir for workdir in workdirs() if workdir.path.resolve() == target]
    if not matches:
        print(f"no product config has workDir {target}", file=sys.stderr)
        return EXIT_USAGE
    workdir = matches[0]
    names = parse_pairs(arguments.name, "--name")
    overrides = parse_pairs(arguments.field, "--field")
    keep = set(arguments.keep or [])
    logins, fields = find(workdir)
    project_path = env_secrets.project_file(workdir.path)
    values = project_values(workdir)

    moves = {}                                   # value -> variable
    new_names = []
    left = []
    for login in logins:
        if login.known:
            moves[login.value] = login.known
        elif login.id in names:
            name = names[login.id]
            current = (values.get(name) or "").strip()
            if current and current != login.value:
                print(f"stopped: {name} already holds another value in {project_path.name}; "
                      f"choose another name for {login.id} (nothing written)")
                return EXIT_CONFLICT
            moves[login.value] = name
            if not current:
                new_names.append((login, name))
        elif login.id not in keep:
            left.append(login)

    if arguments.dry_run:
        print("dry run, nothing written:")
    rows = []
    for login, name in new_names:
        places = ", ".join(sorted({relative(workdir, path) for path, _line in login.places}))
        print(f"  save {login.id} as {name} in {project_path.name}")
        rows.append((name, setup_row(name, environment_of(workdir, name),
                                     f"Login e-mail of the test account this name says, moved out of {places}; "
                                     f"its password: the matching _PASSWORD row")))
        if not arguments.dry_run:
            env_secrets.set_value(name, login.value, project_path)
            if env_secrets.parse(project_path).get(name) != login.value:
                print(f"stopped: {name} doesn't read back the same from {project_path.name}")
                return EXIT_CONFLICT

    changed_files = []
    for path in text_files(workdir):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new_text = text
        for value, name in sorted(moves.items(), key=lambda item: -len(item[0])):
            new_text = replace_in_text(new_text, value, name)
        if new_text != text:
            changed_files.append(relative(workdir, path))
            if not arguments.dry_run:
                path.write_text(new_text, encoding="utf-8")
    for file_name in changed_files:
        print(f"  text: {file_name} names the variables instead of the logins")

    added_fields = []
    if arguments.add_fields:
        for missing in fields:
            name = overrides.get(missing.label, missing.proposed)
            print(f"  config: {missing.label}.{missing.key} = {name}")
            added_fields.append(name)
            rows.append((name, setup_row(name, missing.environment,
                                         f"Login of the test account whose password is in "
                                         f"`{missing.label.split(':', 1)[1]}.passwordEnv`, used in config "
                                         f"`{missing.label.split(':', 1)[1]}.{missing.key}`")))
            if not arguments.dry_run:
                data = json.loads(missing.config.read_text(encoding="utf-8"))
                block = data
                for key in missing.path:
                    block = block[int(key)] if isinstance(block, list) else block[key]
                block[missing.key] = name
                cp.write_config(missing.config, data)
        if added_fields and not arguments.dry_run:
            added, _already = env_secrets.add_names(added_fields, project_path)
            for name in added:
                print(f"  {project_path.name}: {name}= added empty, for the user to fill in")

    if not arguments.dry_run:
        if rows and (workdir.path / env_secrets.SETUP_FILE).is_file():
            for name in cp.add_setup_rows(workdir.path, rows):
                print(f"  setup.md: row added for {name}")
        if keep:
            save_kept(workdir, keep)
        if moves or added_fields:
            cp.add_log_line(workdir.path, "setup: test-account logins moved out of the text into "
                                          f"{project_path.name}, the text names the variables (migration 034)")
    for login in keep:
        print(f"  {login} kept as it is (not a login)")
    for login in left:
        print(f"  {login.id} left: no --name or --keep given")
    print(f"done: {len(moves)} login(s) replaced in {len(changed_files)} file(s), "
          f"{len(new_names)} saved, {len(added_fields)} config field(s) added"
          + (" (dry run)" if arguments.dry_run else ""))
    return EXIT_OK


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan")
    scan.add_argument("--product")
    apply = commands.add_parser("apply")
    apply.add_argument("--workdir", required=True)
    apply.add_argument("--confirmed", action="store_true")
    apply.add_argument("--name", action="append")
    apply.add_argument("--keep", action="append")
    apply.add_argument("--add-fields", action="store_true")
    apply.add_argument("--field", action="append")
    apply.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv):
    arguments = parse_arguments(argv)
    if arguments.command == "scan":
        return command_scan(arguments.product)
    return command_apply(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
