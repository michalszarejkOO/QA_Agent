#!/usr/bin/env python3
"""Keeps a product's <workDir>/.env.project.<product> in step with one item in the team's
1Password vault, so a new tester gets every project secret at once. Never
prints a value: every report names variables only.

Where a product's secrets come from is set in its config (every environment
file of the product carries the same block):

  "secrets": { "source": "1password", "onePassword": { "vault": "Acme QA", "item": "QA_AGENT_ACME_ENV_LOCAL" } }

  source  1password  one Secure Note item holds the product's secrets as a file
          manual     a person hands the values over; testing-knowledge/setup.md says who
          none       the product has no secrets

The file inside the item is still called .env.local (its name from before
migration 033), so testers on an older QA_Agent keep pulling the same item;
on this machine it lives in <workDir>/.env.project.<product>.

Only the product's file goes to 1Password, whole, never the user's own
~/.claude/environments/.env.local (sync, push and pull never touch it).
Guard: a personal name in the project file (setup.md level user, or a known
personal token name, see env_secrets.py "Personal names") stops the push,
with the command that moves it to the user file. Pull never writes such a
name into the project file and says so; status lists the ones already in
the item. A name that only looks personal (env_secrets.looks_personal: a
tool's token such as SONAR_TOKEN, or an e-mail or token name without the
product's prefix) stops the push too, and pull leaves it out, until the
user says it is the project's: a setup.md row with level `project`, or
--project NAME for this one run.

A name the item holds with an empty value that this machine doesn't have
("empty in 1Password, nobody filled it in") is listed by status and pull
with the add-names command that gives it an empty line here (after the
user's yes); then the fill-in flow starts (env_secrets.py, "edit").

Usage:
  project_secrets.py source --workdir DIR
      prints the source (and vault and item) from the product config
  project_secrets.py status --workdir DIR
      compares .env.project.<product> with the 1Password item, names only; changes nothing
  project_secrets.py pull --workdir DIR [--onepassword NAME]... [--local NAME]... [--project NAME]...
      writes the item's values into .env.project.<product> (mode 600); 1Password is the
      source of truth: a value changed only in 1Password since the last sync
      is taken, one changed on this machine too is never overwritten without
      a decision
  project_secrets.py push --workdir DIR [--onepassword NAME]... [--local NAME]... [--project NAME]... [--dry-run] [--allow-empty]
      writes this machine's project file into the item (creates it if missing);
      a name changed in 1Password since this machine last synced needs a decision.
      An empty NAME= line in the project file stops it (exit 3, also with
      --dry-run): the user fills it in first (env_secrets.py edit). Only when
      the user says to push without those values, --allow-empty sends the rest
      (an empty name is never pushed either way)
  project_secrets.py configure --workdir DIR --source 1password|manual|none [--vault V --item I] [--dry-run]
      writes the "secrets" block into every product config of that working directory

A decision is given per name: --onepassword NAME keeps 1Password's value,
--local NAME keeps this machine's. Without one, pull and push write nothing,
list the names that need it and exit 3.

How a change is told from a stale copy: after every pull or push, a small
record of the item's version and a salted hash of each value is kept in
~/.claude/environments/secrets-sync/ (outside every shared folder, mode 600).
With it, a name that differs is "changed here", "changed in 1Password" or
"changed on both"; without it (never synced on this machine) every difference
counts as changed on both.

1Password is reached only through testing-api's op.sh wrapper (a service
account token from the Keychain when the user stored one, otherwise the
1Password app, which asks for approval). Exit codes: 0 done, 1 usage or
config problem, 2 1Password failed, 3 a decision is needed.
Stdlib only, works on macOS system Python 3.9.
"""
import hashlib
import json
import os
import secrets as random_tokens
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import env_secrets  # noqa: E402

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
ENV_DIR = CLAUDE_DIR / "environments"
SYNC_DIR = ENV_DIR / "secrets-sync"
META_FILES = {"atlassian-connectors.json", "project-repo.json", "evidence.json", "handoff.json", "postman.json",
              "qa-agent-migrations.json", "qa-agent-updates.json", "qa-agent-preferences.json"}
OP_WRAPPER = SCRIPTS.parent.parent / "testing-api" / "scripts" / "op.sh"

SOURCES = ("1password", "manual", "none")
REMOTE_FILE = ".env.local"   # the file's name inside the item, kept from before migration 033 so older installs still pull
REMOTE_FILE_ASSIGNMENT = "\\.env\\.local[file]"   # dots escaped, or op reads them as section separators

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_ONEPASSWORD = 2
EXIT_DECISION = 3

# How one name compares between this machine (local), the item (1Password)
# and what this machine last synced (base).
SAME = "same"
NEW_LOCAL = "only on this machine"
NEW_IN_1PASSWORD = "only in 1Password"
CHANGED_LOCALLY = "changed on this machine"
CHANGED_IN_1PASSWORD = "changed in 1Password"
CHANGED_ON_BOTH = "differs, changed on both sides"
REMOVED_LOCALLY = "removed on this machine"
REMOVED_IN_1PASSWORD = "removed from 1Password"


class ProjectSecretsError(Exception):
    """A problem to report in one line, with the exit code it ends with."""

    def __init__(self, message, exit_code=EXIT_CONFIG):
        super().__init__(message)
        self.exit_code = exit_code


@dataclass
class Settings:
    """The product's secrets block, read from its config files."""
    workdir: Path
    product: str
    source: Optional[str]
    vault: Optional[str]
    item: Optional[str]
    config_files: List[Path]


@dataclass
class RemoteItem:
    """The 1Password item and the values in its .env.local file."""
    item_id: str
    vault_id: str
    version: int
    updated_at: str
    has_file: bool
    text: str
    values: Dict[str, str]                 # only names with a value: an empty NAME= in 1Password is "not filled there"
    empty: List[str] = field(default_factory=list)   # names the item holds with an empty value


@dataclass
class SyncBase:
    """What this machine last synced: the item version and a salted hash per value."""
    version: Optional[int] = None
    synced_at: Optional[str] = None
    salt: str = ""
    hashes: Dict[str, str] = field(default_factory=dict)
    # Names removed on this machine on purpose (a rename) before it ever synced
    # them: without a hash the next pull would take them for new in 1Password.
    removed_here: List[str] = field(default_factory=list)

    def hash_of(self, value):
        return hashlib.sha256(f"{self.salt}\0{value}".encode("utf-8")).hexdigest()

    def knows(self):
        return self.version is not None


@dataclass
class NameState:
    """One variable: how it compares, and what pull and push would do with it.

    personal holds why the name belongs in the user's own file (empty when it
    doesn't): pull skips it, push stops on it. looks_personal holds why a
    name on no list still looks like a person's token or e-mail: pull leaves
    it out and push stops until the user says it is the project's.
    """
    name: str
    state: str
    personal: str
    pull_action: str = ""
    push_action: str = ""
    looks_personal: str = ""


# ---------------------------------------------------------------- product config

def product_configs(workdir):
    """(path, data) of every product config in ~/.claude/environments whose workDir is this folder."""
    wanted = Path(str(workdir)).expanduser().resolve()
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
        work_dir = data.get("workDir") if isinstance(data, dict) else None
        if isinstance(work_dir, str) and Path(work_dir).expanduser().resolve() == wanted:
            found.append((path, data))
    return found


def without_notes(block):
    """The secrets block without its free-text 'notes', which may differ between files."""
    if not isinstance(block, dict):
        return block
    return {key: value for key, value in block.items() if key != "notes"}


def read_settings(workdir):
    """The secrets block shared by the product's config files; an error when they disagree."""
    configs = product_configs(workdir)
    if not configs:
        raise ProjectSecretsError(f"no product config in {ENV_DIR} has workDir {workdir}")
    blocks = {json.dumps(without_notes(data.get("secrets")), sort_keys=True) for _path, data in configs}
    if len(blocks) > 1:
        names = ", ".join(path.name for path, _data in configs)
        raise ProjectSecretsError(f"the configs of this working directory ({names}) have different 'secrets' "
                                  "blocks; make them the same (project_secrets.py configure)")
    first = configs[0][1]
    block = first.get("secrets") if isinstance(first.get("secrets"), dict) else {}
    one_password = block.get("onePassword") if isinstance(block.get("onePassword"), dict) else {}
    return Settings(
        workdir=Path(str(workdir)).expanduser(),
        product=str(first.get("product") or Path(str(workdir)).name),
        source=block.get("source"),
        vault=one_password.get("vault"),
        item=one_password.get("item"),
        config_files=[path for path, _data in configs],
    )


def require_onepassword(settings):
    """Stops unless the product keeps its secrets in 1Password with a vault and an item."""
    if settings.source != "1password":
        shown = settings.source or "not set"
        raise ProjectSecretsError(f"secrets.source is {shown}, not 1password: nothing to sync")
    if not settings.vault or not settings.item:
        raise ProjectSecretsError("secrets.onePassword needs 'vault' and 'item'")
    # The block can come from the team repo (products.json, project.json): its names go to op as arguments.
    for what, value in (("vault", settings.vault), ("item", settings.item)):
        if not isinstance(value, str) or value.startswith("-") or any(ord(char) < 32 for char in value):
            raise ProjectSecretsError(f"secrets.onePassword.{what} {value!r} isn't a 1Password name (it may not "
                                      "start with '-' or hold control characters); fix the product config")


def target_text(settings):
    """Where push and pull go, in words: the vault and item names (JSON-quoted), never a value."""
    vault = json.dumps(str(settings.vault), ensure_ascii=False)
    item = json.dumps(str(settings.item), ensure_ascii=False)
    return f"1Password vault {vault}, item {item}"


def print_target(settings):
    """The first line of push and pull: where the values go or come from, before 1Password is asked anything."""
    print(f"target: {target_text(settings)} (the secrets block of {', '.join(path.name for path in settings.config_files)})")


def personal_in(settings, names):
    """{name: why it is personal} for the names that belong in the user's own file."""
    return env_secrets.personal_names(names, settings.workdir)


def looking_personal_in(settings, names, project_ok=()):
    """{name: why} for names on no personal list that still look like a person's own (looks_personal).

    A setup.md row with level project, or --project NAME, says the user chose
    "the project's" for it.
    """
    found = {}
    for name in names:
        if name in project_ok:
            continue
        why = env_secrets.looks_personal(name, settings.workdir)
        if why:
            found[name] = why
    return found


def print_looking_personal(found, settings, command):
    """The names that look personal and the two answers the user picks from (never a value)."""
    for name, why in sorted(found.items()):
        print(f"  looks personal: {name} ({why})")
    names = " ".join(sorted(found))
    print(f"Ask the user for each: their own (move it: python3 -I {SCRIPTS / 'env_secrets.py'} move-to-user "
          f"{names} --workdir {settings.workdir}, then env_secrets.py personal --add NAME) or the project's "
          f"(give it a setup.md row with level project, or run {command} again with --project NAME)")


def empty_nobody_filled(settings, remote, local_text):
    """Names the item holds empty that this machine's project file doesn't have at all.

    Nobody filled them in yet, and without a line here nobody would notice.
    Personal names are left out (they never go into the project file).
    """
    if remote is None:
        return []
    present = set(env_secrets.parse_text(local_text))
    personal = personal_in(settings, remote.empty)
    return [name for name in sorted(remote.empty) if name not in present and name not in personal]


def print_empty_nobody_filled(names, settings):
    """The empty-in-1Password names and the command that adds them here, after the user's yes."""
    if not names:
        return
    print(f"empty in 1Password, nobody filled it in: {', '.join(names)}. Ask the user (Add / Don't add), then: "
          f"python3 -I {SCRIPTS / 'env_secrets.py'} add-names {' '.join(names)} --workdir {settings.workdir} "
          f"--confirmed; it ends with the EMPTY line that opens the file for the values")


# ---------------------------------------------------------------- 1Password

def run_op(arguments, what):
    """Runs op through the wrapper and returns its stdout; never passes a value on the command line."""
    if not OP_WRAPPER.is_file():
        raise ProjectSecretsError(f"{OP_WRAPPER} not found (testing-api's op.sh)", EXIT_ONEPASSWORD)
    result = subprocess.run(["bash", str(OP_WRAPPER)] + arguments, capture_output=True, text=True)
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip().splitlines()
        detail = message[-1] if message else f"exit {result.returncode}"
        raise ProjectSecretsError(f"1Password: {what} failed: {detail}", EXIT_ONEPASSWORD)
    return result.stdout


def find_item_id(vault, title):
    """The id of the item with exactly this title in the vault, or None."""
    listing = json.loads(run_op(["item", "list", "--vault", vault, "--format", "json"], "listing the vault") or "[]")
    matches = [entry for entry in listing if entry.get("title") == title]
    if len(matches) > 1:
        ids = ", ".join(entry.get("id", "?") for entry in matches)
        raise ProjectSecretsError(f"two items called {title!r} in vault {vault!r} ({ids}); keep one, then run again")
    if not matches:
        return None
    return matches[0].get("id")


def item_details(vault, item_id):
    """The item's JSON (version, updated_at, files), without any field values revealed."""
    return json.loads(run_op(["item", "get", item_id, "--vault", vault, "--format", "json"], "reading the item"))


def download_text(vault_id, item_id, scratch):
    """The text of the item's file (called .env.local in the item), read through a private scratch file."""
    target = scratch / "downloaded.env"
    reference = f"op://{vault_id}/{item_id}/{REMOTE_FILE}"
    run_op(["read", reference, "--out-file", str(target), "--force"], "downloading .env.local")
    text = target.read_text(encoding="utf-8")
    target.unlink()
    return text


def read_remote(settings, scratch):
    """The item as it is now, or None when the vault has no item with that title."""
    item_id = find_item_id(settings.vault, settings.item)
    if item_id is None:
        return None
    details = item_details(settings.vault, item_id)
    vault_id = (details.get("vault") or {}).get("id") or settings.vault
    file_names = [entry.get("name") for entry in details.get("files") or []]
    has_file = REMOTE_FILE in file_names
    text = ""
    if has_file:
        text = download_text(vault_id, item_id, scratch)
    return RemoteItem(
        item_id=item_id,
        vault_id=vault_id,
        version=int(details.get("version") or 0),
        updated_at=str(details.get("updated_at") or ""),
        has_file=has_file,
        text=text,
        values=env_secrets.filled(env_secrets.parse_text(text)),
        empty=sorted(name for name, value in env_secrets.parse_text(text).items() if not value),
    )


def item_notes(settings):
    """The item's notes: what it is and where its file goes, never a value."""
    return (f"QA_Agent project secrets for {settings.product}: the attached .env.local belongs in the "
            f"product's working directory as {local_file(settings).name} (project_secrets.py pull puts it there). "
            f"What each name is for and where it comes from: testing-knowledge/setup.md. "
            f"Personal tokens never go here.")


def upload(settings, remote, text, scratch):
    """Creates the item, or replaces its .env.local file (one new version)."""
    upload_file = scratch / "upload.env"
    env_secrets.write_private(upload_file, text)
    assignment = f"{REMOTE_FILE_ASSIGNMENT}={upload_file}"
    if remote is None:
        tags = f"{settings.product.lower()},qa-agent,env-local"
        run_op(["item", "create", "--category", "Secure Note", "--vault", settings.vault,
                "--title", settings.item, "--tags", tags, f"notesPlain={item_notes(settings)}", assignment],
               "creating the item")
    else:
        run_op(["item", "edit", remote.item_id, "--vault", settings.vault, assignment], "updating the item")
    upload_file.unlink()


# ---------------------------------------------------------------- sync record

def base_path(workdir):
    """The sync record for one working directory, named after it."""
    resolved = str(Path(str(workdir)).expanduser().resolve())
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:10]
    return SYNC_DIR / f"{Path(resolved).name}-{digest}.json"


def load_base(settings):
    """What this machine last synced for this item, or an empty record."""
    path = base_path(settings.workdir)
    if not path.is_file():
        return SyncBase()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return SyncBase()
    if data.get("vault") != settings.vault or data.get("item") != settings.item:
        return SyncBase()
    return SyncBase(version=data.get("version"), synced_at=data.get("syncedAt"),
                    salt=data.get("salt", ""), hashes=data.get("hashes") or {},
                    removed_here=list(data.get("removedHere") or []))


def agreed_hashes(previous, local_after, remote_after):
    """The base hash per name after a pull or push.

    A name both sides now hold with the same value gets that value's hash. A
    name still different keeps its previous entry (or stays without one), so
    the next run still sees which side changed it and doesn't take a stale
    copy for a change. A name gone from both sides is dropped.
    """
    hashes = {}
    for name in set(local_after) | set(remote_after) | set(previous.hashes):
        local = local_after.get(name)
        remote = remote_after.get(name)
        if local is not None and local == remote:
            hashes[name] = previous.hash_of(local)
        elif local is None and remote is None:
            continue
        elif name in previous.hashes:
            hashes[name] = previous.hashes[name]
    return hashes


def save_base(settings, version, previous, local_after, remote_after):
    """Records the item version and a salted hash per agreed value (never a value)."""
    if not previous.salt:
        previous.salt = random_tokens.token_hex(16)
    hashes = agreed_hashes(previous, local_after, remote_after)
    # Still worth remembering only while 1Password holds the name and this machine doesn't.
    removed_here = sorted(name for name in previous.removed_here
                          if name in remote_after and name not in local_after)
    record = SyncBase(version=version, synced_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      salt=previous.salt, hashes=hashes)
    data = {
        "workDir": str(settings.workdir),
        "vault": settings.vault,
        "item": settings.item,
        "version": version,
        "syncedAt": record.synced_at,
        "salt": record.salt,
        "hashes": hashes,
        "removedHere": removed_here,
    }
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SYNC_DIR, 0o700)
    env_secrets.write_private(base_path(settings.workdir), json.dumps(data, indent=2) + "\n")


def note_removed_here(workdir, names):
    """Remembers that `names` were removed from this machine's project file on purpose (a rename).

    So the next pull asks before adding them back from 1Password, also on a
    machine that never synced them. Does nothing for a product whose secrets
    aren't in 1Password. Never reads or writes a value.
    """
    try:
        settings = read_settings(Path(str(workdir)))
    except ProjectSecretsError:
        return
    if settings.source != "1password" or not settings.vault or not settings.item:
        return
    path = base_path(settings.workdir)
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    if data and (data.get("vault") != settings.vault or data.get("item") != settings.item):
        data = {}
    data.setdefault("workDir", str(settings.workdir))
    data.setdefault("vault", settings.vault)
    data.setdefault("item", settings.item)
    data["removedHere"] = sorted(set(data.get("removedHere") or []) | set(names))
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SYNC_DIR, 0o700)
    env_secrets.write_private(path, json.dumps(data, indent=2) + "\n")


# ---------------------------------------------------------------- comparing

def compare_one(name, local, remote, base):
    """The state of one name from its local value, its 1Password value and the base (None = absent)."""
    in_base = name in base.hashes
    if local is not None and remote is not None:
        if local == remote:
            return SAME
        if not base.knows() or not in_base:
            return CHANGED_ON_BOTH
        local_changed = base.hash_of(local) != base.hashes[name]
        remote_changed = base.hash_of(remote) != base.hashes[name]
        if local_changed and not remote_changed:
            return CHANGED_LOCALLY
        if remote_changed and not local_changed:
            return CHANGED_IN_1PASSWORD
        return CHANGED_ON_BOTH
    if local is not None:
        if base.knows() and in_base:
            return REMOVED_IN_1PASSWORD
        return NEW_LOCAL
    if (base.knows() and in_base) or name in base.removed_here:
        return REMOVED_LOCALLY
    return NEW_IN_1PASSWORD


PULL_ACTIONS = {
    SAME: "nothing",
    NEW_IN_1PASSWORD: "add",
    REMOVED_LOCALLY: "decide (removed here on purpose? suggested: keep it removed)",
    NEW_LOCAL: "keep (push shares it)",
    CHANGED_LOCALLY: "keep (push shares it)",
    REMOVED_IN_1PASSWORD: "keep (someone removed it from 1Password)",
    CHANGED_IN_1PASSWORD: "update (changed only in 1Password)",
    CHANGED_ON_BOTH: "decide (suggested: 1Password's, the source of truth)",
}

PUSH_ACTIONS = {
    SAME: "nothing",
    NEW_LOCAL: "add",
    CHANGED_LOCALLY: "update",
    CHANGED_IN_1PASSWORD: "keep 1Password's (pull takes it)",
    NEW_IN_1PASSWORD: "keep (pull takes it)",
    CHANGED_ON_BOTH: "decide",
    REMOVED_LOCALLY: "decide (remove from 1Password, or keep)",
    REMOVED_IN_1PASSWORD: "decide (add back, or leave removed)",
}


def compare(settings, local_values, remote, base, project_ok=()):
    """One NameState per name on either side, sorted by name."""
    remote_values = remote.values if remote is not None else {}
    names = set(local_values) | set(remote_values)
    personal = personal_in(settings, names)
    looking = looking_personal_in(settings, [name for name in names if name not in personal], project_ok)
    states = []
    empty_there = set(remote.empty) if remote is not None else set()
    for name in sorted(names):
        state = compare_one(name, local_values.get(name), remote_values.get(name), base)
        if name in empty_there and name in local_values:
            # Empty in 1Password never replaces a value here: keep it, and a push fills it there.
            state = CHANGED_LOCALLY
        entry = NameState(name=name, state=state, personal=personal.get(name, ""),
                          pull_action=PULL_ACTIONS[state], push_action=PUSH_ACTIONS[state])
        if entry.personal:
            entry.pull_action = "skip (personal, not written into the project file)"
            if name in local_values:
                entry.push_action = "stops the push (move it to your own file)"
            else:
                entry.push_action = "left as it is"
        elif name in looking:
            entry.looks_personal = looking[name]
            if name not in local_values:
                entry.pull_action = "skip until the user says it is the project's (looks personal)"
                entry.push_action = "left as it is"
            else:
                entry.push_action = "stops the push until the user says it is the project's (looks personal)"
        states.append(entry)
    return states


def decisions_from(arguments):
    """{name: "onepassword" | "local"} from --onepassword NAME and --local NAME."""
    decided = {}
    position = 0
    while position < len(arguments):
        flag = arguments[position]
        if flag in ("--onepassword", "--local"):
            if position + 1 >= len(arguments):
                raise ProjectSecretsError(f"{flag} needs a variable name")
            decided[arguments[position + 1]] = flag.lstrip("-")
            position += 2
            continue
        position += 1
    return decided


# ---------------------------------------------------------------- reports

def print_states(states, show_pull=True, show_push=True):
    """A table of names and states, never a value."""
    if not states:
        print("  (no names on either side)")
        return
    width = max(len(entry.name) for entry in states)
    for entry in states:
        parts = [f"  {entry.name:<{width}}  {entry.state}"]
        if show_pull:
            parts.append(f"pull: {entry.pull_action}")
        if show_push:
            parts.append(f"push: {entry.push_action}")
        print("  |  ".join(parts))


def print_decisions_needed(names, command):
    """The names that need a decision and how to give it."""
    print(f"\nA decision is needed for: {', '.join(names)}. Nothing was written.")
    print(f"Run again with --onepassword NAME (keep 1Password's value) or --local NAME (keep this "
          f"machine's) for each, e.g. project_secrets.py {command} --workdir DIR --onepassword {names[0]}")


def describe_base(base, remote):
    """One line on when this machine last synced, and whether the item changed since."""
    if not base.knows():
        return "never synced on this machine"
    line = f"last synced on this machine at version {base.version} ({base.synced_at})"
    if remote is not None and remote.version != base.version:
        line += f"; the item is at version {remote.version} now"
    return line


# ---------------------------------------------------------------- commands

def local_file(settings):
    """<workDir>/.env.project.<product>, the only file pull writes and push sends."""
    env_secrets.note_old_file(settings.workdir)
    return env_secrets.project_file(settings.workdir)


def print_personal_local(found, workdir):
    """The personal names in the project file and the command that moves them (never a value)."""
    for name, why in sorted(found.items()):
        print(f"  personal: {name} ({why})")
    print(f"They belong in your own {env_secrets.user_file()}, which is never shared. Move them (values "
          f"stay unseen): python3 -I {SCRIPTS / 'env_secrets.py'} move-to-user {' '.join(sorted(found))} "
          f"--workdir {workdir}")


def print_personal_remote(found, settings):
    """The personal names found in the 1Password item: they don't belong in the team's item."""
    for name, why in sorted(found.items()):
        print(f"personal name in the 1Password item: {name} ({why}); pull doesn't write it here. Remove it "
              f"from {settings.item!r} in the 1Password app (whoever added it keeps it in their own "
              f"{env_secrets.user_file().name})")


def command_source(settings):
    print(f"source: {settings.source or 'not set'}")
    if settings.source == "1password":
        print(f"vault: {settings.vault}")
        print(f"item: {settings.item}")
    print(f"configs: {', '.join(path.name for path in settings.config_files)}")
    return EXIT_OK


def command_status(settings, scratch):
    require_onepassword(settings)
    local_values = env_secrets.filled(env_secrets.parse(local_file(settings)))
    remote = read_remote(settings, scratch)
    base = load_base(settings)
    print(f"1Password item {settings.item!r} in vault {settings.vault!r}")
    if remote is None:
        print("  not found: the first push creates it")
    elif not remote.has_file:
        print(f"  version {remote.version}, but no {REMOTE_FILE} file in it yet")
    else:
        print(f"  version {remote.version}, updated {remote.updated_at}")
    print(f"  {describe_base(base, remote)}")
    states = compare(settings, local_values, remote, base)
    local_text = local_file(settings).read_text(encoding="utf-8") if local_file(settings).is_file() else ""
    print(f"\nNames ({local_file(settings)} vs 1Password):")
    print_states(states)
    behind = [entry.name for entry in states
              if not entry.personal and not (entry.looks_personal and entry.name not in local_values)
              and entry.state in (NEW_IN_1PASSWORD, CHANGED_IN_1PASSWORD, CHANGED_ON_BOTH)]
    ahead = [entry.name for entry in states
             if not entry.personal and entry.state in (NEW_LOCAL, CHANGED_LOCALLY, CHANGED_ON_BOTH)]
    print()
    print(f"behind 1Password: {', '.join(behind) if behind else 'no'}")
    print(f"not in 1Password yet: {', '.join(ahead) if ahead else 'nothing'}")
    empty = env_secrets.empty_names(local_file(settings))
    if empty:
        print(f"\npush stops until they are filled in (or --allow-empty): empty names in {local_file(settings)}:")
        print_empty_local(empty, settings)
    local_personal = personal_in(settings, local_values)
    if local_personal:
        print(f"\npush stops: personal names in {local_file(settings)}:")
        print_personal_local(local_personal, settings.workdir)
    looking_here = {entry.name: entry.looks_personal for entry in states
                    if entry.looks_personal and entry.name in local_values}
    looking_there = {entry.name: entry.looks_personal for entry in states
                     if entry.looks_personal and entry.name not in local_values}
    if looking_here:
        print(f"\npush stops until the user decides: names in {local_file(settings)} that look personal:")
        print_looking_personal(looking_here, settings, "push")
    for name, why in sorted(looking_there.items()):
        print(f"looks personal, in the 1Password item only: {name} ({why}); pull leaves it out. Ask the user: the "
              f"project's (give it a setup.md row with level project, or pull --project {name}) or someone's own "
              f"(remove it from {settings.item!r} in the 1Password app)")
    print_empty_nobody_filled(empty_nobody_filled(settings, remote, local_text), settings)
    remote_values = remote.values if remote is not None else {}
    print_personal_remote(personal_in(settings, remote_values), settings)
    return EXIT_OK


def command_pull(settings, decided, scratch, project_ok=()):
    require_onepassword(settings)
    print_target(settings)
    path = local_file(settings)
    local_text = path.read_text(encoding="utf-8") if path.is_file() else env_secrets.HEADER
    local_values = env_secrets.filled(env_secrets.parse_text(local_text))
    remote = read_remote(settings, scratch)
    if remote is None or not remote.has_file:
        raise ProjectSecretsError(f"1Password item {settings.item!r} in vault {settings.vault!r} has no "
                                  f"{REMOTE_FILE} yet: nothing to pull (push creates it)")
    base = load_base(settings)
    states = compare(settings, local_values, remote, base, project_ok)
    needed = [entry.name for entry in states if entry.pull_action.startswith("decide") and entry.name not in decided]
    if needed:
        print_states(states, show_push=False)
        print_decisions_needed(needed, "pull")
        return EXIT_DECISION

    changes = {}
    report = []
    for entry in states:
        if entry.personal:
            if entry.name in remote.values:
                report.append(f"  {entry.name}: skipped, personal ({entry.personal}); it belongs in your own "
                              f"{env_secrets.user_file()}, not the project file")
            continue
        if entry.looks_personal and entry.name not in local_values:
            report.append(f"  {entry.name}: not written, looks personal ({entry.looks_personal}); if it is the "
                          f"project's, give it a setup.md row with level project or pull --project {entry.name}")
            continue
        if entry.state in (NEW_IN_1PASSWORD, CHANGED_IN_1PASSWORD):
            changes[entry.name] = remote.values[entry.name]
            report.append(f"  {entry.name}: {entry.pull_action}")
        elif entry.pull_action.startswith("decide"):
            if decided[entry.name] == "onepassword":
                changes[entry.name] = remote.values[entry.name]
                report.append(f"  {entry.name}: took 1Password's value"
                              + (" (added back)" if entry.state == REMOVED_LOCALLY else ""))
            elif entry.state == REMOVED_LOCALLY:
                report.append(f"  {entry.name}: stays removed here; push --local {entry.name} removes it "
                              f"from 1Password too")
            else:
                report.append(f"  {entry.name}: kept this machine's value")
        elif entry.state != SAME:
            report.append(f"  {entry.name}: {entry.pull_action}")

    new_text = local_text
    if changes:
        new_text = env_secrets.replace_values(local_text, changes)
    if changes or not path.is_file():
        env_secrets.write_private(path, new_text)
    save_base(settings, remote.version, base, env_secrets.filled(env_secrets.parse_text(new_text)), remote.values)
    print(f"pulled from {settings.item!r} (version {remote.version}) into {path}")
    print("\n".join(report) if report else "  already the same, nothing changed")
    kept = sorted(set(remote.empty) & set(local_values))
    if kept:
        print(f"empty in 1Password, kept this machine's value (push shares it): {', '.join(kept)}")
    remote_personal = personal_in(settings, remote.values)
    if remote_personal:
        print(f"note: {', '.join(sorted(remote_personal))} in the 1Password item look personal and were not "
              f"written; remove them from the item in the 1Password app")
    local_personal = personal_in(settings, env_secrets.filled(env_secrets.parse_text(new_text)))
    if local_personal:
        print(f"note: personal names in {path} (push stops until they move):")
        print_personal_local(local_personal, settings.workdir)
    print_empty_nobody_filled(empty_nobody_filled(settings, remote, new_text), settings)
    env_secrets.print_fill_in(settings.workdir)
    return EXIT_OK


def merged_remote_text(remote, local_values, states, decided):
    """The file to upload: 1Password's file with this machine's changes applied, or None when nothing changes."""
    changes = {}
    for entry in states:
        if entry.personal:
            continue
        local_wins = False
        if entry.state in (NEW_LOCAL, CHANGED_LOCALLY):
            local_wins = True
        elif entry.push_action.startswith("decide"):
            local_wins = decided.get(entry.name) == "local"
        if not local_wins:
            continue
        changes[entry.name] = local_values.get(entry.name)
    if not changes:
        return None, changes
    return env_secrets.replace_values(remote.text, changes), changes


def first_upload_text(local_values):
    """The file for a new item: every name of this machine's project file, without local comments."""
    lines = ["# Project secrets for QA_Agent, NAME=value per line. Names and their purpose: testing-knowledge/setup.md."]
    for name in sorted(local_values):
        lines.append(env_secrets.format_line(name, local_values[name]))
    return "\n".join(lines) + "\n"


def verify_upload(settings, sent_text, version_before, scratch):
    """The item's version went up by one (1 for a new item) and its file reads back as sent."""
    remote = read_remote(settings, scratch)
    expected_version = 1 if version_before is None else version_before + 1
    if remote is None or not remote.has_file:
        raise ProjectSecretsError("after the upload the item or its file is missing; check the "
                                  "item's History in the 1Password app", EXIT_ONEPASSWORD)
    if hashlib.sha256(remote.text.encode()).digest() != hashlib.sha256(sent_text.encode()).digest():
        raise ProjectSecretsError("the uploaded file reads back different from what was sent; check "
                                  "the item's History in the 1Password app", EXIT_ONEPASSWORD)
    if remote.version != expected_version:
        print(f"note: the item is at version {remote.version}, expected {expected_version} "
              "(someone else may have changed it at the same moment); its History shows every version")
    return remote


def print_empty_local(names, settings):
    """The empty names of the project file and the line that opens it at the first one."""
    print(env_secrets.fill_in_line(names, settings.workdir))


def command_push(settings, decided, dry_run, scratch, allow_empty=False, project_ok=()):
    require_onepassword(settings)
    print_target(settings)
    path = local_file(settings)
    empty = env_secrets.empty_names(path)
    if empty and not allow_empty:
        print(f"push stopped, nothing sent: {path} has names without a value. Fill them in first, then push "
              f"(or push without them: --allow-empty, after the user said so):")
        print_empty_local(empty, settings)
        return EXIT_DECISION
    local_values = env_secrets.filled(env_secrets.parse(path))
    personal = personal_in(settings, local_values)
    if personal:
        print(f"push stopped, nothing sent: {path} holds personal names, and this whole file goes to the "
              f"team's 1Password item:")
        print_personal_local(personal, settings.workdir)
        return EXIT_CONFIG
    looking = looking_personal_in(settings, local_values, project_ok)
    if looking:
        print(f"push stopped, nothing sent: {path} holds names that look like a person's own token or e-mail, "
              f"and this whole file goes to the team's 1Password item:")
        print_looking_personal(looking, settings, "push")
        return EXIT_DECISION
    remote = read_remote(settings, scratch)
    base = load_base(settings)

    if remote is None or not remote.has_file:
        if not local_values:
            print(f"nothing to push: no names with a value in {path}")
            return EXIT_OK
        where = "create the item" if remote is None else f"add {REMOTE_FILE} to the item"
        print(f"{where} in {target_text(settings)} with: {', '.join(sorted(local_values))}")
        if dry_run:
            print("dry run: nothing written")
            return EXIT_OK
        text = first_upload_text(local_values)
        version_before = None if remote is None else remote.version
        upload(settings, remote, text, scratch)
        after = verify_upload(settings, text, version_before, scratch)
        save_base(settings, after.version, base, local_values, after.values)
        print(f"pushed: {settings.item!r} is at version {after.version}")
        return EXIT_OK

    states = compare(settings, local_values, remote, base, project_ok)
    print(f"1Password item {settings.item!r} in vault {settings.vault!r}: version {remote.version}; "
          f"{describe_base(base, remote)}")
    print_states([entry for entry in states if entry.state != SAME], show_pull=False)
    needed = [entry.name for entry in states
              if not entry.personal and entry.push_action.startswith("decide") and entry.name not in decided]
    if needed:
        print_decisions_needed(needed, "push")
        return EXIT_DECISION
    text, changes = merged_remote_text(remote, local_values, states, decided)
    if text is None:
        print("nothing to push: 1Password already has this machine's project file")
        save_base(settings, remote.version, base, local_values, remote.values)
        return EXIT_OK
    print(f"would write to {target_text(settings)}: {', '.join(sorted(changes))}")
    if dry_run:
        print("dry run: nothing written")
        return EXIT_OK

    latest = item_details(settings.vault, remote.item_id)
    if int(latest.get("version") or 0) != remote.version:
        print("the item changed while this push was prepared; nothing written. Run it again.")
        return EXIT_DECISION
    upload(settings, remote, text, scratch)
    after = verify_upload(settings, text, remote.version, scratch)
    save_base(settings, after.version, base, local_values, after.values)
    print(f"pushed: {settings.item!r} is at version {after.version}")
    return EXIT_OK


def with_secrets_block(data, block):
    """The config with "secrets" set, placed after projectSkill (or workDir) when it is new."""
    if "secrets" in data:
        updated = dict(data)
        kept_notes = data["secrets"].get("notes") if isinstance(data["secrets"], dict) else None
        updated["secrets"] = dict(block)
        if kept_notes:
            updated["secrets"]["notes"] = kept_notes
        return updated
    anchor = "projectSkill" if "projectSkill" in data else "workDir"
    updated = {}
    for key, value in data.items():
        updated[key] = value
        if key == anchor:
            updated["secrets"] = block
    if "secrets" not in updated:
        updated["secrets"] = block
    return updated


def write_config(path, data):
    """Rewrites the real file behind a config link, keeping its permissions."""
    env_secrets.write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def command_configure(workdir, source, vault, item, dry_run):
    if source not in SOURCES:
        raise ProjectSecretsError(f"--source must be one of {', '.join(SOURCES)}")
    block = {"source": source}
    if source == "1password":
        if not vault or not item:
            raise ProjectSecretsError("--source 1password needs --vault and --item")
        block["onePassword"] = {"vault": vault, "item": item}
    configs = product_configs(workdir)
    if not configs:
        raise ProjectSecretsError(f"no product config in {ENV_DIR} has workDir {workdir}")
    shown = json.dumps({"secrets": block}, ensure_ascii=False)
    for path, data in configs:
        if without_notes(data.get("secrets")) == block:
            print(f"{path.name}: already {shown}")
            continue
        print(f"{path.name}: {'would set' if dry_run else 'set'} {shown} (in {path.resolve()})")
        if not dry_run:
            write_config(path, with_secrets_block(data, block))
    return EXIT_OK


# ---------------------------------------------------------------- main

def option(arguments, flag):
    """The value after a flag, or None."""
    if flag not in arguments:
        return None
    position = arguments.index(flag)
    if position + 1 >= len(arguments):
        raise ProjectSecretsError(f"{flag} needs a value")
    return arguments[position + 1]


def repeated(arguments, flag):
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
    workdir = option(arguments, "--workdir")
    if not workdir:
        raise ProjectSecretsError(f"{command} needs --workdir DIR")
    if command == "configure":
        return command_configure(workdir, option(arguments, "--source"), option(arguments, "--vault"),
                                 option(arguments, "--item"), "--dry-run" in arguments)
    settings = read_settings(workdir)
    if command == "source":
        return command_source(settings)
    if command not in ("status", "pull", "push"):
        raise ProjectSecretsError(f"unknown command: {command} (source, status, pull, push, configure)")
    decided = decisions_from(arguments)
    project_ok = repeated(arguments, "--project")
    scratch = Path(tempfile.mkdtemp(prefix="qa-agent-secrets-"))
    try:
        if command == "status":
            return command_status(settings, scratch)
        if command == "pull":
            return command_pull(settings, decided, scratch, project_ok)
        return command_push(settings, decided, "--dry-run" in arguments, scratch, "--allow-empty" in arguments,
                            project_ok)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except env_secrets.ProductNotFound as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(EXIT_CONFIG)
    except ProjectSecretsError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(error.exit_code)
