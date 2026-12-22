#!/usr/bin/env python3
"""Moves test-account logins and passwords out of the product configs into the
product's <workDir>/.env.local (migration 023). Never prints a value: values
are read, compared and written only inside this script.

A config used to hold the login itself: `password` anywhere, and `email` or
`username` in a login or basicAuth block (`surfaces.<surface>.login.email`,
`surfaces.<surface>.login.password`, `basicAuth.username`,
`basicAuth.password`). Now it holds only the variable's name in
`passwordEnv`, `emailEnv` or `usernameEnv`, and runs read the value with
env_secrets.py.

Usage:
  config_passwords.py scan [--product NAME]
      every login field in the product configs: file, field, whether it holds
      a value or a placeholder, the proposed variable name, and a name already
      holding the same value in that product's .env.local (reused)
  config_passwords.py apply --product NAME [--name FILE:FIELD=VARIABLE]... [--where TEXT] [--dry-run]
      for each field of that product: saves the value in <workDir>/.env.local
      (unless it is a placeholder or the variable already holds it), checks it
      reads back the same, replaces `email` / `username` / `password` with
      `emailEnv` / `usernameEnv` / `passwordEnv`, and adds a row to
      <workDir>/testing-knowledge/setup.md when that file exists (--where
      fills its "Where to get it" column). --name overrides one proposed
      name, e.g. --name acme-staging.json:basicAuth.password=ACME_BASIC_AUTH_PASSWORD

Proposed names follow PRODUCT_ENVIRONMENT_ROLE_WHAT: the surface name for a
login (ACME_STAGING_BACKOFFICE_EMAIL, ACME_STAGING_BACKOFFICE_PASSWORD),
BASIC_AUTH for Basic Auth (ACME_STAGING_BASIC_AUTH_USERNAME).
Placeholders (REPLACE_ME, empty) get a name too, with no value: the user
fills it in later. Exit codes: 0 done, 1 usage or config problem, 3 a
variable already holds a different value (nothing changed for that product).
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

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
ENV_DIR = CLAUDE_DIR / "environments"
META_FILES = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json",
              "qa-agent-migrations.json", "qa-agent-updates.json", "qa-agent-preferences.json"}
PLACEHOLDERS = {"", "REPLACE_ME"}
# Login data a config never holds as a value: key -> the key naming its variable.
LOGIN_KEYS = {"password": "passwordEnv", "email": "emailEnv", "username": "usernameEnv"}
# Blocks where "email" and "username" are login data ("password" is, anywhere).
LOGIN_BLOCKS = {"login", "basicAuth"}
EXIT_OK = 0
EXIT_USAGE = 1
EXIT_CONFLICT = 3


@dataclass
class Finding:
    """One login field (password, email or username) in one config file."""
    config: Path
    data: dict
    product: str
    environment: str
    workdir: Optional[Path]
    path: List[str]          # keys from the top of the file down to the login key
    value: str
    proposed: str
    reuse: Optional[str] = None      # a name in .env.local that already holds this value
    same_as: Optional[str] = None    # an earlier finding of this product with the same value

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


def variable_part(text):
    """Upper case with every run of other characters as one underscore: 'acme-api' -> 'ACME_API'."""
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_")


def proposed_name(product, environment, path):
    """PRODUCT_ENVIRONMENT_ROLE_WHAT for one login field (WHAT: PASSWORD, EMAIL or USERNAME)."""
    if path[:1] == ["basicAuth"]:
        role = "BASIC_AUTH"
    elif len(path) >= 2 and path[0] == "surfaces":
        role = variable_part(path[1])
    else:
        role = variable_part("_".join(path[:-1]))
    parts = [variable_part(product), variable_part(environment), role, variable_part(path[-1])]
    return "_".join(part for part in parts if part)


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


def find_logins(product=None):
    """Every login value in the configs, with a proposed name and reuse hints, never printing a value."""
    findings = []
    seen_values: Dict[str, Dict[str, str]] = {}
    for path, data in product_configs(product):
        name = str(data.get("product") or path.stem)
        environment = str(data.get("environment") or path.stem.replace(f"{name}-", "", 1))
        work_dir = data.get("workDir")
        workdir = Path(work_dir).expanduser() if isinstance(work_dir, str) and work_dir else None
        project_values = {}
        if workdir is not None:
            project_values = env_secrets.parse(workdir / env_secrets.FILE_NAME)
        for key_path in login_paths(data):
            value = lookup(data, key_path)
            finding = Finding(config=path, data=data, product=name, environment=environment,
                              workdir=workdir, path=key_path, value=value,
                              proposed=proposed_name(name, environment, key_path))
            if not finding.is_placeholder:
                holders = sorted(n for n, v in project_values.items() if v == value)
                if finding.proposed in holders:
                    finding.reuse = finding.proposed
                elif holders:
                    finding.reuse = holders[0]
                earlier = seen_values.setdefault(str(workdir), {})
                if value in earlier:
                    finding.same_as = earlier[value]
                else:
                    earlier[value] = finding.label
            findings.append(finding)
    return findings


def taken_with_other_value(finding, name):
    """True when the project .env.local already has this name with a different value."""
    if finding.workdir is None:
        return False
    current = env_secrets.parse(finding.workdir / env_secrets.FILE_NAME).get(name)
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
            notes.append(f"same value already in .env.local as {finding.reuse}, reused")
        elif not finding.is_placeholder and taken_with_other_value(finding, name):
            notes.append(f"{name} already in .env.local with a different value: pick another name")
        if finding.same_as:
            notes.append(f"same value as {finding.same_as}")
        if finding.workdir is None:
            notes.append("config has no workDir")
        line = f"{finding.product}  {finding.config.name}  {finding.field}  {state_of(finding)}  -> {name}"
        if notes:
            line += "  (" + "; ".join(notes) + ")"
        print(line)
    return EXIT_OK


def parse_overrides(arguments):
    """{FILE:FIELD: VARIABLE} from --name FILE:FIELD=VARIABLE."""
    overrides = {}
    position = 0
    while position < len(arguments):
        if arguments[position] == "--name":
            if position + 1 >= len(arguments) or "=" not in arguments[position + 1]:
                sys.exit("--name needs FILE:FIELD=VARIABLE")
            label, name = arguments[position + 1].split("=", 1)
            if not env_secrets.VALID_NAME.match(name):
                sys.exit(f"{name!r} is not a valid variable name")
            overrides[label] = name
            position += 2
            continue
        position += 1
    return overrides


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


def setup_row(finding, name, where):
    """The setup.md row for one moved login field (names only)."""
    kind = {"password": "Password", "email": "E-mail", "username": "Username"}[finding.key]
    if finding.path[:1] == ["basicAuth"]:
        what = f"Basic Auth {kind.lower()} in front of {finding.environment} (config `basicAuth`)"
    else:
        surface = finding.path[1] if len(finding.path) > 1 else "app"
        what = f"{kind} of the {surface} test account on {finding.environment} (config `surfaces.{surface}.login`)"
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
                  "Values go into `<workDir>/.env.local` (project) or",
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


def add_log_line(workdir, names):
    """One line in testing-knowledge/log.md, when it exists."""
    path = workdir / "testing-knowledge" / "log.md"
    if not path.is_file() or not names:
        return
    text = path.read_text(encoding="utf-8").rstrip("\n")
    line = (f"- {date.today().isoformat()} setup.md: {', '.join(names)} added, test-account logins moved "
            "from the product config to .env.local (migration 023)")
    path.write_text(text + "\n" + line + "\n", encoding="utf-8")


def command_apply(product, overrides, where, dry_run):
    if not product:
        sys.exit("apply needs --product NAME")
    findings = find_logins(product)
    if not findings:
        print(f"{product}: no logins or passwords in its configs")
        return EXIT_OK

    plan = []
    conflicts = []
    for finding in findings:
        name = overrides.get(finding.label) or finding.reuse or finding.proposed
        if finding.is_placeholder:
            action = "no value yet: fill it in later"
        elif finding.workdir is None:
            conflicts.append(f"{finding.label}: the config has no workDir, so there is no .env.local for it")
            continue
        elif taken_with_other_value(finding, name):
            conflicts.append(f"{finding.label}: {name} already holds a different value in "
                             f"{finding.workdir / env_secrets.FILE_NAME}; pass another --name")
            continue
        elif env_secrets.parse(finding.workdir / env_secrets.FILE_NAME).get(name) == finding.value:
            action = "already in .env.local"
        else:
            action = "value moved to .env.local"
        plan.append((finding, name, action))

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
        if action == "value moved to .env.local":
            env_secrets.set_value(name, finding.value, finding.workdir / env_secrets.FILE_NAME)
        if not finding.is_placeholder:
            stored = env_secrets.parse(finding.workdir / env_secrets.FILE_NAME).get(name)
            if stored != finding.value:
                print(f"{finding.label}: {name} doesn't read back the same from .env.local; the config was "
                      "left unchanged for this field")
                continue
        current = updated_configs.get(finding.config, finding.data)
        updated_configs[finding.config] = with_env_name(current, finding.path, name)
    for config, data in updated_configs.items():
        write_config(config, data)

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
        add_log_line(workdir, added)
        if added:
            print(f"setup.md: added {', '.join(added)}")
        else:
            print("setup.md: every name already has a row")
    return EXIT_OK


def option(arguments, flag):
    if flag not in arguments:
        return None
    position = arguments.index(flag)
    if position + 1 >= len(arguments):
        sys.exit(f"{flag} needs a value")
    return arguments[position + 1]


def main(arguments):
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return EXIT_OK
    command = arguments[0]
    product = option(arguments, "--product")
    if command == "scan":
        return command_scan(product)
    if command == "apply":
        where = option(arguments, "--where") or "ask the team"
        return command_apply(product, parse_overrides(arguments), where, "--dry-run" in arguments)
    print(f"unknown command: {command} (scan, apply)", file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
