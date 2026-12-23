#!/usr/bin/env python3
"""Checks whether this machine's QA_Agent setup matches the repo. Never changes anything.

Usage:
  check_setup.py          quick check (start of every test run, git hooks)
  check_setup.py --full   full report (end of setup.sh, the checking-qa-agent skill)

Quick mode prints nothing and exits 0 when everything matches. Otherwise it
prints one warning block (what's out of date, and what to run) and exits 1. It
checks only what makes runs misbehave: unlinked skills, pending migrations,
product configs without workDir, Playwright not on its wrapper.

Full mode prints one line per check, FAIL / WARN / OK / INFO, each problem with
the command that fixes it, and exits 1 if anything FAILed. A fix points to
"update QA_Agent" only while the migration that solves it is pending; once it
is applied, the fix names the command or the configure-project step instead. On top of the quick
checks it covers the agent link, dangling skill links, git hooks, the config
validator, every product's paths, the docs it points at (knownCaveatsFile,
envRefreshProcedure), project skill, testing-knowledge/ and domain notes
left in the project skill, REPLACE_ME values, logins and passwords left in a
config, `passwordEnv` / `emailEnv` / `usernameEnv` names not set in the product's .env.project.<product>,
an old <workDir>/.env.local left from before migration 033 (or still holding names the new file lacks),
personal tokens and names that look personal in a project file, the project file or config/ not
gitignored inside a git repo,
where each product's project secrets come from (secrets.source) and setup.md names not set on this machine,
your own API tokens the settings call for (JIRA_<SITE>_EMAIL / _API_TOKEN with assignTicket api, the team
knowledge repo's host token), by name only,
playwright-video and maestro, and the tools runs need (git, python, node, ffmpeg,
agent-device, Xcode/adb, the agent-device iOS signing vars, the 1Password CLI when a product publishes to 1Password or keeps its secrets there), the Postman API key
reference for postman-sync when a product uses Postman, and the
auto-compact window against the recommended 350k, and each product linked to a
team knowledge repo (clone present and on the team branch, base recorded,
files waiting to come in or go out as of the last fetch, the hook, products
in the repo's products.json not linked here), and product names from this
machine's configs left in the QA_Agent repo (product_terms.py). Whether each Jira site is reachable through an
Atlassian MCP server can only be checked from inside Claude; the
checking-qa-agent skill does that part, and also compares .env.project.<product> with the
product's 1Password item live (project_secrets.py status), which this script
doesn't, so a setup.sh run never opens a 1Password prompt.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
ENV_DIR = CLAUDE_DIR / "environments"
META = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json", "qa-agent-migrations.json",
        "qa-agent-updates.json", "qa-agent-preferences.json", "project-repo.json"}
SCRIPTS = REPO / "skills" / "updating-qa-agent" / "scripts"
WRAPPER = CLAUDE_DIR / "skills" / "testing-apps" / "scripts" / "playwright-mcp.sh"
SECRETS_SCRIPTS = REPO / "skills" / "configure-project" / "scripts"
sys.path.insert(0, str(SECRETS_SCRIPTS))
import env_secrets  # noqa: E402
import jira_assign  # noqa: E402  (secret names for assignTicket api)
env_secrets.NOTE_OLD_FILE = False   # the report says it once, as a WARN line
sys.path.insert(0, str(SCRIPTS))
import product_terms  # noqa: E402


def product_files():
    if not ENV_DIR.is_dir():
        return []
    return [p for p in sorted(ENV_DIR.glob("*.json")) if p.name not in META]


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def run(*cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True)


def unlinked_skills():
    return [
        d.name for d in sorted((REPO / "skills").iterdir())
        if d.is_dir() and not (CLAUDE_DIR / "skills" / d.name).exists()
    ]


def pending_migrations():
    return run(sys.executable, "-I", SCRIPTS / "migrations.py", "pending").stdout.split()


_PENDING_NUMBERS = None


def migration_pending(number):
    """True when migration NNN hasn't been applied on this machine yet."""
    global _PENDING_NUMBERS
    if _PENDING_NUMBERS is None:
        _PENDING_NUMBERS = {name[:3] for name in pending_migrations()}
    return number in _PENDING_NUMBERS


def migration_steps(number):
    """The file of migration NNN, for a fix that runs its steps again by hand."""
    found = sorted((SCRIPTS.parent / "migrations").glob(f"{number}-*.md"))
    return found[0] if found else SCRIPTS.parent / "migrations"


def via_migration(number, what, otherwise):
    """The fix for a problem a migration solves: the update while it is pending, otherwise the direct way.

    Once a migration is applied, "update QA_Agent" finds nothing to do, so
    the fix names the command or the step that does the work instead.
    """
    if migration_pending(number):
        return f"in Claude: \"update QA_Agent\" (migration {number} {what})"
    return otherwise


COMPANION_FIELDS = ("knownCaveatsFile", "publish.envRefreshProcedure", "confluence.envRefreshProcedure")


def collection_environments(api):
    """Environment names from <repo>/<collectionPath>/environments/, or an empty
    set when there's no such folder (e.g. an Insomnia export keeps them inside)."""
    if not api.get("repo") or not api.get("collectionPath"):
        return set()
    folder = Path(api["repo"]).expanduser() / api["collectionPath"] / "environments"
    if not folder.is_dir():
        return set()
    names = set()
    for f in folder.iterdir():
        for suffix in (".postman_environment.json", ".bru", ".yml", ".yaml", ".json"):
            if f.is_file() and f.name.endswith(suffix):
                names.add(f.name[: -len(suffix)])
                break
    return names


def companion_files(path, data):
    """(field, filename, where) for each doc the product config points at.

    where is "config" when the file sits next to the real config file
    (<workDir>/config/), "environments" when only the old place has it, and
    None when neither does.
    """
    api = data.get("api") or {}
    found = []
    for field in COMPANION_FIELDS:
        value = api
        for key in field.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if not isinstance(value, str) or not value:
            continue
        if (path.resolve().parent / value).is_file():
            where = "config"
        elif (ENV_DIR / value).is_file():
            where = "environments"
        else:
            where = None
        found.append((f"api.{field}", value, where))
    return found


def playwright_on_wrapper():
    reg = run(sys.executable, "-I", REPO / "skills/testing-apps/scripts/register_playwright_mcp.py", "--check")
    return reg.returncode == 0


def run_check_updates(*args):
    script = Path(__file__).with_name("check_updates.py")
    if not script.exists():
        return ""
    try:
        out = subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        return ""
    return out.stdout.strip()


def remote_updates():
    """One line when the last fetch saw QA_Agent changes not pulled yet (check_updates.py; no fetch)."""
    return run_check_updates() or None


def update_settings():
    try:
        return json.loads(run_check_updates("--settings"))
    except ValueError:
        return {"checkDays": ["mon"]}


def update_hook_registered():
    script = Path(__file__).with_name("register_update_hook.py")
    out = subprocess.run([sys.executable, "-I", str(script), "--check"], capture_output=True, text=True)
    return out.returncode == 0


def quick():
    problems = []
    unlinked = unlinked_skills()
    if unlinked:
        problems.append(f"skills not linked into {CLAUDE_DIR / 'skills'}: {', '.join(unlinked)}")
    products = product_files()
    if products:
        pending = pending_migrations()
        if pending:
            problems.append(f"pending migrations: {', '.join(pending)}")
        no_workdir = [p.name for p in products if "workDir" not in (load(p) or {})]
        if no_workdir:
            problems.append(
                f"product configs without workDir (output would land in the current folder): {', '.join(no_workdir)}"
            )
    if not playwright_on_wrapper():
        problems.append("Playwright MCP doesn't start through playwright-mcp.sh (its files would land in the current folder)")
    if not problems:
        return 0
    print("QA_Agent setup is out of date:")
    for p in problems:
        print(f"  - {p}")
    print(f"Fix: run {REPO / 'setup.sh'}, then tell Claude \"update QA_Agent\" (or \"aktualizuj skille\").")
    return 1


# ---------------------------------------------------------------- full report

class Report:
    def __init__(self):
        self.lines = []

    def add(self, level, text, fix=None):
        self.lines.append((level, text, fix))

    def print(self):
        order = {"FAIL": 0, "WARN": 1, "INFO": 2, "OK": 3}
        fails = sum(1 for l, _, _ in self.lines if l == "FAIL")
        warns = sum(1 for l, _, _ in self.lines if l == "WARN")
        print(f"QA_Agent check: {fails} problem(s), {warns} warning(s)\n")
        for level, text, fix in sorted(self.lines, key=lambda l: order[l[0]]):
            print(f"{level:<5} {text}")
            if fix:
                print(f"      fix: {fix}")
        return 1 if fails else 0


def mcp_servers():
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    path = Path(config_dir) / ".claude.json" if config_dir else Path.home() / ".claude.json"
    data = load(path) or {}
    return data.get("mcpServers", {})


def find_values(obj, needle, prefix=""):
    """Dotted paths whose string value is `needle` (lists count as one)."""
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            hits += find_values(v, needle, f"{prefix}.{k}" if prefix else k)
    elif isinstance(obj, list):
        if any(v == needle for v in obj):
            hits.append(prefix)
        for v in obj:
            if isinstance(v, (dict, list)):
                hits += find_values(v, needle, prefix)
    elif obj == needle:
        hits.append(prefix)
    return hits


def check_links(r):
    unlinked = unlinked_skills()
    if unlinked:
        r.add("FAIL", f"skills not linked: {', '.join(unlinked)}", f"{REPO / 'setup.sh'}")
    skills_dir = CLAUDE_DIR / "skills"
    other_repo, dangling = [], []
    for link in sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []:
        if not link.is_symlink():
            continue
        target = Path(os.readlink(link))
        if not link.exists():
            dangling.append(f"{link.name} -> {target}")
        elif (REPO / "skills" / link.name).is_dir() and target.resolve() != (REPO / "skills" / link.name).resolve():
            other_repo.append(f"{link.name} -> {target}")
    if dangling:
        r.add("WARN", f"skill links pointing at nothing: {'; '.join(dangling)}",
              "remove the ones you don't need (rm <link>), or check out the branch that has them")
    if other_repo:
        r.add("WARN", f"skills linked to another QA_Agent clone: {'; '.join(other_repo)}",
              f"run {REPO / 'setup.sh'} from the clone you want to use")
    agents = sorted(a.stem for a in (REPO / "agents").glob("*.md"))
    unlinked_agents = [a for a in agents if not (CLAUDE_DIR / "agents" / f"{a}.md").exists()]
    if unlinked_agents:
        r.add("FAIL", f"agents not linked: {', '.join(unlinked_agents)}", f"{REPO / 'setup.sh'}")
    if not unlinked and not dangling and not other_repo and not unlinked_agents:
        r.add("OK", f"skills and agents ({', '.join(agents)}) linked to {REPO}")


def check_repo(r):
    branch = run("git", "-C", REPO, "branch", "--show-current").stdout.strip()
    dirty = run("git", "-C", REPO, "status", "--porcelain").stdout.strip()
    r.add("INFO", f"QA_Agent repo on branch '{branch or '?'}'"
          + (f", {len(dirty.splitlines())} uncommitted change(s)" if dirty else ", clean"))
    hooks = run("git", "-C", REPO, "config", "--get", "core.hooksPath").stdout.strip()
    if hooks == ".githooks":
        r.add("OK", "git hooks enabled (pulls and branch switches re-run setup.sh)")
    elif hooks:
        r.add("WARN", f"core.hooksPath is '{hooks}', so QA_Agent's hooks don't run",
              "call .githooks/qa-agent-sync from your own post-merge and post-checkout hooks")
    else:
        r.add("WARN", "git hooks not enabled: pulls won't re-run setup.sh or say when an update is needed",
              f"{REPO / 'setup.sh'}")


def handoff_check(r):
    folder = REPO / "skills/session-handoff/scripts"
    out = subprocess.run([sys.executable, "-I", str(folder / "context_hook.py"), "--settings"],
                         capture_output=True, text=True)
    try:
        conf = json.loads(out.stdout)
    except ValueError:
        conf = {"mode": "ask", "thresholdTokens": 250000}
    if not (ENV_DIR / "handoff.json").exists():
        r.add("INFO", "no handoff.json: the context hook offers a handoff past 250k tokens (mode ask)")
    else:
        r.add("INFO", f"session handoff: mode {conf['mode']}, from {conf['thresholdTokens'] // 1000}k tokens")
    chosen = (load(ENV_DIR / "handoff.json") or {}).get("statusLine")
    if chosen == "qa-agent":
        line = subprocess.run([sys.executable, "-I", str(folder / "register_statusline.py"), "--check"],
                              capture_output=True, text=True)
        if line.returncode == 0:
            r.add("OK", "context status line set (ctx turns yellow at the handoff threshold, red 20k later)")
        else:
            r.add("WARN", "QA_Agent status line chosen but not set: you won't see when the context grows large",
                  f"python3 -I {folder / 'register_statusline.py'} (or run setup.sh)")
    if conf["mode"] == "never":
        return
    reg = subprocess.run([sys.executable, "-I", str(folder / "register_handoff_hook.py"), "--check"],
                         capture_output=True, text=True)
    if reg.returncode == 0:
        r.add("OK", "session-handoff context check runs on every prompt (UserPromptSubmit hook)")
    else:
        r.add("WARN", "session-handoff hook not registered: no hint when a conversation grows large",
              f"python3 -I {folder / 'register_handoff_hook.py'} (or run setup.sh)")


def domain_questions_check(r):
    """The domain-questions reminder: registered, and how many questions wait (questions_hook.py)."""
    folder = REPO / "skills/building-domain-knowledge/scripts"
    report = subprocess.run([sys.executable, "-I", str(folder / "questions_hook.py")],
                            capture_output=True, text=True)
    for line in report.stdout.strip().splitlines():
        if "no domain knowledge yet" not in line and "no product" not in line:
            r.add("INFO", f"domain questions: {line}",
                  "say \"zadaj mi pytania domenowe\" / \"ask me the domain questions\" to answer them")
    reg = subprocess.run([sys.executable, "-I", str(folder / "register_questions_hook.py"), "--check"],
                         capture_output=True, text=True)
    if reg.returncode == 0:
        r.add("OK", "domain-questions reminder runs when Claude starts (SessionStart hook)")
    else:
        r.add("WARN", "domain-questions hook not registered: no reminder of open questions for you",
              f"python3 -I {folder / 'register_questions_hook.py'} (or run setup.sh)")


def secrets_file_check(r, path, label):
    """A secrets file, if it exists, is readable only by its owner (it holds passwords and tokens)."""
    if not path.is_file():
        return
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        r.add("WARN", f"{label}: {path} can be read by other users of this Mac (mode {oct(mode)[2:]})",
              f"chmod 600 {path}")


def user_secrets_check(r):
    """The user's own secrets file (tokens used in every project)."""
    path = ENV_DIR / ".env.local"
    if not path.is_file():
        r.add("INFO", f"no user secrets file yet ({path}): your own tokens (Bitbucket, GitLab, Figma) have no place",
              f"python3 -I {REPO / 'skills/configure-project/scripts/env_secrets.py'} init (or run setup.sh)")
        return
    secrets_file_check(r, path, "user secrets")


def project_file_check(r, product, work_dir):
    """The product's .env.project.<product>: private, no old .env.local in its place, no personal tokens."""
    try:
        path = env_secrets.project_file(work_dir)
    except env_secrets.ProductNotFound as error:
        r.add("WARN", f"{product}: {error}", "set 'product' in the product config")
        return
    secrets_file_check(r, path, f"{product}: project secrets")
    old = env_secrets.old_project_file(work_dir)
    rename = SCRIPTS / "project_secrets_file.py"
    if old.is_file() and not path.exists():
        r.add("WARN", f"{product}: {old} is the old name of the project secrets file and isn't read any more "
                      f"(now {path.name})",
              via_migration("033", "checks it is QA_Agent's file, renames it and moves personal tokens to your "
                                   "own file after your yes",
                            f"python3 -I {rename} scan, then after your yes: python3 -I {rename} apply --workdir "
                            f"{work_dir} --rename (or --only-known / --app-file, as the scan says)")
              + f"; if it is the app's own .env.local: python3 -I {SECRETS_SCRIPTS / 'env_secrets.py'} init "
                f"--workdir {work_dir}")
    elif old.is_file():
        left_behind = env_secrets.old_names_left_behind(work_dir, old, path)
        if left_behind:
            r.add("WARN", f"{product}: the old {old.name} still holds names {path.name} lacks, so runs and "
                          f"pushes don't see them: {', '.join(left_behind)}",
                  via_migration("033", "merges them after your yes",
                                f"after your yes: python3 -I {rename} apply --workdir {work_dir} --rename "
                                "(--dry-run first; or --only-known when the app uses that file too)"))
    values = env_secrets.parse(path)
    personal = env_secrets.personal_names(values, work_dir)
    if personal:
        listed = ", ".join(f"{name} ({why})" for name, why in sorted(personal.items()))
        r.add("WARN", f"{product}: personal names in {path.name}, so a push to 1Password stops: {listed}",
              f"python3 -I {SECRETS_SCRIPTS / 'env_secrets.py'} move-to-user {' '.join(sorted(personal))} "
              f"--workdir {work_dir}")
    looking = {name: env_secrets.looks_personal(name, work_dir) for name in values if name not in personal}
    looking = {name: why for name, why in looking.items() if why}
    if looking:
        listed = ", ".join(f"{name} ({why})" for name, why in sorted(looking.items()))
        r.add("WARN", f"{product}: names in {path.name} that look like a person's own token or e-mail, so a push "
                      f"to 1Password stops until you decide: {listed}",
              "yours: python3 -I " + f"{SECRETS_SCRIPTS / 'env_secrets.py'} move-to-user {' '.join(sorted(looking))} "
              f"--workdir {work_dir}; the project's: give each a row with level project in testing-knowledge/setup.md")
    gitignore_check(r, product, work_dir, path)


def gitignore_check(r, product, work_dir, path):
    """Inside a git repo, the project secrets file and config/ are ignored (never committed)."""
    folder = Path(work_dir).expanduser()
    if not folder.is_dir():
        return
    top = run("git", "-C", str(folder), "rev-parse", "--show-toplevel")
    if top.returncode != 0 or not top.stdout.strip():
        return
    root = Path(top.stdout.strip()).resolve()
    for target, pattern in ((path, ".env.project.*"), (folder / "config", "config/")):
        if not target.exists():
            continue
        ignored = run("git", "-C", str(folder), "check-ignore", "-q", str(target))
        if ignored.returncode == 0:
            continue
        try:
            relative = folder.resolve().relative_to(root).as_posix()
        except ValueError:
            relative = ""
        line = f"/{relative}/{pattern}" if relative and relative != "." else f"/{pattern}"
        r.add("WARN", f"{product}: {target} is inside the git repo {root} and not ignored, so it can be committed",
              f"add the line {line} to {root / '.gitignore'} (then: git -C {root} check-ignore -q {target})")


TOPIC_MAX_LINES = 300
TOPIC_CONTENTS_FROM = 100


def topic_size_check(r, product, folder):
    """Testing-knowledge topic files small enough to be read whole (testing-knowledge.md, "Size")."""
    if not folder.is_dir():
        return
    for path in sorted(folder.rglob("*.md")):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        head = "\n".join(lines[:5])
        if "Search, don't read whole" in head:
            continue
        name = path.relative_to(folder)
        if len(lines) > TOPIC_MAX_LINES:
            r.add("INFO", f"{product}: testing-knowledge/{name} has {len(lines)} lines "
                          f"(over {TOPIC_MAX_LINES}, may not be read whole)",
                  "split it by sub-topic, see configure-project references/testing-knowledge.md, \"Size\"")
        sections = [line for line in lines if line.startswith("## ")]
        has_contents = any(line.strip().lower().startswith(("contents", "## contents", "- [")) for line in lines[:15])
        if len(lines) > TOPIC_CONTENTS_FROM and len(sections) > 1 and not has_contents:
            r.add("INFO", f"{product}: testing-knowledge/{name} has {len(lines)} lines and no contents list at the top",
                  "add one line per ## section under the Read when: line")


def domain_sources_check(r, products):
    """Per working directory with Jira: the domainKnowledge block that says which tickets count."""
    with_jira = {}
    with_block = set()
    for path in products:
        data = load(path) or {}
        work_dir = data.get("workDir")
        if not work_dir:
            continue
        if isinstance(data.get("jira"), dict):
            with_jira.setdefault(work_dir, data.get("product") or path.stem)
        if isinstance(data.get("domainKnowledge"), dict):
            with_block.add(work_dir)
    for work_dir, product in sorted(with_jira.items()):
        if work_dir not in with_block:
            r.add("WARN", f"{product}: has Jira but no domainKnowledge block, so it isn't set which tickets "
                          "the domain knowledge may learn from (default: only tickets that passed QA, by "
                          "statuses nobody named yet)",
                  via_migration("029", "asks it", "in Claude: configure-project references/product-config.md "
                                                  f"step 3b for {product} (asks which tickets count)"))


def knowledge_check(r, products):
    """Per working directory: testing-knowledge/ exists, and domain notes aren't left in the project skill."""
    domain_sources_check(r, products)
    seen = set()
    for path in products:
        data = load(path) or {}
        work_dir = data.get("workDir")
        if not work_dir or work_dir in seen:
            continue
        seen.add(work_dir)
        product = data.get("product") or path.stem
        folder = Path(work_dir).expanduser()
        project_file_check(r, product, work_dir)
        if folder.is_dir() and not (folder / "testing-knowledge" / "README.md").exists():
            r.add("INFO", f"{product}: no testing knowledge yet ({folder / 'testing-knowledge'}): "
                  "how to test it still lives in the project skill or nowhere",
                  via_migration("022", "builds it from the project skill",
                                f"in Claude: configure-project references/product-config.md step 7 for {product} "
                                "(builds the testing knowledge skeleton), or follow the steps of "
                                f"{migration_steps('022')} for it"))
        topic_size_check(r, product, folder / "testing-knowledge")
        skill = data.get("projectSkill")
        if not skill:
            continue
        old = Path(skill).expanduser() / "references" / "domain-knowledge"
        if old.is_dir():
            r.add("WARN", f"{product}: domain notes are still in the project skill ({old}), "
                  f"so runs don't find them in {folder / 'domain-knowledge'}",
                  via_migration("022", "moves them", f"in Claude: follow the domain notes step of "
                                                       f"{migration_steps('022')} for {product} (moves them)"))


def password_fields(node, key_name, prefix=""):
    """(dotted path, value) of every key called key_name in a config."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key == key_name:
                found.append((path, value))
            elif isinstance(value, (dict, list)):
                found += password_fields(value, key_name, path)
    elif isinstance(node, list):
        for value in node:
            found += password_fields(value, key_name, prefix)
    return found


LOGIN_ENV_KEYS = ("passwordEnv", "emailEnv", "usernameEnv")


def plaintext_login_fields(node, prefix="", block=""):
    """Dotted paths of login values written in a config.

    A "password" key anywhere; "email" and "username" in a login or basicAuth
    block (the same rule as the validator and config_passwords.py).
    """
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key == "password":
                found.append(path)
            elif key in ("email", "username") and block in ("login", "basicAuth") and isinstance(value, str):
                found.append(path)
            elif isinstance(value, (dict, list)):
                found += plaintext_login_fields(value, path, key)
    elif isinstance(node, list):
        for value in node:
            found += plaintext_login_fields(value, prefix, block)
    return found


def describe_source(block):
    """One phrase on where a product's project secrets come from."""
    if not isinstance(block, dict) or "source" not in block:
        return None
    source = block.get("source")
    if source == "1password":
        one_password = block.get("onePassword") or {}
        return (f"from the 1Password item '{one_password.get('item')}' in vault '{one_password.get('vault')}' "
                "(project_secrets.py pull)")
    if source == "manual":
        return "handed over by a person (testing-knowledge/setup.md says who)"
    if source == "none":
        return "none (the product has no secrets)"
    return f"unknown source {source!r}"


def after_filling_in(block):
    """What happens after the user filled in the secrets file, by where the product's secrets come from."""
    source = block.get("source") if isinstance(block, dict) else None
    if source == "1password":
        return ", then updates 1Password"
    if source == "manual":
        return "; they stay on this machine, a person hands them over (setup.md says who)"
    if source == "none":
        return "; they stay on this machine, secrets.source is none"
    return "; they stay on this machine, secrets.source isn't set"


def is_missing(name, work_dir):
    """True when neither secrets file holds a value for the name (only the user file without a product name)."""
    try:
        return env_secrets.where(name, work_dir) == "missing"
    except env_secrets.ProductNotFound:
        return env_secrets.where(name) == "missing"


def project_file_shown(work_dir):
    """The project secrets file's path for a message, or its pattern when the product has no name."""
    try:
        return str(env_secrets.project_file(work_dir))
    except env_secrets.ProductNotFound:
        return f"{Path(work_dir).expanduser()}/.env.project.<product>"


def secrets_check(r, products):
    """Per product: no login in a config, every login variable set, where secrets come from, setup.md names set."""
    by_workdir = {}
    for path in products:
        data = load(path) or {}
        work_dir = data.get("workDir")
        if not work_dir:
            continue
        by_workdir.setdefault(work_dir, []).append((path, data))
        plaintext = plaintext_login_fields(data)
        if plaintext:
            r.add("WARN", f"{path.name}: a login or password is written in the config ({', '.join(plaintext)}); "
                  "it can't be shared and sits in two places",
                  via_migration("023", "moves it to <workDir>/.env.project.<product>",
                                f"python3 -I {SCRIPTS / 'config_passwords.py'} scan, then in Claude: follow step 4 "
                                f"of {migration_steps('023')} (names asked, apply --confirmed after your yes)"))
        missing = []
        for env_key in LOGIN_ENV_KEYS:
            for field, name in password_fields(data, env_key):
                if isinstance(name, str) and is_missing(name, work_dir):
                    missing.append(f"{name} ({field})")
        if missing:
            r.add("WARN", f"{path.name}: runs can't sign in, not set on this machine: {', '.join(missing)}",
                  "in Claude: \"uzupełnij sekrety\" / \"fill in the secrets\" (after your yes adds the names to "
                  f"{project_file_shown(work_dir)}, opens it for the values{after_filling_in(data.get('secrets'))}); "
                  "where to get each: testing-knowledge/setup.md")
    for work_dir, entries in by_workdir.items():
        product = entries[0][1].get("product") or entries[0][0].stem
        source = describe_source(entries[0][1].get("secrets"))
        if source is None:
            r.add("INFO", f"{product}: where project secrets come from isn't set (secrets.source)",
                  via_migration("023", "asks", f"in Claude: configure-project references/product-config.md step "
                                               f"7b for {product} (asks, then project_secrets.py configure)"))
        else:
            r.add("INFO", f"{product}: project secrets {source}")
        rows = env_secrets.setup_rows(work_dir) or []
        unset = [name for name, _level in rows if is_missing(name, work_dir)]
        if unset:
            names = ", ".join(unset)
            fill_in = ("in Claude: \"uzupełnij sekrety\" / \"fill in the secrets\" (adds the names after your yes "
                       "and opens the secrets file for the values)")
            fix = f"{fill_in}; where to get each: testing-knowledge/setup.md"
            if (entries[0][1].get("secrets") or {}).get("source") == "1password":
                fix = (f"python3 -I {SECRETS_SCRIPTS / 'project_secrets.py'} pull --workdir {work_dir} "
                       f"(1Password asks for approval); what 1Password lacks: {fill_in}")
            r.add("INFO", f"{product}: listed in setup.md but not set on this machine: {names}", fix)


SHARING = REPO / "skills" / "sharing-qa-projects" / "scripts"
sys.path.insert(0, str(SHARING))
import git_hosts  # noqa: E402  (token names a team repo's host needs)
from product_link import printable  # noqa: E402  (team values escaped to one printable line)


def assign_ticket_setting(prefs, product):
    """The assignTicket preference for one product: its own override, else the global one, else link."""
    per_product = (prefs.get("products") or {}).get(product) if isinstance(prefs.get("products"), dict) else None
    if isinstance(per_product, dict) and per_product.get("assignTicket"):
        return per_product["assignTicket"]
    actions = prefs.get("actions") if isinstance(prefs.get("actions"), dict) else {}
    return actions.get("assignTicket") or "link"


def user_token_missing(name):
    """True when the user-level secrets file has no value for the name."""
    return not env_secrets.parse(env_secrets.user_file()).get(name)


def set_user_secret_command(name):
    """The fix for a missing user-level token: the fill-in flow, never a bare `set` (it needs a terminal).

    The agent adds the empty line after the user's yes, opens the user's own
    file at it, the user types the value, and the agent checks the name.
    """
    script = SECRETS_SCRIPTS / "env_secrets.py"
    if name in env_secrets.parse(env_secrets.user_file()):
        add = ""
    else:
        add = f"python3 -I {script} add-names {name} --user --confirmed, then "
    return (f"in Claude: \"uzupełnij sekrety\" / \"fill in the secrets\" (after your yes: {add}"
            f"python3 -I {script} edit --user --name {name}; you type the value, the agent checks the name)")


def api_tokens_check(r, products):
    """Your own API tokens the products' settings call for, by name only (values are never read out).

    assignTicket api needs JIRA_<SITE>_EMAIL and JIRA_<SITE>_API_TOKEN for the
    product's jira.site; a team knowledge repo on GitHub (without a signed-in
    gh), Bitbucket Cloud or GitLab needs its host token to open pull requests.
    """
    prefs = load(ENV_DIR / "qa-agent-preferences.json") or {}
    needed = {}
    for path in products:
        data = load(path) or {}
        product = data.get("product") or path.stem
        jira = data.get("jira") if isinstance(data.get("jira"), dict) else {}
        site = jira.get("site")
        if site and assign_ticket_setting(prefs, product) == "api":
            try:
                host = jira_assign.site_host(str(site))
            except ValueError:
                host = None
            if host:
                for name in jira_assign.secret_names(host):
                    needed.setdefault(name, set()).add(f"{product}: assignTicket api on {host}")
        shared = data.get("sharedRepo") if isinstance(data.get("sharedRepo"), dict) else {}
        if shared.get("url"):
            kind = git_hosts.host_kind(str(shared["url"]), shared.get("host"))
            if kind == git_hosts.GITHUB and shutil.which("gh"):
                continue   # gh opens the pull requests when it is signed in; GITHUB_TOKEN is the fallback
            for name in git_hosts.TOKEN_NAMES.get(kind, []):
                needed.setdefault(name, set()).add(f"{product}: pull requests on the team knowledge repo")
    for name in sorted(needed):
        why = "; ".join(sorted(needed[name]))
        if user_token_missing(name):
            r.add("WARN", f"API token not set: {name} ({why})", set_user_secret_command(name))
        else:
            r.add("OK", f"API token set: {name}")


def sharing_settings_line():
    """The five sharing settings from the preferences file, defaults auto, task-end, always, 3 and add."""
    prefs = load(ENV_DIR / "qa-agent-preferences.json") or {}
    sharing = prefs.get("sharing") if isinstance(prefs.get("sharing"), dict) else {}
    pull = sharing.get("pull") or "auto"
    publish_when = sharing.get("publishWhen") or "task-end"
    before_task = sharing.get("pullBeforeTask") or "always"
    open_request = sharing.get("updateOpenRequest") or "add"
    remind_every = sharing.get("batchRemindEvery")
    if isinstance(remind_every, bool) or not isinstance(remind_every, int):
        remind_every = 3
    remind = f"after {remind_every} tasks"
    if remind_every == 0:
        remind = "next day only"
    return (f"colleagues' knowledge arrives: {pull}; publishing offered: {publish_when}; "
            f"pulled before a task: {before_task}; knowledge batch reminder: {remind}; "
            f"your open pull request: {open_request}")


def linked_workdirs(products):
    """{workDir: sharedRepo block} for products linked to a team knowledge repo."""
    linked = {}
    for path in products:
        data = load(path) or {}
        block = data.get("sharedRepo")
        if data.get("workDir") and isinstance(block, dict):
            linked[data["workDir"]] = block
    return linked


def knowledge_status(work_dir):
    """knowledge_sync.py status --no-fetch --json for one product, or None when it fails."""
    out = subprocess.run([sys.executable, "-I", str(SHARING / "knowledge_sync.py"), "status", "--workdir",
                          work_dir, "--no-fetch", "--json"], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except ValueError:
        return None


def team_products_not_linked(r, products, clones):
    """Products in a connected team repo's products.json that this machine has but didn't link, or lacks."""
    for clone in sorted(clones):
        out = subprocess.run([sys.executable, "-I", str(SHARING / "team_repo.py"), "products", "--clone", clone,
                              "--json"], capture_output=True, text=True)
        try:
            rows = json.loads(out.stdout)
        except ValueError:
            continue
        for row in rows:
            if row.get("here") == "configured":
                r.add("INFO", f"{row['name']} is in the team repo {clone} but not linked here "
                              f"({row['workDir']} keeps its knowledge to itself)",
                      f"python3 -I {SHARING / 'team_repo.py'} link --workdir {row['workDir']} --clone {clone} "
                      f"--folder {row['folder']} (or \"podłącz repo zespołu\")")
            elif row.get("here") == "none":
                r.add("INFO", f"{row['name']} is in the team repo {clone}, not on this machine",
                      f"if you work on it: \"dołącz do {row['name']} z repo zespołu\"")


def shared_repo_check(r, products):
    """Team knowledge repo (sharing-qa-projects): read-only, no fetch, nothing pushed or pulled."""
    if (ENV_DIR / "project-repo.json").exists():
        r.add("WARN", "project-repo.json is from the older sharing version (workDir inside a company checkout)",
              via_migration("024", "moves it", f"in Claude: follow the steps of {migration_steps('024')}"))
    linked = linked_workdirs(products)
    if not linked:
        r.add("INFO", "no product is linked to a team knowledge repo (knowledge stays on this machine)",
              "to share it: \"podłącz repo zespołu\" / \"connect the team knowledge repo\"")
        return
    r.add("INFO", f"team knowledge: {sharing_settings_line()}",
          "python3 -I " + str(REPO / "skills/configure-project/scripts/preferences.py")
          + " sharing --pull MODE --publish-when WHEN --pull-before-task MODE --batch-remind-every N"
          + " --update-open-request MODE")
    clones = set()
    for work_dir, block in sorted(linked.items()):
        clone = Path(os.path.expanduser(str(block.get("clone", ""))))
        clones.add(str(clone))
        label = f"{work_dir} <-> {block.get('url')} ({block.get('branch')}, folder {block.get('path')})"
        if not (clone / ".git").exists():
            r.add("FAIL", f"team knowledge: {label}: the clone {clone} is missing",
                  f"python3 -I {SHARING / 'team_repo.py'} clone --url {block.get('url')} --dir {clone}")
            continue
        branch = run("git", "-C", str(clone), "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if branch and branch != block.get("branch"):
            r.add("WARN", f"team knowledge: {clone} is on {branch}, not the team branch {block.get('branch')}",
                  f"git -C {clone} switch {block.get('branch')}")
            continue
        status = knowledge_status(work_dir)
        if status is None:
            r.add("WARN", f"team knowledge: {label}: status failed",
                  f"python3 -I {SHARING / 'knowledge_sync.py'} status --workdir {work_dir}")
            continue
        record = list((ENV_DIR / "knowledge-sync").glob(f"{Path(os.path.expanduser(work_dir)).name}-*.json"))
        counts = status.get("counts") or {}
        removed = status.get("removedByColleague") or []
        if removed:
            r.add("INFO", f"team knowledge: {label}: a colleague removed environment(s) {', '.join(removed)} "
                  "from the team repo, still here",
                  "in Claude: \"pobierz wiedzę\" (asks whether to delete them here or keep them only here)")
        for line in status.get("teamChanges") or []:
            r.add("WARN", f"team knowledge: {label}: a colleague changed the product's settings in the team repo "
                  f"({printable(line)}); this machine still uses its current values",
                  "in Claude: \"pobierz wiedzę\" (asks whether to keep the current values or use the new ones)")
        scripts = status.get("scriptsWaiting") or []
        if scripts:
            r.add("INFO", f"team knowledge: {label}: colleagues changed {len(scripts)} script(s) that haven't run "
                  f"here since ({printable(', '.join(scripts))}); Claude shows each change and asks before its "
                  "first run",
                  f"python3 -I {SHARING / 'knowledge_sync.py'} scripts --workdir {work_dir}")
        gitignore = str(status.get("gitignore") or "current")
        if gitignore.startswith("problem"):
            r.add("WARN", f"team knowledge: {label}: the team repo's .gitignore can't be generated "
                  f"({gitignore[len('problem: '):]})",
                  "fix products.json in the team repo (a product folder inside another, or a name with * ? [ ])")
        elif gitignore == "out of date":
            r.add("INFO", f"team knowledge: {label}: the team repo's .gitignore is out of date for products.json",
                  "the next knowledge publish brings it up to date in its pull request")
        batch = status.get("batch") or []
        if batch:
            r.add("INFO", f"team knowledge: {label}: the knowledge batch waits to be published: {len(batch)} "
                  f"task(s) ({', '.join(batch)})",
                  "in Claude: \"wyślij paczkę wiedzy\" / \"send the knowledge batch\" (one pull request, "
                  "after your yes)")
        if not record:
            r.add("INFO", f"team knowledge: {label}: never synced on this machine",
                  f"python3 -I {SHARING / 'knowledge_sync.py'} status --workdir {work_dir}, then pull or publish")
        elif counts:
            summary = ", ".join(f"{count} {state}" for state, count in sorted(counts.items()))
            r.add("INFO", f"team knowledge: {label}: {summary} (as of the last fetch)",
                  "\"pobierz wiedzę\" / \"udostępnij wiedzę\"")
        else:
            r.add("OK", f"team knowledge: {label}: in step (as of the last fetch)")
    reg = subprocess.run([sys.executable, "-I", str(SHARING / "register_sync_hook.py"), "--check"],
                         capture_output=True, text=True)
    if reg.returncode == 0:
        r.add("OK", "team knowledge sync runs when Claude starts (SessionStart hook)")
    else:
        r.add("WARN", "team knowledge hook not registered: colleagues' knowledge doesn't arrive by itself",
              f"python3 -I {SHARING / 'register_sync_hook.py'} (or run setup.sh)")
    team_products_not_linked(r, products, clones)


def check_configs(r, products):
    if not ENV_DIR.is_dir():
        r.add("FAIL", f"{ENV_DIR} doesn't exist", f"{REPO / 'setup.sh'}")
        return
    if not products:
        r.add("INFO", "no products configured yet", "in Claude: \"set up QA_Agent\" (configure-project)")
    pending = pending_migrations() if products else []
    if pending:
        r.add("FAIL", f"pending migrations: {', '.join(pending)}", "in Claude: \"update QA_Agent\" (updating-qa-agent)")
    elif products:
        r.add("OK", "all migrations applied")
    val = run(sys.executable, "-I", REPO / "environments.example/validate_environments.py", ENV_DIR)
    bad = [l for l in val.stdout.splitlines() if not l.endswith(": ok")]
    if val.returncode != 0 or bad:
        r.add("FAIL", "config validator: " + " | ".join(l.strip() for l in bad),
              f"python3 {REPO / 'environments.example/validate_environments.py'}")
    elif products:
        r.add("OK", f"config validator: {len(products)} product file(s) ok")
    evidence = load(ENV_DIR / "evidence.json")
    if evidence is None:
        r.add("INFO", "no evidence.json: runs record evidence without asking (mode auto)")


def allowed_dirs():
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    path = Path(config_dir) / "settings.json" if config_dir else Path.home() / ".claude" / "settings.json"
    entries = ((load(path) or {}).get("permissions") or {}).get("additionalDirectories") or []
    return [Path(e).expanduser().resolve() for e in entries if isinstance(e, str)]


def covered(folder, allowed):
    folder = Path(folder).expanduser().resolve()
    return any(folder == a or a in folder.parents for a in allowed)


def check_product(r, path, servers):
    data = load(path)
    if data is None:
        return False
    name = path.name
    if not path.is_symlink():
        work_dir = data.get("workDir")
        if isinstance(work_dir, str) and work_dir:
            target = Path(work_dir).expanduser() / "config" / name
            by_hand = (f"mkdir -p {target.parent} && mv {path} {target} && ln -s {target} {path} "
                       f"(or in Claude: follow the steps of {migration_steps('001')})")
        else:
            by_hand = f"in Claude: follow the steps of {migration_steps('001')}"
        r.add("WARN", f"{name} is a real file in {ENV_DIR}, not a link into its project's config/",
              via_migration("001", "moves it into <workDir>/config/", by_hand))
    missing = []
    for label, p in [("workDir", data.get("workDir"))] + [
        (f"surfaces.{n}.repo", s.get("repo")) for n, s in (data.get("surfaces") or {}).items() if isinstance(s, dict)
    ] + [(f"repos.{n}", v if isinstance(v, str) else (v or {}).get("repoLocalPath")) for n, v in (data.get("repos") or {}).items()] + [
        ("api.repo", (data.get("api") or {}).get("repo")),
        ("api.publish.apiCollectionsFolder", ((data.get("api") or {}).get("publish") or {}).get("apiCollectionsFolder")),
    ]:
        if p and not Path(p).expanduser().exists():
            missing.append(f"{label} ({p})")
    api = data.get("api") or {}
    if api.get("repo") and api.get("collectionPath"):
        cp = Path(api["repo"]).expanduser() / api["collectionPath"]
        if Path(api["repo"]).expanduser().exists() and not cp.exists():
            missing.append(f"api.collectionPath ({cp})")
    if missing:
        r.add("WARN", f"{name}: paths that don't exist: {', '.join(missing)}", "clone/create them or fix the paths in the config")
    env_names = collection_environments(api)
    for field in ("defaultEnvironment", "ticketEnvironment"):
        value = api.get(field)
        if env_names and isinstance(value, str) and value not in env_names:
            r.add("WARN", f"{name}: api.{field} is {value!r}, but the collection's environments are "
                  f"{', '.join(sorted(env_names))}",
                  f"set api.{field} to one of them in the config")
    for field, filename, where in companion_files(path, data):
        if where is None:
            r.add("FAIL", f"{name}: {field} points at {filename}, which is neither in "
                  f"{path.resolve().parent} nor in {ENV_DIR}",
                  "find the file and put it next to the config, or remove the field")
        elif where == "environments" and path.resolve().parent != ENV_DIR:
            r.add("WARN", f"{name}: {field} file {filename} is still in {ENV_DIR}, "
                  "not next to the config in <workDir>/config/",
                  via_migration("004", "moves it", f"mv {ENV_DIR / filename} {path.resolve().parent}/"))
    work_dir = data.get("workDir")
    if work_dir and Path(work_dir).expanduser().exists() and not covered(work_dir, allowed_dirs()):
        r.add("WARN", f"{name}: workDir {work_dir} is not in additionalDirectories, so sessions opened "
              "elsewhere ask before saving there",
              via_migration("002", "adds it to ~/.claude/settings.json",
                            f"add {work_dir} to permissions.additionalDirectories in "
                            f"{CLAUDE_DIR / 'settings.json'} (or in Claude: follow the steps of "
                            f"{migration_steps('002')})"))
    skill = data.get("projectSkill")
    if skill:
        product = Path(skill).expanduser().name
        link = CLAUDE_DIR / "skills" / product
        if not link.exists():
            r.add("WARN", f"{name}: project skill '{product}' isn't linked, so it won't load in normal sessions",
                  f"ln -s {skill} {link}")
    else:
        r.add("INFO", f"{name}: no projectSkill (product knowledge has nowhere to go)",
              "in Claude: \"set up QA_Agent\" and add a project skill")
    placeholders = find_values(data, "REPLACE_ME")
    if placeholders:
        r.add("INFO", f"{name}: REPLACE_ME in {', '.join(placeholders)} (runs ask for these when needed)")
    mobile = any(isinstance(s, dict) and "platform" in s for s in (data.get("surfaces") or {}).values())
    return mobile


def check_mcp(r, servers, any_mobile, any_web):
    if playwright_on_wrapper():
        r.add("OK", "Playwright MCP starts through playwright-mcp.sh")
    else:
        r.add("FAIL", "Playwright MCP doesn't start through playwright-mcp.sh (its files land in the current folder)",
              f"python3 {REPO / 'skills/testing-apps/scripts/register_playwright_mcp.py'}")
    video = servers.get("playwright-video")
    if any_web:
        if video is None:
            r.add("WARN", "playwright-video MCP not registered: web runs can't record videos",
                  f"claude mcp add --scope user playwright-video -- {WRAPPER} --isolated --caps=devtools")
        elif video.get("command") != str(WRAPPER):
            r.add("WARN", "playwright-video doesn't start through playwright-mcp.sh",
                  f"python3 {REPO / 'skills/testing-apps/scripts/register_playwright_mcp.py'}")
        else:
            r.add("OK", "playwright-video MCP registered (web videos)")
    if any_mobile and "maestro" not in servers:
        r.add("INFO", "no maestro MCP (only needed for Maestro flows; agent-device covers mobile runs)")
    atlassian = [n for n, s in servers.items() if "atlassian.com" in str(s.get("url", ""))]
    connectors = (load(ENV_DIR / "atlassian-connectors.json") or {}).get("connectors", {})
    if connectors:
        sites = ", ".join(sorted(c.get("site", "?") for c in connectors.values()))
        local = ", ".join(atlassian) or "none"
        r.add("INFO", f"Jira sites to reach: {sites}; local Atlassian MCP servers: {local} "
              "(claude.ai connectors aren't listed here; checking-qa-agent verifies each site live)")


SIGNING_VARS = ("AGENT_DEVICE_IOS_TEAM_ID", "AGENT_DEVICE_IOS_BUNDLE_ID")
SHELL_PROFILES = (".zshenv", ".zprofile", ".zshrc", ".bash_profile", ".bashrc", ".profile")


def signing_var_set(name):
    if os.environ.get(name):
        return True
    pattern = re.compile(rf"^\s*(export\s+)?{name}=\S", re.M)
    for profile in SHELL_PROFILES:
        try:
            if pattern.search((Path.home() / profile).read_text()):
                return True
        except (OSError, UnicodeDecodeError):
            pass
    return False


def check_tools(r, any_mobile, any_web):
    def version(cmd, pattern=r"(\d+)\.(\d+)"):
        out = run(*cmd)
        m = re.search(pattern, out.stdout + out.stderr)
        return tuple(int(x) for x in m.groups()) if m else None

    if not shutil.which("git"):
        r.add("FAIL", "git not found", "xcode-select --install")
    py = version(["python3", "--version"])
    if py and py < (3, 9):
        r.add("WARN", f"python3 is {py[0]}.{py[1]}: QA_Agent's scripts need 3.9+ (macOS ships 3.9)",
              "brew install python")
    if not shutil.which("npx"):
        r.add("FAIL", "node/npx not found: Playwright MCP, Newman, Bruno and Inso all run through npx",
              "brew install node")
    if any_web and not shutil.which("ffmpeg"):
        r.add("WARN", "ffmpeg not found: web videos stay .webm (poor QuickTime/Jira playback)", "brew install ffmpeg")
    if any_mobile:
        if not shutil.which("agent-device"):
            r.add("WARN", "agent-device not found: mobile runs can't drive a device", "npm install -g agent-device")
        if not shutil.which("xcrun") and not shutil.which("adb"):
            r.add("WARN", "neither Xcode tools (xcrun) nor adb found: no iOS or Android device access",
                  "install Xcode, or Android platform-tools (brew install android-platform-tools)")
        if shutil.which("xcrun") and shutil.which("agent-device"):
            missing = [v for v in SIGNING_VARS if not signing_var_set(v)]
            if missing:
                r.add("WARN", f"{' and '.join(missing)} not set in your shell: an agent-device daemon started "
                      "without them signs its iOS runner with agent-device's default team, and physical-iPhone "
                      "runs fail (\"No Account for Team 2S799L9W4M\" or \"Daemon request timed out\")",
                      "add to ~/.zshenv: export AGENT_DEVICE_IOS_TEAM_ID=<your team id> and "
                      "export AGENT_DEVICE_IOS_BUNDLE_ID=com.<you>.agentdevice.runner "
                      "(skills/testing-apps/references/adapters/physical-device-setup.md, step 5, finds the team id)")
            else:
                r.add("OK", "agent-device iOS signing vars set in your shell")
    if shutil.which("git") and shutil.which("npx") and not (py and py < (3, 9)):
        r.add("OK", "tools: git, python3, node/npx" + (", ffmpeg" if shutil.which("ffmpeg") else ""))


def uses_onepassword(products):
    """Products that need the 1Password CLI: their API collection is published to 1Password
    (api.publish.target, or the old per-part shape before migration 016), or their project
    secrets are kept in a 1Password item (secrets.source)."""
    names = []
    for p in products:
        data = load(p) or {}
        pub = (data.get("api") or {}).get("publish") or {}
        publishes = isinstance(pub, dict) and (
            "1password" in str(pub.get("target", "")) or "1password" in (pub.get("collection"), pub.get("environments")))
        secrets = data.get("secrets")
        keeps_secrets = isinstance(secrets, dict) and secrets.get("source") == "1password"
        if publishes or keeps_secrets:
            names.append(p.name)
    return names


def check_onepassword(r, users):
    """The 1Password CLI is required only when a product publishes to 1Password."""
    if not users:
        return
    if not shutil.which("op"):
        r.add("FAIL", f"1Password CLI (op) not found, but {', '.join(users)} use(s) 1Password",
              "brew install --cask 1password-cli, then in the 1Password app: Settings > Developer > "
              "Integrate with 1Password CLI")
        return
    try:
        out = subprocess.run(["op", "account", "list", "--format", "json"],
                             capture_output=True, text=True, timeout=15)
        accounts = json.loads(out.stdout or "[]") if out.returncode == 0 else []
    except (subprocess.TimeoutExpired, ValueError):
        accounts = []
    if accounts:
        r.add("OK", f"1Password CLI (op) installed, {len(accounts)} account(s)")
    else:
        r.add("WARN", "1Password CLI (op) has no account yet: publishing to 1Password and pulling project secrets will fail",
              "in the 1Password app: Settings > Developer > Integrate with 1Password CLI, then run `op vault list` and approve the dialog")


def postman_products(products):
    """Products whose API collection is a Postman one (publishing syncs it through postman-sync)."""
    return [p.name for p in products if ((load(p) or {}).get("api") or {}).get("client") == "postman"]


def postman_plugin_enabled():
    settings = load(CLAUDE_DIR / "settings.json") or {}
    plugins = settings.get("enabledPlugins") or {}
    return [k for k, on in plugins.items() if on and k.split("@")[0].lower() == "postman"]


def check_postman(r, users):
    """postman-sync connects with the API key that environments/postman.json points at."""
    plugin = postman_plugin_enabled()
    if plugin:
        r.add("WARN", f"Postman plugin still enabled ({', '.join(plugin)}): its tools load into every session, "
              "and QA_Agent uses the postman-sync agent instead",
              f"claude plugin disable {plugin[0]}")
    if not users:
        return
    config = ENV_DIR / "postman.json"
    data = load(config)
    ref = (data or {}).get("apiKeyRef") if isinstance(data, dict) else None
    if not config.exists():
        r.add("WARN", f"no environments/postman.json, but {', '.join(users)} use(s) Postman: publishing "
              "can't sync with the Postman app",
              via_migration("010", "creates it", f"in Claude: follow the steps of {migration_steps('010')} "
                                                 "(or write it by hand, environments.example/README.md)"))
    elif not (isinstance(ref, str) and ref.startswith("op://")):
        r.add("FAIL", "environments/postman.json has no apiKeyRef op://<vault>/<item>/<field>",
              via_migration("010", "asks for it", "set apiKeyRef in the file by hand "
                            f"(environments.example/README.md), or in Claude: follow the steps of {migration_steps('010')}"))
    else:
        r.add("OK", "Postman API key reference set (postman-sync agent); the key itself is read only when it connects")


def check_stray_files(r, products):
    """Product files left outside their workDir (find_project_files.py, read-only)."""
    script = Path(__file__).with_name("find_project_files.py")
    if not products or not script.exists():
        return
    try:
        out = subprocess.run([sys.executable, "-I", str(script), "--summary"],
                             capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return
    summary = out.stdout.strip()
    if out.returncode == 0 and summary and summary != "none":
        r.add("INFO", f"project files outside their working directories ({summary})",
              f"see them: python3 -I {script}; in Claude: \"pozbieraj pliki projektów\" / \"gather project files\" "
              "moves them, asking before each move")


def check_product_terms(r):
    """Names from this machine's product configs found in the QA_Agent repo (product_terms.py)."""
    if not product_files():
        return
    matches = product_terms.find("tree")
    script = Path(__file__).with_name("product_terms.py")
    if not matches:
        r.add("OK", "QA_Agent repo holds no product names from your configs")
        return
    shown = ", ".join(f"{name}:{number} ({found})" for name, number, found in matches[:5])
    more = f" and {len(matches) - 5} more" if len(matches) > 5 else ""
    r.add("WARN", f"QA_Agent repo names a product from your configs: {shown}{more}; skills and agents must stay "
          "product-agnostic",
          f"list them: python3 -I {script} --tree; replace each with a neutral example (Acme, ABC-123) "
          "or move the rule to that product's project skill")


RECOMMENDED_COMPACT_WINDOW = 350_000
COMPACT_ENV = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"


def parse_tokens(value):
    """Reads a token count such as 200000, "200000", "200k" or "1M"; None if it isn't one."""
    match = re.fullmatch(r"\s*(\d+)\s*([kKmM]?)\s*", str(value))
    if not match:
        return None
    multiplier = {"": 1, "k": 1_000, "m": 1_000_000}[match.group(2).lower()]
    return int(match.group(1)) * multiplier


def compact_window():
    """Where the auto-compact window comes from: (tokens, source), or (None, None) when unset.

    The environment variable wins over the user setting, as in Claude Code.
    """
    env_value = os.environ.get(COMPACT_ENV)
    if env_value:
        return parse_tokens(env_value), COMPACT_ENV
    settings = load(CLAUDE_DIR / "settings.json") or {}
    if "autoCompactWindow" in settings:
        return parse_tokens(settings["autoCompactWindow"]), "autoCompactWindow in settings.json"
    return None, None


def check_compact_window(r):
    tokens, source = compact_window()
    why = "cost per session explained in README, \"Context and token cost\""
    fix = "in Claude: /autocompact 350k (this session), or \"autoCompactWindow\": 350000 in ~/.claude/settings.json (every session)"
    if tokens is None and source is None:
        r.add("INFO", "auto-compact window not set: sessions on 1M-context models compact only near 1M tokens, "
              f"so a long day costs about 2x more than at the recommended 350k ({why})", fix)
    elif tokens is None:
        r.add("WARN", f"{source} is not a token count (expected e.g. 350000 or 350k)", fix)
    elif tokens == RECOMMENDED_COMPACT_WINDOW:
        r.add("OK", f"sessions compact at {tokens // 1000}k tokens (recommended; {source})")
    else:
        r.add("INFO", f"sessions compact at {tokens // 1000}k tokens ({source}); recommended is 350k ({why})", fix)


def full():
    r = Report()
    check_links(r)
    check_repo(r)
    products = product_files()
    check_configs(r, products)
    servers = mcp_servers()
    any_mobile = any_web = False
    for p in products:
        mobile = check_product(r, p, servers)
        data = load(p) or {}
        any_mobile |= bool(mobile)
        any_web |= any(isinstance(s, dict) and "appUrl" in s for s in (data.get("surfaces") or {}).values())
    check_mcp(r, servers, any_mobile, any_web)
    check_tools(r, any_mobile, any_web)
    check_onepassword(r, uses_onepassword(products))
    check_postman(r, postman_products(products))
    check_stray_files(r, products)
    check_product_terms(r)
    check_compact_window(r)
    handoff_check(r)
    knowledge_check(r, products)
    secrets_check(r, products)
    user_secrets_check(r)
    domain_questions_check(r)
    shared_repo_check(r, products)
    api_tokens_check(r, products)
    days = update_settings()["checkDays"]
    when = {"daily": "every day", "never": "never"}.get(days) if isinstance(days, str) else ", ".join(days)
    r.add("INFO", f"update check: {when}" + ("" if days == "never" else " (first session that day)"),
          "change it in Claude: \"zmień ustawienia aktualizacji\" / \"change update settings\"")
    if days == "never":
        pass
    elif update_hook_registered():
        r.add("OK", "update check runs when Claude starts (SessionStart hook)")
    else:
        r.add("WARN", "update-check hook not registered: you won't hear about new QA_Agent changes",
              f"python3 -I {Path(__file__).with_name('register_update_hook.py')} (or run setup.sh)")
    updates = remote_updates()
    if updates:
        r.add("INFO", updates)
    return r.print()


if __name__ == "__main__":
    sys.exit(full() if "--full" in sys.argv else quick())
