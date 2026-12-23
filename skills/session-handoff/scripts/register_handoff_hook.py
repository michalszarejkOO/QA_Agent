#!/usr/bin/env python3
"""Registers the session-handoff context check as a Claude Code UserPromptSubmit hook.

Usage: register_handoff_hook.py [--check]

Adds to the user settings (~/.claude/settings.json, or $CLAUDE_CONFIG_DIR) one
UserPromptSubmit hook running context_hook.py --hook, so it works whatever
folder Claude is opened in. What it does is set in environments/handoff.json
(mode ask / auto / never); with "never" it stays registered and prints
nothing. An existing entry for context_hook.py is updated in place (the repo
moved); every other hook and setting is left as it is. Safe to run any number
of times.

--check only reports and exits 1 if the hook is missing or points elsewhere.
"""
import json
import os
import shlex
import stat
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("context_hook.py")
COMMAND = f"python3 -I {shlex.quote(str(SCRIPT))} --hook"
EVENT = "UserPromptSubmit"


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


def settings_path():
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "settings.json"


def ours(hook):
    return isinstance(hook, dict) and "context_hook.py" in str(hook.get("command", ""))


def main():
    # --help only prints this text: it must never register anything.
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(__doc__.strip())
        return 0
    path = settings_path()
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        print(f"skipped: session-handoff hook ({path} is not valid JSON; fix it, then run setup.sh again)")
        return 1
    groups = data.setdefault("hooks", {}).setdefault(EVENT, [])
    found = [h for g in groups if isinstance(g, dict) for h in g.get("hooks", []) if ours(h)]
    if found and all(h.get("command") == COMMAND for h in found):
        print("ok:      session-handoff context check runs on every prompt (UserPromptSubmit hook)")
        return 0
    if "--check" in sys.argv:
        print("missing: session-handoff hook" if not found else "outdated: session-handoff hook")
        return 1
    if found:
        for h in found:
            h["command"] = COMMAND
        action = "updated"
    else:
        groups.append({"hooks": [{"type": "command", "command": COMMAND, "timeout": 10}]})
        action = "added"
    write_json(path, data)
    print(f"linked:  session-handoff context check {action} as a UserPromptSubmit hook in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
