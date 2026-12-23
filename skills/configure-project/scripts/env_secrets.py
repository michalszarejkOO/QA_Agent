#!/usr/bin/env python3
"""Reads secrets from the two local env files, without ever printing a value
unless asked for one by name.

Two levels, both on this machine only, never in a repo:
  project  <workDir>/.env.local                          what belongs to one product
                                                         (test account passwords, peppers,
                                                         environment API keys, DB access)
  user     ~/.claude/environments/.env.local             what belongs to the person and works
           (or under $CLAUDE_CONFIG_DIR)                 in every project (Bitbucket, GitLab,
                                                         Figma, Postman tokens, the Jira API token
                                                         jira_assign.py uses)

A name is looked up in the project file first, then in the user file, so a
product can override a personal value (another account for one product).
Each product's testing-knowledge/setup.md lists the names it needs, what each
is for, where to get it and which level it goes into.

File format: one NAME=value per line; blank lines and lines starting with #
are skipped; an `export ` prefix and one pair of surrounding quotes are
removed.

Usage:
  env_secrets.py get NAME [--workdir DIR]       prints the value (for $(...) in a shell);
                                            exit 1 and a message on stderr if it's missing
  env_secrets.py where NAME... [--workdir DIR]  prints NAME: project | user | missing (never a value)
  env_secrets.py names [--workdir DIR]          every name in both files with its level (never a value)
  env_secrets.py init [--workdir DIR]           creates the missing files, empty, readable only by you
  env_secrets.py set NAME --workdir DIR         saves a value in the project file; the value comes from
  env_secrets.py set NAME --user                stdin, or a prompt that doesn't show it, never from the
                                            command line. --user saves it in the user file instead
  env_secrets.py missing --workdir DIR          the names neither file has a value for (never a value):
                                            rows of <workDir>/testing-knowledge/setup.md and the
                                            login variables (emailEnv, usernameEnv, passwordEnv) of
                                            the product configs whose workDir is DIR; exit 1 if any
  env_secrets.py add-names NAME... --workdir DIR
                                            appends an empty NAME= line to the project file for each
                                            name it doesn't have yet (creates the file, mode 600), so
                                            the user only types the values; never writes a value
  env_secrets.py edit --workdir DIR | --user    opens the file in the default text editor (macOS
                                            `open -t`, Linux `xdg-open`), creating it when missing

A name with an empty value (NAME=) counts as missing everywhere: get, where
and missing treat it as absent, and project_secrets.py never pushes it.

Without --workdir only the user file is read: the project level needs the
product's working directory named explicitly. A .env.local found in the
current folder or above it is never used, since it can belong to the app
under test (a Next.js or Vite project keeps its own .env.local).

From Python (a project skill's script):
  sys.path.insert(0, str(Path.home() / ".claude/skills/configure-project/scripts"))
  import env_secrets
  value = env_secrets.get("ACME_STAGE_PASSWORD_PEPPER", workdir=WORK_DIR)

A product config never holds a login or a password: `login.emailEnv`,
`login.usernameEnv`, `login.passwordEnv`, `basicAuth.usernameEnv` and
`basicAuth.passwordEnv` name the variables, and runs read the values with
`get NAME --workdir <workDir>` right before typing them.

Naming (configure-project references/testing-knowledge.md, setup.md): a
project name is SYSTEM_ENVIRONMENT_WHAT (ACME_STAGE_DB_PASSWORD), and for a
login WHAT names whose account it is, not the part of the app:
ACME_STAGE_AUDITOR_EMAIL, ACME_STAGE_AUDITOR_PASSWORD, never
ACME_STAGE_BACKOFFICE_PASSWORD; Basic Auth keeps ACME_STAGE_BASIC_AUTH_USERNAME.
The agent proposes a name with its reason and asks before saving one.

Stdlib only, works on macOS system Python 3.9.
"""
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

FILE_NAME = ".env.local"
SETUP_FILE = Path("testing-knowledge") / "setup.md"
VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
QUOTES = "\"'"


def user_file():
    """The person's own secrets file in the QA_Agent environments folder."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(config_dir).expanduser() / "environments" / FILE_NAME


def project_file(workdir=None):
    """The product's secrets file, <workdir>/.env.local; None without a workdir.

    There is no search from the current folder: the nearest .env.local can be
    the tested app's own file, so the project level is read only when the
    caller names the product's working directory.
    """
    if not workdir:
        return None
    return Path(str(workdir)).expanduser() / FILE_NAME


def parse_line(raw):
    """(name, value) from one line of an env file, or None for a blank line or a comment."""
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    if line.startswith("export "):
        line = line[len("export "):].strip()
    name, value = line.split("=", 1)
    name = name.strip()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in QUOTES:
        value = value[1:-1]
    return name, value


def parse_text(text):
    """NAME -> value from the text of an env file."""
    values = {}
    for raw in text.splitlines():
        parsed = parse_line(raw)
        if parsed is not None:
            name, value = parsed
            values[name] = value
    return values


def parse(path):
    """NAME -> value from one env file; an absent file gives an empty dict."""
    if path is None or not path.is_file():
        return {}
    return parse_text(path.read_text(encoding="utf-8"))


def filled(values):
    """Only the names that have a value: an empty NAME= line waits for the user and counts as missing."""
    return {name: value for name, value in values.items() if value}


def format_line(name, value):
    """One NAME=value line that parse_line reads back as exactly that value.

    A value with spaces at either end, or one that starts and ends with the
    same quote, is wrapped in double quotes, since parsing strips one pair.
    """
    if "\n" in value or "\r" in value:
        raise ValueError(f"{name}: a value can't span several lines")
    needs_quotes = value != value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in QUOTES:
        needs_quotes = True
    if needs_quotes:
        return f'{name}="{value}"'
    return f"{name}={value}"


def replace_values(text, changes):
    """The env file text with some names set or removed, everything else kept as it was.

    changes maps NAME to its new value, or to None to remove the name. A name
    already in the file is changed on its own line; a new one is appended.
    Comments, blank lines and the order of the other lines stay.
    """
    remaining = dict(changes)
    lines = []
    for raw in text.splitlines():
        parsed = parse_line(raw)
        if parsed is None or parsed[0] not in remaining:
            lines.append(raw)
            continue
        name = parsed[0]
        new_value = remaining.pop(name)
        if new_value is not None:
            lines.append(format_line(name, new_value))
    for name, new_value in remaining.items():
        if new_value is not None:
            lines.append(format_line(name, new_value))
    return "\n".join(lines) + "\n"


def write_private(path, text):
    """Writes the file readable only by its owner, replacing it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def levels(workdir=None):
    """The two files in lookup order, as (level, path, values)."""
    project = project_file(workdir)
    user = user_file()
    return [("project", project, parse(project)), ("user", user, parse(user))]


def where(name, workdir=None):
    """Which level holds the name: project, user, or missing."""
    for level, _path, values in levels(workdir):
        if values.get(name):
            return level
    return "missing"


def get(name, workdir=None):
    """The value of a name, project first, then user; None when neither has it."""
    for _level, _path, values in levels(workdir):
        if values.get(name):
            return values[name]
    return None


HEADER = ("# Secrets for QA_Agent, NAME=value per line. Local only, never commit or share.\n"
          "# Which names go here: testing-knowledge/setup.md of each product.\n")


def create_private(path):
    """An empty file only its owner can read, with a header saying what it is."""
    write_private(path, HEADER)


def set_value(name, value, path):
    """Saves NAME=value in one env file (created when missing), keeping its other lines."""
    if not VALID_NAME.match(name):
        raise ValueError(f"{name!r} is not a valid variable name (letters, digits and _, not starting with a digit)")
    text = HEADER
    if path.is_file():
        text = path.read_text(encoding="utf-8")
    write_private(path, replace_values(text, {name: value}))


def secrets_section(lines):
    """The lines under setup.md's "## Secrets" heading, or every line when it has none."""
    start = None
    for position, line in enumerate(lines):
        if line.strip().lower() == "## secrets":
            start = position + 1
            break
    if start is None:
        return lines
    section = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        section.append(line)
    return section


def setup_rows(workdir):
    """(name, level) for each row of the Secrets table in <workdir>/testing-knowledge/setup.md.

    A row is one whose first cell is a name in backticks, e.g.
    | `ACME_STAGE_DB_PASSWORD` | project | stage | ... |. None when the file doesn't exist.
    """
    path = Path(str(workdir)).expanduser() / SETUP_FILE
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = []
    for line in secrets_section(lines):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        first = cells[0]
        if len(first) > 2 and first.startswith("`") and first.endswith("`"):
            name = first[1:-1]
            if VALID_NAME.match(name):
                rows.append((name, cells[1].lower()))
    return rows


LOGIN_ENV_KEYS = ("emailEnv", "usernameEnv", "passwordEnv")


def environments_dir():
    """The folder that holds the product configs (~/.claude/environments or under $CLAUDE_CONFIG_DIR)."""
    return user_file().parent


def same_folder(first, second):
    """True when two folder paths (with ~ or not) point to the same place."""
    return Path(str(first)).expanduser().resolve() == Path(str(second)).expanduser().resolve()


def login_variables(node, prefix=""):
    """(dotted field, variable name) for every emailEnv, usernameEnv and passwordEnv in a config."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key in LOGIN_ENV_KEYS and isinstance(value, str):
                found.append((path, value))
            elif isinstance(value, (dict, list)):
                found += login_variables(value, path)
    elif isinstance(node, list):
        for value in node:
            found += login_variables(value, prefix)
    return found


def config_login_names(workdir):
    """(name, where it is used) for the login variables of every product config with this workDir.

    Where it is used reads like "acme-staging.json surfaces.backoffice.login.passwordEnv".
    One entry per name: a name used by several configs lists each use.
    """
    uses = {}
    for path in sorted(environments_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("workDir"):
            continue
        if not same_folder(data["workDir"], workdir):
            continue
        for field, name in login_variables(data):
            uses.setdefault(name, []).append(f"{path.name} {field}")
    return [(name, ", ".join(places)) for name, places in uses.items()]


def needed_names(workdir):
    """(name, why it is needed) from setup.md rows and the product configs, each name once, setup.md first."""
    needed = []
    seen = set()
    for name, level in setup_rows(workdir) or []:
        needed.append((name, f"setup.md, level {level or '?'}"))
        seen.add(name)
    for name, places in config_login_names(workdir):
        if name not in seen:
            needed.append((name, f"config {places}"))
            seen.add(name)
    return needed


def add_names(names, path):
    """Appends NAME= for each name the file doesn't hold yet; returns (added, already there).

    A name already in the file, empty or not, is left alone: its value is never touched.
    """
    for name in names:
        if not VALID_NAME.match(name):
            raise ValueError(f"{name!r} is not a valid variable name (letters, digits and _, not starting with a digit)")
    text = HEADER
    if path.is_file():
        text = path.read_text(encoding="utf-8")
    present = set(parse_text(text))
    added = []
    already = []
    for name in names:
        if name in present or name in added:
            already.append(name)
        else:
            added.append(name)
    if added or not path.is_file():
        if text and not text.endswith("\n"):
            text += "\n"
        text += "".join(f"{name}=\n" for name in added)
        write_private(path, text)
    return added, already


def open_in_editor(path):
    """Opens the file in the default text editor without waiting for it; returns the command used, or None."""
    if sys.platform == "darwin":
        command = ["open", "-t", str(path)]
    elif shutil.which("xdg-open"):
        command = ["xdg-open", str(path)]
    else:
        return None
    subprocess.run(command, check=True)
    return " ".join(command[:-1])


def read_secret_input(name):
    """The value to save: piped stdin, or a prompt that doesn't echo what is typed."""
    if sys.stdin.isatty():
        return getpass.getpass(f"{name} (not shown): ")
    return sys.stdin.read().rstrip("\r\n")


def read_workdir(args):
    """The value after --workdir, or None."""
    if "--workdir" not in args:
        return None
    position = args.index("--workdir")
    if position + 1 >= len(args):
        sys.exit("--workdir needs a folder")
    return args[position + 1]


def without_workdir(args):
    """The arguments with --workdir and its value removed."""
    if "--workdir" not in args:
        return args
    position = args.index("--workdir")
    return args[:position] + args[position + 2:]


def main(argv):
    workdir = read_workdir(argv)
    args = without_workdir(argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command = args[0]
    names = args[1:]

    if command == "get":
        if len(names) != 1:
            sys.exit("usage: env_secrets.py get NAME [--workdir DIR]")
        value = get(names[0], workdir)
        if value is None:
            project = project_file(workdir)
            if project is None:
                project_text = "a project .env.local (pass --workdir DIR to read it)"
            else:
                project_text = str(project)
            print(f"{names[0]} is in neither {project_text} nor {user_file()}; "
                  f"see the product's testing-knowledge/setup.md for where to get it", file=sys.stderr)
            return 1
        print(value)
        return 0

    if command == "where":
        if not names:
            sys.exit("usage: env_secrets.py where NAME... [--workdir DIR]")
        for name in names:
            print(f"{name}: {where(name, workdir)}")
        return 0

    if command == "names":
        for level, path, values in levels(workdir):
            shown = path if path else "(not read: pass --workdir DIR)"
            print(f"{level}: {shown}")
            for name in sorted(values):
                print(f"  {name}")
        return 0

    if command == "init":
        targets = [user_file()]
        if workdir:
            targets.append(project_file(workdir))
        for path in targets:
            if path.exists():
                print(f"exists: {path}")
            else:
                create_private(path)
                print(f"created: {path}")
        return 0

    if command == "set":
        to_user_file = "--user" in names
        names = [name for name in names if name != "--user"]
        if len(names) != 1:
            sys.exit("usage: env_secrets.py set NAME --workdir DIR | set NAME --user (the value comes from stdin)")
        name = names[0]
        if to_user_file:
            target = user_file()
        elif workdir:
            target = project_file(workdir)
        else:
            sys.exit("set needs --workdir DIR (project file) or --user (your own file)")
        value = read_secret_input(name)
        if not value:
            sys.exit(f"{name}: empty value, nothing saved")
        try:
            set_value(name, value, target)
        except ValueError as error:
            sys.exit(str(error))
        print(f"{name}: saved in {target}")
        return 0

    if command == "missing":
        if not workdir:
            sys.exit("usage: env_secrets.py missing --workdir DIR")
        if setup_rows(workdir) is None:
            print(f"no {Path(workdir).expanduser() / SETUP_FILE}: only the product configs' login variables are checked")
        needed = needed_names(workdir)
        if not needed:
            print("no names to check: no setup.md rows and no login variables in the product configs")
            return 0
        missing_names = [(name, why) for name, why in needed if where(name, workdir) == "missing"]
        if not missing_names:
            print(f"all {len(needed)} name(s) are set")
            return 0
        for name, why in missing_names:
            print(f"{name}: missing ({why})")
        return 1

    if command == "add-names":
        if not workdir or not names:
            sys.exit("usage: env_secrets.py add-names NAME... --workdir DIR")
        target = project_file(workdir)
        try:
            added, already = add_names(names, target)
        except ValueError as error:
            sys.exit(str(error))
        for name in added:
            print(f"added: {name}= (empty, type the value)")
        for name in already:
            print(f"already in the file: {name}")
        print(f"file: {target}")
        return 0

    if command == "edit":
        if "--user" in names:
            target = user_file()
        elif workdir:
            target = project_file(workdir)
        else:
            sys.exit("usage: env_secrets.py edit --workdir DIR | edit --user")
        if not target.exists():
            create_private(target)
        opened_with = open_in_editor(target)
        if opened_with is None:
            print(f"no way to open an editor here; open it yourself: {target}")
            return 1
        print(f"opened with {opened_with}: {target}")
        return 0

    sys.exit(f"unknown command: {command} (get, where, names, init, set, missing, add-names, edit)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
