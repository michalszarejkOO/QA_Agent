#!/usr/bin/env python3
"""Reads and writes this machine's QA_Agent preferences: which actions run by
themselves, which ask first, and which never happen.

File: ~/.claude/environments/qa-agent-preferences.json (or under
$CLAUDE_CONFIG_DIR). Shape: environments.example/qa-agent-preferences.example.json.
Docs: skills/configure-project/references/preferences.md.

Usage:
  preferences.py get <action> [--product <name>]   prints the value: ask | auto | never, or for
                                                    assignTicket link | connector | api | never,
                                                    remindPoTeamQuestions weekly | daily | never
  preferences.py set <action> <value> [--product <name>]
  preferences.py show                               every action, its value and where it comes from
  preferences.py permissions [--apply]              Claude Code allow rules for `claudePermissions`
  preferences.py actions                            the known actions and what each one does
  preferences.py connection [wifi,usb|usb,wifi|wifi|usb]
                                                    how physical mobile devices are reached: prints the
                                                    order, or sets it (first choice, then the fallback)
  preferences.py sharing [--pull auto|ask|notify|manual] [--publish-when task-end|next-day|batch|manual]
                         [--pull-before-task always|ask|never] [--batch-remind-every N]
                         [--update-open-request add|ask|new]
                                                    team knowledge repo: how colleagues' knowledge
                                                    arrives, when publishing yours is offered,
                                                    whether a task pulls the team's news before it
                                                    reads a ticket, after how many batched tasks
                                                    Claude asks to send the knowledge batch (0:
                                                    only the next-day reminder), and whether a
                                                    publish adds to your still-open knowledge pull
                                                    request (add), asks (ask) or always opens a
                                                    new one (new); prints all five, each marked
                                                    (saved) or (default: not in the file yet), or
                                                    sets the ones given

`set` without --product changes the default for every product; with --product
it changes only that product. `permissions` without --apply only prints the
rules it would add to ~/.claude/settings.json and exits 1 if any are missing;
--apply adds them (never removes anything) and keeps a .bak of the old file.
Stdlib only, works on macOS system Python 3.9.
"""
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
ENV_DIR = CLAUDE_DIR / "environments"
PREFS = ENV_DIR / "qa-agent-preferences.json"
SETTINGS = CLAUDE_DIR / "settings.json"

VALUES = ("ask", "auto", "never")
# Actions whose values are not ask/auto/never. assignTicket: how the ticket gets
# assigned to the tester at the start of a test (preferences.md, "At the start
# of a ticket test").
ASSIGN_TICKET_VALUES = ("link", "connector", "api", "never")
# remindPoTeamQuestions: how often a session start lists the domain questions
# waiting for the PO and the team (building-domain-knowledge questions_hook.py).
REMIND_PO_TEAM_VALUES = ("weekly", "daily", "never")
ACTION_VALUES = {"assignTicket": ASSIGN_TICKET_VALUES, "remindPoTeamQuestions": REMIND_PO_TEAM_VALUES}
TRANSPORTS = ("wifi", "usb")
# Team knowledge repo (sharing-qa-projects): defaults auto, task-end, always, 3 and add.
SHARING_PULL = ("auto", "ask", "notify", "manual")
SHARING_PUBLISH_WHEN = ("task-end", "next-day", "batch", "manual")
SHARING_PULL_BEFORE_TASK = ("always", "ask", "never")
# updateOpenRequest: while your own knowledge pull request is open, a publish adds a
# commit to it (add), asks which (ask) or opens a new one (new).
SHARING_UPDATE_OPEN_REQUEST = ("add", "ask", "new")
# batchRemindEvery: after how many tasks added to the knowledge batch Claude asks
# to send it (0: never by count, only at the first session of the next day).
SHARING_BATCH_REMIND_MAX = 100
SHARING_DEFAULTS = {"pull": "auto", "publishWhen": "task-end", "pullBeforeTask": "always", "batchRemindEvery": 3,
                    "updateOpenRequest": "add"}
SHARING_ALLOWED = {"pull": SHARING_PULL, "publishWhen": SHARING_PUBLISH_WHEN,
                   "pullBeforeTask": SHARING_PULL_BEFORE_TASK, "updateOpenRequest": SHARING_UPDATE_OPEN_REQUEST}

# action -> (default, what it does). Keep in step with references/preferences.md.
ACTIONS = {
    "confirmTicketEnvironment": ("ask", "testing-api ticket mode: use api.ticketEnvironment without asking (auto) or confirm it first (ask)"),
    "publishCollection": ("ask", "after an API run, upload the collection/environments to the configured target (1Password, Confluence)"),
    "postJiraComment": ("ask", "after a test run, post the prepared comment on the tested ticket"),
    "fileBugs": ("ask", "after a test run, create a Jira bug for each bug draft"),
    "attachEvidence": ("ask", "attach screenshots/videos to the posted comment or the filed bug"),
    "updateProjectSkill": ("ask", "add the run's proposed lines to the product's testing knowledge (workDir/testing-knowledge/) and commit them"),
    "updateDomainKnowledge": ("ask", "add the run's domain findings to the product's domain notes (workDir/domain-knowledge/) and commit them"),
    "askDomainQuestions": ("ask", "at most once a day when a session starts, offer to go through the domain knowledge's open questions for the testers, your own first (ask), start asking them (auto), or stay silent until asked (never)"),
    "remindPoTeamQuestions": ("weekly", "when a session starts, say how many domain questions wait for the PO and the team and offer the list for refinement: once a week (weekly), once a day (daily), or only when asked (never)"),
    "updateLocalApp": ("never", "after a publish, replace the collection and environments in this machine's Postman or Bruno (auto), or leave the import to the user (never: manual)"),
    "publishProjectSecrets": ("ask", "after a project secret is added or changed in workDir/.env.project.<product>, update the product's 1Password item (secrets.source 1password): ask first, do it (auto), or only remind (never)"),
    "planGates": ("ask", "run the independent test-plan-reviewer gates (plan, test data, environment, results) by themselves (auto), ask before each (ask), or skip them (never)"),
    "assignTicket": ("link", "at the start of a ticket test, when the ticket isn't assigned to you: give its link so you assign yourself (link), assign it after your yes through the Atlassian connector (connector) or through the Jira REST API with your own token (api), or skip the check (never)"),
}


def values_for(action):
    """The values an action accepts: its own list, or ask/auto/never."""
    return ACTION_VALUES.get(action, VALUES)

# Claude Code permission groups -> rules. Atlassian groups expand per connector
# in atlassian-connectors.json (Atlassian's own MCP server).
OP_WRAPPER = str(CLAUDE_DIR / "skills" / "testing-api" / "scripts" / "op.sh")
OP_READ_SUB = ["vault list", "account list", "item list", "item get", "read"]
OP_WRITE_SUB = ["item create", "item edit"]
OP_READ = [f"Bash({cmd} {sub}:*)" for cmd in ("op", OP_WRAPPER, "~/.claude/skills/testing-api/scripts/op.sh")
           for sub in OP_READ_SUB] + [f"Bash({OP_WRAPPER} --auth)"]
OP_WRITE = [f"Bash({cmd} {sub}:*)" for cmd in ("op", OP_WRAPPER, "~/.claude/skills/testing-api/scripts/op.sh")
            for sub in OP_WRITE_SUB]
# project_secrets.py reaches 1Password through op.sh: status and pull only read the
# item (pull writes the local .env.project.<product>), push writes it.
SECRETS_SCRIPT = str(CLAUDE_DIR / "skills" / "configure-project" / "scripts" / "project_secrets.py")
SECRETS_SCRIPT_PATHS = (SECRETS_SCRIPT, "~/.claude/skills/configure-project/scripts/project_secrets.py")
OP_READ += [f"Bash(python3 -I {path} {sub}:*)" for path in SECRETS_SCRIPT_PATHS for sub in ("status", "pull")]
OP_WRITE += [f"Bash(python3 -I {path} push:*)" for path in SECRETS_SCRIPT_PATHS]
OFFICIAL = {
    "jira-read": ["getAccessibleAtlassianResources", "getJiraIssue", "searchJiraIssuesUsingJql", "discover",
                  "executeRead", "atlassianUserInfo"],
    "jira-write": ["addOrEditJiraIssueComment", "createJiraIssue", "editJiraIssue", "executeWrite"],
    "confluence-read": ["getAccessibleAtlassianResources", "searchConfluence", "getConfluenceContent",
                        "discover", "executeRead"],
    "confluence-write": ["createConfluenceContent", "updateConfluenceContent", "executeWrite"],
}
GROUPS = ("1password-read", "1password-write", "jira-read", "jira-write", "confluence-read", "confluence-write")


def load(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except ValueError as e:
        sys.exit(f"{path}: invalid JSON ({e}); fix it by hand first")


def save(path, data):
    write_json(path, data)


def write_json(path, data):
    """Writes the JSON file in one step: through a link to its real file, via a temporary file of its own.

    A settings.json that is a link (kept in a dotfiles repo) stays a link; the
    temporary file has a unique name next to the real file, so two runs never
    share one, and the file keeps its permissions.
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
            handle.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.chmod(temporary, mode)
        os.replace(temporary, str(real))
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def resolve(prefs, action, product=None):
    """(value, source) for one action."""
    allowed = values_for(action)
    if product:
        v = ((prefs.get("products") or {}).get(product) or {}).get(action)
        if v in allowed:
            return v, f"products.{product}"
    v = (prefs.get("actions") or {}).get(action)
    if v in allowed:
        return v, "actions"
    return ACTIONS[action][0], "default"


def arg_after(flag):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        sys.exit(f"{flag} needs a value")
    return None


def connectors():
    data = load(ENV_DIR / "atlassian-connectors.json", {})
    return (data.get("connectors") or {}) if isinstance(data, dict) else {}


def wanted_rules(prefs):
    rules = []
    for group in prefs.get("claudePermissions") or []:
        if group not in GROUPS:
            print(f"warning: unknown permission group {group!r} (known: {', '.join(GROUPS)})", file=sys.stderr)
            continue
        if group == "1password-read":
            rules += OP_READ
        elif group == "1password-write":
            rules += OP_WRITE
        else:
            for name, entry in connectors().items():
                server = (entry or {}).get("server", name)
                rules += [f"mcp__{server}__{t}" for t in OFFICIAL[group]]
    seen, out = set(), []
    for r in rules:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def valid_batch_remind_every(value):
    """True for a whole number from 0 to SHARING_BATCH_REMIND_MAX (not a bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return 0 <= value <= SHARING_BATCH_REMIND_MAX


def sharing_saved(prefs):
    """{key: value} of the sharing settings the file holds with a valid value (the rest are at their default)."""
    saved = prefs.get("sharing") if isinstance(prefs.get("sharing"), dict) else {}
    found = {}
    for key, allowed in SHARING_ALLOWED.items():
        if saved.get(key) in allowed:
            found[key] = saved[key]
    if valid_batch_remind_every(saved.get("batchRemindEvery")):
        found["batchRemindEvery"] = saved["batchRemindEvery"]
    return found


def sharing_values(prefs):
    """{pull, publishWhen, pullBeforeTask, batchRemindEvery, updateOpenRequest} in effect: saved, else default."""
    values = dict(SHARING_DEFAULTS)
    values.update(sharing_saved(prefs))
    return values


def sharing_source(prefs, key):
    """"saved" when the file holds this sharing setting, "default" when it is only the default."""
    if key in sharing_saved(prefs):
        return "saved"
    return "default"


def batch_remind_every_argument():
    """--batch-remind-every as an int, None when not given; stops on a value that isn't 0 to the maximum."""
    text = arg_after("--batch-remind-every")
    if text is None:
        return None
    try:
        value = int(text)
    except ValueError:
        value = -1
    if not valid_batch_remind_every(value):
        sys.exit(f"--batch-remind-every must be a whole number from 0 to {SHARING_BATCH_REMIND_MAX} "
                 "(0: only the next-day reminder)")
    return value


def cmd_sharing(prefs):
    """Prints or sets the five team knowledge settings."""
    wanted = {"pull": arg_after("--pull"), "publishWhen": arg_after("--publish-when"),
              "pullBeforeTask": arg_after("--pull-before-task"),
              "updateOpenRequest": arg_after("--update-open-request")}
    flags = {"pull": "--pull", "publishWhen": "--publish-when", "pullBeforeTask": "--pull-before-task",
             "updateOpenRequest": "--update-open-request"}
    for key, value in wanted.items():
        if value is not None and value not in SHARING_ALLOWED[key]:
            sys.exit(f"{flags[key]} must be one of {', '.join(SHARING_ALLOWED[key])}")
    wanted["batchRemindEvery"] = batch_remind_every_argument()
    before = sharing_values(prefs)
    if all(value is None for value in wanted.values()):
        for key in SHARING_DEFAULTS:
            print(f"sharing.{key:17} {str(before[key]):9} ({sharing_source(prefs, key)})")
        return 0
    sharing = prefs.setdefault("sharing", {})
    for key, value in wanted.items():
        if value is not None:
            sharing[key] = value
    save(PREFS, prefs)
    after = sharing_values(prefs)
    changes = ", ".join(f"sharing.{key}: {before[key]} -> {after[key]}" for key in SHARING_DEFAULTS)
    print(f"{changes} (saved in {PREFS})")
    return 0


def cmd_permissions(prefs):
    rules = wanted_rules(prefs)
    settings = load(SETTINGS, {})
    allow = (settings.get("permissions") or {}).get("allow") or []
    missing = [r for r in rules if r not in allow]
    if not rules:
        print("claudePermissions is empty: nothing to allow.")
        return 0
    if not missing:
        print(f"ok: all {len(rules)} allow rules for {', '.join(prefs.get('claudePermissions'))} are in {SETTINGS}")
        return 0
    if "--apply" not in sys.argv:
        print(f"missing in {SETTINGS} (permissions.allow):")
        for r in missing:
            print(f"  {r}")
        print("add them with: preferences.py permissions --apply")
        return 1
    if SETTINGS.exists():
        shutil.copy2(SETTINGS, SETTINGS.with_suffix(".json.bak"))
    settings.setdefault("permissions", {}).setdefault("allow", []).extend(missing)
    save(SETTINGS, settings)
    print(f"added {len(missing)} allow rules to {SETTINGS} (backup: settings.json.bak):")
    for r in missing:
        print(f"  {r}")
    print("They apply to new Claude Code sessions; remove a line from permissions.allow to take one back.")
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    prefs = load(PREFS, {})
    product = arg_after("--product")

    if cmd == "actions":
        for a, (d, what) in ACTIONS.items():
            print(f"{a:26} default {d:5}  values {'|'.join(values_for(a)):26}  {what}")
        return 0
    if cmd == "get":
        if len(sys.argv) < 3 or sys.argv[2] not in ACTIONS:
            sys.exit(f"usage: get <action>; actions: {', '.join(ACTIONS)}")
        print(resolve(prefs, sys.argv[2], product)[0])
        return 0
    if cmd == "set":
        if len(sys.argv) < 4 or sys.argv[2] not in ACTIONS:
            sys.exit(f"usage: set <action> <value> [--product <name>]; actions: {', '.join(ACTIONS)}")
        action, value = sys.argv[2], sys.argv[3]
        allowed = values_for(action)
        if value not in allowed:
            sys.exit(f"{action} must be one of {', '.join(allowed)}, got {value!r}")
        before = resolve(prefs, action, product)[0]
        if product:
            prefs.setdefault("products", {}).setdefault(product, {})[action] = value
        else:
            prefs.setdefault("actions", {})[action] = value
        prefs.setdefault("notes", "QA_Agent preferences for this machine. ask: ask every time; auto: do it "
                         "without asking; never: don't do it and don't ask (the draft is still shown). "
                         "Docs: skills/configure-project/references/preferences.md.")
        save(PREFS, prefs)
        scope = f"for {product}" if product else "for every product"
        print(f"{action}: {before} -> {value} {scope} (saved in {PREFS})")
        print(f"undo: preferences.py set {action} {before}" + (f" --product {product}" if product else ""))
        return 0
    if cmd == "show":
        products = sorted((prefs.get("products") or {}).keys())
        print(f"{PREFS}{'' if PREFS.exists() else ' (not created yet: everything is at its default)'}")
        for a in ACTIONS:
            v, src = resolve(prefs, a)
            line = f"  {a:26} {v:9} ({src})"
            over = [f"{p}={prefs['products'][p][a]}" for p in products if a in (prefs["products"][p] or {})]
            print(line + (f"  overrides: {', '.join(over)}" if over else ""))
        res = prefs.get("results") or {}
        print(f"  results.saveReportFiles    {bool(res.get('saveReportFiles', False))}")
        print(f"  claudePermissions          {', '.join(prefs.get('claudePermissions') or []) or '(none)'}")
        conn = (prefs.get("mobile") or {}).get("connection")
        print(f"  mobile.connection          {' then '.join(conn) if conn else 'not set (any ready device)'}")
        sharing = sharing_values(prefs)
        for key in SHARING_DEFAULTS:
            name = f"sharing.{key}"
            print(f"  {name:26} {str(sharing[key]):9} ({sharing_source(prefs, key)})")
        return 0
    if cmd == "permissions":
        return cmd_permissions(prefs)
    if cmd == "sharing":
        return cmd_sharing(prefs)
    if cmd == "connection":
        current = (prefs.get("mobile") or {}).get("connection")
        if len(sys.argv) < 3:
            print(",".join(current) if current else "not set (any ready device, cable and Wi-Fi equal)")
            return 0
        order = [x.strip() for x in sys.argv[2].split(",") if x.strip()]
        if not order or any(x not in TRANSPORTS for x in order) or len(set(order)) != len(order):
            sys.exit("usage: connection <wifi,usb | usb,wifi | wifi | usb>")
        prefs.setdefault("mobile", {})["connection"] = order
        save(PREFS, prefs)
        print(f"mobile.connection: {','.join(current) if current else 'not set'} -> {','.join(order)} "
              f"(saved in {PREFS})")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
