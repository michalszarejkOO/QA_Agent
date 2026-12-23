#!/usr/bin/env python3
"""Connects products on this machine to a team knowledge repo
(configure-project references/team-repo.md is the contract).

The team repo is a separate clone, one per repo, next to the working
directories; the agent never works inside it. A product is linked by the
`sharedRepo` block in its configs; knowledge_sync.py then pulls and publishes.

Usage:
  team_repo.py branches URL
      the repo's branches and default branch (git ls-remote), its host and how
      pull requests will be opened from this machine
  team_repo.py clone --url URL [--dir DIR] [--branch NAME]
      clones the repo once (default ~/Projects/<repo name>); an existing clone
      of the same repo is reused. --branch is the team branch the clone stays
      on (default: the remote's default branch; ignored for an empty repo,
      where `create` names it). Prints the products in its products.json
  team_repo.py products --clone DIR [--json]
      the products in products.json and, for each, whether this machine has it
      linked, configured but not linked (same Jira prefix or name), or not at all
  team_repo.py create --clone DIR --branch NAME [--products TEXT]
      writes the skeleton (README.md, .gitignore, an empty products.json) into
      a clone of a new, empty repo and commits it on NAME; nothing is pushed
  team_repo.py push-branch --clone DIR --branch NAME
      pushes a team branch that exists only here (after create), after the user's yes
  team_repo.py join --clone DIR --folder FOLDER --workdir DIR
      sets up a colleague's product: configs from project.json (personal
      fields REPLACE_ME), the secrets block from products.json, the sharedRepo
      link, then the knowledge copied in (knowledge_sync.py pull) and the
      project skills linked into ~/.claude/skills
  team_repo.py link --workdir DIR --clone DIR --folder FOLDER
      links a product already configured here to its folder in the repo; a
      product linked to another folder of the same repo (a folder the team
      renamed) keeps its sync record, so nothing counts as removed
  team_repo.py add-product --workdir DIR --clone DIR --folder FOLDER [--skills a,b] [--name NAME]
                           [--folders testing-knowledge=testing,...]
      links a product the repo doesn't have yet and prepares its products.json
      entry; knowledge_sync.py publish then sends it, the .gitignore lines that
      let its knowledge in and the knowledge as a pull request. FOLDER may be
      nested (team/acme); --folders when the repo names a shared folder
      differently (written into the entry, so colleagues get the same names)
  team_repo.py unlink --workdir DIR
      removes the link (the knowledge stays in the workDir and in the repo)
  team_repo.py project-json --workdir DIR
      the product's project.json as it would be shared (preview)

products, join, link and add-product fetch the team repo first, so they read
the team's current products.json and project.json (products only warns when
the fetch fails). A clone stopped by the network timeout leaves nothing
behind, also in an empty folder that existed before.

Exit codes: 0 done, 1 usage or config problem, 2 git or the server failed.
Stdlib only, works on macOS system Python 3.9.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent.parent / "configure-project" / "scripts"))
import env_secrets  # noqa: E402
import git_hosts  # noqa: E402
import knowledge_sync  # noqa: E402
import product_link as pl  # noqa: E402

QA_AGENT_REPO = SCRIPTS.parents[2]
TEMPLATES = QA_AGENT_REPO / "skills" / "configure-project" / "assets" / "team-repo"

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_GIT = 2


class TeamRepoError(Exception):
    """A problem to report in one line, with the exit code it ends with."""

    def __init__(self, message, exit_code=EXIT_CONFIG):
        super().__init__(message)
        self.exit_code = exit_code


# ---------------------------------------------------------------- the clone

def repo_name(url):
    """The repo's name from its URL (the last path part without .git)."""
    text = url.strip().rstrip("/")
    if text.endswith(".git"):
        text = text[:-4]
    return text.replace(":", "/").rsplit("/", 1)[-1]


def origin_url(clone):
    """The clone's origin URL."""
    return pl.git_ok(clone, "remote", "get-url", "origin").strip()


def current_branch(clone):
    """The branch the clone has checked out (also an unborn one in an empty repo)."""
    return pl.git_ok(clone, "symbolic-ref", "--short", "HEAD").strip()


def command_branches(url):
    url = git_hosts.normalise_url(url)
    kind = git_hosts.host_kind(url)
    try:
        default, branches = git_hosts.remote_branches(url)
    except git_hosts.HostError as error:
        raise TeamRepoError(str(error), EXIT_GIT) from error
    print(f"url: {url}")
    print(f"host: {kind}")
    print(f"default branch: {default or 'none (empty repo)'}")
    print(f"branches: {', '.join(branches) or 'none'}")
    print(f"pull requests: {git_hosts.describe_access(kind, url)}")
    return EXIT_OK


def check_branch_exists(url, branch):
    """Stops when the remote has branches but not this one; an empty repo has none yet, so any name passes."""
    try:
        _default, branches = git_hosts.remote_branches(url)
    except git_hosts.HostError as error:
        raise TeamRepoError(str(error), EXIT_GIT) from error
    if branches and branch not in branches:
        raise TeamRepoError(f"{url} has no branch {branch}; its branches: {', '.join(branches)}")
    return bool(branches)


def command_clone(url, folder, branch):
    url = git_hosts.normalise_url(url)
    target = pl.expand(folder) if folder else Path.home() / "Projects" / repo_name(url)
    if (target / ".git").exists():
        existing = origin_url(target)
        if not git_hosts.same_remote(existing, url):
            raise TeamRepoError(f"{target} is a clone of {existing}, not {url}; choose another folder")
        current = current_branch(target)
        if branch and branch != current:
            # Linked products sync the branch the clone is on, so it is never switched under them.
            raise TeamRepoError(f"{target} is already a clone of this repo on {current}, not {branch}; "
                                f"clone {branch} into another folder (--dir)")
        print(f"reused: {target} (already a clone of this repo)")
    elif target.exists() and any(target.iterdir()):
        raise TeamRepoError(f"{target} exists and isn't empty; choose another folder")
    else:
        command = ["git", "clone", "--quiet"]
        if branch and check_branch_exists(url, branch):
            command += ["--branch", branch]
        target.parent.mkdir(parents=True, exist_ok=True)
        existed = target.exists()
        try:
            result = git_hosts.run_network(command + [url, str(target)], f"clone of {url}")
        except git_hosts.NetworkTimeout as error:
            # A clone stopped by the timeout leaves a half-made folder (or a half-made .git in the
            # empty folder it was given); a failed one cleans up by itself.
            remove_half_clone(target, existed)
            raise TeamRepoError(f"{error}\nnothing was cloned", EXIT_GIT) from error
        if result.returncode != 0:
            kind = git_hosts.host_kind(url)
            raise TeamRepoError(f"clone failed: {result.stderr.strip()}\nhint: {git_hosts.ACCESS_HINT[kind]}",
                                EXIT_GIT)
        print(f"cloned: {url} -> {target}")
    print(f"branch: {current_branch(target)}")
    return command_products(target, False, fetch=False)


def remove_half_clone(target, existed):
    """Removes what a stopped clone left: the folder it made, or everything inside the empty folder it was given."""
    if not target.exists():
        return
    if not existed:
        shutil.rmtree(target, ignore_errors=True)
        return
    for child in target.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink()


def refresh_clone(clone):
    """Fetches the team repo into the clone and fast-forwards its team branch, so products.json and
    project.json are the team's current ones (join, link, add-product, products)."""
    clone = pl.expand(clone)
    if not (clone / ".git").exists():
        raise TeamRepoError(f"{clone} isn't a clone of the team repo")
    link = pl.SharedRepo(url=origin_url(clone), clone=clone, branch=current_branch(clone), path=".")
    knowledge_sync.require_clean_clone(link)
    knowledge_sync.fetch(link)


# ---------------------------------------------------------------- products

def local_match(entry):
    """('linked', workDir) / ('configured', workDir) / ('none', None) for one products.json entry."""
    prefix = str((entry.get("jira") or {}).get("prefix") or "").upper()
    name = str(entry.get("name") or "").lower()
    for path, data in pl.all_product_configs():
        link = data.get("sharedRepo") if isinstance(data.get("sharedRepo"), dict) else None
        if link and link.get("path") == entry.get("folder"):
            return "linked", data["workDir"]
    for path, data in pl.all_product_configs():
        prefixes = {str(value).upper() for value in data.get("ticketPrefixes") or []}
        if (prefix and prefix in prefixes) or str(data.get("product") or "").lower() == name:
            return "configured", data["workDir"]
    return "none", None


def command_products(clone, as_json, fetch=True):
    clone = pl.expand(clone)
    if fetch:
        try:
            refresh_clone(clone)
        except knowledge_sync.SyncError as error:
            # The list still helps; say it may be old.
            print(f"couldn't fetch the team repo, the list may be old: {error}", file=sys.stderr)
    data = pl.read_products(clone)
    rows = []
    for entry in data["products"]:
        state, workdir = local_match(entry)
        rows.append({"name": entry.get("name"), "folder": entry.get("folder"),
                     "jira": (entry.get("jira") or {}).get("prefix"), "skills": pl.entry_skills(entry),
                     "secrets": (entry.get("secrets") or {}).get("source"), "here": state, "workDir": workdir})
    if as_json:
        print(json.dumps(rows, indent=1))
        return EXIT_OK
    if not rows:
        print(f"products.json in {clone} lists no products yet")
        return EXIT_OK
    print(f"products in {clone / pl.PRODUCTS_JSON}:")
    for row in rows:
        if row["here"] == "linked":
            here = f"linked here ({row['workDir']})"
        elif row["here"] == "configured":
            here = f"configured here but not linked ({row['workDir']}): team_repo.py link"
        else:
            here = "not on this machine: team_repo.py join"
        print(f"  {pl.printable(row['name'])} (folder {pl.printable(row['folder'])}, "
              f"Jira {pl.printable(row['jira'] or '-')}): {here}")
    return EXIT_OK


# ---------------------------------------------------------------- a new team repo

def fill_template(text, values):
    """Replaces {{NAME}} placeholders."""
    for name, value in values.items():
        text = text.replace("{{" + name + "}}", value)
    return text


def qa_agent_url():
    """Where QA_Agent is cloned from (its origin), for the team repo's README."""
    result = pl.git(QA_AGENT_REPO, "remote", "get-url", "origin")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return "the QA_Agent repository"


def command_create(clone, branch, products_text):
    clone = pl.expand(clone)
    if not (clone / ".git").exists():
        raise TeamRepoError(f"{clone} isn't a clone; clone the new, empty repo first (team_repo.py clone)")
    if pl.git(clone, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0:
        if pl.git(clone, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
            pl.git_ok(clone, "switch", "--quiet", branch)
        else:
            pl.git_ok(clone, "switch", "--quiet", "--orphan", branch)
    else:
        pl.git_ok(clone, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    name = repo_name(origin_url(clone))
    values = {"REPO_NAME": name, "PRODUCTS": products_text or "the team's products",
              "QA_AGENT_URL": qa_agent_url(), "BRANCH": branch}
    written = []
    readme = clone / "README.md"
    if not readme.exists():
        readme.write_text(fill_template((TEMPLATES / "README.md").read_text(encoding="utf-8"), values),
                          encoding="utf-8")
        written.append("README.md")
    ignore = clone / pl.GITIGNORE
    if not ignore.exists():
        template = (TEMPLATES / "gitignore.template").read_text(encoding="utf-8")
        ignore.write_text(pl.updated_gitignore(template, pl.read_products(clone)["products"]), encoding="utf-8")
        written.append(pl.GITIGNORE)
    products = clone / pl.PRODUCTS_JSON
    if not products.exists():
        products.write_bytes(pl.canonical_json({"version": 1, "products": []}))
        written.append(pl.PRODUCTS_JSON)
    if not written:
        print(f"{clone} already has the skeleton")
        return EXIT_OK
    pl.git_ok(clone, "add", "--", *written)
    pl.git_ok(clone, "commit", "--quiet", "-m", "Team knowledge repo skeleton (QA_Agent)")
    print(f"created on {branch} in {clone}: {', '.join(written)} (committed, not pushed)")
    print(f"next: push the branch after the user's yes: team_repo.py push-branch --clone {clone} --branch {branch}")
    return EXIT_OK


def command_push_branch(clone, branch):
    clone = pl.expand(clone)
    url = origin_url(clone)
    try:
        _default, branches = git_hosts.remote_branches(url)
    except git_hosts.HostError as error:
        raise TeamRepoError(f"{error}\nthe branch wasn't pushed; it is still committed in {clone}", EXIT_GIT) from error
    if branch in branches:
        raise TeamRepoError(f"{branch} is already on the team repo; changes go through pull requests "
                            "(knowledge_sync.py publish)")
    try:
        result = pl.git(clone, "push", "--quiet", "--set-upstream", "origin", branch)
    except git_hosts.NetworkTimeout as error:
        raise TeamRepoError(f"{error}\nthe branch wasn't pushed; it is still committed in {clone}", EXIT_GIT) from error
    if result.returncode != 0:
        kind = git_hosts.host_kind(url)
        raise TeamRepoError(f"push failed: {result.stderr.strip()}\nhint: {git_hosts.PUSH_HINT[kind]}", EXIT_GIT)
    print(f"pushed: {branch} to {url}")
    return EXIT_OK


# ---------------------------------------------------------------- linking products

def link_for(clone, folder, folders=None):
    """A SharedRepo for a folder of a clone, on the clone's current branch.

    The folder names come from `folders` when given, else from the product's
    products.json entry, so every tester of a product uses the repo's names.
    """
    clone = pl.expand(clone)
    if not (clone / ".git").exists():
        raise TeamRepoError(f"{clone} isn't a clone of the team repo")
    problem = pl.repo_path_problem(folder, "--folder")
    if problem:
        raise TeamRepoError(problem)
    if folders is None:
        folders = pl.entry_folders(pl.product_entry(clone, folder))
    return pl.SharedRepo(url=origin_url(clone), clone=clone, branch=current_branch(clone), path=folder,
                         folders=dict(folders))


def parse_folders(text):
    """{"testing-knowledge": "testing"} from "testing-knowledge=testing" (comma separated); {} for "standard"."""
    folders = {}
    if text.strip().lower() in ("", "standard", "default"):
        return folders
    for part in text.split(","):
        local_name, equals, repo_name = part.partition("=")
        local_name, repo_name = local_name.strip(), repo_name.strip()
        if not equals or local_name not in pl.SHARED_FOLDER_NAMES or not repo_name:
            raise TeamRepoError(f"--folders takes NAME=REPO_NAME pairs, NAME one of "
                                f"{', '.join(pl.SHARED_FOLDER_NAMES)} (got {part.strip()!r})")
        if repo_name != local_name:
            folders[local_name] = repo_name
    return folders


def require_configs(workdir):
    """Stops when no product config on this machine has this workDir."""
    if not pl.product_configs(workdir):
        raise TeamRepoError(f"no product config on this machine has workDir {workdir}; "
                            "configure the product first (configure-project)")


def command_link(workdir, clone, folder):
    require_configs(workdir)
    refresh_clone(clone)
    link = link_for(clone, folder)
    if pl.product_entry(link.clone, folder) is None:
        raise TeamRepoError(f"products.json in {link.clone} has no product with folder {folder}; "
                            "to add this product use add-product")
    previous = pl.shared_repo_of(workdir)
    moved = pl.move_record(workdir, previous, link)
    written = pl.set_shared_repo(workdir, link)
    print(f"linked: {workdir} <-> {link.url} ({link.branch}), folder {folder}")
    if moved:
        print(f"moved from folder {previous.path}: the sync record follows, so files the team only moved "
              "compare as in step and nothing here counts as removed")
    for path in written:
        print(f"  sharedRepo written to {path}")
    print(f"next: knowledge_sync.py status --workdir {workdir} (a first sync asks about every file that differs)")
    return EXIT_OK


def entry_from_configs(workdir, folder, name, skills):
    """The products.json entry for a product of this machine (no values, only names)."""
    configs = pl.product_configs(workdir)
    first = configs[0][1]
    entry = {"name": name or str(first.get("product") or pl.expand(workdir).name), "folder": folder}
    prefixes = first.get("ticketPrefixes") or []
    jira = {}
    if prefixes:
        jira["prefix"] = str(prefixes[0])
    site = (first.get("jira") or {}).get("site")
    if site:
        jira["site"] = site
    if jira:
        entry["jira"] = jira
    entry["skills"] = skills
    secrets = first.get("secrets")
    if isinstance(secrets, dict) and secrets.get("source"):
        entry["secrets"] = {key: value for key, value in secrets.items() if key != "notes"}
    return entry


def default_skills(workdir):
    """The project skill of the product's configs (its folder name), as a list."""
    for _path, data in pl.product_configs(workdir):
        if isinstance(data.get("projectSkill"), str):
            return [pl.expand(data["projectSkill"]).name]
    return []


def command_add_product(workdir, clone, folder, skills_text, name, folders_text):
    require_configs(workdir)
    refresh_clone(clone)
    folders = None
    if folders_text is not None:
        folders = parse_folders(folders_text)
    elif pl.product_entry(pl.expand(clone), folder) is None:
        current = pl.shared_repo_of(workdir)
        if current is not None and current.path == folder:
            folders = current.folders
    link = link_for(clone, folder, folders)
    skills = default_skills(workdir)
    if skills_text:
        skills = [skill.strip() for skill in skills_text.split(",") if skill.strip()]
    for skill in skills:
        problem = pl.simple_name_problem(skill, "--skills name")
        if problem:
            raise TeamRepoError(problem)
    existing = pl.product_entry(link.clone, folder)
    entry = entry_from_configs(workdir, folder, name, skills)
    if link.folders:
        entry["folders"] = dict(link.folders)
    others = [item for item in pl.read_products(link.clone)["products"] if item.get("folder") != folder]
    try:
        pl.gitignore_block(others + [entry])
    except pl.LinkError as error:
        raise TeamRepoError(f"this folder can't go into the team repo: {error}") from error
    pl.set_shared_repo(workdir, link)
    record = pl.load_record(workdir, link)
    if existing == entry:
        record.pending_entry = None
    else:
        record.pending_entry = entry
    pl.save_record(record, link)
    print(f"linked: {workdir} <-> {link.url} ({link.branch}), folder {folder}")
    if link.folders:
        print(f"folder names in the repo: {json.dumps(link.folders)}")
    print("products.json entry and the .gitignore lines for it (sent with the next publish):")
    print(json.dumps(entry, indent=2, ensure_ascii=False))
    print(f"next: knowledge_sync.py publish --workdir {workdir} --dry-run, then publish after the user's yes")
    return EXIT_OK


def command_unlink(workdir):
    link = pl.shared_repo_of(workdir)
    if link is None:
        print(f"{workdir} isn't linked")
        return EXIT_OK
    pl.set_shared_repo(workdir, None)
    record = pl.record_path(workdir)
    if record.exists():
        record.unlink()
    print(f"unlinked: {workdir} from {link.url} (knowledge stays in both places)")
    return EXIT_OK


# ---------------------------------------------------------------- joining

def team_project(link):
    """The repo's project.json for the folder, parsed; stops when it's missing."""
    path = link.product_root() / pl.PROJECT_JSON
    if not (path.is_file() or path.is_symlink()) or not pl.is_tracked(link.clone, path):
        raise TeamRepoError(f"{path} isn't on the team branch: the product's config isn't shared yet (the "
                            "pull request that adds it may not be merged). Ask the colleague who added the "
                            "product; if you work on it yourself, configure it with configure-project, then "
                            "team_repo.py link")
    problem = pl.unsafe_path(path, link.clone)
    if problem:
        raise TeamRepoError(f"{path} can't be used: {problem}; QA_Agent never reads through a link in the team "
                            "repo. Ask the colleague who added it to replace it with the file")
    return pl.parse_project_json(path.read_bytes(), path)


def command_join(clone, folder, workdir):
    refresh_clone(clone)
    link = link_for(clone, folder)
    entry = pl.product_entry(link.clone, folder)
    if entry is None:
        raise TeamRepoError(f"products.json in {link.clone} has no product with folder {folder}")
    workdir_path = pl.expand(workdir)
    if pl.product_configs(workdir_path):
        raise TeamRepoError(f"{workdir_path} already has product configs here; use link instead of join")
    project = team_project(link)
    if isinstance(entry.get("secrets"), dict):
        for environment in (project.get("environments") or {}).values():
            if "secrets" not in environment:
                environment["secrets"] = entry["secrets"]
    workdir_path.mkdir(parents=True, exist_ok=True)
    problems = []
    skills = pl.entry_skills(entry, problems)
    for line in problems:
        print(line)
    applied = pl.apply_project_json(workdir_path, project, link, skills)
    for result in applied:
        print(f"config created: {result.path} -> {result.path.resolve()}")
        for line in result.notes:
            print(line)
        for dotted in result.asks:
            print(f"ask: {result.path.name} {pl.printable(dotted)} (personal, REPLACE_ME until the user gives it)")
        for dotted, url in result.clones.items():
            print(f"clone: {pl.printable(dotted)} from {pl.printable(url)} (ask whether to clone it, then write its "
                  "path there)")
    product = knowledge_sync.load_product(workdir_path)
    pulled, notes, unresolved = knowledge_sync.pull(product, [], [])
    print(f"knowledge copied in: {len(pulled)} file(s)")
    for line in notes:
        print(line)
    for skill in skills:
        folder_path = pl.local_skill_folder(workdir_path, skill)
        if folder_path.is_dir() and pl.link_skill(folder_path):
            print(f"skill linked: {pl.SKILLS_DIR / skill} -> {folder_path}")
    if unresolved:
        print(f"conflict: {', '.join(state.key for state in unresolved)}")
    print_secrets_next(workdir_path, entry)
    return EXIT_OK


def print_secrets_next(workdir, entry):
    """What the new tester still has to fill in, and in which secrets file."""
    secrets = entry.get("secrets") or {}
    if secrets.get("source") == "1password":
        print(f"secrets: {pl.describe_secrets(secrets)}: offer "
              f"project_secrets.py pull --workdir {workdir} (1Password asks for approval)")
    rows = env_secrets.setup_rows(workdir) or []
    names = [name for name, _level in rows]
    names += [name for name in pl.login_env_names(workdir) if name not in names]
    missing = [name for name in names if env_secrets.where(name, workdir) == "missing"]
    if missing:
        levels = env_secrets.setup_levels(workdir)
        files = {"project": env_secrets.project_file(workdir), "user": env_secrets.user_file()}
        print("still missing (where to get each: testing-knowledge/setup.md):")
        for name in missing:
            print(f"  {pl.printable(name)} (goes into {files[env_secrets.target_level(name, levels)]})")


def command_project_json(workdir):
    print(json.dumps(pl.build_project_json(workdir), indent=2, sort_keys=True, ensure_ascii=False))
    return EXIT_OK


# ---------------------------------------------------------------- command line

def parse_arguments(argv):
    parser = argparse.ArgumentParser(description="Team knowledge repo (see the module docstring).")
    commands = parser.add_subparsers(dest="command", required=True)
    branches = commands.add_parser("branches")
    branches.add_argument("url")
    clone = commands.add_parser("clone")
    clone.add_argument("--url", required=True)
    clone.add_argument("--dir")
    clone.add_argument("--branch", help="the team branch to stay on (default: the remote's default branch)")
    products = commands.add_parser("products")
    products.add_argument("--clone", required=True)
    products.add_argument("--json", action="store_true")
    create = commands.add_parser("create")
    create.add_argument("--clone", required=True)
    create.add_argument("--branch", required=True)
    create.add_argument("--products")
    push_branch = commands.add_parser("push-branch")
    push_branch.add_argument("--clone", required=True)
    push_branch.add_argument("--branch", required=True)
    join = commands.add_parser("join")
    join.add_argument("--clone", required=True)
    join.add_argument("--folder", required=True)
    join.add_argument("--workdir", required=True)
    link = commands.add_parser("link")
    link.add_argument("--workdir", required=True)
    link.add_argument("--clone", required=True)
    link.add_argument("--folder", required=True)
    add = commands.add_parser("add-product")
    add.add_argument("--workdir", required=True)
    add.add_argument("--clone", required=True)
    add.add_argument("--folder", required=True)
    add.add_argument("--skills")
    add.add_argument("--name")
    add.add_argument("--folders", help="the repo's names for the shared folders, e.g. testing-knowledge=testing")
    unlink = commands.add_parser("unlink")
    unlink.add_argument("--workdir", required=True)
    preview = commands.add_parser("project-json")
    preview.add_argument("--workdir", required=True)
    return parser.parse_args(argv)


def run(arguments):
    command = arguments.command
    if command == "branches":
        return command_branches(arguments.url)
    if command == "clone":
        return command_clone(arguments.url, arguments.dir, arguments.branch)
    if command == "products":
        return command_products(arguments.clone, arguments.json)
    if command == "create":
        return command_create(arguments.clone, arguments.branch, arguments.products)
    if command == "push-branch":
        return command_push_branch(arguments.clone, arguments.branch)
    if command == "join":
        return command_join(arguments.clone, arguments.folder, arguments.workdir)
    if command == "link":
        return command_link(arguments.workdir, arguments.clone, arguments.folder)
    if command == "add-product":
        return command_add_product(arguments.workdir, arguments.clone, arguments.folder, arguments.skills,
                                   arguments.name, arguments.folders)
    if command == "unlink":
        return command_unlink(arguments.workdir)
    return command_project_json(arguments.workdir)


def main(argv):
    pl.guard_output()
    arguments = parse_arguments(argv)
    try:
        return run(arguments)
    except (TeamRepoError, knowledge_sync.SyncError, pl.LinkError, git_hosts.HostError) as error:
        print(f"error: {error}", file=sys.stderr)
        if isinstance(error, git_hosts.HostError):
            return EXIT_GIT
        return getattr(error, "exit_code", EXIT_CONFIG)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
