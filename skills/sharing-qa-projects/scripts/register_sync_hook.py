#!/usr/bin/env python3
"""Registers the team knowledge sync as a Claude Code SessionStart hook.

Usage: register_sync_hook.py [--check]

Adds to the user settings (~/.claude/settings.json, or $CLAUDE_CONFIG_DIR) one
SessionStart hook, matcher "startup|resume|clear", running knowledge_sync.py
hook. With no product linked to a team knowledge repo (no sharedRepo in any
product config) the hook prints nothing; otherwise colleagues' knowledge is
pulled or reported per the `sharing.pull` preference. An existing entry for
knowledge_sync.py, or for the older sync_repo.py, is updated in place; every
other hook and setting is left as it is. Safe to run any number of times.

--check only reports and exits 1 if the hook is missing or points elsewhere.
"""
import json
import os
import shlex
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("knowledge_sync.py")
SCRIPT_NAMES = ("sync_repo.py", "knowledge_sync.py")
COMMAND = f"python3 -I {shlex.quote(str(SCRIPT))} hook"
MATCHER = "startup|resume|clear"


def settings_path():
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "settings.json"


def ours(hook):
    """True for this hook, also in the form an older QA_Agent registered (sync_repo.py)."""
    if not isinstance(hook, dict):
        return False
    command = str(hook.get("command", ""))
    return any(name in command for name in SCRIPT_NAMES)


def main():
    # --help only prints this text: it must never register anything.
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(__doc__.strip())
        return 0
    path = settings_path()
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        print(f"skipped: team knowledge hook ({path} is not valid JSON; fix it, then run setup.sh again)")
        return 1
    groups = data.setdefault("hooks", {}).setdefault("SessionStart", [])
    found = [(g, h) for g in groups if isinstance(g, dict) for h in g.get("hooks", []) if ours(h)]
    if found and all(h.get("command") == COMMAND and g.get("matcher") == MATCHER for g, h in found):
        print("ok:      team knowledge sync runs when Claude starts (SessionStart hook)")
        return 0
    if "--check" in sys.argv:
        print("missing: team knowledge hook" if not found else "outdated: team knowledge hook")
        return 1
    if found:
        for g, h in found:
            h["command"] = COMMAND
            if g.get("matcher") == MATCHER:
                continue
            if len(g.get("hooks", [])) == 1:
                g["matcher"] = MATCHER
            else:  # shares a group with someone else's hooks: move it out, leave theirs as they were
                g["hooks"].remove(h)
                groups.append({"matcher": MATCHER, "hooks": [h]})
        action = "updated"
    else:
        groups.append({"matcher": MATCHER,
                       "hooks": [{"type": "command", "command": COMMAND, "timeout": 60}]})
        action = "added"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)
    print(f"linked:  team knowledge sync {action} as a SessionStart hook in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
