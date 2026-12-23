#!/usr/bin/env python3
"""Registers the domain-questions reminder as a Claude Code SessionStart hook.

Usage: register_questions_hook.py [--check]

Adds to the user settings (~/.claude/settings.json, or $CLAUDE_CONFIG_DIR) one
SessionStart hook, matcher "startup|resume|clear", running questions_hook.py
--hook, so it works whatever folder Claude is opened in. What it says is set by
the askDomainQuestions (ask / auto / never) and remindPoTeamQuestions (weekly /
daily / never) preferences; with both at "never" it stays registered and prints
nothing. An existing
entry for questions_hook.py is updated in place (the repo moved); every other
hook and setting is left as it is. Safe to run any number of times.

--check only reports and exits 1 if the hook is missing or points elsewhere.
"""
import json
import os
import shlex
import stat
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("questions_hook.py")
COMMAND = f"python3 -I {shlex.quote(str(SCRIPT))} --hook"
EVENT = "SessionStart"
MATCHER = "startup|resume|clear"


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
    return isinstance(hook, dict) and "questions_hook.py" in str(hook.get("command", ""))


def main():
    # --help only prints this text: it must never register anything.
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(__doc__.strip())
        return 0
    path = settings_path()
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        print(f"skipped: domain-questions hook ({path} is not valid JSON; fix it, then run setup.sh again)")
        return 1
    groups = data.setdefault("hooks", {}).setdefault(EVENT, [])
    found = [(g, h) for g in groups if isinstance(g, dict) for h in g.get("hooks", []) if ours(h)]
    if found and all(h.get("command") == COMMAND and g.get("matcher") == MATCHER for g, h in found):
        print("ok:      domain-questions reminder runs when Claude starts (SessionStart hook)")
        return 0
    if "--check" in sys.argv:
        print("missing: domain-questions hook" if not found else "outdated: domain-questions hook")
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
                       "hooks": [{"type": "command", "command": COMMAND, "timeout": 10}]})
        action = "added"
    write_json(path, data)
    print(f"linked:  domain-questions reminder {action} as a SessionStart hook in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
