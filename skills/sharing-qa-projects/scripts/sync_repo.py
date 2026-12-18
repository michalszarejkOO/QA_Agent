#!/usr/bin/env python3
"""Keeps the shared QA projects repo in sync on this machine: colleagues'
changes in, yours out (always after the user's yes), and who works on which
ticket. Settings and checkout come from project_repo.py (project-repo.json).

Usage:
  sync_repo.py hook                 Claude Code SessionStart hook: fetch, then by
                                    `pull` (auto / ask / notify / manual) pull or
                                    report colleagues' changes; colleagues' new
                                    projects; with pushWhen next-day, an offer to
                                    push yesterday's work. Prints hook JSON or nothing.
  sync_repo.py pull                 Pull now (fast-forward or rebase, never when a
                                    file you changed is also changed upstream).
  sync_repo.py claim TICKET [--folder F] [--take] [--push]
                                    Ticket start: pull, then mark the ticket as
                                    yours in <folder>/qa-evidence/<TICKET>/owner.
                                    Prints `not shared` (exit 0) when the ticket's
                                    project isn't in the shared repo, so any skill
                                    can call it. Exit 3 when someone else owns it (--take to
                                    take it over after the user's yes). --push
                                    pushes that one commit (after the user's yes).
  sync_repo.py check-push [--json]  Before a push: what you'd push, per ticket, and
                                    what colleagues changed in the same tickets,
                                    the project skill or project.json since.
  sync_repo.py push [FOLDER ...] [-m MSG] [--max-mb 5]
                                    After the user's yes: commit (size and secret
                                    gate), rebase onto colleagues' changes, push.
                                    Never forces; a conflict stops it with nothing lost.
                                    --keep-both (after the user's yes): on a conflict
                                    the colleague's version stays in the file and
                                    yours goes next to it as <file>-<you>.md.

A session start never fails or waits long because of this: any error or no
network means silence (fetch has an 8-second limit). Stdlib only, Python 3.9.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

_spec = importlib.util.spec_from_file_location("project_repo", Path(__file__).with_name("project_repo.py"))
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "qa-agent" / "project-repo.json"
HOOK_EVERY_S = 600  # at most one fetch per 10 minutes (sessions are often cleared and restarted)
TICKET_DIRS = ("qa-evidence", "api-runs")
TICKET = re.compile(r"^[A-Z][A-Z0-9]+-\d+")


def git(cwd, *args, timeout=60):
    return pr.git(cwd, *args, timeout=timeout)


def load_cache():
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def save_cache(c):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(c, indent=1))
    except OSError:
        pass


def today():
    return datetime.date.today().isoformat()


def topic(path):
    """What a repo path is about: (folder, label) — a ticket, the project skill, project.json or other."""
    parts = path.split("/")
    folder = parts[0]
    if len(parts) >= 3 and parts[1] in TICKET_DIRS and TICKET.match(parts[2]):
        return folder, TICKET.match(parts[2]).group(0)
    if len(parts) >= 2 and parts[1] == "skills":
        return folder, "project skill"
    if len(parts) == 2 and parts[1] == "project.json":
        return folder, "project.json"
    return folder, "other"


def incoming(checkout):
    """Colleagues' commits not pulled yet: {(folder, label): {authors}} and the paths."""
    out, paths = {}, set()
    r = git(checkout, "log", "HEAD..@{u}", "--format=@%an", "--name-only")
    author = None
    for line in r.stdout.splitlines():
        if line.startswith("@"):
            author = line[1:]
        elif line.strip():
            paths.add(line)
            out.setdefault(topic(line), set()).add(author)
    return out, paths


def local_changes(checkout):
    """Paths changed here and not pushed: uncommitted plus commits ahead of upstream."""
    paths = set()
    for line in git(checkout, "status", "--porcelain").stdout.splitlines():
        p = line[3:].split(" -> ")[-1].strip('"')
        paths.add(p)
    if git(checkout, "rev-parse", "@{u}").returncode == 0:
        paths |= {x for x in git(checkout, "diff", "--name-only", "@{u}...HEAD").stdout.splitlines() if x}
    return paths


def counts(checkout):
    c = git(checkout, "rev-list", "--left-right", "--count", "HEAD...@{u}").stdout.split()
    return (int(c[0]), int(c[1])) if len(c) == 2 else (0, 0)


def describe(topics):
    by_folder = {}
    for (folder, label), authors in sorted(topics.items()):
        who = ", ".join(sorted(a for a in authors if a))
        by_folder.setdefault(folder, []).append(f"{label} ({who})" if who else label)
    return "; ".join(f"{f}: {', '.join(items)}" for f, items in by_folder.items())


def do_pull(checkout):
    """Returns (ok, message). Never touches a file changed both here and upstream."""
    ahead, behind = counts(checkout)
    if behind == 0:
        return True, "up to date"
    topics, paths = incoming(checkout)
    dirty = {line[3:].split(" -> ")[-1].strip('"') for line in git(checkout, "status", "--porcelain").stdout.splitlines()}
    both = sorted(dirty & paths)
    if both:
        return False, ("not pulled: you have uncommitted changes in files a colleague also changed: "
                       + ", ".join(both[:10]))
    before = git(checkout, "rev-parse", "HEAD").stdout.strip()
    if ahead == 0:
        r = git(checkout, "merge", "--ff-only", "--quiet", "@{u}")
    else:
        r = git(checkout, "rebase", "--autostash", "--quiet", "@{u}")
        if r.returncode != 0:
            git(checkout, "rebase", "--abort")
            return False, ("not pulled: your unpushed commits conflict with a colleague's in: "
                           + describe(topics) + ". Nothing changed; resolve with the user (sync_repo.py check-push).")
    if r.returncode != 0:
        return False, f"not pulled: {r.stderr.strip()[:300]}"
    changed_pj = [p for p in paths if p.endswith("/project.json") and p.count("/") == 1]
    msg = f"pulled {behind} commit(s): {describe(topics)}"
    if changed_pj:
        msg += (f". project.json changed in {', '.join(sorted(p.split('/')[0] for p in changed_pj))} "
                f"(see `git -C {checkout} diff {before[:10]} HEAD -- '*/project.json'`)")
    return True, msg


def new_projects(s, cache, quiet_today=True):
    told = cache.setdefault("told", {})
    out = []
    for p in pr.list_projects(s):
        if p["configured"] or p["ignored"]:
            continue
        if quiet_today and told.get(p["folder"]) == today():
            continue
        told[p["folder"]] = today()
        who = f"{p['lastChangeBy']} " if p["lastChangeBy"] else ""
        if p["localWorkDir"]:
            out.append(f"{p['folder']} ({', '.join(filter(None, p['products']))}) is in the repo, added by "
                       f"{who or 'a colleague'}and also set up locally in {p['localWorkDir']}: joining means "
                       f"merging the two (sharing-qa-projects, \"Joining a project you already have\")")
        else:
            out.append(f"{who or 'A colleague '}added {p['folder']} ({', '.join(filter(None, p['products']))}): "
                       f"offer to set it up here (sharing-qa-projects, \"Joining a colleague's project\"), "
                       f"later, or never (project_repo.py set --ignore {p['folder']})")
    return out


def stale_work(checkout):
    """Unpushed work from before today (for pushWhen next-day)."""
    start = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()
    for p in local_changes(checkout):
        f = checkout / p
        try:
            if f.exists() and f.stat().st_mtime < start:
                return True
        except OSError:
            continue
    if git(checkout, "rev-parse", "@{u}").returncode == 0:
        for ts in git(checkout, "log", "@{u}..HEAD", "--format=%ct").stdout.split():
            if int(ts) < start:
                return True
    return False


def cmd_hook(_args):
    s = pr.load_settings()
    if not s or not s.get("remote") or not s.get("path"):
        return 0
    checkout = pr.checkout_path(s)
    if not (checkout / ".git").exists():
        print(json.dumps({"systemMessage": f"🔁 Shared QA projects repo: {checkout} is missing "
                                           f"(project_repo.py connect, or check-setup)."}))
        return 0
    cache = load_cache()
    if time.time() - cache.get("lastHook", 0) < HOOK_EVERY_S:
        return 0
    cache["lastHook"] = time.time()
    user, context = [], []
    mode = s.get("pull", "auto")
    fetched = False
    if mode != "manual" and git(checkout, "rev-parse", "@{u}").returncode == 0:
        try:
            fetched = git(checkout, "fetch", "--quiet", "origin", timeout=8).returncode == 0
        except subprocess.TimeoutExpired:
            fetched = False
    if fetched:
        _ahead, behind = counts(checkout)
        if behind:
            topics, _ = incoming(checkout)
            what = describe(topics)
            if mode == "auto":
                ok, msg = do_pull(checkout)
                user.append(("Colleagues' changes: " if ok else "") + msg)
                if ok and "project.json changed" in msg:
                    context.append("A colleague changed project facts in project.json. Run project_repo.py "
                                   "compare <folder> --local-workdir <checkout>/<folder>, update the "
                                   "project-fact fields of the local config/ files to the repo's values and "
                                   "tell the user each change (old -> new). Work settings stay as they are.")
                if not ok:
                    context.append("Pulling colleagues' changes stopped: " + msg + " Tell the user and offer to "
                                   "sort it out (sharing-qa-projects, \"Pulling and pushing\").")
            elif mode == "ask":
                user.append(f"Colleagues' changes waiting: {what}")
                context.append(f"The shared QA projects repo has {behind} new commit(s) from colleagues ({what}). "
                               "Ask the user whether to pull them now; on yes run sync_repo.py pull and show its line.")
            elif mode == "notify":
                user.append(f"Colleagues' changes waiting ({what}); say \"pull the QA projects\" to get them")
    news = new_projects(s, cache)
    if news:
        context += news
        user.append("New project in the shared repo: " + "; ".join(n.split(" (")[0].split()[-1] for n in news))
    if s.get("pushWhen") == "next-day" and cache.get("pushOffered") != today() and stale_work(checkout):
        cache["pushOffered"] = today()
        context.append("pushWhen is next-day and this machine has unpushed QA work from before today in the "
                       "shared repo. Run sync_repo.py check-push, show the user what would go out and any "
                       "overlap with colleagues, and ask whether to push; on yes run sync_repo.py push.")
    save_cache(cache)
    if not user and not context:
        return 0
    out = {}
    if user:
        out["systemMessage"] = "🔁 " + " | ".join(user)
    if context:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                     "additionalContext": "Shared QA projects repo (sharing-qa-projects): "
                                                          + "\n".join(context)}
    print(json.dumps(out))
    return 0


def require():
    s = pr.require_settings()
    return s, pr.checkout_path(s)


def cmd_pull(_args):
    s, checkout = require()
    if git(checkout, "rev-parse", "@{u}").returncode != 0:
        print("no upstream yet (project_repo.py publish-branch)")
        return 0
    if git(checkout, "fetch", "--quiet", "origin", timeout=30).returncode != 0:
        raise SystemExit("fetch failed (network or access); nothing changed")
    ok, msg = do_pull(checkout)
    print(msg)
    return 0 if ok else 4


def folder_for(s, ticket):
    prefix = ticket.split("-")[0].upper()
    hits = []
    for p in pr.list_projects(s):
        data = pr.read_project(pr.checkout_path(s), p["folder"])
        if any(prefix in [x.upper() for x in prod.get("ticketPrefixes", [])] for prod in data.get("products", [])):
            hits.append(p["folder"])
    if len(hits) > 1:
        raise SystemExit(f"can't tell which project folder {ticket} belongs to ({', '.join(hits)}); pass --folder")
    return hits[0] if hits else None


def read_owner(text):
    d = {}
    for line in (text or "").splitlines():
        k, _, v = line.partition(":")
        d[k.strip()] = v.strip()
    return d


def cmd_claim(args):
    s = pr.load_settings()
    ticket = args.ticket.upper()
    if not s or not s.get("remote"):
        print(f"not shared: no shared QA projects repo on this machine; nothing to do for {ticket}")
        return 0
    checkout = pr.checkout_path(s)
    folder = args.folder or folder_for(s, ticket)
    if not folder:
        print(f"not shared: {ticket}'s project isn't in the shared QA projects repo; nothing to do")
        return 0
    has_up = git(checkout, "rev-parse", "@{u}").returncode == 0
    if has_up and git(checkout, "fetch", "--quiet", "origin", timeout=30).returncode == 0:
        ok, msg = do_pull(checkout)
        print(msg)
    rel = f"{folder}/qa-evidence/{ticket}/owner"
    me = git(checkout, "config", "user.name").stdout.strip() or os.environ.get("USER", "unknown")
    current = read_owner((checkout / rel).read_text() if (checkout / rel).exists() else "")
    if has_up:
        up = git(checkout, "show", f"@{{u}}:{rel}")
        if up.returncode == 0:
            current = read_owner(up.stdout)
    if current.get("name") == me:
        print(f"yours: {ticket} (since {current.get('since')})")
        return 0
    if current.get("name") and not args.take:
        print(f"owned: {ticket} by {current['name']} since {current.get('since')}")
        return 3
    (checkout / rel).parent.mkdir(parents=True, exist_ok=True)
    (checkout / rel).write_text(f"name: {me}\nsince: {today()}\n"
                                + (f"took-over-from: {current['name']}\n" if current.get("name") else ""))
    git(checkout, "add", "-f", "--", rel)
    r = git(checkout, "commit", "--quiet", "-m", f"{ticket}: {me} works on it", "--", rel)
    if r.returncode != 0:
        raise SystemExit(f"commit failed: {r.stderr.strip()}")
    print(f"claimed: {ticket} for {me} in {rel} (committed)")
    if args.push:
        ahead, _ = counts(checkout) if has_up else (1, 0)
        if ahead > 1:
            print(f"not pushed: {ahead - 1} other unpushed commit(s) would go along; push them with "
                  f"sync_repo.py push after the user's yes")
            return 0
        r = git(checkout, "push", "--quiet", "origin", s["branch"], timeout=120) if has_up else \
            git(checkout, "push", "--quiet", "--set-upstream", "origin", s["branch"], timeout=120)
        if r.returncode != 0:
            raise SystemExit(f"push failed: {r.stderr.strip()}\nhint: {pr.PUSH_HINT[pr.host_kind(s['remote'])]}")
        print("pushed: the claim")
    return 0


def owner_of(checkout, folder, ticket):
    rel = f"{folder}/qa-evidence/{ticket}/owner"
    up = git(checkout, "show", f"@{{u}}:{rel}")
    if up.returncode == 0:
        return read_owner(up.stdout).get("name")
    p = checkout / rel
    return read_owner(p.read_text()).get("name") if p.exists() else None


def cmd_check_push(args):
    s, checkout = require()
    has_up = git(checkout, "rev-parse", "@{u}").returncode == 0
    if has_up:
        git(checkout, "fetch", "--quiet", "origin", timeout=30)
    mine = {}
    for p in local_changes(checkout):
        mine.setdefault(topic(p), []).append(p)
    theirs, _ = incoming(checkout) if has_up else ({}, set())
    me = git(checkout, "config", "user.name").stdout.strip()
    report = {"push": [], "overlap": [], "owners": [], "behind": counts(checkout)[1] if has_up else 0}
    for (folder, label), paths in sorted(mine.items()):
        report["push"].append({"folder": folder, "topic": label, "files": len(paths), "examples": sorted(paths)[:3]})
        if (folder, label) in theirs:
            report["overlap"].append({"folder": folder, "topic": label, "by": sorted(theirs[(folder, label)])})
        if TICKET.match(label):
            owner = owner_of(checkout, folder, label)
            if owner and owner != me:
                report["owners"].append({"folder": folder, "ticket": label, "owner": owner})
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    if not report["push"]:
        print("nothing to push")
        return 0
    print("would push:")
    for x in report["push"]:
        print(f"  {x['folder']}: {x['topic']} — {x['files']} file(s), e.g. {', '.join(x['examples'])}")
    if report["behind"]:
        print(f"colleagues' commits not pulled yet: {report['behind']} (push rebases onto them)")
    for x in report["overlap"]:
        print(f"OVERLAP: {x['folder']}: {x['topic']} also changed by {', '.join(x['by'])} — show the user before pushing")
    for x in report["owners"]:
        print(f"OWNER: {x['folder']}: {x['ticket']} belongs to {x['owner']}")
    return 0


def cmd_push(args):
    s, checkout = require()
    folders = args.folders or [p["folder"] for p in pr.list_projects(s)]
    changed = sorted({topic(p)[1] for p in local_changes(checkout) if p.split("/")[0] in folders} - {"other"})
    msg = args.message or ("QA: " + ", ".join(changed[:8]) if changed else "QA notes")
    pr.commit_gated(checkout, folders, msg, args.max_mb)
    has_up = git(checkout, "rev-parse", "@{u}").returncode == 0
    if has_up:
        if git(checkout, "fetch", "--quiet", "origin", timeout=30).returncode != 0:
            raise SystemExit("fetch failed (network or access); committed locally, not pushed")
        ahead, behind = counts(checkout)
        if behind:
            r = git(checkout, "rebase", "--autostash", "--quiet", "@{u}")
            while r.returncode != 0:
                files = git(checkout, "diff", "--name-only", "--diff-filter=U").stdout.split()
                if not args.keep_both or not files:
                    git(checkout, "rebase", "--abort")
                    raise SystemExit("not pushed: a colleague changed the same lines in: " + ", ".join(files[:10])
                                     + ". Your commit is kept locally; show both versions to the user, then "
                                       "edit and push again, or push with --keep-both.")
                me = re.sub(r"[^A-Za-z0-9]+", "-", git(checkout, "config", "user.name").stdout.strip()).strip("-")
                for f in files:
                    # In a rebase, stage 2 is the colleague's (upstream) side, stage 3 is yours.
                    theirs = git(checkout, "show", f":2:{f}")
                    mine = git(checkout, "show", f":3:{f}")
                    path = Path(f)
                    mine_path = path.with_name(f"{path.stem}-{me or 'mine'}{path.suffix}")
                    (checkout / f).write_text(theirs.stdout)
                    (checkout / mine_path).write_text(mine.stdout)
                    git(checkout, "add", "-f", "--", f, str(mine_path))
                    print(f"kept both: {f} (colleague's) and {mine_path} (yours)")
                r = subprocess.run(["git", "-C", str(checkout), "rebase", "--continue"], capture_output=True,
                                   text=True, env=dict(os.environ, GIT_EDITOR="true"))
        if counts(checkout)[0] == 0:
            print("nothing to push")
            return 0
        r = git(checkout, "push", "--quiet", "origin", s["branch"], timeout=120)
    else:
        r = git(checkout, "push", "--quiet", "--set-upstream", "origin", s["branch"], timeout=120)
    if r.returncode != 0:
        raise SystemExit(f"push failed: {r.stderr.strip()}\nhint: {pr.PUSH_HINT[pr.host_kind(s['remote'])]}")
    c = load_cache()
    c["lastPush"] = today()
    save_cache(c)
    print(f"pushed: {msg}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    sub.add_parser("pull")
    c = sub.add_parser("claim")
    c.add_argument("ticket")
    c.add_argument("--folder")
    c.add_argument("--take", action="store_true")
    c.add_argument("--push", action="store_true")
    k = sub.add_parser("check-push")
    k.add_argument("--json", action="store_true")
    p = sub.add_parser("push")
    p.add_argument("folders", nargs="*")
    p.add_argument("-m", "--message")
    p.add_argument("--max-mb", type=float, default=5)
    p.add_argument("--keep-both", action="store_true")
    args = ap.parse_args()
    if args.cmd == "hook":
        try:
            return cmd_hook(args)
        except Exception:  # a session start must never fail because of this
            return 0
    return {"pull": cmd_pull, "claim": cmd_claim, "check-push": cmd_check_push, "push": cmd_push}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
