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
to its own password (ACME_STAGE_REVIEWER_EMAIL with ACME_STAGE_REVIEWER_PASSWORD,
or _USERNAME for a username login), one pair per account even when two
accounts share a value, and the text names the variables.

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
                    X_2_PASSWORD, a copy of X_PASSWORD, and a line where it
                    is the only account names the new password (a line with
                    several accounts keeps X_PASSWORD). Without a password on its lines, the
                    role its e-mail names and the environment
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

Usage:
  plain_logins.py scan [--product NAME]
      the groups above per working directory; exit 1 when anything is left
      to move or decide
  plain_logins.py apply --workdir DIR --confirmed [--accept ID]... [--name ID[:PASSWORD_VAR]=VARIABLE]...
                        [--password ID[:PASSWORD_VAR]=VARIABLE]... [--keep ID]...
                        [--add-fields] [--field FILE:FIELD=VARIABLE]... [--dry-run]
      known values: the text names the variable instead.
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
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".sh", ".sql", ".yaml", ".yml", ".csv", ".js", ".ts", ".http"}
SKIPPED_FOLDERS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
IDENTITY_SUFFIXES = ("_EMAIL", "_USERNAME", "_LOGIN")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PASSWORD_NAME = re.compile(r"\b([A-Z][A-Z0-9_]*_PASSWORD)\b")
SHORTEST_MASKED_SECRET = 4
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


@dataclass
class Login:
    """One login value found in the text (the value is never printed)."""
    id: str
    value: str
    known: Optional[str] = None          # the variable already holding it
    group: str = MOVE
    pairs: Dict[str, Pair] = field(default_factory=dict)   # password variable ("" for none) -> pair
    note: str = ""
    places: List[Place] = field(default_factory=list)
    contexts: List[str] = field(default_factory=list)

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
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and path not in files:
                files.append(path)
    return files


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
    """({value: name} to look for, [(name, why not looked for)])."""
    known = {}
    generic = []
    for name in login_names(workdir):
        value = (values.get(name) or "").strip()
        if not value:
            continue
        reason = env_secrets.generic_login_reason(name, value, workdir.path)
        if reason:
            generic.append((name, reason))
        elif value not in known:
            known[value] = name
    return known, generic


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
    """The line with every e-mail as <login ID> and every other given value as its label, shortened.

    E-mails go first, so a secret that is part of an address (a short Basic
    Auth username) can't break the address in two and leave half of it shown.
    """
    text = EMAIL.sub(lambda match: f"<login {login_id(match.group(0))}>", line.strip())
    for value, label in sorted(values.items(), key=lambda item: -len(item[0])):
        text = text.replace(value, label)
    if len(text) > LONGEST_CONTEXT:
        text = text[:LONGEST_CONTEXT] + "..."
    return text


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


def propose(workdir, login, lines_by_place, taken):
    """Fills login.pairs, or moves the login to DECIDE with what to ask."""
    passwords = []
    for place in login.places:
        if place.password and place.password not in passwords:
            passwords.append(place.password)
    for password in passwords:
        base = password[:-len("_PASSWORD")]
        chosen = free_base(base, taken)
        if chosen == base:
            login.pairs[password] = Pair(email=f"{base}_EMAIL", password_from=password,
                                         reason=f"the password {password} on its lines")
        else:
            login.pairs[password] = Pair(email=f"{chosen}_EMAIL", password_from=password,
                                         password_new=f"{chosen}_PASSWORD",
                                         reason=f"{base}_EMAIL is another account's; its own password "
                                                f"{chosen}_PASSWORD, a copy of {password}")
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


def find(workdir):
    """Everything the scan reports for one working directory; values stay inside."""
    values = project_values(workdir)
    known, generic = known_logins(workdir, values)
    kept = kept_hashes(workdir)
    domains = own_domains(workdir)
    masks = {value: f"<login {login_id(value)}>" for value in known}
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
            for value, name in known.items():
                if patterns[value].search(line):
                    login = logins.setdefault(value, Login(id=login_id(value), value=value, known=name))
                    login.places.append(Place(path, number, password))
                    login.contexts.append(masked(line, masks))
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
                login.contexts.append(masked(line, masks))
                lines_of.setdefault(value, []).append(line)
    taken = set(values) | set(login_names(workdir))
    for login in logins.values():
        if login.known is None and login.group == MOVE:
            propose(workdir, login, lines_of.get(login.value, []), taken)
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
    return ", ".join(f"{relative(workdir, place.path)}:{place.line}" for place in login.places)


def show_contexts(login):
    for context in login.contexts[:CONTEXTS_SHOWN]:
        print(f"        | {context}")


def describe(workdir, found):
    print(f"workDir: {workdir.path} (product {workdir.product})")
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
                print(f"    {login.id}  known: the value of {login.known}, {len(login.places)} place(s): "
                      f"{place_list(workdir, login)}")
            else:
                print(f"    {login.id}  e-mail, {len(login.places)} place(s): {place_list(workdir, login)}")
                for key, pair in login.pairs.items():
                    lines = f"lines naming {key}" if key else "its lines"
                    print(f"        {lines} -> {pair.email} ({pair.reason})")
            show_contexts(login)
    if decide:
        print("  needs a decision (whose account, which environment, or not a login: --keep):")
        for login in decide:
            print(f"    {login.id}  e-mail, {len(login.places)} place(s): {place_list(workdir, login)}; {login.note}")
            show_contexts(login)
    if personal:
        print("  personal address in shared knowledge (yours or a teammate's, not a test account; no project "
              "variable: move it to your own notes or replace it with a role, then --keep):")
        for login in personal:
            print(f"    {login.id}  {len(login.places)} place(s): {place_list(workdir, login)}")
            show_contexts(login)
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


def rewrite_line(line, moves):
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
            name, rename = login.known, None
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
            moving.append((login, {}))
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
        lines = read_lines(path)
        if lines is None:
            continue
        new_lines = [rewrite_line(line, moves) for line in lines]
        if new_lines != lines:
            changed_files.append(relative(workdir, path))
            if not arguments.dry_run:
                path.write_text("\n".join(new_lines), encoding="utf-8")
    for file_name in changed_files:
        print(f"  text: {file_name} names the variables instead of the logins")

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
    return parser.parse_args(argv)


def main(argv):
    arguments = parse_arguments(argv)
    if arguments.command == "scan":
        return command_scan(arguments.product)
    return command_apply(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
