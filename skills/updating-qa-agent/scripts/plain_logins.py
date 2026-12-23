#!/usr/bin/env python3
"""Finds test-account logins (e-mails, usernames) written in plain text in a
product's shared knowledge and moves them into the product's project secrets
file (migration 034). Never prints a login or any other secret value: every
report names variables, files, lines and short ids only, and a line shown for
context keeps only plain words and variable names: every login, every project
secret and every other token with a digit, a symbol or mixed case (a password
typed next to a login) is masked.

Why: testing-knowledge/, domain-knowledge/ and the project skill go to the
team knowledge repo. A password was already only a variable name there, but
setup.md rows and account lists often kept the e-mail next to it. Now every
account's login is its own variable in <workDir>/.env.project.<product>, next
to its own password (ACME_STAGING_REVIEWER_EMAIL with
ACME_STAGING_REVIEWER_PASSWORD, or _USERNAME for a username login), one pair
per account even when two accounts share a value, and the text names the
variables.

Searched: testing-knowledge/, domain-knowledge/ and the project skill folder
(`projectSkill`) of every working directory in the product configs, text
files only. The scan sorts what it finds into groups:
  will move         the value of a login variable the product already has
                    (emailEnv, usernameEnv or passwordEnv in a config, or a
                    setup.md row ending in _EMAIL, _USERNAME or _LOGIN), and
                    e-mails with a proposed pair of names. The proposal comes
                    from the password variable named on the same line
                    (X_PASSWORD -> X_EMAIL, so the environment is that
                    variable's); when X_EMAIL already belongs to another
                    account the e-mail gets X_2_EMAIL and its own
                    X_2_PASSWORD, a copy of X_PASSWORD (empty when it
                    has no value), and a line where it
                    is the only account names the new password (a line with
                    several accounts keeps X_PASSWORD). A password name
                    with no value yet is added empty with a setup.md row,
                    and the scan says so. Without a password on its lines,
                    the role its e-mail names and the environment. A known
                    value held by several variables shows which one each
                    line gets
  needs a decision  e-mails with no proposal: whose account and which
                    environment are asked
  personal          addresses on the domain of your git user.email (yours or
                    a teammate's): not test accounts, so no project variable;
                    move them to your own notes or replace them with a role
  too generic       login variables whose value can't be looked for in text
                    (Basic Auth, short, a plain word, the product's or a
                    folder's name): reported once, without places
  not a login       git SSH addresses (git@host:...), example and pattern
                    addresses (example.*, name@domain, a one-letter local
                    part, next to * or { }), service accounts, and the ids
                    the user kept
  field             a `login` block with passwordEnv but no emailEnv or
                    usernameEnv
  in a script       the lines of the above that are in a script, SQL or a
                    data file (anything but .md and .txt): apply saves the
                    value but never edits these files, since a backticked
                    name breaks them; the scan says per language how to read
                    the variable at run time instead

Usage:
  plain_logins.py scan [--product NAME]
      the groups above per working directory; exit 1 when anything is left
      to move or decide
  plain_logins.py apply --workdir DIR --confirmed [--accept ID]... [--name ID[:PASSWORD_VAR]=VARIABLE]...
                        [--password ID[:PASSWORD_VAR]=VARIABLE]... [--keep ID]...
                        [--add-fields] [--field FILE:FIELD=VARIABLE]... [--dry-run]
      known values: the text names the variable instead. When several
      variables hold the same value (one login on stage and on demo), each
      line gets the one paired with the password it names, else the one
      whose environment it names; the lines that say neither wait for
      --name ID=NAME (one of those variables). A password variable the text
      names for an account but that has no value yet gets an empty line and
      a setup.md row, like a new one.
      --accept ID: an e-mail the user said is a test account, with the
      proposed names; --name / --password change one name (ID alone: the
      pair used on lines without a password variable; ID:PASSWORD_VAR: the
      pair for lines naming that password). The e-mail is saved under its
      name, a new password name gets the copied value (or an empty line to
      fill when there is nothing to copy), and the text names them. Stopped
      (exit 3, nothing written) when a name already holds another value.
      --keep ID: not a login, left and not reported again (only a hash is
      kept, in ~/.claude/environments/plain-logins/kept.json).
      --add-fields: each login block without a login variable gets emailEnv
      (usernameEnv when its method says username) with the proposed name or
      the one from --field, an empty line in the project file and a setup.md
      row.

  plain_logins.py check-scripts [--product NAME]
      lines in scripts and data files where an older apply put `NAME` in place
      of a login (migration 037); comment lines are left out; exit 1 when found
  plain_logins.py show-script --workdir DIR FILE
      the file with line numbers, every e-mail, known login and project secret
      masked, and most values that look like a password shown as <value> (a
      literal given to a name with pass, pw, pwd, secret, token, key, auth,
      bearer or credentials in it, the token after Bearer/Basic, the -p
      password of sshpass and mysql, user:password, a quoted or bare value
      with letters and digits or a symbol), to propose a change by hand. A
      password in an unusual form can still show: read the output before
      quoting it
  plain_logins.py replace-line --workdir DIR --file FILE --line N --id ID --text TEXT --confirmed
      after the user's yes for that file: replaces line N, which must hold
      login ID, with TEXT (keeping its indentation); stops when TEXT holds a
      login or a secret. Other lines (an import, reading the variable) are
      edited normally: they hold no value

Ids are the first 8 hex digits of the value's SHA-256, so they stay the same
between scan and apply. Exit codes: 0 done (scan: nothing to do), 1 usage
problem or (scan) something to do, 3 a variable holds another value
(nothing written). Stdlib only, works on macOS system Python 3.9.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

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
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".sh", ".bash", ".zsh", ".sql", ".yaml", ".yml", ".csv", ".js",
                 ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".http", ".env", ".toml", ".ini", ".cfg", ".xml",
                 ".properties", ".graphql"}
# Only prose is rewritten. Everything else (a script, SQL, JSON, YAML, a file type not listed) is code:
# a backticked name there breaks it, so apply leaves it and the scan says how to change it by hand.
PROSE_SUFFIXES = {".md", ".txt"}
SHELL_SUFFIXES = {".sh", ".bash", ".zsh"}
PYTHON_SUFFIXES = {".py"}
SQL_SUFFIXES = {".sql"}
JAVASCRIPT_SUFFIXES = {".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx"}
ENV_SECRETS = "~/.claude/skills/configure-project/scripts/env_secrets.py"
SKIPPED_FOLDERS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
IDENTITY_SUFFIXES = ("_EMAIL", "_USERNAME", "_LOGIN")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PASSWORD_NAME = re.compile(r"\b([A-Z][A-Z0-9_]*_PASSWORD)\b")
SHORTEST_MASKED_SECRET = 4
# What a context line may show as it is (masked): a plain word in one case, a variable name, a placeholder.
PLAIN_WORD = re.compile(r"^(?:[a-z]+|[A-Z][a-z]+|[A-Z]+)(?:[-'][a-z]+)*$")
VARIABLE_NAME = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
PLACEHOLDER = re.compile(r"^<(?:login-[0-9a-f]{8}|secret|value)>$")
EDGE_PUNCTUATION = "`'\"()[]{}.,;:!?*|-=#"
# Masked tokens that look like a password: letters with digits, or a symbol inside.
# The token after one of these words is masked even when it is a plain word ("password qwerty").
SECRET_WORDS = {"password", "passwords", "pass", "passwd", "pwd", "pw", "pin", "otp", "token", "secret", "key"}
PASSWORD_LIKE = re.compile(r"^(?=.*[A-Za-z])(?=.*[0-9!@#$%^&*_+=~?.-]).{6,}$")
LONGEST_CONTEXT = 160
CONTEXTS_SHOWN = 2
KEPT_FILE = Path("plain-logins") / "kept.json"   # a subfolder: top-level *.json files are product configs

# Example and pattern addresses: never a real account.
# Only labels no real test domain uses: test.com and mail domains do hold real test accounts.
EXAMPLE_DOMAIN_LABELS = {"example", "domain", "yourdomain", "yourcompany", "sample"}
EXAMPLE_LOCAL_PARTS = {"user", "name", "email", "test", "example", "someone", "foo", "bar", "username",
                       "firstname.lastname", "first.last", "name.surname", "john.doe", "jane.doe", "your.name"}
PATTERN_NEIGHBOURS = set("*{}^$?")   # regex and template characters; brackets and parentheses are ordinary prose
SERVICE_ACCOUNT_DOMAINS = ("gserviceaccount.com",)

MOVE = "move"
DECIDE = "decide"
PERSONAL = "personal"


@dataclass
class Workdir:
    """One working directory and what the scan needs from its configs (names, never values)."""
    path: Path
    product: str
    configs: List[Tuple[Path, dict]]
    environments: List[str]
    skill_dirs: List[Path]


@dataclass
class Pair:
    """The names one account gets: its login and, when needed, its own password."""
    email: str
    password_from: Optional[str]         # the password variable named on its lines
    password_new: Optional[str] = None   # its own password name, when it needs one
    reason: str = ""


@dataclass
class Place:
    path: Path
    line: int
    password: Optional[str]              # the first password variable named on that line
    known_name: Optional[str] = None     # for a known login: the variable apply writes on that line

    @property
    def code(self):
        return is_code(self.path)


@dataclass
class Login:
    """One login value found in the text (the value is never printed)."""
    id: str
    value: str
    known: Optional[str] = None          # the variable already holding it (the first, when several do)
    known_names: List[str] = field(default_factory=list)   # every variable holding it
    unclear: List[Tuple[Path, int]] = field(default_factory=list)   # lines where it can't tell which of them
    group: str = MOVE
    pairs: Dict[str, Pair] = field(default_factory=dict)   # password variable ("" for none) -> pair
    note: str = ""
    places: List[Place] = field(default_factory=list)
    contexts: List[str] = field(default_factory=list)
    password_lines: List[Tuple[Path, int]] = field(default_factory=list)   # lines with a password-like value

    def prose_places(self):
        return [place for place in self.places if not place.code]

    def code_places(self):
        return [place for place in self.places if place.code]

    def name_at(self, place):
        """The variable a place's login belongs to, or None while it isn't decided."""
        if self.known:
            return place.known_name
        pair = self.pair_for(place.password)
        if pair is None:
            return None
        return pair.email

    def default_pair(self):
        if "" in self.pairs:
            return self.pairs[""]
        return next(iter(self.pairs.values()), None)

    def pair_for(self, password):
        if password and password in self.pairs:
            return self.pairs[password]
        return self.default_pair()


@dataclass
class Skipped:
    id: str
    reason: str
    places: int = 0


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


@dataclass
class Findings:
    logins: List[Login]
    skipped: List[Skipped]
    generic: List[Tuple[str, str]]       # (variable, why it isn't looked for)
    fields: List[MissingField]
    taken: Set[str]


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
            scanned = path.suffix.lower() in TEXT_SUFFIXES or path.name.startswith(".env")
            if path.is_file() and scanned and path not in files:
                files.append(path)
    return files


def is_code(path):
    """True for every file that isn't prose (.md, .txt): apply never rewrites it."""
    return path.suffix.lower() not in PROSE_SUFFIXES


def script_advice(path, name):
    """How a file of this kind should get the login from NAME at run time (one sentence)."""
    suffix = path.suffix.lower()
    if suffix in SHELL_SUFFIXES:
        return (f'shell: {name}="$(python3 -I {ENV_SECRETS} get {name} --workdir "$WORKDIR")", '
                f'then use "${name}" where the login was')
    if suffix in PYTHON_SUFFIXES:
        return (f'Python: env_secrets.get("{name}", workdir=WORKDIR) from {ENV_SECRETS} '
                "(WORKDIR from the script's own location), where the login was")
    if suffix in SQL_SUFFIXES:
        return (f"SQL: take the login as a parameter (psql -v login=... and :'login'), filled from {name} "
                f"by whoever runs it, or a placeholder with a comment naming {name}")
    if suffix in JAVASCRIPT_SUFFIXES:
        return (f"JavaScript: process.env.{name}, set by the command that runs it from "
                f"python3 -I {ENV_SECRETS} get {name} --workdir <workDir>")
    return (f"data file: a placeholder here, filled from {name} (env_secrets.py get {name}) "
            "at the place that loads the file")


def read_lines(path):
    try:
        return path.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------- what is a login

def login_names(workdir):
    """Login variables: emailEnv, usernameEnv and passwordEnv in configs, setup.md rows ending in _EMAIL etc."""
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
    """({value: [names holding it]} to look for, [(name, why not looked for)]).

    One login value may sit under several names (the same account on stage
    and on demo): each line then gets the name it is about (known_name_for).
    """
    known: Dict[str, List[str]] = {}
    generic = []
    for name in login_names(workdir):
        value = (values.get(name) or "").strip()
        if not value:
            continue
        reason = env_secrets.generic_login_reason(name, value, workdir.path)
        if reason:
            generic.append((name, reason))
        elif name not in known.setdefault(value, []):
            known[value].append(name)
    return known, generic


def identity_base(name):
    """ACME_STAGING_REVIEWER_EMAIL -> ACME_STAGING_REVIEWER (the account part shared with its password)."""
    for suffix in IDENTITY_SUFFIXES:
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


def known_name_for(workdir, line, names):
    """Which of the names holding one login value a line is about, or None when it can't tell.

    One name: that one. Several: the one paired with the password variable
    the line names (X_PASSWORD -> X_EMAIL), else the one whose environment
    the line names; otherwise the user decides (--name ID=NAME).
    """
    if len(names) == 1:
        return names[0]
    password_match = PASSWORD_NAME.search(line)
    if password_match:
        base = password_match.group(1)[:-len("_PASSWORD")]
        paired = [name for name in names if identity_base(name) == base]
        if len(paired) == 1:
            return paired[0]
    by_environment = []
    for name in names:
        environment = name_parts(workdir, name)[0]
        if environment and re.search(r"\b" + re.escape(environment) + r"\b", line, re.IGNORECASE):
            by_environment.append(name)
    if len(by_environment) == 1:
        return by_environment[0]
    return None


def value_pattern(value):
    """The value as a whole word: not part of a longer e-mail, name or address."""
    return re.compile(r"(?<![\w.@+-])" + re.escape(value) + r"(?![\w@-]|\.\w)")


def own_domains(workdir):
    """Lower-case domains of the git user.email, global and in the workDir's repo: addresses of people."""
    domains = set()
    for command in (["git", "config", "--global", "user.email"],
                    ["git", "-C", str(workdir.path), "config", "user.email"]):
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        address = result.stdout.strip()
        if "@" in address:
            domains.add(address.rsplit("@", 1)[1].lower())
    return domains


def not_a_login(value, before, after):
    """Why an e-mail-shaped text isn't a test account, or None."""
    local, domain = value.rsplit("@", 1)
    domain = domain.lower()
    if local.lower() == "git":
        return "a git SSH address"
    if before in PATTERN_NEIGHBOURS or after in PATTERN_NEIGHBOURS:
        return "a pattern, not an address"
    labels = domain.split(".")
    if any(label in EXAMPLE_DOMAIN_LABELS for label in labels[:-1]) or len(labels[0]) == 1:
        return "an example address"
    if len(local) == 1 or local.lower() in EXAMPLE_LOCAL_PARTS:
        return "an example address"
    if domain.endswith(SERVICE_ACCOUNT_DOMAINS):
        return "a service account"
    return None


def masked(line, values):
    """(the line safe to show, True when it holds a masked value that looks like a password).

    Every e-mail becomes <login-ID> and every given value its label. E-mails
    go first, so a secret that is part of an address (a short Basic Auth
    username) can't break the address in two and leave half of it shown.
    Then every other token that isn't a plain word, a variable name or
    markdown becomes <value>: a password typed next to a login, a token from
    the user's own file, a number, a path. Nothing else is shown.
    """
    text = EMAIL.sub(lambda match: f"<login-{login_id(match.group(0))}>", line.strip())
    for value, label in sorted(values.items(), key=lambda item: -len(item[0])):
        text = text.replace(value, label)
    shown = []
    password_like = False
    after_secret_word = False
    for token in text.split():
        core = token.strip(EDGE_PUNCTUATION)
        plain = bool(core) and bool(PLAIN_WORD.match(core)) and not after_secret_word
        no_alphanumerics = not any(character.isalnum() for character in core)
        if no_alphanumerics or PLACEHOLDER.match(core) or plain or VARIABLE_NAME.match(core):
            shown.append(token)
            if core:
                after_secret_word = core.lower() in SECRET_WORDS
            continue
        if PASSWORD_LIKE.match(core) or after_secret_word:
            password_like = True
        after_secret_word = False
        start = token.find(core)
        shown.append(token[:start] + "<value>" + token[start + len(core):])
    text = " ".join(shown)
    if len(text) > LONGEST_CONTEXT:
        text = text[:LONGEST_CONTEXT] + "..."
    return text, password_like


def kept_path():
    return env_secrets.environments_dir() / KEPT_FILE


def kept_hashes(workdir):
    try:
        data = json.loads(kept_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data.get(str(workdir.path.resolve()), []))


def save_kept(workdir, ids):
    path = kept_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(workdir.path.resolve())
    data[key] = sorted(set(data.get(key, [])) | set(ids))
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- proposals

def free_base(base, taken):
    """base when base_EMAIL is free, else base_2, base_3 ... with both names free; reserves them."""
    if f"{base}_EMAIL" not in taken:
        taken.add(f"{base}_EMAIL")
        return base
    number = 2
    while f"{base}_{number}_EMAIL" in taken or f"{base}_{number}_PASSWORD" in taken:
        number += 1
    chosen = f"{base}_{number}"
    taken.update({f"{chosen}_EMAIL", f"{chosen}_PASSWORD"})
    return chosen


def environment_in(workdir, lines):
    if len(workdir.environments) == 1:
        return workdir.environments[0]
    for candidate in workdir.environments:
        pattern = re.compile(r"\b" + re.escape(candidate) + r"\b", re.IGNORECASE)
        if any(pattern.search(line) for line in lines):
            return candidate
    return None


def own_identity_name(base, login, values):
    """base_EMAIL (or _USERNAME, _LOGIN) when it already holds exactly this login, else None."""
    for suffix in IDENTITY_SUFFIXES:
        name = f"{base}{suffix}"
        if (values.get(name) or "").strip() == login.value:
            return name
    return None


def propose(workdir, login, lines_by_place, taken, values):
    """Fills login.pairs, or moves the login to DECIDE with what to ask.

    Each pair's reason names every variable apply would add for it, so the
    user decides on all of them before anything is written: a password name
    the text uses that has no value yet is added empty with a setup.md row.
    """
    passwords = []
    for place in login.places:
        if place.password and place.password not in passwords:
            passwords.append(place.password)
    for password in passwords:
        base = password[:-len("_PASSWORD")]
        holder = own_identity_name(base, login, values)
        if holder:
            # The variable next to this password already holds exactly this login: use it, no second account.
            taken.add(holder)
            login.pairs[password] = Pair(email=holder, password_from=password,
                                         reason=f"{holder} already holds this login, next to {password}")
            continue
        chosen = free_base(base, taken)
        has_value = bool((values.get(password) or "").strip())
        if chosen == base:
            reason = f"the password {password} on its lines"
            if not has_value:
                reason += f"; {password} has no value: added empty with a setup.md row, for you to fill in"
            login.pairs[password] = Pair(email=f"{base}_EMAIL", password_from=password, reason=reason)
        else:
            reason = f"{base}_EMAIL is another account's; its own password {chosen}_PASSWORD, "
            if has_value:
                reason += f"a copy of {password}"
            else:
                reason += (f"added empty with a setup.md row ({password} has no value to copy), "
                           "for you to fill in")
            login.pairs[password] = Pair(email=f"{chosen}_EMAIL", password_from=password,
                                         password_new=f"{chosen}_PASSWORD", reason=reason)
    if login.pairs:
        return
    role = cp.role_from_identity(login.value)
    environment = environment_in(workdir, lines_by_place)
    if not role or not environment:
        login.group = DECIDE
        login.note = "ask whose account it is and on which environment"
        return
    base = cp.join_name(cp.variable_part(workdir.product), cp.variable_part(environment), role)
    chosen = free_base(base, taken)
    password_new = f"{chosen}_PASSWORD"
    reason = f"the role {role} its e-mail names, environment {environment}"
    if chosen == base and password_new in taken:
        reason += f"; check that {password_new} is this account's password"
        password_new = None
    else:
        reason += f"; its own password {password_new}, added empty (no password on its lines)"
    login.pairs[""] = Pair(email=f"{chosen}_EMAIL", password_from=None, password_new=password_new, reason=reason)


def add_context(login, path, number, line, masks):
    """Keeps the masked line for the report, and notes a line that also holds a password-like value."""
    text, password_like = masked(line, masks)
    login.contexts.append(text)
    if password_like and (path, number) not in login.password_lines:
        login.password_lines.append((path, number))


def find(workdir):
    """Everything the scan reports for one working directory; values stay inside."""
    values = project_values(workdir)
    known, generic = known_logins(workdir, values)
    kept = kept_hashes(workdir)
    domains = own_domains(workdir)
    masks = {value: f"<login-{login_id(value)}>" for value in known}
    for value in values.values():
        if value and len(value) >= SHORTEST_MASKED_SECRET and value not in masks:
            masks[value] = "<secret>"
    patterns = {value: value_pattern(value) for value in known}
    logins: Dict[str, Login] = {}
    skipped: Dict[str, Skipped] = {}
    lines_of: Dict[str, List[str]] = {}
    for path in text_files(workdir):
        lines = read_lines(path)
        if lines is None:
            continue
        for number, line in enumerate(lines, 1):
            password_match = PASSWORD_NAME.search(line)
            password = password_match.group(1) if password_match else None
            seen_here = set()
            for value, names in known.items():
                if patterns[value].search(line):
                    login = logins.setdefault(value, Login(id=login_id(value), value=value, known=names[0],
                                                           known_names=list(names)))
                    if known_name_for(workdir, line, names) is None:
                        login.unclear.append((path, number))
                        login.group = DECIDE
                    login.places.append(Place(path, number, password, known_name_for(workdir, line, names)))
                    add_context(login, path, number, line, masks)
                    seen_here.add(value)
            for match in EMAIL.finditer(line):
                value = match.group(0)
                if value in seen_here or value in known:
                    continue
                seen_here.add(value)
                identifier = login_id(value)
                if identifier in kept:
                    continue
                before = line[match.start() - 1] if match.start() > 0 else ""
                after = line[match.end()] if match.end() < len(line) else ""
                reason = not_a_login(value, before, after)
                if reason:
                    entry = skipped.setdefault(identifier, Skipped(id=identifier, reason=reason))
                    entry.places += 1
                    continue
                login = logins.get(value)
                if login is None:
                    group = PERSONAL if value.rsplit("@", 1)[1].lower() in domains else MOVE
                    login = Login(id=identifier, value=value, group=group)
                    logins[value] = login
                login.places.append(Place(path, number, password))
                add_context(login, path, number, line, masks)
                lines_of.setdefault(value, []).append(line)
    taken = set(values) | set(login_names(workdir))
    for login in logins.values():
        if login.known is None and login.group == MOVE:
            propose(workdir, login, lines_of.get(login.value, []), taken, values)
    # An address that is a login somewhere is moved everywhere, so it isn't also listed as skipped.
    login_ids = {login.id for login in logins.values()}
    skipped = {identifier: entry for identifier, entry in skipped.items() if identifier not in login_ids}
    return Findings(logins=list(logins.values()), skipped=list(skipped.values()), generic=generic,
                    fields=missing_fields(workdir), taken=taken)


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


def place_list(workdir, login):
    """The prose places apply rewrites, and how many lines in scripts wait to be changed by hand."""
    text = ", ".join(f"{relative(workdir, place.path)}:{place.line}" for place in login.prose_places())
    if not text:
        text = "none in text"
    scripts = len(login.code_places())
    if scripts:
        text += f"; {scripts} line(s) in scripts, by hand (below)"
    return text


def describe_scripts(workdir, logins):
    """The lines in scripts, SQL and data files: listed to change by hand, never rewritten."""
    lines = []
    for login in logins:
        for place in login.code_places():
            name = login.name_at(place)
            if name:
                advice = script_advice(place.path, name)
            else:
                name = "the name decided above"
                advice = "once the name is decided, read it at run time (env_secrets.py get NAME)"
            lines.append(f"    {relative(workdir, place.path)}:{place.line}  <login-{login.id}> -> {name}; {advice}")
    if not lines:
        return
    print("  a login inside a script: change it by hand (apply saves the value under its name but never "
          "edits these files; show-script and replace-line help):")
    for line in lines:
        print(line)


def known_names_text(workdir, login):
    """The variable(s) apply writes for a known login: one name, or each name with its lines."""
    by_name: Dict[str, List[str]] = {}
    for place in login.places:
        name = place.known_name or login.known
        by_name.setdefault(name, []).append(f"{relative(workdir, place.path)}:{place.line}")
    if len(by_name) == 1:
        return f"the value of {next(iter(by_name))}"
    per_line = "; ".join(f"{name} on {', '.join(places)}" for name, places in by_name.items())
    return f"the value of {' and '.join(by_name)} (per line: {per_line})"


def show_contexts(workdir, login):
    for context in login.contexts[:CONTEXTS_SHOWN]:
        print(f"        | {context}")
    if login.password_lines:
        places = ", ".join(f"{relative(workdir, path)}:{number}" for path, number in login.password_lines)
        print(f"        also a value that looks like a password next to it ({places}): apply doesn't move it; "
              "ask the user, then save it under its own variable (env_secrets.py add-names + edit) and "
              "name the variable in the text instead")


def describe(workdir, found):
    print(f"workDir: {workdir.path} (product {workdir.product})")
    for login in found.logins:
        if login.known and login.unclear:
            places = ", ".join(f"{relative(workdir, path)}:{number}" for path, number in login.unclear)
            login.note = (f"the value of {' and '.join(login.known_names)} (one value, several accounts' "
                          f"variables): ask which one {places} is about, then --name {login.id}=NAME")
    try:
        print(f"  project file: {env_secrets.project_file(workdir.path)}")
    except env_secrets.ProductNotFound:
        pass
    move = [login for login in found.logins if login.group == MOVE]
    decide = [login for login in found.logins if login.group == DECIDE]
    personal = [login for login in found.logins if login.group == PERSONAL]
    if not (move or decide or personal or found.fields):
        print("  nothing to move: no login in plain text, every login block names its login variable")
    if move:
        print("  will move (test accounts; the text then names the variables):")
        for login in move:
            if login.known:
                print(f"    {login.id}  known: {known_names_text(workdir, login)}, {len(login.places)} place(s): "
                      f"{place_list(workdir, login)}")
            else:
                print(f"    {login.id}  e-mail, {len(login.places)} place(s): {place_list(workdir, login)}")
                for key, pair in login.pairs.items():
                    lines = f"lines naming {key}" if key else "its lines"
                    print(f"        {lines} -> {pair.email} ({pair.reason})")
            show_contexts(workdir, login)
    if decide:
        print("  needs a decision (whose account, which environment, or not a login: --keep):")
        for login in decide:
            print(f"    {login.id}  e-mail, {len(login.places)} place(s): {place_list(workdir, login)}; {login.note}")
            show_contexts(workdir, login)
    if personal:
        print("  personal address in shared knowledge (yours or a teammate's, not a test account; no project "
              "variable: move it to your own notes or replace it with a role, then --keep):")
        for login in personal:
            print(f"    {login.id}  {len(login.places)} place(s): {place_list(workdir, login)}")
            show_contexts(workdir, login)
    describe_scripts(workdir, move + decide)
    if found.generic:
        print("  too generic to look for (check by hand):")
        for name, reason in found.generic:
            print(f"    {name}: {reason}")
    if found.skipped:
        print("  not a login, skipped:")
        for entry in found.skipped:
            print(f"    {entry.id}  {entry.reason}, {entry.places} place(s)")
    for missing in found.fields:
        print(f"  field  {missing.label} has passwordEnv but no login variable: add {missing.key} = "
              f"{missing.proposed} ({missing.reason})")


def command_scan(product):
    todo = False
    found_any = False
    for workdir in workdirs(product):
        found_any = True
        found = find(workdir)
        describe(workdir, found)
        todo = todo or any(login.group in (MOVE, DECIDE, PERSONAL) for login in found.logins) or bool(found.fields)
    if not found_any:
        print("no product config with a workDir: nothing to scan")
    return EXIT_TODO if todo else EXIT_OK


# ---------------------------------------------------------------- apply

LOGIN_KINDS = {"_EMAIL": "Login e-mail", "_USERNAME": "Login username", "_LOGIN": "Login",
               "_PASSWORD": "Password"}
NUMBERED = re.compile(r"^(?P<role>.*?)_?(?P<number>[2-9]|[1-9][0-9]+)$")


def ordinal(number):
    """2 -> 2nd, 3 -> 3rd, 11 -> 11th."""
    if 10 <= number % 100 <= 20:
        return f"{number}th"
    return f"{number}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th') }"


def name_parts(workdir, name):
    """(environment, account words, kind) read from a PRODUCT_ENVIRONMENT_ACCOUNT_WHAT name.

    The environment is the name's own part (ACME_REH_REVIEWER_EMAIL -> reh), a
    config environment when it matches one, never another environment's. kind
    is the WHAT part as words ("Login e-mail", "Password").
    """
    kind = "Login"
    rest = name
    for suffix, words in LOGIN_KINDS.items():
        if rest.endswith(suffix):
            kind = words
            rest = rest[:-len(suffix)]
            break
    product = cp.variable_part(workdir.product)
    if product and rest.startswith(product + "_"):
        rest = rest[len(product) + 1:]
    environment = None
    for candidate in sorted(workdir.environments, key=len, reverse=True):
        part = cp.variable_part(candidate)
        if part and (rest == part or rest.startswith(part + "_")):
            environment = candidate
            rest = rest[len(part) + 1:]
            break
    if environment is None and "_" in rest:
        first, rest = rest.split("_", 1)
        environment = first.lower()
    return environment, rest, kind


def account_words(account):
    """'REVIEWER_2' -> '2nd REVIEWER test account', 'REVIEWER' -> 'REVIEWER test account'."""
    match = NUMBERED.match(account)
    if match and match.group("role"):
        return f"{ordinal(int(match.group('number')))} {match.group('role')} test account"
    if account:
        return f"{account} test account"
    return "test account"


def where_to_get(workdir):
    """The product's secrets source as setup.md's "Where to get it": the 1Password item, else the team."""
    for _path, data in workdir.configs:
        secrets = data.get("secrets")
        if not isinstance(secrets, dict) or secrets.get("source") != "1password":
            continue
        item = (secrets.get("onePassword") or {}).get("item")
        vault = (secrets.get("onePassword") or {}).get("vault")
        if item:
            return f'1Password, item "{item}"' + (f" (vault {vault})" if vault else "")
    return "Ask the team"


def setup_row(workdir, name):
    """A short setup.md row for a new login or password name: whose account, which environment, where from.

    Never lists the files a value was moved from: the row says what the name is.
    """
    environment, account, kind = name_parts(workdir, name)
    if environment is None:
        environment = environment_of(workdir, name)
    what = f"{kind} of the {account_words(account)} on {environment}"
    return f"| `{name}` | project | {environment} | {what} | {where_to_get(workdir)} | - |"


def parse_overrides(items, flag):
    """{(id, password variable or ""): name} from ID=NAME or ID:PASSWORD_VAR=NAME."""
    found = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"{flag} needs ID=VARIABLE or ID:PASSWORD_VAR=VARIABLE, got {item!r}")
        left, name = (part.strip() for part in item.split("=", 1))
        if not env_secrets.VALID_NAME.match(name):
            raise SystemExit(f"{flag}: {name!r} is not a valid variable name")
        identifier, _, password = left.partition(":")
        found[(identifier, password)] = name
    return found


def parse_fields(items):
    found = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"--field needs FILE:FIELD=VARIABLE, got {item!r}")
        left, name = (part.strip() for part in item.split("=", 1))
        if not env_secrets.VALID_NAME.match(name):
            raise SystemExit(f"--field: {name!r} is not a valid variable name")
        found[left] = name
    return found


def environment_of(workdir, name):
    for environment in workdir.environments:
        if f"_{cp.variable_part(environment)}_" in f"_{name}_":
            return environment
    return workdir.environments[0] if len(workdir.environments) == 1 else "all"


def chosen_pairs(login, names, passwords):
    """The login's pairs with the user's --name / --password changes."""
    pairs = {}
    for key, pair in login.pairs.items():
        email = names.get((login.id, key)) or pair.email
        password_new = passwords.get((login.id, key)) or pair.password_new
        pairs[key] = Pair(email=email, password_from=pair.password_from, password_new=password_new, reason=pair.reason)
    if not pairs and (login.id, "") in names:
        pairs[""] = Pair(email=names[(login.id, "")], password_from=None,
                         password_new=passwords.get((login.id, "")))
    if (login.id, "") in names and "" not in login.pairs and pairs:
        first = next(iter(pairs))
        pairs[first].email = names[(login.id, "")]
    return pairs


def plan_values(logins, values):
    """{name: value} to save, or (None, message) on a name that holds another value."""
    to_save = {}
    for login, pairs in logins:
        for pair in pairs.values():
            wanted = [(pair.email, login.value)]
            if pair.password_new and pair.password_from:
                copied = (values.get(pair.password_from) or "").strip()
                if copied:
                    wanted.append((pair.password_new, copied))
            for name, value in wanted:
                current = (values.get(name) or "").strip()
                planned = to_save.get(name)
                if (current and current != value) or (planned is not None and planned != value):
                    return None, f"{name} already holds another value; choose another name for {login.id}"
                if current != value:
                    to_save[name] = value
    return to_save, ""


IDENTITY_NAME = re.compile(r"\b[A-Z][A-Z0-9_]*(?:_EMAIL|_USERNAME|_LOGIN)\b")


def accounts_on(line, moves):
    """How many accounts a line names: e-mails, moved logins and login variable names, each once."""
    found = {match.group(0).lower() for match in EMAIL.finditer(line)}
    found |= {match.group(0) for match in IDENTITY_NAME.finditer(line)}
    for value, _login, _pairs in moves:
        if value_pattern(value).search(line):
            found.add(value.lower())
    return len(found)


def rewrite_line(line, moves, workdir=None):
    """One line with each moved value as its variable and, for a new password, the password renamed.

    The password variable is renamed only on a line where that account is the
    only login: a line naming several accounts (a setup.md row "login of a@...
    and b@...") keeps its password name, so the first account's row stays its own.
    """
    single_account = accounts_on(line, moves) <= 1
    for value, login, pairs in moves:
        pattern = value_pattern(value)
        if not pattern.search(line):
            continue
        if login.known:
            name = known_name_for(workdir, line, login.known_names) if workdir else login.known
            name = name or pairs.get("chosen")
            if not name:
                continue        # several variables hold this value and nobody said which one this line is about
            rename = None
        else:
            password_match = PASSWORD_NAME.search(line)
            password = password_match.group(1) if password_match else None
            pair = pairs.get(password) if password in pairs else (pairs.get("") or next(iter(pairs.values())))
            name = pair.email
            rename = (pair.password_from, pair.password_new) if pair.password_from and pair.password_new else None
        line = re.sub(r"`" + re.escape(value) + r"`", f"`{name}`", line)
        line = pattern.sub(f"`{name}`", line)
        if rename and single_account and rename[0] in line:
            line = re.sub(r"\b" + re.escape(rename[0]) + r"\b", rename[1], line)
    return line


def applied_name(login, pairs, place):
    """The variable apply saved a place's login under (the user's --name included), or None."""
    if login.known:
        return place.known_name or pairs.get("chosen")
    if place.password in pairs:
        return pairs[place.password].email
    pair = pairs.get("") or next(iter(pairs.values()), None)
    if pair is None:
        return None
    return pair.email


# ---------------------------------------------------------------- scripts, by hand

BACKTICKED_NAME = re.compile(r"`([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)`")
COMMENT_STARTS = ("#", "--", "//", "/*", "*", "<!--", ";")


def command_check_scripts(product):
    """Lines in scripts and data files where an older apply put `NAME` in place of a login (migration 037).

    The old apply rewrote every text file, so a script could end up with
    "username=`ACME_STAGING_ADMIN_EMAIL`": the shell runs it as a command, SQL
    and Python take it as literal text. Comment lines are left out: a comment
    naming the variable is fine. Names only, never a value.
    """
    todo = False
    found_any = False
    for workdir in workdirs(product):
        found_any = True
        names = set(login_names(workdir))
        values = project_values(workdir)
        masks = {value: "<secret>" for value in values.values() if value and len(value) >= SHORTEST_MASKED_SECRET}
        lines_found = []
        for path in text_files(workdir):
            if not is_code(path):
                continue
            lines = read_lines(path)
            if lines is None:
                continue
            for number, line in enumerate(lines, 1):
                if line.strip().startswith(COMMENT_STARTS):
                    continue
                for match in BACKTICKED_NAME.finditer(line):
                    name = match.group(1)
                    if name in names or name.endswith(IDENTITY_SUFFIXES):
                        context, _password_like = masked(line, masks)
                        lines_found.append((path, number, name, context))
        print(f"workDir: {workdir.path} (product {workdir.product})")
        if not lines_found:
            print("  ok: no script names a login variable in backticks")
            continue
        todo = True
        print("  a login variable in backticks inside a script (an older apply put it where the login was; "
              "it breaks the script): change it by hand")
        for path, number, name, context in lines_found:
            print(f"    {relative(workdir, path)}:{number}  `{name}`; {script_advice(path, name)}")
            print(f"        | {context}")
    if not found_any:
        print("no product config with a workDir: nothing to check")
    return EXIT_TODO if todo else EXIT_OK


def knowledge_file(workdir_path, file_name):
    """(workdir, the file) when the file is in that working directory's scanned knowledge, else exits."""
    target = Path(workdir_path).expanduser().resolve()
    matches = [workdir for workdir in workdirs() if workdir.path.resolve() == target]
    if not matches:
        raise SystemExit(f"no product config has workDir {target}")
    workdir = matches[0]
    path = Path(file_name).expanduser()
    if not path.is_absolute():
        path = workdir.path / path
    path = path.resolve()
    if path not in [candidate.resolve() for candidate in text_files(workdir)]:
        raise SystemExit(f"{file_name} is not a text file of {workdir.path}'s knowledge or project skill")
    return workdir, path


def login_masks(workdir):
    """{value: label} for every known login and project secret, longest first when used."""
    values = project_values(workdir)
    known, _generic = known_logins(workdir, values)
    masks = {value: f"<login-{login_id(value)}>" for value in known}
    for value in values.values():
        if value and len(value) >= SHORTEST_MASKED_SECRET and value not in masks:
            masks[value] = "<secret>"
    return masks


# A value given to a name that holds a secret word: PASS='x', "password": "x", --token x, api_key = x,
# DB_PW=x, auth: x, credentials = x. Any literal is masked, whatever its characters.
SECRET_ASSIGNMENT = re.compile(
    r"(?P<name>[A-Za-z0-9_.-]*(?:pass(?:word|wd)?|pwd|pw|secret|token|api[_-]?key|(?<![A-Za-z])key|auth|bearer|"
    r"credentials?|otp|pin)[A-Za-z0-9_-]*)"
    r"(?P<between>[\"']?\s*(?:=|:)\s*|\s+)"
    r"(?P<value>\"[^\"]*\"|'[^']*'|`[^`]*`|[^\s,;)\]}]+)",
    re.IGNORECASE)
# user:password in a URL or after -u / --user.
USER_INFO = re.compile(r"(?P<before>(?://|(?:^|\s)(?:-u|--user)[\s=]+['\"]?)[^\s:/@'\"]+:)(?P<value>[^\s@'\"]+)")
# The token after Bearer / Basic / Token (an Authorization header), whatever its characters.
AUTH_SCHEME = re.compile(r"(?P<before>\b(?:Bearer|Basic|Token)\s+)(?P<value>[A-Za-z0-9._~+/=:-]{4,})")
# The password after -p of sshpass and the mysql tools (-p'x', -p x, -pX).
DASH_P_PASSWORD = re.compile(r"(?P<before>\b(?:sshpass|mysql|mysqldump|mysqladmin|mariadb)\b[^\n]*?\s-p\s*)"
                             r"(?P<value>\"[^\"]*\"|'[^']*'|[^\s'\"]+)")
QUOTED = re.compile(r"(?P<quote>[\"'`])(?P<value>[^\"'`\s]{6,})(?P=quote)")
BARE_TOKEN = re.compile(r"(?<![^\s=:(,\[])[^\s\"'`=:(),\[\]{}]{6,}(?![^\s,;)\]}])")
# Joined words (Content-Type, snake_case, os.path.join) and file names are code, not a secret.
JOINED_WORDS = re.compile(r"^[A-Za-z]+(?:[-_.][A-Za-z]+)*$")
FILE_NAME = re.compile(r"^[\w.-]+\.[A-Za-z]{1,5}$")
CODE_CHARACTERS = set("/$%{}()<>\\[]")


def looks_secret(value):
    """True for a value the scan would mask as password-like (letters with digits or a symbol), not code."""
    core = value.strip(EDGE_PUNCTUATION)
    if len(core) < 6 or PLACEHOLDER.match(core) or VARIABLE_NAME.match(core) or JOINED_WORDS.match(core):
        return False
    if core.startswith("-") or FILE_NAME.match(core) or any(character in CODE_CHARACTERS for character in core):
        return False
    return bool(PASSWORD_LIKE.match(core))


def looks_secret_bare(value):
    """looks_secret for an unquoted token, stricter (python3, sha256, utf8 are code): a symbol, or both cases and digits."""
    core = value.strip(EDGE_PUNCTUATION)
    if not looks_secret(core):
        return False
    if any(character in "!@#^&*+=~?" for character in core):
        return True
    return (len(core) >= 8 and any(c.isdigit() for c in core) and any(c.isupper() for c in core)
            and any(c.islower() for c in core))


def secret_value_masked(value):
    """<value> for a literal given to a secret name; a variable, a call or an empty string stays."""
    quote = value[0] if value[:1] in ("'", '"', "`") else ""
    inner = value[1:-1] if quote and len(value) > 1 else value
    if not inner or inner.startswith("$") or PLACEHOLDER.match(inner) or VARIABLE_NAME.match(inner):
        return value
    if any(character in "([{<" for character in inner) and not quote:
        return value
    if inner.lower() in ("none", "null", "true", "false", "undefined"):
        return value
    if not quote and (inner.startswith("-") or inner in ("Bearer", "Basic", "Token")):
        return value   # a flag (sshpass -p) or an auth scheme: the value after it is masked on its own
    return f"{quote}<value>{quote}"


def code_line_masked(line, masks):
    """A script line as it is, except every e-mail, known login, project secret and password-like value.

    The values of the scan (masked()) are hidden in code too: a literal given
    to a name with a secret word in it (PASS='...', "password": "...",
    --token ...), the password of user:password, and every quoted or bare
    value that looks like a password (letters with digits or a symbol) and
    isn't code (a path, a file name, joined words, a $variable, a call; an
    unquoted one needs a symbol, or both cases and digits).
    Each shows as <value>; the rest of the line stays as it is.
    """
    text = EMAIL.sub(lambda match: f"<login-{login_id(match.group(0))}>", line)
    for value, label in sorted(masks.items(), key=lambda item: -len(item[0])):
        text = text.replace(value, label)
    text = AUTH_SCHEME.sub(lambda match: match.group("before") + secret_value_masked(match.group("value")), text)
    text = DASH_P_PASSWORD.sub(lambda match: match.group("before") + secret_value_masked(match.group("value")),
                               text)
    text = SECRET_ASSIGNMENT.sub(
        lambda match: match.group("name") + match.group("between") + secret_value_masked(match.group("value")),
        text)
    text = USER_INFO.sub(lambda match: match.group("before") + secret_value_masked(match.group("value")), text)
    text = QUOTED.sub(lambda match: (match.group("quote") + "<value>" + match.group("quote")
                                     if looks_secret(match.group("value")) else match.group(0)), text)
    return BARE_TOKEN.sub(lambda match: "<value>" if looks_secret_bare(match.group(0)) else match.group(0), text)


def command_show_script(arguments):
    """The script with line numbers and the logins masked, so a change can be proposed without the value."""
    workdir, path = knowledge_file(arguments.workdir, arguments.file)
    lines = read_lines(path)
    if lines is None:
        print(f"{path} can't be read as UTF-8 text", file=sys.stderr)
        return EXIT_USAGE
    masks = login_masks(workdir)
    for number, line in enumerate(lines, 1):
        print(f"{number:5}  {code_line_masked(line, masks)}")
    return EXIT_OK


def command_replace_line(arguments):
    """Replaces one line that holds login ID with the user-approved text; the value never passes the agent."""
    if not arguments.confirmed:
        print("replace-line changes a script only after the user's yes for that file: show the change "
              "(show-script), ask, then run it again with --confirmed", file=sys.stderr)
        return EXIT_USAGE
    workdir, path = knowledge_file(arguments.workdir, arguments.file)
    lines = read_lines(path)
    if lines is None or not 1 <= arguments.line <= len(lines):
        print(f"{relative(workdir, path)} has no line {arguments.line}", file=sys.stderr)
        return EXIT_USAGE
    old = lines[arguments.line - 1]
    masks = login_masks(workdir)
    if f"<login-{arguments.id}>" not in code_line_masked(old, masks):
        print(f"stopped: {relative(workdir, path)}:{arguments.line} has no login {arguments.id} "
              "(nothing written)", file=sys.stderr)
        return EXIT_USAGE
    new_text = arguments.text.strip()
    if code_line_masked(new_text, masks) != new_text:
        print("stopped: the new text holds a login or a secret value (nothing written)", file=sys.stderr)
        return EXIT_USAGE
    indent = old[:len(old) - len(old.lstrip())]
    lines[arguments.line - 1] = indent + new_text
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"  {relative(workdir, path)}:{arguments.line} replaced (login {arguments.id} no longer in it)")
    return EXIT_OK


def command_apply(arguments):
    if not arguments.confirmed:
        return cp.not_confirmed("apply")
    target = Path(arguments.workdir).expanduser().resolve()
    matches = [workdir for workdir in workdirs() if workdir.path.resolve() == target]
    if not matches:
        print(f"no product config has workDir {target}", file=sys.stderr)
        return EXIT_USAGE
    workdir = matches[0]
    names = parse_overrides(arguments.name, "--name")
    passwords = parse_overrides(arguments.password, "--password")
    overrides = parse_fields(arguments.field)
    accepted = set(arguments.accept or []) | {identifier for identifier, _password in names}
    keep = set(arguments.keep or [])
    found = find(workdir)
    project_path = env_secrets.project_file(workdir.path)
    values = project_values(workdir)

    moving = []                                   # (login, pairs)
    left = []
    for login in found.logins:
        if login.known:
            chosen = names.get((login.id, ""))
            if chosen and chosen not in login.known_names:
                print(f"stopped: {login.id} is the value of {', '.join(login.known_names)}; --name must be one "
                      "of them (nothing written)")
                return EXIT_USAGE
            if login.unclear and not chosen:
                left.append(login)
            moving.append((login, {"chosen": chosen} if chosen else {}))
        elif login.id in accepted and login.id not in keep:
            pairs = chosen_pairs(login, names, passwords)
            if not pairs:
                print(f"stopped: {login.id} has no proposed name; give one with --name {login.id}=NAME")
                return EXIT_USAGE
            moving.append((login, pairs))
        elif login.id not in keep:
            left.append(login)
    to_save, problem = plan_values([(login, pairs) for login, pairs in moving if not login.known], values)
    if to_save is None:
        print(f"stopped: {problem} (nothing written)")
        return EXIT_CONFLICT

    if arguments.dry_run:
        print("dry run, nothing written:")
    rows = []
    empty_names = []
    for login, pairs in moving:
        if login.known:
            continue
        for pair in pairs.values():
            print(f"  {login.id}: login as {pair.email}" + (f", password as {pair.password_new}" if pair.password_new else ""))
            rows.append((pair.email, setup_row(workdir, pair.email)))
            if pair.password_from and not pair.password_new and not (values.get(pair.password_from) or "").strip():
                # The text names it as this account's password, but nobody has its value yet: fill it in.
                rows.append((pair.password_from, setup_row(workdir, pair.password_from)))
                empty_names.append(pair.password_from)
            if pair.password_new:
                rows.append((pair.password_new, setup_row(workdir, pair.password_new)))
                if pair.password_new not in to_save and not (values.get(pair.password_new) or "").strip():
                    empty_names.append(pair.password_new)
    if not arguments.dry_run:
        for name, value in to_save.items():
            env_secrets.set_value(name, value, project_path)
            if env_secrets.parse(project_path).get(name) != value:
                print(f"stopped: {name} doesn't read back the same from {project_path.name}")
                return EXIT_CONFLICT
    for name in to_save:
        print(f"  {project_path.name}: {name} saved")

    moves = [(login.value, login, pairs) for login, pairs in moving]
    moves.sort(key=lambda item: -len(item[0]))
    changed_files = []
    for path in text_files(workdir):
        if is_code(path):
            continue            # a backticked name breaks a script: listed below, changed by hand
        lines = read_lines(path)
        if lines is None:
            continue
        new_lines = [rewrite_line(line, moves, workdir) for line in lines]
        if new_lines != lines:
            changed_files.append(relative(workdir, path))
            if not arguments.dry_run:
                path.write_text("\n".join(new_lines), encoding="utf-8")
    for file_name in changed_files:
        print(f"  text: {file_name} names the variables instead of the logins")
    for login, pairs in moving:
        for place in login.code_places():
            name = applied_name(login, pairs, place) or "its variable"
            print(f"  script: {relative(workdir, place.path)}:{place.line} still has the login of {name}, "
                  "not changed: change it by hand (scan says how)")

    added_fields = []
    if arguments.add_fields:
        for missing in found.fields:
            name = overrides.get(missing.label, missing.proposed)
            print(f"  config: {missing.label}.{missing.key} = {name}")
            added_fields.append(name)
            rows.append((name, setup_row(workdir, name)))
            if not arguments.dry_run:
                data = json.loads(missing.config.read_text(encoding="utf-8"))
                block = data
                for key in missing.path:
                    block = block[int(key)] if isinstance(block, list) else block[key]
                block[missing.key] = name
                cp.write_config(missing.config, data)
    empty_names += added_fields

    if not arguments.dry_run:
        if empty_names:
            added, _already = env_secrets.add_names(empty_names, project_path)
            for name in added:
                print(f"  {project_path.name}: {name}= added empty, for the user to fill in")
        if rows and (workdir.path / env_secrets.SETUP_FILE).is_file():
            for name in cp.add_setup_rows(workdir.path, rows):
                print(f"  setup.md: row added for {name}")
        if keep:
            save_kept(workdir, keep)
        if moving or added_fields:
            cp.add_log_line(workdir.path, "setup: test-account logins moved out of the text into "
                                          f"{project_path.name}, the text names the variables (migration 034)")
    for identifier in sorted(keep):
        print(f"  {identifier} kept as it is (not a test account)")
    for login in left:
        if login.known:
            print(f"  {login.id} left on the lines where it can't tell which of {', '.join(login.known_names)} "
                  f"they are about: --name {login.id}=NAME")
            continue
        print(f"  {login.id} left ({login.group}): no --accept, --name or --keep given")
    print(f"done: {len(moving)} login(s) replaced in {len(changed_files)} file(s), {len(to_save)} value(s) saved, "
          f"{len(added_fields)} config field(s) added" + (" (dry run)" if arguments.dry_run else ""))
    if not arguments.dry_run:
        env_secrets.print_fill_in(workdir.path)
    return EXIT_OK


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan")
    scan.add_argument("--product")
    apply = commands.add_parser("apply")
    apply.add_argument("--workdir", required=True)
    apply.add_argument("--confirmed", action="store_true")
    apply.add_argument("--accept", action="append")
    apply.add_argument("--name", action="append")
    apply.add_argument("--password", action="append")
    apply.add_argument("--keep", action="append")
    apply.add_argument("--add-fields", action="store_true")
    apply.add_argument("--field", action="append")
    apply.add_argument("--dry-run", action="store_true")
    check = commands.add_parser("check-scripts")
    check.add_argument("--product")
    show = commands.add_parser("show-script")
    show.add_argument("--workdir", required=True)
    show.add_argument("file")
    replace = commands.add_parser("replace-line")
    replace.add_argument("--workdir", required=True)
    replace.add_argument("--file", required=True)
    replace.add_argument("--line", type=int, required=True)
    replace.add_argument("--id", required=True)
    replace.add_argument("--text", required=True)
    replace.add_argument("--confirmed", action="store_true")
    return parser.parse_args(argv)


def main(argv):
    arguments = parse_arguments(argv)
    if arguments.command == "scan":
        return command_scan(arguments.product)
    if arguments.command == "check-scripts":
        return command_check_scripts(arguments.product)
    if arguments.command == "show-script":
        return command_show_script(arguments)
    if arguments.command == "replace-line":
        return command_replace_line(arguments)
    return command_apply(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
