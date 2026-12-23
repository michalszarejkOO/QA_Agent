#!/usr/bin/env python3
"""Reads secrets from the two local env files, without ever printing a value
unless asked for one by name.

Two levels, both on this machine only, never in a repo:
  project  <workDir>/.env.project.<product>              what belongs to one product
                                                         (test account passwords, peppers,
                                                         environment API keys, DB access);
                                                         the only file that goes to the team's
                                                         1Password item (project_secrets.py)
  user     ~/.claude/environments/.env.local             what belongs to the person and works
           (or under $CLAUDE_CONFIG_DIR)                 in every project (Bitbucket, GitLab,
                                                         GitHub, Figma, Postman tokens, the Jira
                                                         API token jira_assign.py uses); never
                                                         shared, never synced

<product> is the `product` field of the product configs whose workDir is that
folder, in lower case (Acme -> .env.project.acme), so the file says whose it
is and doesn't clash with the tested app's own .env.local or .env.<mode>.
Before migration 033 the project file was <workDir>/.env.local; that old file
is not read any more (the commands say so when it is still there, also
next to the new file when the old one still holds names the new one lacks;
only names are compared, never values).

A name is looked up in the project file first, then in the user file, so a
product can override a personal value (another account for one product).
Each product's testing-knowledge/setup.md lists the names it needs, what each
is for, where to get it and which level it goes into.

File format: one NAME=value per line; blank lines and lines starting with #
are skipped; an `export` prefix (followed by any whitespace) is removed. A
value in single or double quotes is taken as it is between them, # and
spaces included, and anything after the closing quote is a comment. In an
unquoted value, a # right after a space or tab starts a comment (NAME=abc
# note gives abc); a # with no whitespace before it is part of the value
(NAME=ab#c gives ab#c). Writing quotes a value that would read back
otherwise. A value typed by hand that has spaces or " #" goes in single
quotes (NAME='ab #c'): edit says so, and missing warns about a line cut
by " #".

Usage:
  env_secrets.py get NAME [--workdir DIR]       prints the value (for $(...) in a shell);
                                            exit 1 and a message on stderr if it's missing
  env_secrets.py where NAME... [--workdir DIR]  prints NAME: project | user | missing (never a value)
  env_secrets.py names [--workdir DIR]          every name in both files with its level (never a value)
  env_secrets.py init [--workdir DIR]           creates the missing files, empty, readable only by you
  env_secrets.py set NAME --workdir DIR [--project NAME]
  env_secrets.py set NAME --user                saves a value in the project file; the value comes from
                                            stdin, or a prompt that doesn't show it, never from the
                                            command line. --user saves it in the user file instead.
                                            For a script or a pipe: run by the agent it has no
                                            terminal, so a value the user types goes in with
                                            add-names --confirmed and edit instead. A name that
                                            looks personal (looks_personal) stops it until the user
                                            picks: --user, or --project NAME
  env_secrets.py missing --workdir DIR          the names neither file has a value for (never a value):
                                            rows of <workDir>/testing-knowledge/setup.md and the
                                            login variables (emailEnv, usernameEnv, passwordEnv) of
                                            the product configs whose workDir is DIR; exit 1 if any.
                                            Names not in the file yet get the add-names command,
                                            names with an empty NAME= line the edit command. It
                                            also warns (names only) about a filled line whose
                                            unquoted value has text after " #", which is read as
                                            a comment
  env_secrets.py add-names NAME... --workdir DIR | --user [--confirmed] [--project NAME]...
                                            appends an empty NAME= line to the project file (or, with
                                            --user, to the user file) for each name it doesn't have yet
                                            (creates the file, mode 600), so the user only types the
                                            values; never writes a value. `missing` says which file
                                            each name goes into. Without --confirmed it only shows
                                            what it would add (exit 3): the user says yes first. A
                                            name that looks personal (looks_personal: a tool's token
                                            or someone's e-mail) stops the project file too (exit 3)
                                            until the user picks: your own file (--user, then
                                            `personal --add NAME`) or the project (--project NAME)
  env_secrets.py move-to-user NAME... --workdir DIR [--replace]
                                            moves personal names from the project file to the user
                                            file, values unseen; a name the user file already holds
                                            with another value is left alone unless --replace
  env_secrets.py personal --workdir DIR     names in the project file that are personal (setup.md
                                            level user, a known personal token name, or your personal
                                            list); exit 1 if any
  env_secrets.py personal --add NAME... [--add-pattern REGEX]...
                                            adds names (or regular expressions) to your personal list,
                                            ~/.claude/environments/personal-names/personal-names.json,
                                            merged with the built-in names everywhere (set, add-names,
                                            push, pull, the checks)
  env_secrets.py edit --workdir DIR | --user [--name NAME]...
                                            opens the file, creating it when missing, at the line
                                            of the first NAME given, else of the first empty NAME=,
                                            and lists the empty names with their lines. Editor,
                                            chosen automatically: VS Code (`code -g FILE:LINE`, the
                                            `code` on PATH or the one inside the app on macOS), else
                                            the default text editor (macOS `open -t`, Linux
                                            `xdg-open`, which can't jump to a line)

A command that leaves empty NAME= lines for the user (add-names here,
plain_logins.py, config_passwords.py, project_secrets_file.py) ends with one
line, `EMPTY (fill in before anything else): NAME, ... -> ... edit ... --name
NAME`. The agent then opens the file with that command, says which lines to
fill and where each value comes from, waits, checks, and only then goes on
(configure-project references/testing-knowledge.md, "Filling in missing
secrets").

A name with an empty value (NAME=) counts as missing everywhere: get, where
and missing treat it as absent, and project_secrets.py never pushes it.

Without --workdir only the user file is read: the project level needs the
product's working directory named explicitly. No env file found in the
current folder or above it is ever used, since it can belong to the app under
test (a Next.js or Vite project keeps its own .env.local).

Personal names (`personal`, and project_secrets.py's push guard): a name
setup.md lists with level `user`, or, without a `project` row, one that
looks like a personal token: GITHUB_*, GITLAB_*, BITBUCKET_*, FIGMA_*,
POSTMAN_*, ATLASSIAN_*, JIRA_<SITE>_EMAIL, JIRA_<SITE>_API_TOKEN,
OP_SERVICE_ACCOUNT_TOKEN, plus the names and patterns of your personal list
(environments/personal-names/personal-names.json, `personal --add`). A row
with level `project` in setup.md (a shared team token on purpose) overrides
them. A name on no list that still looks like a person's token or e-mail
(a tool word such as SONAR, or not the product's prefix) is only flagged
by add-names, for the user to decide.

From Python (a project skill's script):
  sys.path.insert(0, str(Path.home() / ".claude/skills/configure-project/scripts"))
  import env_secrets
  value = env_secrets.get("ACME_STAGING_PASSWORD_PEPPER", workdir=WORK_DIR)

A product config never holds a login or a password: `login.emailEnv`,
`login.usernameEnv`, `login.passwordEnv`, `basicAuth.usernameEnv` and
`basicAuth.passwordEnv` name the variables, and runs read the values with
`get NAME --workdir <workDir>` right before typing them.

Naming (configure-project references/testing-knowledge.md, setup.md): a
project name is SYSTEM_ENVIRONMENT_WHAT (ACME_STAGING_DB_PASSWORD), and for a
login WHAT names whose account it is, not the part of the app:
ACME_STAGING_REVIEWER_EMAIL, ACME_STAGING_REVIEWER_PASSWORD, never
ACME_STAGING_BACKOFFICE_PASSWORD; Basic Auth keeps
ACME_STAGING_BASIC_AUTH_USERNAME.
The agent proposes a name with its reason and asks before saving one.

Stdlib only, works on macOS system Python 3.9.
"""
import getpass
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

USER_FILE_NAME = ".env.local"
PROJECT_FILE_PREFIX = ".env.project."
OLD_PROJECT_FILE_NAME = ".env.local"   # the project file's name before migration 033
SETUP_FILE = Path("testing-knowledge") / "setup.md"
VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
QUOTES = "\"'"


class ProductNotFound(ValueError):
    """No product config names this working directory, so the project file has no name."""


def user_file():
    """The person's own secrets file in the QA_Agent environments folder."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(config_dir).expanduser() / "environments" / USER_FILE_NAME


def file_part(product):
    """The product name as it appears in the file name: lower case, letters, digits, '_' and '-' only."""
    text = re.sub(r"[^a-z0-9_-]+", "-", str(product).strip().lower()).strip("-")
    return text


def project_file_name(product):
    """.env.project.<product> for one product name (Acme -> .env.project.acme)."""
    part = file_part(product)
    if not part:
        raise ProductNotFound(f"{product!r} can't be used in a file name")
    return PROJECT_FILE_PREFIX + part


def product_of(workdir):
    """The `product` of the configs whose workDir is this folder; an error when none or several differ."""
    products = []
    for _path, data in product_configs(workdir):
        product = data.get("product")
        if isinstance(product, str) and product.strip() and product not in products:
            products.append(product)
    if not products:
        raise ProductNotFound(f"no product config in {environments_dir()} has workDir {workdir} and a "
                              "'product' field, so its secrets file has no name (.env.project.<product>)")
    if len({file_part(product) for product in products}) > 1:
        raise ProductNotFound(f"the configs with workDir {workdir} name different products "
                              f"({', '.join(products)}); one working directory holds one product")
    return products[0]


def project_file(workdir=None):
    """The product's secrets file, <workdir>/.env.project.<product>; None without a workdir.

    There is no search from the current folder: the nearest env file can be
    the tested app's own, so the project level is read only when the caller
    names the product's working directory. Raises ProductNotFound when no
    product config has that workDir.
    """
    if not workdir:
        return None
    return Path(str(workdir)).expanduser() / project_file_name(product_of(workdir))


def old_project_file(workdir):
    """<workdir>/.env.local, the project file's name before migration 033."""
    return Path(str(workdir)).expanduser() / OLD_PROJECT_FILE_NAME


def old_file_note(workdir):
    """A note when only the old <workdir>/.env.local exists, or None.

    The old file is never read: it can be the tested app's own file, so only
    the update (migration 033) decides whether it is QA_Agent's and renames it.
    """
    if not workdir:
        return None
    old = old_project_file(workdir)
    new = project_file(workdir)
    if not old.is_file():
        return None
    if new.exists():
        left_behind = old_names_left_behind(workdir, old, new)
        if not left_behind:
            return None
        merge = Path(__file__).resolve().parents[2] / "updating-qa-agent" / "scripts" / "project_secrets_file.py"
        return (f"note: {old} is not read, and it still holds QA_Agent names that {new.name} lacks: "
                f"{', '.join(left_behind)}. Before pushing or filling them in again, merge them after the user's "
                f"yes (names only, values unseen; --dry-run first): python3 -I {merge} apply --workdir {workdir} "
                f"--rename (or --only-known when the app uses that .env.local too)")
    return (f"note: {old} is not read: the product's secrets file is now {new.name}. If {old.name} holds "
            f"QA_Agent's secrets, run the update (in Claude: \"update QA_Agent\", migration 033 renames it); "
            f"if it is the app's own file, create the new one with: env_secrets.py init --workdir {workdir}")


def old_names_left_behind(workdir, old, new):
    """Names with a value in the old file that the new one lacks and that are QA_Agent's.

    QA_Agent's: a setup.md row, a login variable of the product configs, or
    the product's prefix (ACME_...). An app's own .env.local in the same
    folder holds other names, so it never triggers the note. Names only.
    """
    try:
        old_values = filled(parse(old))
    except (OSError, UnicodeDecodeError):
        return []
    new_values = filled(parse(new))
    ours = {name for name, _why in needed_names(workdir)}
    try:
        prefix = re.sub(r"[^A-Z0-9]+", "_", product_of(workdir).upper()).strip("_") + "_"
    except ProductNotFound:
        prefix = None
    return sorted(name for name in old_values
                  if name not in new_values and (name in ours or (prefix and name.startswith(prefix))))


NOTE_OLD_FILE = True   # a caller that reports the old file itself (check_setup.py) turns this off
_NOTED = set()


def note_old_file(workdir):
    """Prints old_file_note on stderr, once per working directory and process."""
    if not NOTE_OLD_FILE or not workdir or str(workdir) in _NOTED:
        return
    _NOTED.add(str(workdir))
    note = old_file_note(workdir)
    if note:
        print(note, file=sys.stderr)


EXPORT_PREFIX = re.compile(r"^export\s+")
INLINE_COMMENT = re.compile(r"\s#")


def parse_value(text):
    """The value from what follows NAME=, see "File format" above."""
    value = text.strip()
    if value and value[0] in QUOTES:
        closing = value.find(value[0], 1)
        if closing > 0:
            after = value[closing + 1:].strip()
            if not after or after.startswith("#"):
                return value[1:closing]
    comment = INLINE_COMMENT.search(value)
    if comment:
        value = value[:comment.start()]
    return value.strip()


def parse_line(raw):
    """(name, value) from one line of an env file, or None for a blank line or a comment."""
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    line = EXPORT_PREFIX.sub("", line, count=1)
    name, value = line.split("=", 1)
    return name.strip(), parse_value(value)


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

    A value that wouldn't read back as it is (spaces at either end, a # after
    whitespace, a leading quote) is wrapped in double quotes, or in single
    quotes when it holds a double quote.
    """
    if "\n" in value or "\r" in value:
        raise ValueError(f"{name}: a value can't span several lines")
    if parse_value(value) == value:
        return f"{name}={value}"
    for quote in ('"', "'"):
        if quote not in value:
            return f"{name}={quote}{value}{quote}"
    raise ValueError(f"{name}: a value with both kinds of quotes and a # or spaces can't be written safely")


def replace_values(text, changes):
    """The env file text with some names set or removed, everything else kept as it was.

    changes maps NAME to its new value, or to None to remove the name. A name
    already in the file is changed on its own line; a new one is appended.
    A second line of a changed name is dropped, so the value is unambiguous.
    Comments, blank lines and the order of the other lines stay.
    """
    remaining = dict(changes)
    lines = []
    for raw in text.splitlines():
        parsed = parse_line(raw)
        if parsed is not None and parsed[0] in changes and parsed[0] not in remaining:
            continue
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
    write_atomic(path, text, 0o600)


def write_atomic(path, text, mode=None):
    """Replaces a file in one step: through a link to its real file, via a temporary file of its own.

    A link stays a link and its target gets the new content. The temporary
    file has a unique name next to the real file (created readable only by
    its owner), so two writers never share one. `mode` sets the permissions;
    without it the file keeps its own (a new one gets the usual ones).
    """
    real = Path(os.path.realpath(str(path)))
    real.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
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


def levels(workdir=None):
    """The two files in lookup order, as (level, path, values)."""
    project = project_file(workdir)
    note_old_file(workdir)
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
    | `ACME_STAGING_DB_PASSWORD` | project | staging | ... |. None when the file doesn't exist.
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


BASIC_AUTH_PART = "_BASIC_AUTH_"
SHORTEST_CHECKED_LOGIN = 6
PLAIN_WORD = re.compile(r"^[A-Za-z]+$")


def folder_names(workdir):
    """Lower-case names of the folders right inside the workDir and its skills/ folder."""
    names = set()
    root = Path(str(workdir)).expanduser()
    for folder in (root, root / "skills"):
        if folder.is_dir():
            names.update(child.name.lower() for child in folder.iterdir() if child.is_dir())
    return names


def generic_login_reason(name, value, workdir=None):
    """Why a login variable's value isn't looked for in the knowledge's text, or None when it is.

    Basic Auth in front of an environment isn't a test account. A short value,
    a plain word, the product's name or a folder name would match ordinary
    text (a skill's name, a path), so it can only be checked by hand.
    """
    if BASIC_AUTH_PART in f"_{name}_":
        return "Basic Auth, not a test account"
    text = value.strip()
    if len(text) < SHORTEST_CHECKED_LOGIN:
        return f"shorter than {SHORTEST_CHECKED_LOGIN} characters"
    if PLAIN_WORD.match(text):
        return "a plain word"
    if workdir is not None:
        try:
            if text.lower() == product_of(workdir).lower():
                return "the product's name"
        except ProductNotFound:
            pass
        if text.lower() in folder_names(workdir):
            return "a folder name"
    return None


def product_configs(workdir):
    """(path, data) of every product config whose workDir is this folder, sorted by file name."""
    found = []
    for path in sorted(environments_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("workDir"), str) or not data["workDir"]:
            continue
        if same_folder(data["workDir"], workdir):
            found.append((path, data))
    return found


def config_login_names(workdir):
    """(name, where it is used) for the login variables of every product config with this workDir.

    Where it is used reads like "acme-staging.json surfaces.backoffice.login.passwordEnv".
    One entry per name: a name used by several configs lists each use.
    """
    uses = {}
    for path, data in product_configs(workdir):
        for field, name in login_variables(data):
            uses.setdefault(name, []).append(f"{path.name} {field}")
    return [(name, ", ".join(places)) for name, places in uses.items()]


PERSONAL_PATTERNS = (
    (re.compile(r"^(GITHUB|GITLAB|BITBUCKET|FIGMA|POSTMAN|ATLASSIAN)_"), "a personal Git host, Figma, Postman or Atlassian token"),
    (re.compile(r"^JIRA_[A-Z0-9_]+_(EMAIL|API_TOKEN)$"), "your own Jira sign-in (jira_assign.py)"),
    (re.compile(r"^OP_SERVICE_ACCOUNT_TOKEN$"), "a 1Password service account token"),
)


def setup_levels(workdir):
    """NAME -> level from setup.md's Secrets table ({} when there is no setup.md)."""
    return dict(setup_rows(workdir) or [])


def personal_reason(name, levels_by_name):
    """Why a name belongs in the user file, or None when it may sit in the project file.

    setup.md decides first: level user is personal, level project is not (a
    team token shared on purpose). Without a row, a known personal token name
    is personal.
    """
    level = levels_by_name.get(name)
    if level == "user":
        return "setup.md level user"
    if level == "project":
        return None
    for pattern, reason in PERSONAL_PATTERNS:
        if pattern.match(name):
            return reason
    extra_names, extra_patterns = personal_list()
    if name in extra_names:
        return f"on your personal list {personal_list_file()}"
    for pattern in extra_patterns:
        if pattern.match(name):
            return f"matches {pattern.pattern} on your personal list {personal_list_file()}"
    return None


# Your own additions to the personal names, merged with PERSONAL_PATTERNS. In a
# subfolder: top-level *.json files in environments/ are product configs.
PERSONAL_LIST = Path("personal-names") / "personal-names.json"


def personal_list_file():
    """~/.claude/environments/personal-names/personal-names.json (or under $CLAUDE_CONFIG_DIR)."""
    return environments_dir() / PERSONAL_LIST


def personal_list():
    """(names, compiled patterns) from the personal list file; empty when there is none.

    Format: {"names": ["ACME_TOOL_TOKEN"], "patterns": ["^SONAR_"]}. A pattern
    that doesn't compile is skipped with a note on stderr.
    """
    path = personal_list_file()
    if not path.is_file():
        return set(), []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"note: {path} is not read ({error})", file=sys.stderr)
        return set(), []
    names = {name for name in data.get("names") or [] if isinstance(name, str)}
    patterns = []
    for text in data.get("patterns") or []:
        try:
            patterns.append(re.compile(text))
        except (re.error, TypeError):
            print(f"note: {path}: pattern {text!r} doesn't compile, skipped", file=sys.stderr)
    return names, patterns


def add_to_personal_list(names=(), patterns=()):
    """Adds names and patterns to the personal list file; returns what was new."""
    for name in names:
        if not VALID_NAME.match(name):
            raise ValueError(f"{name!r} is not a valid variable name")
    for text in patterns:
        re.compile(text)
    path = personal_list_file()
    data = {"names": [], "patterns": []}
    if path.is_file():
        data.update(json.loads(path.read_text(encoding="utf-8")))
    added = []
    for key, values in (("names", names), ("patterns", patterns)):
        for value in values:
            if value not in data[key]:
                data[key].append(value)
                added.append(value)
    write_private(path, json.dumps(data, indent=2) + "\n")
    return added


# Names that look like a person's own sign-in but are on no list: asked, never decided silently.
TOOL_WORDS = ("GITHUB", "GITLAB", "BITBUCKET", "FIGMA", "POSTMAN", "ATLASSIAN", "JIRA", "CONFLUENCE",
              "SLACK", "NPM", "DOCKER", "SONAR", "SENTRY", "OPENAI", "ANTHROPIC", "CLAUDE", "GOOGLE",
              "AZURE", "AWS", "GCP", "VERCEL", "NETLIFY", "BROWSERSTACK", "OP")
PERSONAL_LOOKING_ENDS = ("_TOKEN", "_API_TOKEN", "_API_KEY", "_PAT", "_ACCESS_TOKEN", "_EMAIL", "_USERNAME")


def looks_personal(name, workdir=None):
    """Why a name looks like a person's own token or e-mail although no list says so, or None.

    A token, API key or e-mail name that names a tool (GITLAB, SONAR, ...) or
    doesn't start with the product's prefix (ACME_...) looks like someone's
    own account, not a test account or an environment key. setup.md's
    `project` row, or a name already personal, is never flagged.
    """
    if not name.endswith(PERSONAL_LOOKING_ENDS):
        return None
    levels_by_name = setup_levels(workdir) if workdir else {}
    if levels_by_name.get(name) == "project" or personal_reason(name, levels_by_name):
        return None
    words = name.split("_")
    tool = next((word for word in words[:-1] if word in TOOL_WORDS), None)
    if tool:
        return f"a {tool} token or sign-in of a person"
    prefix = None
    if workdir:
        try:
            prefix = re.sub(r"[^A-Z0-9]+", "_", product_of(workdir).upper()).strip("_")
        except ProductNotFound:
            prefix = None
    if prefix and not name.startswith(prefix + "_"):
        return f"not a {prefix}_... name: a token or e-mail of a person's own account?"
    return None


def personal_names(names, workdir):
    """{name: why it is personal} for the names that belong in the user file, never in the project file."""
    levels_by_name = setup_levels(workdir)
    found = {}
    for name in names:
        reason = personal_reason(name, levels_by_name)
        if reason:
            found[name] = reason
    return found


def target_level(name, levels_by_name):
    """Which file a missing name goes into: user for personal names, project otherwise."""
    if personal_reason(name, levels_by_name):
        return "user"
    return "project"


def move_to_user(names, workdir, replace=False):
    """Moves names from the project file to the user file without showing a value.

    Returns (moved, conflicts, absent): a name the user file already holds
    with another value is a conflict and stays where it is unless replace is
    set; a name with the same value there is only removed from the project file.
    """
    project = project_file(workdir)
    project_text = project.read_text(encoding="utf-8") if project.is_file() else ""
    project_values = parse_text(project_text)
    user = user_file()
    user_text = user.read_text(encoding="utf-8") if user.is_file() else HEADER
    user_values = parse_text(user_text)
    moved, conflicts, absent = [], [], []
    to_user = {}
    from_project = {}
    for name in names:
        if name not in project_values:
            absent.append(name)
            continue
        value = project_values[name]
        current = user_values.get(name)
        if current and value and current != value and not replace:
            conflicts.append(name)
            continue
        if value and current != value:
            to_user[name] = value
        from_project[name] = None
        moved.append(name)
    if to_user or not user.is_file():
        write_private(user, replace_values(user_text, to_user))
    if from_project:
        write_private(project, replace_values(project_text, from_project))
    return moved, conflicts, absent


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


def empty_names(path):
    """The names with an empty value (NAME=) in one env file, in file order; [] for an absent file."""
    if path is None or not path.is_file():
        return []
    values = parse(path)
    found = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        parsed = parse_line(raw)
        if parsed is not None and not values.get(parsed[0]) and parsed[0] not in found:
            found.append(parsed[0])
    return found


def line_of(path, name):
    """The 1-based line number of NAME's last line in the file (the one that counts), or None."""
    if not path.is_file():
        return None
    found = None
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parsed = parse_line(raw)
        if parsed is not None and parsed[0] == name:
            found = number
    return found


def cut_by_comment(path):
    """Names whose filled, unquoted value has text after " #" (read as a comment, so the value is cut).

    Only names: the agent tells the user to put that value in single quotes.
    """
    if path is None or not path.is_file():
        return []
    found = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        parsed = parse_line(raw)
        if parsed is None or not parsed[1]:
            continue
        text = EXPORT_PREFIX.sub("", raw.strip(), count=1).split("=", 1)[1].strip()
        if text and text[0] in QUOTES:
            continue
        comment = INLINE_COMMENT.search(text)
        if comment and text[comment.end():].strip() and parsed[0] not in found:
            found.append(parsed[0])
    return found


def print_cut_by_comment(path):
    """A warning (names only) for values cut at " #"; returns the names."""
    names = cut_by_comment(path)
    if names:
        print(f"check: {', '.join(names)} in {path} have text after ' #', which is read as a comment, so only the "
              f"part before it counts. If the ' #...' is part of the value, the user puts the whole value in "
              f"single quotes (NAME='...'); a note after a real value may stay")
    return names


SCRIPT = Path(__file__).resolve()
FILL_IN_MARK = "EMPTY (fill in before anything else):"


def fill_in_line(names, workdir=None, user=False):
    """The one line every script ends with when it leaves empty NAME= lines for the user, or None.

    It names them and gives the command that opens the file at the first one
    (configure-project references/testing-knowledge.md, "Filling in missing
    secrets"): the agent opens it, waits until the user filled them, checks,
    and only then goes on.
    """
    if not names:
        return None
    where = "--user" if user else f"--workdir {workdir}"
    return (f"{FILL_IN_MARK} {', '.join(names)} -> python3 -I {SCRIPT} edit {where} --name {names[0]}")


def print_fill_in(workdir=None, user=False):
    """Prints fill_in_line for every empty name of the project file (or the user file); returns the names."""
    path = user_file() if user else project_file(workdir)
    names = empty_names(path)
    line = fill_in_line(names, workdir, user)
    if line:
        print(line)
    return names


# VS Code's command-line tool inside the app, for when `code` isn't on PATH.
VSCODE_APP_CLIS = (
    Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"),
    Path.home() / "Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
)


def vscode_command():
    """The VS Code command-line tool: `code` on PATH, else the one inside the app on macOS; None without VS Code."""
    on_path = shutil.which("code")
    if on_path:
        return on_path
    if sys.platform == "darwin":
        for candidate in VSCODE_APP_CLIS:
            if candidate.is_file():
                return str(candidate)
    return None


def editor_command(path, line=None, column=None):
    """The command that opens the file, chosen automatically, or None when there is no way here.

    VS Code first (`code -g FILE:LINE:COLUMN` puts the cursor right after
    `NAME=`), else the default text editor: macOS `open -t`, Linux `xdg-open`
    (they can't jump to a line).
    """
    code = vscode_command()
    if code:
        target = str(path)
        if line:
            target += f":{line}"
            if column:
                target += f":{column}"
        return [code, "-g", target]
    if sys.platform == "darwin":
        return ["open", "-t", str(path)]
    if shutil.which("xdg-open"):
        return ["xdg-open", str(path)]
    return None


def open_in_editor(path, line=None, column=None):
    """Opens the file without waiting for the editor; returns the command used, or None."""
    command = editor_command(path, line, column)
    if command is None:
        return None
    subprocess.run(command, check=True)
    return command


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
                project_text = "a project .env.project.<product> (pass --workdir DIR to read it)"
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
        project_ok = []
        while "--project" in names:
            position = names.index("--project")
            if position + 1 >= len(names):
                sys.exit("--project needs a variable name")
            project_ok.append(names[position + 1])
            names = names[:position] + names[position + 2:]
        if len(names) != 1:
            sys.exit("usage: env_secrets.py set NAME --workdir DIR | set NAME --user (the value comes from stdin)")
        name = names[0]
        if to_user_file:
            target = user_file()
        elif workdir:
            target = project_file(workdir)
            reason = personal_names([name], workdir).get(name)
            if reason:
                sys.exit(f"{name} is personal ({reason}): it goes into your own file, which is never "
                         f"shared. Run: env_secrets.py set {name} --user")
            why = looks_personal(name, workdir)
            if why and name not in project_ok:
                print(f"looks personal: {name} ({why}); nothing saved. Ask the user: their own file "
                      f"(set {name} --user, then personal --add {name}) or the project's "
                      f"(set {name} --workdir {workdir} --project {name})", file=sys.stderr)
                return 3
        else:
            sys.exit("set needs --workdir DIR (project file) or --user (your own file)")
        value = read_secret_input(name)
        if not value:
            scope = "--user" if to_user_file else f"--workdir {workdir}"
            sys.exit(f"{name}: empty value, nothing saved. A value the user types goes in through the file: "
                     f"env_secrets.py add-names {name} {scope} --confirmed (after the user's yes), then "
                     f"env_secrets.py edit {scope} --name {name}")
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
        files = {"project": project_file(workdir), "user": user_file()}
        print_cut_by_comment(files["project"])
        print_cut_by_comment(files["user"])
        if not missing_names:
            print(f"all {len(needed)} name(s) are set")
            return 0
        levels_by_name = setup_levels(workdir)
        lines_in = {level: set(parse(path)) for level, path in files.items()}
        for name, why in missing_names:
            level = target_level(name, levels_by_name)
            state = "empty line, type the value" if name in lines_in[level] else "not in the file"
            print(f"{name}: missing ({state}), goes into the {level} file {files[level]} ({why})")
        for level, scope in (("project", f"--workdir {workdir}"), ("user", "--user")):
            of_level = [name for name, _why in missing_names if target_level(name, levels_by_name) == level]
            absent = [name for name in of_level if name not in lines_in[level]]
            empty = [name for name in of_level if name in lines_in[level]]
            if absent:
                print(f"add them after the user's yes: env_secrets.py add-names {' '.join(absent)} {scope} "
                      f"--confirmed")
            if empty:
                print(f"{FILL_IN_MARK} {', '.join(empty)} -> python3 -I {SCRIPT} edit {scope} --name {empty[0]}")
        return 1

    if command == "add-names":
        to_user_file = "--user" in names
        confirmed = "--confirmed" in names
        project_ok = []
        rest = [name for name in names if name not in ("--user", "--confirmed")]
        while "--project" in rest:
            position = rest.index("--project")
            if position + 1 >= len(rest):
                sys.exit("--project needs a variable name")
            project_ok.append(rest[position + 1])
            rest = rest[:position] + rest[position + 2:]
        names = rest
        if not names or (not workdir and not to_user_file):
            sys.exit("usage: env_secrets.py add-names NAME... --workdir DIR | add-names NAME... --user "
                     "[--confirmed] [--project NAME]...")
        if to_user_file:
            target = user_file()
        else:
            target = project_file(workdir)
            personal = personal_names(names, workdir)
            if personal:
                listed = ", ".join(f"{name} ({why})" for name, why in sorted(personal.items()))
                sys.exit(f"personal, they go into your own file, not the project's: {listed}. "
                         f"Run: env_secrets.py add-names {' '.join(sorted(personal))} --user --confirmed")
        for name in names:
            if not VALID_NAME.match(name):
                sys.exit(f"{name!r} is not a valid variable name (letters, digits and _, not starting with a digit)")
        present = set(parse(target))
        flagged = {}
        if not to_user_file:
            for name in names:
                why = looks_personal(name, workdir)
                if why and name not in project_ok:
                    flagged[name] = why
        if not confirmed or flagged:
            level = "your own file" if to_user_file else "the project file"
            for name in names:
                state = "already in the file" if name in present else f"would add to {level}"
                print(f"{name}: {state}")
            print(f"file: {target}")
            for name, why in flagged.items():
                print(f"looks personal: {name} ({why}); move it to your own file and add it to the personal "
                      f"list? My own: env_secrets.py add-names {name} --user --confirmed, then "
                      f"env_secrets.py personal --add {name}. Project: add --project {name}")
            if not confirmed:
                print("nothing written: ask the user first (each name, what it is for, which file: Add / "
                      "Rename / Don't add), then run again with --confirmed")
            else:
                print("nothing written: ask My own / Project for the names that look personal")
            return 3
        try:
            added, already = add_names(names, target)
        except ValueError as error:
            sys.exit(str(error))
        for name in added:
            print(f"added: {name}= (empty, type the value)")
        for name in already:
            print(f"already in the file: {name}")
        print(f"file: {target}")
        print_fill_in(workdir, to_user_file)
        return 0

    if command == "edit":
        to_user_file = "--user" in names
        wanted = []
        rest = [name for name in names if name != "--user"]
        while "--name" in rest:
            position = rest.index("--name")
            if position + 1 >= len(rest):
                sys.exit("--name needs a variable name")
            wanted.append(rest[position + 1])
            rest = rest[:position] + rest[position + 2:]
        if rest:
            sys.exit(f"edit: unexpected {' '.join(rest)}")
        if to_user_file:
            target = user_file()
        elif workdir:
            target = project_file(workdir)
        else:
            sys.exit("usage: env_secrets.py edit --workdir DIR [--name NAME]... | edit --user [--name NAME]...")
        if not target.exists():
            create_private(target)
        empty = empty_names(target)
        absent = [name for name in wanted if line_of(target, name) is None]
        if absent:
            scope = "--user" if to_user_file else f"--workdir {workdir}"
            print(f"not in the file yet: {', '.join(absent)} (add them first: env_secrets.py add-names "
                  f"{' '.join(absent)} {scope} --confirmed)")
        candidates = [name for name in wanted if name not in absent] or empty
        line = None
        column = None
        if candidates:
            line = line_of(target, candidates[0])
            raw = target.read_text(encoding="utf-8").splitlines()[line - 1]
            column = raw.index("=") + 2
        opened_with = open_in_editor(target, line, column)
        if opened_with is None:
            print(f"no way to open an editor here; open it yourself: {target}" + (f" line {line}" if line else ""))
            return 1
        at = ""
        if line and "-g" in opened_with:
            at = f" at line {line}"
        elif line:
            at = f" (this editor can't jump to a line: go to line {line})"
        print(f"opened with {' '.join(opened_with[:-1])}: {target}{at}")
        if empty:
            listed = ", ".join(f"{name} (line {line_of(target, name)})" for name in empty)
            print(f"empty, the user types each value after =, saves and says it's done: {listed}")
            print("a value with spaces or # goes in single quotes: NAME='value with # or spaces'")
        else:
            print("no empty names in the file")
        return 0

    if command == "move-to-user":
        replace = "--replace" in names
        names = [name for name in names if name != "--replace"]
        if not workdir or not names:
            sys.exit("usage: env_secrets.py move-to-user NAME... --workdir DIR [--replace]")
        try:
            moved, conflicts, absent = move_to_user(names, workdir, replace)
        except ValueError as error:
            sys.exit(str(error))
        for name in moved:
            print(f"moved: {name} (now only in {user_file()})")
        for name in conflicts:
            print(f"not moved: {name} (your own file already holds another value; keep yours with "
                  f"`edit --workdir` and delete the line, or take the project's with --replace)")
        for name in absent:
            print(f"not in the project file: {name}")
        return 1 if conflicts else 0

    if command == "personal":
        if "--add" in names or "--add-pattern" in names:
            add, add_patterns = [], []
            rest = list(names)
            for flag, bucket in (("--add", add), ("--add-pattern", add_patterns)):
                while flag in rest:
                    position = rest.index(flag)
                    if position + 1 >= len(rest):
                        sys.exit(f"{flag} needs a value")
                    bucket.append(rest[position + 1])
                    rest = rest[:position] + rest[position + 2:]
            try:
                added = add_to_personal_list(add, add_patterns)
            except (ValueError, re.error) as error:
                sys.exit(str(error))
            print(f"personal list {personal_list_file()}: " + (f"added {', '.join(added)}" if added else "already there"))
            return 0
        if not workdir:
            sys.exit("usage: env_secrets.py personal --workdir DIR | personal --add NAME... [--add-pattern REGEX]...")
        project = project_file(workdir)
        found = personal_names(parse(project), workdir)
        if not found:
            print(f"no personal names in {project}")
            return 0
        for name, why in sorted(found.items()):
            print(f"{name}: personal ({why}), belongs in {user_file()}")
        print(f"move them (values stay unseen): env_secrets.py move-to-user {' '.join(sorted(found))} "
              f"--workdir {workdir}")
        return 1

    sys.exit(f"unknown command: {command} (get, where, names, init, set, missing, add-names, "
             "move-to-user, personal, edit)")


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ProductNotFound as error:
        sys.exit(str(error))
