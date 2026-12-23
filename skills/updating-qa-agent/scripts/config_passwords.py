#!/usr/bin/env python3
"""Moves test-account logins and passwords out of the product configs into the
product's <workDir>/.env.project.<product> (migration 023; it was <workDir>/.env.local
before migration 033), and renames login variables
named after a part of the app to names that say whose account they are
(migration 028). Never prints a value: values are read, compared and written
only inside this script.

A config used to hold the login itself: `password` anywhere, and `email` or
`username` in a login or basicAuth block (`surfaces.<surface>.login.email`,
`surfaces.<surface>.login.password`, `basicAuth.username`,
`basicAuth.password`). Now it holds only the variable's name in
`passwordEnv`, `emailEnv` or `usernameEnv`, and runs read the value with
env_secrets.py.

This script only proposes names. The agent shows every proposal with its
reason and asks the user; `apply` and `rename` write only after the user said
yes, which the agent passes as --confirmed (and a changed name as --name).

Usage:
  config_passwords.py scan [--product NAME]
      every login field holding a value in the product configs: file, field,
      whether it holds a value or a placeholder, the proposed variable name
      and why (the account it is for, or a setup.md row naming the same account)
  config_passwords.py apply --product NAME --confirmed [--name FILE:FIELD=VARIABLE]... [--where TEXT] [--dry-run]
      for each field of that product: saves the value in <workDir>/.env.project.<product>
      (unless it is a placeholder or the variable already holds it), checks it
      reads back the same, replaces `email` / `username` / `password` with
      `emailEnv` / `usernameEnv` / `passwordEnv`, and adds a row to
      <workDir>/testing-knowledge/setup.md when that file exists (--where
      fills its "Where to get it" column). --name overrides one proposed
      name, e.g. --name acme-staging.json:basicAuth.password=ACME_STAGING_BASIC_AUTH_PASSWORD
  config_passwords.py surface-names [--product NAME]
      every login variable name (emailEnv, usernameEnv, passwordEnv in a
      `login` block) that names a part of the app (ACME_STAGING_BACKOFFICE_EMAIL)
      instead of an account, with the proposed account name and why
  config_passwords.py rename --product NAME --confirmed [--name OLD=NEW]... [--keep-existing OLD]... [--dry-run]
      renames those names (the proposals, or the ones given with --name) in
      <workDir>/.env.project.<product>, every product config of the working directory,
      and the text files that mention them in testing-knowledge/,
      domain-knowledge/ and the project skill (projectSkill), never the
      product's own repos elsewhere in the working directory. When the new name already holds a
      different value, nothing changes (exit 3) until the user decides:
      --keep-existing OLD keeps the new name's value and drops OLD's

Names follow PRODUCT_ENVIRONMENT_ACCOUNT_WHAT, where the account is whose
login it is, never the part of the app it is used in:
  1. a setup.md row describing the same account (the same e-mail or username
     in its text, or the same role in its name) is reused;
  2. otherwise the account is the login's role (`login.role`, or "Role
     REVIEWER" in `login.notes`), else the role the e-mail's local part or the
     username names (reviewer@..., admin@...): ACME_STAGING_REVIEWER_EMAIL,
     ACME_STAGING_REVIEWER_PASSWORD;
  3. only when none of these says whose account it is, the surface name
     (ACME_STAGING_BACKOFFICE_PASSWORD), marked "ask the user".
Basic Auth isn't a person's account: ACME_STAGING_BASIC_AUTH_USERNAME.
Placeholders (REPLACE_ME, empty) get a name too and an empty NAME= line in
the project file: the user fills it in. apply and rename end with the
EMPTY line (env_secrets.py, "edit") when the file has empty names.
Every account gets its own names even when the values repeat: when two
accounts (a different e-mail or username, or two login blocks whose login
isn't known) would get the same name, the second gets _2_ (ACME_STAGING_
REVIEWER_2_EMAIL, ACME_STAGING_REVIEWER_2_PASSWORD) and scan says so; apply
and rename stop when the names given with --name would still put two
accounts under one name.
A --name whose label matches nothing (apply: FILE:FIELD as the scan prints
it; rename: the old name) stops with exit 1 before anything is written.
Exit codes: 0 done, 1 usage or config problem, 3 a variable already holds
a different value, or two accounts would share a name (nothing changed for
that product).
Stdlib only, works on macOS system Python 3.9.
"""
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "skills" / "configure-project" / "scripts"))
import env_secrets  # noqa: E402
import project_secrets  # noqa: E402

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
ENV_DIR = CLAUDE_DIR / "environments"
META_FILES = {"atlassian-connectors.json", "project-repo.json", "evidence.json", "handoff.json", "postman.json",
              "qa-agent-migrations.json", "qa-agent-updates.json", "qa-agent-preferences.json"}
PLACEHOLDERS = {"", "REPLACE_ME"}
# Login data a config never holds as a value: key -> the key naming its variable.
LOGIN_KEYS = {"password": "passwordEnv", "email": "emailEnv", "username": "usernameEnv"}
# The other way round: passwordEnv -> password.
ENV_KEYS = {env_key: key for key, env_key in LOGIN_KEYS.items()}
# The last part of a variable name for each login key.
WHAT_PARTS = {"password": "PASSWORD", "email": "EMAIL", "username": "USERNAME"}
# Blocks where "email" and "username" are login data ("password" is, anywhere).
LOGIN_BLOCKS = {"login", "basicAuth"}
# Words that name a role when they appear in an e-mail's local part or a username.
ROLE_WORDS = {"admin", "administrator", "superadmin", "auditor", "inspector", "manager", "owner",
              "operator", "reviewer", "approver", "viewer", "editor", "supervisor", "support",
              "employee", "employer", "customer", "client", "agent", "officer", "accountant",
              "moderator", "tester", "user", "guest", "member", "partner", "vendor", "teacher",
              "student", "doctor", "patient", "driver", "courier", "merchant", "seller", "buyer"}
# "Role REVIEWER", "role: reviewer", "role=REVIEWER" in a login's notes.
ROLE_IN_NOTES = re.compile(r"\brole\b\s*[:=]?\s*[`'\"]?([A-Za-z][A-Za-z0-9_-]*)", re.IGNORECASE)
# Folders of a working directory never searched when renaming a variable.
SKIPPED_FOLDERS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
LARGEST_TEXT_FILE = 2 * 1024 * 1024
EXIT_OK = 0
EXIT_USAGE = 1
EXIT_CONFLICT = 3


@dataclass
class Proposal:
    """A proposed variable name and why it was chosen (never holding a value)."""
    name: str
    reason: str
    ask_whose: bool = False          # no account found: the user must say whose login it is


@dataclass
class Account:
    """Whose login a login block holds, as far as the config and the project file tell."""
    role: Optional[str]              # e.g. REVIEWER
    role_source: str                 # where the role came from, for the reason text
    identity: Optional[str]          # the e-mail or username (a value: never printed)


@dataclass
class SetupRow:
    """One row of the Secrets table in testing-knowledge/setup.md."""
    name: str
    environment: str
    text: str                        # every cell of the row, for finding an e-mail or a role


@dataclass
class Finding:
    """One login field (password, email or username) holding a value in one config file."""
    config: Path
    data: dict
    product: str
    environment: str
    workdir: Optional[Path]
    path: List[str]          # keys from the top of the file down to the login key
    value: str
    proposed: str
    reason: str = ""
    account: Optional[Account] = None
    reuse: Optional[str] = None      # the proposed name, when the project file already holds this value under it
    account_key: tuple = ()          # whose login this is (account_key); never a value in clear
    shared_note: str = ""            # set when another account was proposed the same name

    @property
    def field(self):
        return ".".join(self.path)

    @property
    def key(self):
        """password, email or username."""
        return self.path[-1]

    @property
    def env_key(self):
        """passwordEnv, emailEnv or usernameEnv."""
        return LOGIN_KEYS[self.key]

    @property
    def is_placeholder(self):
        return self.value.strip() in PLACEHOLDERS

    @property
    def label(self):
        return f"{self.config.name}:{self.field}"


@dataclass
class SurfaceName:
    """A login variable name in a config that names a part of the app, not an account."""
    config: Path
    product: str
    environment: str
    workdir: Optional[Path]
    field: str               # e.g. surfaces.backoffice.login.passwordEnv
    old: str
    proposal: Proposal
    account_key: tuple = ()  # whose login this is (account_key); never a value in clear
    keep: bool = False       # the name already says whose account it is: listed only to spot shared names


def variable_part(text):
    """Upper case with every run of other characters as one underscore: 'acme-api' -> 'ACME_API'."""
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_")


def join_name(*parts):
    return "_".join(part for part in parts if part)


def is_basic_auth(path):
    return path[:1] == ["basicAuth"]


def surface_of(path):
    """The surface name for surfaces.<surface>.login..., else None."""
    if len(path) >= 2 and path[0] == "surfaces":
        return path[1]
    return None


# --- whose account a login is ----------------------------------------------

def role_from_login_block(block):
    """(ROLE, where it came from) from `role` or the notes of a login block, or None."""
    role = block.get("role")
    if isinstance(role, str) and role.strip():
        return variable_part(role), "login.role"
    notes = block.get("notes")
    if isinstance(notes, str):
        for match in ROLE_IN_NOTES.finditer(notes):
            word = match.group(1)
            if word.isupper() or word.lower() in ROLE_WORDS:
                return variable_part(word), "login.notes"
    return None


def role_from_identity(identity):
    """The role an e-mail's local part or a username names (reviewer@..., qa-admin), or None."""
    if not identity:
        return None
    local_part = identity.split("@", 1)[0].split("+", 1)[0]
    words = [word for word in re.split(r"[^a-z]+", local_part.lower()) if word]
    roles = [word for word in words if word in ROLE_WORDS]
    if not roles:
        return None
    return variable_part("_".join(roles))


def login_identity(block, workdir):
    """The e-mail or username of a login block: written in it, or read through its emailEnv/usernameEnv."""
    for key in ("email", "username"):
        value = block.get(key)
        if isinstance(value, str) and value.strip() not in PLACEHOLDERS:
            return value.strip()
    if workdir is None:
        return None
    project_values = env_secrets.parse(env_secrets.project_file(workdir))
    for env_key in ("emailEnv", "usernameEnv"):
        name = block.get(env_key)
        if isinstance(name, str):
            value = project_values.get(name, "")
            if value.strip() not in PLACEHOLDERS:
                return value.strip()
    return None


def account_of(block, workdir):
    """Whose login this block holds: its role and its e-mail or username."""
    identity = login_identity(block, workdir)
    from_block = role_from_login_block(block)
    if from_block:
        role, source = from_block
        return Account(role=role, role_source=source, identity=identity)
    role = role_from_identity(identity)
    if role:
        return Account(role=role, role_source="the e-mail or username", identity=identity)
    return Account(role=None, role_source="", identity=identity)


def account_key(workdir, account, fallback):
    """What tells two accounts apart: the e-mail or username, else the fallback.

    The fallback is the login block (023) or the old variable pair (028): when
    neither the config nor the project file holds the login, two blocks count
    as two accounts. Used only for comparing, never printed.
    """
    if account is not None and account.identity:
        return (str(workdir), "login", account.identity.strip().lower())
    return (str(workdir),) + tuple(fallback)


def what_of(name):
    """(name without _EMAIL/_PASSWORD/_USERNAME, that last part), or (name, "")."""
    for what in WHAT_PARTS.values():
        if name.endswith("_" + what):
            return name[:-len(what) - 1], what
    return name, ""


def numbered(name, number):
    """ACME_STAGING_REVIEWER_EMAIL, 2 -> ACME_STAGING_REVIEWER_2_EMAIL."""
    base, what = what_of(name)
    if not what:
        return f"{name}_{number}"
    return f"{base}_{number}_{what}"


def number_shared_names(items, owns=None):
    """Gives every account its own names when two accounts were proposed the same ones.

    Rule: each account has its own variable pair, even when the values are
    the same. Items are (key, name) pairs: key is the account_key, name the
    proposed name. The first account keeps the name (or the one whose value
    the project file already holds under it, per `owns`); the next ones get
    _2_, _3_ before EMAIL/PASSWORD/USERNAME, the same number for the e-mail
    and the password of one account. Returns {index: (new name, other name)}
    for the items renamed, other name being the name they would have shared.
    """
    owns = owns or (lambda _index: False)
    accounts_by_base: Dict[tuple, list] = {}
    for index, (key, name) in enumerate(items):
        base, _what = what_of(name)
        group = (key[0], base)
        accounts = accounts_by_base.setdefault(group, [])
        if key not in accounts:
            accounts.append(key)
    for group, accounts in accounts_by_base.items():
        owners = [key for key in accounts
                  if any(owns(index) for index, (item_key, name) in enumerate(items)
                         if item_key == key and (item_key[0], what_of(name)[0]) == group)]
        accounts_by_base[group] = owners[:1] + [key for key in accounts if key not in owners[:1]]
    taken = {name for _key, name in items}
    changes = {}
    numbers: Dict[tuple, int] = {}
    for index, (key, name) in enumerate(items):
        base, _what = what_of(name)
        accounts = accounts_by_base[(key[0], base)]
        position = accounts.index(key)
        if position == 0:
            continue
        number_key = (key[0], base, key)
        if number_key not in numbers:
            number = position + 1
            while numbered(name, number) in taken:
                number += 1
            numbers[number_key] = number
        new = numbered(name, numbers[number_key])
        taken.add(new)
        changes[index] = (new, name)
    return changes


# --- setup.md ---------------------------------------------------------------

def setup_table(workdir):
    """Every row of the Secrets table in <workdir>/testing-knowledge/setup.md (empty when there is none)."""
    if workdir is None:
        return []
    path = workdir / env_secrets.SETUP_FILE
    if not path.is_file():
        return []
    rows = []
    for line in env_secrets.secrets_section(path.read_text(encoding="utf-8").splitlines()):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        first = cells[0] if cells else ""
        if len(first) <= 2 or not (first.startswith("`") and first.endswith("`")):
            continue
        name = first[1:-1]
        if not env_secrets.VALID_NAME.match(name):
            continue
        environment = cells[2].lower() if len(cells) > 2 else ""
        rows.append(SetupRow(name=name, environment=environment, text=" ".join(cells[1:])))
    return rows


def same_account_in_setup(rows, what, environment, account, exclude):
    """(name, how it matched) of a setup.md row for the same account and the same WHAT, or None.

    The same e-mail or username in the row's text wins over the same role in
    the row's name. Rows of another environment are skipped (`all` fits every
    environment).
    """
    fitting = []
    for row in rows:
        if row.name in exclude or not row.name.endswith("_" + what):
            continue
        if row.environment not in (environment.lower(), "all", "-", ""):
            continue
        fitting.append(row)
    if account.identity:
        for row in fitting:
            if account.identity.lower() in row.text.lower():
                return row.name, "the same e-mail or username"
    if account.role:
        for row in fitting:
            if f"_{account.role}_" in f"_{row.name}":
                return row.name, f"the same role {account.role}"
    return None


# --- the proposal -----------------------------------------------------------

def propose(product, environment, path, account, setup_rows, exclude=(), with_environment=True):
    """The name for one login field and why: setup.md reuse, the account, or the surface as a last resort."""
    key = path[-1] if path[-1] in LOGIN_KEYS else ENV_KEYS[path[-1]]
    what = WHAT_PARTS[key]
    environment_part = variable_part(environment) if with_environment else ""
    prefix = join_name(variable_part(product), environment_part)
    if is_basic_auth(path):
        return Proposal(join_name(prefix, "BASIC_AUTH", what),
                        "Basic Auth in front of the environment, not a person's account")
    if account is not None:
        reused = same_account_in_setup(setup_rows, what, environment, account, exclude)
        if reused:
            name, how = reused
            return Proposal(name, f"setup.md already names this account ({how}): reused")
        if account.role:
            return Proposal(join_name(prefix, account.role, what),
                            f"account role {account.role} from {account.role_source}")
    surface = surface_of(path)
    if surface:
        fallback = variable_part(surface)
    else:
        fallback = variable_part("_".join(path[:-1]))
    return Proposal(join_name(prefix, fallback, what),
                    "no role in the config or the login: ask whose account it is "
                    "(the part of the app is only a fallback)", ask_whose=True)


def login_paths(node, prefix=None, block=""):
    """Key paths of every login value in the config.

    A "password" key anywhere; "email" and "username" inside a login or
    basicAuth block.
    """
    prefix = prefix or []
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "password" and isinstance(value, str):
                found.append(prefix + [key])
            elif key in ("email", "username") and block in LOGIN_BLOCKS and isinstance(value, str):
                found.append(prefix + [key])
            elif isinstance(value, (dict, list)):
                found += login_paths(value, prefix + [key], key)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += login_paths(value, prefix + [str(index)], block)
    return found


def env_name_paths(node, prefix=None, block=""):
    """Key paths of every emailEnv, usernameEnv and passwordEnv inside a `login` block."""
    prefix = prefix or []
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ENV_KEYS and block == "login" and isinstance(value, str):
                found.append(prefix + [key])
            elif isinstance(value, (dict, list)):
                found += env_name_paths(value, prefix + [key], key)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += env_name_paths(value, prefix + [str(index)], block)
    return found


def lookup(data, path):
    """The value at a key path (list indexes as strings)."""
    node = data
    for key in path:
        if isinstance(node, list):
            node = node[int(key)]
        else:
            node = node[key]
    return node


def product_configs(product=None):
    """(path, data) of each product config, optionally only one product's."""
    configs = []
    if not ENV_DIR.is_dir():
        return configs
    for path in sorted(ENV_DIR.glob("*.json")):
        if path.name in META_FILES:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"skipped {path.name}: not readable JSON", file=sys.stderr)
            continue
        if not isinstance(data, dict):
            continue
        if product and data.get("product") != product:
            continue
        configs.append((path, data))
    return configs


def config_identity(path, data):
    """(product, environment, workdir) of one config."""
    name = str(data.get("product") or path.stem)
    environment = str(data.get("environment") or path.stem.replace(f"{name}-", "", 1))
    work_dir = data.get("workDir")
    workdir = Path(work_dir).expanduser() if isinstance(work_dir, str) and work_dir else None
    return name, environment, workdir


def find_logins(product=None):
    """Every login value in the configs, with a proposed name, never printing a value.

    Every account gets its own variable: two accounts with the same password
    become two names holding the same value, and two accounts proposed the
    same name (the same role) get numbered names (number_shared_names). A
    value already in the project file is reused only under the finding's own
    proposed name (the same account on the same environment), never under
    another account's name.
    """
    findings = []
    values_by_workdir = {}
    for path, data in product_configs(product):
        name, environment, workdir = config_identity(path, data)
        project_values = {}
        if workdir is not None:
            project_values = env_secrets.filled(env_secrets.parse(env_secrets.project_file(workdir)))
        values_by_workdir[str(workdir)] = project_values
        rows = setup_table(workdir)
        surface_style = surface_style_names(rows, data)
        for key_path in login_paths(data):
            value = lookup(data, key_path)
            account = None
            if not is_basic_auth(key_path):
                account = account_of(lookup(data, key_path[:-1]), workdir)
            proposal = propose(name, environment, key_path, account, rows, exclude=surface_style)
            finding = Finding(config=path, data=data, product=name, environment=environment,
                              workdir=workdir, path=key_path, value=value,
                              proposed=proposal.name, reason=proposal.reason, account=account,
                              account_key=account_key(workdir, account, ("block", path.name) + tuple(key_path[:-1])))
            findings.append(finding)

    def owns(index):
        finding = findings[index]
        values = values_by_workdir.get(str(finding.workdir), {})
        return not finding.is_placeholder and values.get(finding.proposed) == finding.value

    items = [(finding.account_key, finding.proposed) for finding in findings]
    for index, (new, shared) in number_shared_names(items, owns).items():
        finding = findings[index]
        finding.proposed = new
        finding.shared_note = (f"another account was proposed {shared} too: numbered, each account has its "
                               "own names; ask the user whether it really is another account")
    for finding in findings:
        values = values_by_workdir.get(str(finding.workdir), {})
        if not finding.is_placeholder and values.get(finding.proposed) == finding.value:
            finding.reuse = finding.proposed
    return findings


def shared_by_two_accounts(named):
    """Lines for names that two different accounts would get: [(name, labels)].

    `named` is a list of (name, account key, label). One account may use a
    name in several places (the same login on two surfaces); two accounts never.
    """
    accounts: Dict[str, dict] = {}
    for name, key, label in named:
        accounts.setdefault(name, {}).setdefault(key, []).append(label)
    shared = []
    for name, by_account in accounts.items():
        if len(by_account) > 1:
            labels = [label for labels in by_account.values() for label in labels]
            shared.append((name, labels))
    return shared


def taken_with_other_value(finding, name):
    """True when the project file already has this name with a different value.

    An empty NAME= line (left by add-names for the user to fill in) counts as
    missing, as everywhere in env_secrets.py, so the value can go into it.
    """
    if finding.workdir is None:
        return False
    current = env_secrets.filled(env_secrets.parse(env_secrets.project_file(finding.workdir))).get(name)
    return current is not None and current != finding.value


def state_of(finding):
    if finding.is_placeholder:
        return "placeholder (no value yet)"
    return "value"


def command_scan(product):
    findings = find_logins(product)
    if not findings:
        print("no logins or passwords in the product configs")
        return EXIT_OK
    for finding in findings:
        name = finding.reuse or finding.proposed
        notes = []
        if finding.reuse:
            notes.append(f"already in the project file as {finding.reuse} with this value, reused")
        else:
            notes.append(finding.reason)
            if finding.shared_note:
                notes.append(finding.shared_note)
            if not finding.is_placeholder and taken_with_other_value(finding, name):
                notes.append(f"{name} already in the project file with a different value: pick another name")
        if finding.workdir is None:
            notes.append("config has no workDir")
        line = f"{finding.product}  {finding.config.name}  {finding.field}  {state_of(finding)}  -> {name}"
        line += "  (" + "; ".join(notes) + ")"
        print(line)
    print("proposals only: show them with their reasons and ask before apply --confirmed")
    return EXIT_OK


def parse_overrides(arguments):
    """{LABEL: VARIABLE} from --name LABEL=VARIABLE (LABEL is FILE:FIELD for apply, OLD for rename)."""
    overrides = {}
    position = 0
    while position < len(arguments):
        if arguments[position] == "--name":
            if position + 1 >= len(arguments) or "=" not in arguments[position + 1]:
                sys.exit("--name needs LABEL=VARIABLE")
            label, name = arguments[position + 1].split("=", 1)
            if not env_secrets.VALID_NAME.match(name):
                sys.exit(f"{name!r} is not a valid variable name")
            overrides[label] = name
            position += 2
            continue
        position += 1
    return overrides


def unknown_labels(overrides, labels, form, fields):
    """EXIT_USAGE after an error for each --name LABEL that matches nothing, else None.

    A label that matches nothing would otherwise be dropped and the proposal
    written instead of the user's name. `fields` maps each label to its field
    alone, so a label given without its file gets the full form suggested.
    """
    unknown = [label for label in overrides if label not in labels]
    if not unknown:
        return None
    for label in unknown:
        matching = [full for full, field_name in fields.items() if field_name == label]
        hint = f"; did you mean {' or '.join(matching)}" if matching else ""
        print(f"error: --name {label}=... matches nothing here (expected {form}){hint}",
              file=sys.stderr)
    print(f"known: {', '.join(labels) if labels else 'none'}; nothing changed", file=sys.stderr)
    return EXIT_USAGE


def replace_key(container, old_key, new_key, new_value):
    """The dict with old_key replaced by new_key at the same position."""
    updated = {}
    for key, value in container.items():
        if key == old_key:
            updated[new_key] = new_value
        else:
            updated[key] = value
    return updated


def with_env_name(data, path, name):
    """The config with the login key at this path (e.g. `email`) replaced by its `...Env` key."""
    key = path[-1]
    parent_path = path[:-1]
    if not parent_path:
        return replace_key(data, key, LOGIN_KEYS[key], name)
    parent = lookup(data, parent_path)
    new_parent = replace_key(parent, key, LOGIN_KEYS[key], name)
    grand = lookup(data, parent_path[:-1]) if len(parent_path) > 1 else data
    grand[parent_path[-1]] = new_parent
    return data


def write_config(path, data):
    """Rewrites the real file behind a config link, keeping its permissions."""
    real = path.resolve()
    mode = real.stat().st_mode & 0o777
    temporary = real.with_name(real.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.chmod(temporary, mode)
    os.replace(temporary, real)


def whose_account(account, surface):
    """'the REVIEWER test account' for a setup.md row.

    Never the e-mail or username: setup.md goes to the team repo, and the
    login is a variable of its own (migration 034).
    """
    if account is not None and account.role:
        return f"the {account.role} test account"
    return f"the test account used on {surface} (role not known yet)"


def setup_row(finding, name, where):
    """The setup.md row for one moved login field: whose account it is and where the config uses it."""
    kind = {"password": "Password", "email": "E-mail", "username": "Username"}[finding.key]
    if is_basic_auth(finding.path):
        what = f"Basic Auth {kind.lower()} in front of {finding.environment} (config `basicAuth.{finding.env_key}`)"
    else:
        surface = surface_of(finding.path) or "app"
        config_field = ".".join(finding.path[:-1] + [finding.env_key])
        what = (f"{kind} of {whose_account(finding.account, surface)} on {finding.environment}, "
                f"used in config `{config_field}`")
    return f"| `{name}` | project | {finding.environment} | {what} | {where} | - |"


def add_setup_rows(workdir, rows):
    """Appends rows to setup.md's Secrets table; returns the rows added (names already there are skipped)."""
    path = workdir / env_secrets.SETUP_FILE
    existing = {name for name, _level in (env_secrets.setup_rows(workdir) or [])}
    new_rows = [(name, row) for name, row in rows if name not in existing]
    if not new_rows:
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    insert_at = table_end(lines)
    added = [row for _name, row in new_rows]
    if insert_at is None:
        lines += ["", "## Secrets", "",
                  "Values go into `<workDir>/.env.project.<product>` (project) or",
                  "`~/.claude/environments/.env.local` (user), never here.", "",
                  "| Name | Level | Environment | What for | Where to get it | Also in |",
                  "| --- | --- | --- | --- | --- | --- |"] + added
    else:
        lines = lines[:insert_at] + added + lines[insert_at:]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [name for name, _row in new_rows]


def table_end(lines):
    """The line index right after the Secrets table (header "| Name | Level |"), or None."""
    header = None
    for position, line in enumerate(lines):
        if line.strip().startswith("| Name | Level"):
            header = position
            break
    if header is None:
        return None
    position = header + 1
    while position < len(lines) and lines[position].strip().startswith("|"):
        position += 1
    return position


def add_log_line(workdir, text):
    """One line in testing-knowledge/log.md, when it exists."""
    path = workdir / "testing-knowledge" / "log.md"
    if not path.is_file() or not text:
        return
    current = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_text(current + "\n" + f"- {date.today().isoformat()} {text}" + "\n", encoding="utf-8")


def not_confirmed(command):
    print(f"{command} writes only names the user confirmed: show the proposals with their reasons, ask "
          f"(use them / change them), then run it again with --confirmed (and --name for each changed one)",
          file=sys.stderr)
    return EXIT_USAGE


def command_apply(product, overrides, where, dry_run, confirmed):
    if not product:
        sys.exit("apply needs --product NAME")
    if not dry_run and not confirmed:
        return not_confirmed("apply")
    findings = find_logins(product)
    unknown = unknown_labels(overrides, [finding.label for finding in findings], "FILE:FIELD as scan prints it",
                             {finding.label: finding.field for finding in findings})
    if unknown:
        return unknown
    if not findings:
        print(f"{product}: no logins or passwords in its configs")
        return EXIT_OK

    plan = []
    conflicts = []
    for finding in findings:
        name = overrides.get(finding.label) or finding.reuse or finding.proposed
        if finding.is_placeholder:
            action = "no value yet: added empty, the user fills it in"
        elif finding.workdir is None:
            conflicts.append(f"{finding.label}: the config has no workDir, so there is no project secrets file for it")
            continue
        elif taken_with_other_value(finding, name):
            conflicts.append(f"{finding.label}: {name} already holds a different value in "
                             f"{env_secrets.project_file(finding.workdir)}; pass another --name")
            continue
        elif env_secrets.parse(env_secrets.project_file(finding.workdir)).get(name) == finding.value:
            action = "already in the project file"
        else:
            action = "value moved to the project file"
        plan.append((finding, name, action))

    named = [(name, finding.account_key, finding.label) for finding, name, _action in plan]
    for name, labels in shared_by_two_accounts(named):
        conflicts.append(f"{name} would be used by two different accounts ({', '.join(labels)}): each account "
                         "needs its own names; pass another --name for one of them")

    if conflicts:
        for line in conflicts:
            print(f"conflict: {line}")
        print(f"{product}: nothing changed")
        return EXIT_CONFLICT

    for finding, name, action in plan:
        print(f"{finding.label} -> {finding.env_key} {name}: {action}")
    if dry_run:
        print("dry run: nothing written")
        return EXIT_OK

    updated_configs: Dict[Path, dict] = {}
    for finding, name, action in plan:
        if action == "value moved to the project file":
            env_secrets.set_value(name, finding.value, env_secrets.project_file(finding.workdir))
        if not finding.is_placeholder:
            stored = env_secrets.parse(env_secrets.project_file(finding.workdir)).get(name)
            if stored != finding.value:
                print(f"{finding.label}: {name} doesn't read back the same from the project file; the config was "
                      "left unchanged for this field")
                continue
        current = updated_configs.get(finding.config, finding.data)
        updated_configs[finding.config] = with_env_name(current, finding.path, name)
    for config, data in updated_configs.items():
        write_config(config, data)
    # A placeholder's name gets an empty line, so the user only types the value.
    empty_by_workdir: Dict[str, list] = {}
    for finding, name, _action in plan:
        if finding.is_placeholder and finding.workdir is not None:
            empty_by_workdir.setdefault(str(finding.workdir), []).append(name)
    for work_dir, names in empty_by_workdir.items():
        added, _already = env_secrets.add_names(names, env_secrets.project_file(Path(work_dir)))
        for name in added:
            print(f"{name}= added empty to {env_secrets.project_file(Path(work_dir)).name}, for the user to fill in")

    rows_by_workdir: Dict[str, list] = {}
    for finding, name, _action in plan:
        if finding.workdir is not None:
            rows_by_workdir.setdefault(str(finding.workdir), []).append((name, setup_row(finding, name, where)))
    for work_dir, rows in rows_by_workdir.items():
        workdir = Path(work_dir)
        unique_rows = list(dict(rows).items())
        if not (workdir / env_secrets.SETUP_FILE).is_file():
            names = ", ".join(name for name, _row in unique_rows)
            print(f"no {workdir / env_secrets.SETUP_FILE} yet: {names} get their setup.md rows when the "
                  "testing knowledge is built (the configs keep listing them by name)")
            continue
        added = add_setup_rows(workdir, unique_rows)
        if added:
            add_log_line(workdir, f"setup.md: {', '.join(added)} added, test-account logins moved "
                                  "from the product config to the project file (migration 023)")
            print(f"setup.md: added {', '.join(added)}")
        else:
            print("setup.md: every name already has a row")
    for work_dir in sorted({str(finding.workdir) for finding, _name, _action in plan if finding.workdir is not None}):
        env_secrets.print_fill_in(Path(work_dir))
    return EXIT_OK


# --- migration 028: names of a part of the app -> names of an account -------

def names_a_surface(old, surfaces):
    """True when the part right before EMAIL/PASSWORD/USERNAME is a surface name (BACKOFFICE, APP)."""
    surface_parts = {variable_part(surface) for surface in surfaces} | {"APP", "BACKOFFICE"}
    for surface_part in surface_parts:
        for what in WHAT_PARTS.values():
            if old == f"{surface_part}_{what}" or old.endswith(f"_{surface_part}_{what}"):
                return True
    return False


def surface_style_names(rows, data):
    """setup.md names that name a part of the app: never proposed for reuse."""
    surfaces = data.get("surfaces") if isinstance(data.get("surfaces"), dict) else {}
    return {row.name for row in rows if names_a_surface(row.name, surfaces)}


def find_surface_names(product=None):
    """Every login variable name that names a part of the app, with the proposed account name."""
    found = []
    for path, data in product_configs(product):
        name, environment, workdir = config_identity(path, data)
        surfaces = data.get("surfaces") if isinstance(data.get("surfaces"), dict) else {}
        rows = setup_table(workdir)
        surface_style = surface_style_names(rows, data)
        for key_path in env_name_paths(data):
            old = lookup(data, key_path)
            if not names_a_surface(old, surfaces):
                continue
            account = account_of(lookup(data, key_path[:-1]), workdir)
            environment_prefix = join_name(variable_part(name), variable_part(environment)) + "_"
            proposal = propose(name, environment, key_path, account, rows, exclude=surface_style | {old},
                               with_environment=old.startswith(environment_prefix))
            account_unknown = account.role is None and account.identity is None
            found.append(SurfaceName(config=path, product=name, environment=environment, workdir=workdir,
                                     field=".".join(key_path), old=old, proposal=proposal,
                                     account_key=account_key(workdir, account, ("old", what_of(old)[0]))))
            found[-1].keep = proposal.name == old and not account_unknown
    # Two accounts with the same role (two old pairs) get their own new names;
    # a name that already says whose account it is stays with its account.
    items = [(item.account_key, item.proposal.name) for item in found]
    for index, (new, shared) in number_shared_names(items, lambda index: found[index].keep).items():
        item = found[index]
        item.proposal = Proposal(new, f"{item.proposal.reason}; another account was proposed {shared} too: "
                                      "numbered, each account has its own names", item.proposal.ask_whose)
        item.keep = False
    return found


def command_surface_names(product):
    found = [item for item in find_surface_names(product) if not item.keep]
    if not found:
        print("no login variable names a part of the app instead of an account")
        return EXIT_OK
    for item in found:
        print(f"{item.product}  {item.config.name}  {item.field}  {item.old}  -> {item.proposal.name}  "
              f"({item.proposal.reason})")
    print("proposals only: show them with their reasons and ask before rename --confirmed")
    return EXIT_OK


def renaming_plan(found, overrides):
    """{workdir: {OLD: NEW}} from the findings, with the user's --name OLD=NEW changes."""
    plan: Dict[str, Dict[str, str]] = {}
    for item in found:
        if item.workdir is None:
            continue
        new = overrides.get(item.old) or item.proposal.name
        if new == item.old:
            # The account is unknown and the user kept the name: listed so they see it,
            # but there is nothing to rename. Renaming a name to itself would drop its value.
            print(f"{item.old}: stays as it is")
            continue
        renames = plan.setdefault(str(item.workdir), {})
        if renames.get(item.old, new) != new:
            print(f"note: {item.old} gets different proposals in different files; {renames[item.old]} is used "
                  f"(pass --name {item.old}=NAME to choose)")
            continue
        renames[item.old] = new
    return plan


def shared_new_names(found, overrides):
    """Conflict lines for a new name that two different accounts (two old pairs) would get."""
    named = [(overrides.get(item.old) or item.proposal.name, item.account_key, item.old)
             for item in found if item.workdir is not None]
    lines = []
    for name, olds in shared_by_two_accounts(named):
        olds = sorted(set(olds))
        lines.append(f"{name} would hold two different accounts ({', '.join(olds)}): each account needs its "
                     f"own names; pass --name OLD=ANOTHER_NAME for one of them")
    return lines


def env_local_changes(workdir, renames, keep_existing):
    """(changes for env_secrets.replace_values, conflicts) for renaming names in the project file.

    When the new name already holds a different value, the rename needs a
    decision: --keep-existing OLD keeps the new name's value and drops OLD's,
    --name OLD=ANOTHER_NAME picks another name. An empty NAME= line counts as
    missing: an empty OLD never overwrites a filled NEW (its line is only
    dropped, or renamed when NEW isn't there), and an empty NEW takes OLD's value.
    """
    lines = env_secrets.parse(env_secrets.project_file(workdir))
    values = env_secrets.filled(lines)
    target: Dict[str, Optional[str]] = {}
    conflicts = []
    for old, new in renames.items():
        if old not in lines or new == old:
            continue
        if old not in values:
            target[old] = None
            if new not in lines and new not in target:
                target[new] = ""
            continue
        value = values[old]
        if new in target:
            already = target[new]
        else:
            already = values.get(new)
        if already and already != value:
            if old in keep_existing:
                target[old] = None
                continue
            conflicts.append(f"{new} already holds a different value than {old} in "
                             f"{env_secrets.project_file(workdir)}: ask which one works, then pass "
                             f"--keep-existing {old} (keep {new}'s value) or --name {old}=ANOTHER_NAME")
            continue
        target[new] = value
        target[old] = None
    return target, conflicts


def rename_in_node(node, renames):
    """The config with every string equal to an old name replaced by its new name."""
    if isinstance(node, dict):
        return {key: rename_in_node(value, renames) for key, value in node.items()}
    if isinstance(node, list):
        return [rename_in_node(value, renames) for value in node]
    if isinstance(node, str) and node in renames:
        return renames[node]
    return node


def word_pattern(name):
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")


def rename_in_text(text, renames):
    for old, new in renames.items():
        text = word_pattern(old).sub(new, text)
    return text


def without_repeated_setup_rows(text):
    """setup.md with a second Secrets row of the same name dropped (after a rename onto an existing name)."""
    seen = set()
    lines = []
    for line in text.split("\n"):
        match = re.match(r"\s*\|\s*`([A-Za-z_][A-Za-z0-9_]*)`\s*\|", line)
        if match:
            if match.group(1) in seen:
                continue
            seen.add(match.group(1))
        lines.append(line)
    return "\n".join(lines)


QA_FOLDERS = ("testing-knowledge", "domain-knowledge")


def qa_folders(workdir, configs):
    """The folders a rename may edit: the knowledge folders and the project skills.

    Never the whole working directory: it often holds the product's own repos
    (back end, front end, automation), whose files aren't QA_Agent's to change.
    """
    folders = [workdir / name for name in QA_FOLDERS]
    for path, data in configs:
        if str(config_identity(path, data)[2]) != str(workdir):
            continue
        skill = data.get("projectSkill")
        if isinstance(skill, str) and skill:
            folders.append(Path(skill).expanduser())
    unique = []
    for folder in folders:
        if folder.is_dir() and folder not in unique:
            unique.append(folder)
    return unique


def text_files(workdir, configs):
    """Text files of the QA folders (qa_folders): no .git, node_modules, env files or a nested repo."""
    for top in qa_folders(workdir, configs):
        yield from text_files_under(top)


def text_files_under(top):
    for root, folders, files in os.walk(top):
        root_path = Path(root)
        folders[:] = [folder for folder in folders if folder not in SKIPPED_FOLDERS
                      and not (root_path / folder / ".git").exists()]
        for file_name in files:
            path = root_path / file_name
            if path.name.startswith((env_secrets.OLD_PROJECT_FILE_NAME, env_secrets.PROJECT_FILE_PREFIX)) \
                    or path.is_symlink():
                continue
            try:
                if path.stat().st_size > LARGEST_TEXT_FILE:
                    continue
                yield path, path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue


def command_rename(product, overrides, keep_existing, dry_run, confirmed):
    if not product:
        sys.exit("rename needs --product NAME")
    if not dry_run and not confirmed:
        return not_confirmed("rename")
    every = find_surface_names(product)
    found = [item for item in every if not item.keep]
    unknown = unknown_labels(overrides, [item.old for item in every], "the old name as surface-names prints it", {})
    if unknown:
        return unknown
    if not found:
        print(f"{product}: no login variable names a part of the app")
        return EXIT_OK
    plan = renaming_plan(found, overrides)
    if not plan:
        print(f"{product}: nothing to rename")
        return EXIT_OK

    conflicts = shared_new_names(every, overrides)
    env_changes = {}
    for work_dir, renames in plan.items():
        changes, problems = env_local_changes(Path(work_dir), renames, keep_existing)
        env_changes[work_dir] = changes
        conflicts += problems
    if conflicts:
        for line in conflicts:
            print(f"conflict: {line}")
        print(f"{product}: nothing changed")
        return EXIT_CONFLICT

    configs = [(path, data) for path, data in product_configs()
               if str(config_identity(path, data)[2]) in plan]
    for work_dir, renames in plan.items():
        workdir = Path(work_dir)
        for old, new in renames.items():
            print(f"{old} -> {new}")
        renamed_in_env = sorted(name for name, value in env_changes[work_dir].items() if value is None)
        missing = sorted(set(renames) - set(renamed_in_env))
        print(f"  project file: {len(renamed_in_env)} renamed"
              + (f"; not there (no value on this machine): {', '.join(missing)}" if missing else ""))
        for path, data in configs:
            if str(config_identity(path, data)[2]) == work_dir and rename_in_node(data, renames) != data:
                print(f"  config: {path.name}")
        for path, text in text_files(workdir, configs):
            if rename_in_text(text, renames) != text:
                shown = path.relative_to(workdir) if path.is_relative_to(workdir) else path
                print(f"  file: {shown}")
    if dry_run:
        print("dry run: nothing written")
        return EXIT_OK

    for work_dir, renames in plan.items():
        workdir = Path(work_dir)
        env_file = env_secrets.project_file(workdir)
        if env_changes[work_dir]:
            env_secrets.write_private(env_file, env_secrets.replace_values(env_file.read_text(encoding="utf-8"),
                                                                           env_changes[work_dir]))
            # The old names now live under new ones: the next pull from 1Password asks before adding them back.
            removed = [name for name, value in env_changes[work_dir].items() if value is None]
            project_secrets.note_removed_here(workdir, removed)
        for path, data in configs:
            if str(config_identity(path, data)[2]) != work_dir:
                continue
            renamed = rename_in_node(data, renames)
            if renamed != data:
                write_config(path, renamed)
        setup_path = workdir / env_secrets.SETUP_FILE
        for path, text in list(text_files(workdir, configs)):
            renamed = rename_in_text(text, renames)
            if path == setup_path:
                renamed = without_repeated_setup_rows(renamed)
            if renamed != text:
                path.write_text(renamed, encoding="utf-8")
        pairs = ", ".join(f"{old} to {new}" for old, new in renames.items())
        add_log_line(workdir, f"setup.md: renamed {pairs}, login names now say whose account they are "
                              "(migration 028)")
    print("renamed")
    for work_dir in plan:
        env_secrets.print_fill_in(Path(work_dir))
    return EXIT_OK


def option(arguments, flag):
    if flag not in arguments:
        return None
    position = arguments.index(flag)
    if position + 1 >= len(arguments):
        sys.exit(f"{flag} needs a value")
    return arguments[position + 1]


def repeated_option(arguments, flag):
    """Every value given after this flag (it may be given several times)."""
    values = set()
    for position, argument in enumerate(arguments[:-1]):
        if argument == flag:
            values.add(arguments[position + 1])
    return values


def main(arguments):
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return EXIT_OK
    command = arguments[0]
    product = option(arguments, "--product")
    dry_run = "--dry-run" in arguments
    confirmed = "--confirmed" in arguments
    if command == "scan":
        return command_scan(product)
    if command == "apply":
        where = option(arguments, "--where") or "ask the team"
        return command_apply(product, parse_overrides(arguments), where, dry_run, confirmed)
    if command == "surface-names":
        return command_surface_names(product)
    if command == "rename":
        return command_rename(product, parse_overrides(arguments), repeated_option(arguments, "--keep-existing"),
                              dry_run, confirmed)
    print(f"unknown command: {command} (scan, apply, surface-names, rename)", file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
