#!/usr/bin/env python3
"""Reminds the user, at most once a day, that the domain knowledge has open
questions waiting for their answer.

Usage:
  questions_hook.py --hook     Claude Code SessionStart hook: once a day, when a
                               product has open questions for the user, prints
                               JSON with a message for the user and context for
                               Claude; otherwise nothing.
  questions_hook.py            One line per product: how many open questions
                               wait for the user, the PO and the team. Never
                               marks the day as shown.

Products are the files in ~/.claude/environments/ (or $CLAUDE_CONFIG_DIR) with a
`workDir`; their questions are in <workDir>/domain-knowledge/open-questions.md,
and a question waits for the user when its "- Ask:" line starts with "user"
(domain.py questions). When the session starts inside a product's workDir or
project skill, only that product counts; anywhere else every product does.

What the hook does is the `askDomainQuestions` preference
(qa-agent-preferences.json, per product or for all, see
skills/configure-project/references/preferences.md):
  ask    (default) offer to go through the questions
  auto   start asking them at the first reply
  never  stay silent; the user asks for them ("zadaj mi pytania domenowe")

The day it last spoke is kept in ~/.cache/qa-agent/domain-questions.json. Any
error means silence: a session start must never fail or wait because of it.
"""
import datetime
import importlib.util
import json
import os
import sys
from pathlib import Path

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
ENV_DIR = CLAUDE_DIR / "environments"
PREFS = ENV_DIR / "qa-agent-preferences.json"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "qa-agent" / "domain-questions.json"
DOMAIN_FOLDER = "domain-knowledge"  # fixed name, inside the product's workDir
ACTION = "askDomainQuestions"
VALUES = ("ask", "auto", "never")
DEFAULT = "ask"


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def load_domain_module():
    """domain.py from the same folder (python3 -I leaves the script's folder off sys.path)."""
    path = Path(__file__).resolve().with_name("domain.py")
    spec = importlib.util.spec_from_file_location("qa_agent_domain", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preference(prefs, product):
    """The askDomainQuestions value for one product: per product, then for all, then the default."""
    value = ((prefs.get("products") or {}).get(product) or {}).get(ACTION)
    if value in VALUES:
        return value
    value = (prefs.get("actions") or {}).get(ACTION)
    if value in VALUES:
        return value
    return DEFAULT


def products():
    """One entry per working directory: {"product", "domainFolder", "folders"}.

    domainFolder is <workDir>/domain-knowledge; folders are the workDir and the
    projectSkill, used to tell which product a session is about.
    """
    found = {}
    for path in sorted(ENV_DIR.glob("*.json")):
        data = load_json(path)
        if not isinstance(data, dict) or not data.get("workDir"):
            continue
        work_dir = Path(str(data["workDir"])).expanduser()
        entry = found.setdefault(str(work_dir), {
            "product": data.get("product") or path.stem,
            "domainFolder": work_dir / DOMAIN_FOLDER,
            "folders": {work_dir},
        })
        if data.get("projectSkill"):
            entry["folders"].add(Path(str(data["projectSkill"])).expanduser())
    return list(found.values())


def inside(folder, cwd):
    try:
        cwd.resolve().relative_to(folder.resolve())
        return True
    except (ValueError, OSError):
        return False


def in_scope(all_products, cwd):
    """The products the session is about: the one cwd is inside, or all of them."""
    here = [p for p in all_products if any(inside(folder, cwd) for folder in p["folders"])]
    return here or all_products


def counts(domain, product):
    """{"user": n, "po": n, "team": n} open questions for one product, or None without domain knowledge."""
    folder = product["domainFolder"]
    if not (folder / "open-questions.md").exists():
        return None
    loaded = domain.load(folder)
    return {who: len(domain.open_for(loaded, who)) for who in domain.ASKEES}


def shown_today():
    return load_json(CACHE).get("lastShown") == datetime.date.today().isoformat()


def mark_shown():
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"lastShown": datetime.date.today().isoformat()}) + "\n")
    except OSError:
        pass


def hook_input():
    try:
        data = json.loads(sys.stdin.read() or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def context(waiting, mode):
    listing = "; ".join(
        f"{w['product']}: {w['user']} (folder {w['domainFolder']})" for w in waiting)
    out = f"Open domain-knowledge questions waiting for the user's answer: {listing}.\n"
    if mode == "auto":
        out += ("At your first reply in this session, first handle what the user asked, then say in their "
                "language how many domain questions wait for them and start asking them, following the "
                "building-domain-knowledge skill, section \"Asking the open questions\". If they say not now, "
                "stop and don't bring it up again this session.")
    else:
        out += ("At your first reply in this session, after handling what the user asked, tell them in their "
                "language in one or two lines how many questions about how the product works wait for their "
                "answer (per product) and ask whether to go through them now. On a yes, follow the "
                "building-domain-knowledge skill, section \"Asking the open questions\". On a no, carry on and "
                "don't bring it up again this session.")
    return out


def run_hook():
    data = hook_input()
    if data.get("source") == "compact" or shown_today():
        return 0
    prefs = load_json(PREFS)
    domain = load_domain_module()
    cwd = Path(data.get("cwd") or os.getcwd())
    waiting = []
    modes = set()
    for product in in_scope(products(), cwd):
        mode = preference(prefs, product["product"])
        if mode == "never":
            continue
        numbers = counts(domain, product)
        if not numbers or not numbers["user"]:
            continue
        waiting.append({**product, **numbers})
        modes.add(mode)
    if not waiting:
        return 0
    mark_shown()
    total = sum(w["user"] for w in waiting)
    per_product = ", ".join(f"{w['product']} {w['user']}" for w in waiting)
    word = "question" if total == 1 else "questions"
    message = (f"Domain knowledge: {total} open {word} waiting for your answer ({per_product}). "
               "Say \"zadaj mi pytania domenowe\" / \"ask me the domain questions\" to go through them.")
    mode = "auto" if modes == {"auto"} else "ask"
    print(json.dumps({
        "systemMessage": "❓ " + message,
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context(waiting, mode)},
    }))
    return 0


def run_report():
    prefs = load_json(PREFS)
    domain = load_domain_module()
    all_products = products()
    if not all_products:
        print("no product with a workDir in", ENV_DIR)
        return 0
    for product in all_products:
        numbers = counts(domain, product)
        mode = preference(prefs, product["product"])
        if numbers is None:
            print(f"{product['product']}: no domain knowledge yet ({product['domainFolder']})")
            continue
        print(f"{product['product']}: {numbers['user']} for the user, {numbers['po']} for the PO, "
              f"{numbers['team']} for the team; reminder: {mode}")
    return 0


def main():
    if "--hook" in sys.argv:
        try:
            return run_hook()
        except Exception:  # a session start must never fail because of this
            return 0
    return run_report()


if __name__ == "__main__":
    sys.exit(main())
