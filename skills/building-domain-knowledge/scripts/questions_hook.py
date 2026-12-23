#!/usr/bin/env python3
"""Reminds the user of the domain knowledge's open questions: the testers' ones
(at most once a day), the ones for the PO and the team (weekly by default), and
the ones parked until a ticket moves.

Usage:
  questions_hook.py --hook     Claude Code SessionStart hook: when a reminder is
                               due, prints JSON with one message for the user and
                               context for Claude; otherwise nothing.
  questions_hook.py            One line per product: how many open questions
                               are yours, asked of other testers, for the PO,
                               for the team and waiting for a ticket, and the
                               reminder settings. Never marks anything as shown.

Products are the files in ~/.claude/environments/ (or $CLAUDE_CONFIG_DIR) with a
`workDir`; their questions are in <workDir>/domain-knowledge/open-questions.md.
Who a question waits for is the first word of its "- Ask:" line (user, po,
team); a question with a "- Waits for: ABC-123 (passes QA)" line is parked and
not counted with the others (domain.py questions). Every tester sees every
question, in the order of domain.py questions: their own first ("- Ask: user"
with no name or with theirs; domain.py tester: the first word of
`git config user.name`, lower case), then the ones asked of another tester
("- Ask: user (anna)": answer if you know), then the PO's and the team's. When
the session starts inside a product's workDir or project skill, only that
product counts; anywhere else every product does.

Three kinds of reminder, combined into one message per session start:

  user      the `askDomainQuestions` preference, at most once a day per product,
            for the testers' questions (the user's own listed first, then how
            many are asked of other testers):
              ask    (default) offer to go through them
              auto   start asking them at the first reply
              never  stay silent; the user asks ("zadaj mi pytania domenowe")
  po/team   the `remindPoTeamQuestions` preference, per product:
              weekly (default) on the first session 7 or more days after the last one
              daily  at most once a day
              never  stay silent; the list comes on request or in refinement prep
            says how many questions wait for the PO and for the team (and since
            when, from log.md's `question` lines) and offers the refinement list.
  waiting   rides along with the reminder of the question's own kind: a parked
            question for the user is checked with the user's reminder, one for the
            PO or the team with theirs. The hook never calls Jira: it tells Claude
            which tickets to check (read-only, through the product's Atlassian
            connector, one JQL search per product) and the product's
            domainKnowledge.passedStatuses.

Preferences are in qa-agent-preferences.json (per product or for all, see
skills/configure-project/references/preferences.md). The last day each kind
spoke is kept in ~/.cache/qa-agent/domain-questions.json: "lastShown" (user)
and "poTeamShown" (PO and team), both {product: date}; an older "lastShown"
that is one date counts for every product. Any error means silence: a session
start must never fail or wait because of it.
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

# The user's own questions: askDomainQuestions, at most once a day.
USER_ACTION = "askDomainQuestions"
USER_VALUES = ("ask", "auto", "never")
USER_DEFAULT = "ask"

# The PO's and the team's questions: remindPoTeamQuestions, per product.
PO_TEAM_ACTION = "remindPoTeamQuestions"
PO_TEAM_VALUES = ("weekly", "daily", "never")
PO_TEAM_DEFAULT = "weekly"
PO_TEAM_DAYS = {"daily": 1, "weekly": 7}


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


def preference(prefs, product, action, values, default):
    """One action's value for one product: per product, then for all, then the default."""
    value = ((prefs.get("products") or {}).get(product) or {}).get(action)
    if value in values:
        return value
    value = (prefs.get("actions") or {}).get(action)
    if value in values:
        return value
    return default


def user_preference(prefs, product):
    return preference(prefs, product, USER_ACTION, USER_VALUES, USER_DEFAULT)


def po_team_preference(prefs, product):
    return preference(prefs, product, PO_TEAM_ACTION, PO_TEAM_VALUES, PO_TEAM_DEFAULT)


def products():
    """One entry per working directory: {"product", "domainFolder", "folders", "passedStatuses"}.

    domainFolder is <workDir>/domain-knowledge; folders are the workDir and the
    projectSkill, used to tell which product a session is about; passedStatuses
    is domainKnowledge.passedStatuses from the config ([] when not set).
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
            "passedStatuses": [],
        })
        if data.get("projectSkill"):
            entry["folders"].add(Path(str(data["projectSkill"])).expanduser())
        block = data.get("domainKnowledge")
        statuses = block.get("passedStatuses") if isinstance(block, dict) else None
        if isinstance(statuses, list) and not entry["passedStatuses"]:
            entry["passedStatuses"] = [str(status) for status in statuses]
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


def question_summary(domain, product, tester):
    """What one product's open-questions.md holds, or None without domain knowledge.

    Answerable now (not waiting for a ticket), in the order of domain.py questions:
    {"mine": [question],                       the tester's own ("- Ask: user" with no name, or theirs)
     "user": n,                                len(mine)
     "userOthers": n,                          asked of another tester ("- Ask: user (anna)")
     "po": n, "team": n,
     "poTeamOldest": "YYYY-MM-DD" or "",      earliest log.md date of the PO/team ones
     "waitingUser": [question], "waitingPoTeam": [question]}   parked until a ticket moves,
                                               every tester's, the tester's own first
    """
    folder = product["domainFolder"]
    if not (folder / "open-questions.md").exists():
        return None
    loaded = domain.load(folder)
    groups = domain.by_section(domain.open_for(loaded, "all"), tester)
    summary = {
        "mine": groups[domain.SECTION_YOURS],
        "user": len(groups[domain.SECTION_YOURS]),
        "userOthers": len(groups[domain.SECTION_OTHER_TESTERS]),
        "po": len(domain.open_for(loaded, "po")),
        "team": len(domain.open_for(loaded, "team")),
    }
    po_team = domain.open_for(loaded, "po") + domain.open_for(loaded, "team")
    summary["poTeamOldest"] = domain.oldest_date(loaded, po_team)
    waiting = domain.by_section(domain.open_waiting(loaded), tester)
    summary["waitingUser"] = waiting[domain.SECTION_YOURS] + waiting[domain.SECTION_OTHER_TESTERS]
    summary["waitingPoTeam"] = waiting[domain.SECTION_PO_TEAM]
    return summary


def testers_total(summary):
    """The questions the daily reminder is about: the tester's own and those asked of other testers."""
    return summary["user"] + summary["userOthers"]


def today():
    return datetime.date.today()


def read_cache():
    data = load_json(CACHE)
    return data if isinstance(data, dict) else {}


def write_cache(data):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    except OSError:
        pass


def user_shown(cache, product):
    """The last day the user's reminder spoke for one product.

    "lastShown" is {product: date}; an older install kept one date for every product.
    """
    shown = cache.get("lastShown")
    if isinstance(shown, dict):
        return shown.get(product)
    if isinstance(shown, str):
        return shown
    return None


def user_due(cache, product):
    return user_shown(cache, product) != today().isoformat()


def po_team_due(cache, product, mode):
    """True when the product's PO/team reminder hasn't spoken for its interval (1 or 7 days)."""
    if mode == "never":
        return False
    shown = (cache.get("poTeamShown") or {}).get(product)
    if not shown:
        return True
    try:
        last = datetime.date.fromisoformat(shown)
    except ValueError:
        return True
    return (today() - last).days >= PO_TEAM_DAYS[mode]


def hook_input():
    try:
        data = json.loads(sys.stdin.read() or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def plural(number, word):
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def waiting_line(question):
    why = f" ({question.waits_why})" if question.waits_why else ""
    hint = f" ({question.ask_hint})" if question.ask_hint else ""
    return (f"{question.question_id} {question.title} [ask: {question.askee or '?'}{hint}] "
            f"waits for {', '.join(question.waits_for)}{why}")


MAX_LISTED = 5  # own questions named in the one-line message; the rest are "+N more"


def own_ids(entry):
    """'Q-001, Q-004' for the tester's own questions, at most MAX_LISTED, then '+N more'."""
    ids = [question.question_id for question in entry["mine"]]
    text = ", ".join(ids[:MAX_LISTED])
    if len(ids) > MAX_LISTED:
        text += f" +{len(ids) - MAX_LISTED} more"
    return text


def testers_text(entry):
    """'2 yours (Q-001, Q-004), 1 asked of another tester' for one product."""
    parts = []
    if entry["user"]:
        parts.append(f"{entry['user']} yours ({own_ids(entry)})")
    if entry["userOthers"]:
        noun = "another tester" if entry["userOthers"] == 1 else "other testers"
        parts.append(f"{entry['userOthers']} asked of {noun}")
    return ", ".join(parts)


def user_context(entries, mode):
    lines = []
    for e in entries:
        lines.append(f"- {e['product']} (folder {e['domainFolder']}): {e['user']} the user's own, "
                     f"{e['userOthers']} asked of other testers")
        lines.extend(f"    own: {q.question_id} {q.title}" for q in e["mine"])
    out = ("Open domain-knowledge questions for the testers. Every open question is shared by the team and "
           "anyone may answer it: the user's own (\"- Ask: user\" with no name or with theirs) come first, "
           "then those asked of another tester (\"- Ask: user (anna)\": the user answers if they know), then the "
           "PO's and the team's (answer if they know or already heard it). `domain.py questions <folder>` "
           "lists all of them in that order.\n" + "\n".join(lines) + "\n")
    if mode == "auto":
        out += ("At your first reply in this session, first handle what the user asked, then say in their "
                "language how many domain questions are theirs and how many are asked of other testers (they "
                "may know the answer), and start asking them, own first, following the "
                "building-domain-knowledge skill, section \"Asking the open questions\". If they say not now, "
                "stop and don't bring it up again this session.\n")
    else:
        out += ("At your first reply in this session, after handling what the user asked, tell them in their "
                "language in one or two lines how many questions about how the product works are theirs (name "
                "them by number) and how many are asked of other testers that they may know (per product), "
                "and ask whether to go through them now. On a yes, follow the building-domain-knowledge "
                "skill, section \"Asking the open questions\". On a no, carry on and don't bring it up again "
                "this session.\n")
    return out


def po_team_context(entries):
    parts = []
    for e in entries:
        since = f", the oldest logged {e['poTeamOldest']}" if e["poTeamOldest"] else ""
        parts.append(f"{e['product']}: {e['po']} for the PO, {e['team']} for the team{since} "
                     f"(folder {e['domainFolder']})")
    return ("Open domain-knowledge questions asked of the PO or the team: " + "; ".join(parts) + ".\n"
            "In the same first reply (one message with any other reminder, after the testers' questions), tell "
            "the user in their language in one or two lines how many wait for the PO and for the team (they "
            "may answer one themselves if they know or already heard it) and offer to prepare the list for "
            "refinement: `python3 -I ~/.claude/skills/building-domain-knowledge/scripts/domain.py questions "
            "<folder> --for po` and `--for team` (the preparing-refinement-questions skill can use it). Their "
            "answers come back through the user and are written as building-domain-knowledge, \"Asking the open "
            "questions\", says. On a no, carry on and don't bring it up again this session.\n")


def passed_jql(keys, statuses):
    """The JQL that finds which of `keys` have passed QA and stay passed.

    Passed through one of `statuses` and now still in one of them or done: a
    ticket that passed and was then reopened (sent back to development or QA)
    doesn't count until it passes again. The same rule as the first build
    (bootstrap.md, "Which sources count").
    """
    quoted = ", ".join(f'"{status}"' for status in statuses) if statuses else '"<status>", ...'
    return (f"key in ({', '.join(keys)}) AND status WAS IN ({quoted}) "
            f"AND (status IN ({quoted}) OR statusCategory = Done)")


def waiting_context(entries):
    lines = []
    for e in entries:
        statuses = (", ".join(f'"{s}"' for s in e["passedStatuses"]) if e["passedStatuses"]
                    else "not set in the product config (domainKnowledge.passedStatuses): ask the user which "
                         "statuses mean passed QA")
        keys = sorted({key for q in e["waiting"] for key in q.waits_for})
        lines.append(f"- {e['product']} (folder {e['domainFolder']}; statuses that mean passed QA: {statuses}):")
        lines.extend(f"    {waiting_line(q)}" for q in e["waiting"])
        lines.append(f"    JQL: {passed_jql(keys, e['passedStatuses'])}")
    return ("Open domain-knowledge questions parked until a ticket moves:\n" + "\n".join(lines) + "\n"
            "In the same first reply, check the listed tickets read-only through the product's Atlassian "
            "connector (reading-jira-tickets, \"Which connector\"): one JQL search per product with the JQL "
            "line above (searchJiraIssuesUsingJql, fields key and status). A ticket counts as passed when the search "
            "returns it: it has passed through one of the statuses above and is still in one of them or done; "
            "a ticket reopened after QA doesn't count until it passes again. "
            "For each question whose tickets have all passed, say which question can now be revisited "
            "and offer to do it (building-domain-knowledge, \"Asking the open questions\", \"Questions that wait "
            "for a ticket\"); remove its \"- Waits for:\" line only after the user's answer. For the rest say at "
            "most one short line (how many still wait). Never write to Jira. If the connector isn't available, "
            "say the tickets couldn't be checked and carry on.\n")


def run_hook():
    data = hook_input()
    if data.get("source") == "compact":
        return 0
    prefs = load_json(PREFS)
    domain = load_domain_module()
    cache = read_cache()
    cwd = Path(data.get("cwd") or os.getcwd())
    tester = domain.tester_name()

    user_entries = []
    user_modes = set()
    user_shown_now = []
    po_team_entries = []
    po_team_shown = []
    waiting_entries = []
    for product in in_scope(products(), cwd):
        name = product["product"]
        summary = question_summary(domain, product, tester)
        if not summary:
            continue
        waiting = []
        user_mode = user_preference(prefs, name)
        if user_due(cache, name) and user_mode != "never":
            if testers_total(summary):
                user_entries.append({**product, **summary})
                user_modes.add(user_mode)
            waiting += summary["waitingUser"]
            if testers_total(summary) or summary["waitingUser"]:
                user_shown_now.append(name)
        po_team_mode = po_team_preference(prefs, name)
        if po_team_due(cache, name, po_team_mode):
            if summary["po"] or summary["team"]:
                po_team_entries.append({**product, **summary})
            waiting += summary["waitingPoTeam"]
            if summary["po"] or summary["team"] or summary["waitingPoTeam"]:
                po_team_shown.append(name)
        if waiting:
            waiting_entries.append({**product, "waiting": waiting})
    if not (user_entries or po_team_entries or waiting_entries):
        return 0

    # Mark only the kinds and products that speak now; one with nothing to say keeps its date.
    previous = cache.get("lastShown")
    user_dates = dict(previous) if isinstance(previous, dict) else {}
    if isinstance(previous, str):
        # The older single date: keep it for every product that doesn't speak now.
        for product in products():
            user_dates[product["product"]] = previous
    for name in user_shown_now:
        user_dates[name] = today().isoformat()
    cache["lastShown"] = user_dates
    shown = cache.get("poTeamShown") if isinstance(cache.get("poTeamShown"), dict) else {}
    for name in po_team_shown:
        shown[name] = today().isoformat()
    cache["poTeamShown"] = shown
    write_cache(cache)

    messages = []
    context = ""
    if user_entries:
        total = sum(testers_total(e) for e in user_entries)
        per_product = "; ".join(f"{e['product']}: {testers_text(e)}" for e in user_entries)
        messages.append(f"{plural(total, 'open question')} for testers ({per_product}); "
                        "say \"zadaj mi pytania domenowe\" / \"ask me the domain questions\" to see them all, "
                        "the PO's and team's too")
        context += user_context(user_entries, "auto" if user_modes == {"auto"} else "ask")
    if po_team_entries:
        per_product = []
        for e in po_team_entries:
            since = f", oldest from {e['poTeamOldest']}" if e["poTeamOldest"] else ""
            per_product.append(f"{e['product']}: {e['po']} for the PO, {e['team']} for the team{since}")
        messages.append("questions for the PO and the team (" + "; ".join(per_product) + "); "
                        "Claude can prepare the list for refinement")
        context += po_team_context(po_team_entries)
    if waiting_entries:
        keys = sorted({key for e in waiting_entries for q in e["waiting"] for key in q.waits_for})
        count = sum(len(e["waiting"]) for e in waiting_entries)
        if len(keys) == 1:
            check = "Claude checks whether it has passed QA"
        else:
            check = "Claude checks whether they have passed QA"
        messages.append(f"{plural(count, 'question')} waiting for a ticket ({', '.join(keys)}); {check}")
        context += waiting_context(waiting_entries)
    print(json.dumps({
        "systemMessage": "❓ Domain knowledge: " + "; ".join(messages) + ".",
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context.rstrip()},
    }))
    return 0


def run_report():
    prefs = load_json(PREFS)
    domain = load_domain_module()
    tester = domain.tester_name()
    all_products = products()
    if not all_products:
        print("no product with a workDir in", ENV_DIR)
        return 0
    for product in all_products:
        name = product["product"]
        summary = question_summary(domain, product, tester)
        if summary is None:
            print(f"{name}: no domain knowledge yet ({product['domainFolder']})")
            continue
        waiting = len(summary["waitingUser"]) + len(summary["waitingPoTeam"])
        print(f"{name}: {summary['user']} yours, {summary['userOthers']} asked of other testers, "
              f"{summary['po']} for the PO, {summary['team']} for the team, {waiting} waiting for a ticket; "
              f"reminders: you {user_preference(prefs, name)}, PO and team {po_team_preference(prefs, name)}")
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
