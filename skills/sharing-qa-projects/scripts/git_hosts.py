#!/usr/bin/env python3
"""Where a team knowledge repo lives and how a pull request is opened there.

Used by team_repo.py and knowledge_sync.py; not run on its own.

A repo URL tells the host kind:
  github            github.com or a GitHub Enterprise host (*.ghe.com, or sharedRepo.host)
  bitbucket-cloud   bitbucket.org (SSH host ssh.bitbucket.org)
  bitbucket-server  a self-hosted Bitbucket (scm/ paths, port 7999)
  gitlab            gitlab.com or a host with "gitlab" in its name (or sharedRepo.host)
  local             a folder or file:// URL (a bare repo on this disk, used for tests)
  other             any other git server

Pull requests go through the host's REST API with the user's own token from
~/.claude/environments/.env.local (user level, read through env_secrets.py,
never printed):
  github            the gh CLI when it is signed in, else GITHUB_TOKEN
  bitbucket-cloud   BITBUCKET_EMAIL + BITBUCKET_API_TOKEN (an Atlassian API token)
  gitlab            GITLAB_TOKEN (a personal access token with api scope)
Without a token (or on bitbucket-server and other) nothing is called: the
branch is pushed and the link to open the pull request is printed for the user.
On a `local` repo there are no pull requests: a knowledge branch that isn't
merged into the team branch counts as an open one, and merging it is a git merge.

Every call that reaches a server (git fetch/push/clone/ls-remote, gh, the
REST APIs) waits at most QA_AGENT_NETWORK_TIMEOUT seconds (default 120; set
it higher for a slow network or a big first clone) and never waits for a
password nobody sees: git runs with GIT_TERMINAL_PROMPT=0 and, unless the
user already chose an ssh command (GIT_SSH_COMMAND, GIT_SSH or
core.sshCommand), ssh runs with BatchMode=yes. A server that doesn't answer
in time stops the command with NetworkTimeout ("check VPN/access").

Stdlib only, works on macOS system Python 3.9.
"""
import base64
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS.parent.parent / "configure-project" / "scripts"))
import env_secrets  # noqa: E402

KNOWLEDGE_BRANCH_PREFIX = "knowledge/"
NETWORK_TIMEOUT_ENV = "QA_AGENT_NETWORK_TIMEOUT"
NETWORK_TIMEOUT_DEFAULT = 120

GITHUB = "github"
BITBUCKET_CLOUD = "bitbucket-cloud"
BITBUCKET_SERVER = "bitbucket-server"
GITLAB = "gitlab"
LOCAL = "local"
OTHER = "other"
HOST_KINDS = (GITHUB, BITBUCKET_CLOUD, BITBUCKET_SERVER, GITLAB, LOCAL, OTHER)

ACCESS_HINT = {
    GITHUB: "check that your SSH key is added to your GitHub account (Settings > SSH and GPG keys), "
            "or for HTTPS sign in with a personal access token (e.g. `gh auth login`), and that you "
            "have access to the repo",
    BITBUCKET_CLOUD: "check that your SSH key is added to Bitbucket (Personal settings > SSH keys), or for "
                     "HTTPS use your Atlassian account email with an API token, and that your workspace "
                     "gives you access to the repo",
    BITBUCKET_SERVER: "check that your SSH key is added to your Bitbucket profile (SSH keys), or for HTTPS "
                      "an HTTP access token, and that the project gives you access; SSH often uses port 7999",
    GITLAB: "check that your SSH key is added to GitLab (Preferences > SSH Keys), or for HTTPS use a "
            "personal access token, and that you are a member of the project",
    LOCAL: "check that the folder exists and is a git repository",
    OTHER: "check your SSH key or HTTPS credentials for this host and your access to the repo",
}

PUSH_HINT = {
    GITHUB: "a branch ruleset or protection may block this push; ask a repo admin",
    BITBUCKET_CLOUD: "branch restrictions may block this push; ask a repo admin",
    BITBUCKET_SERVER: "branch permissions may block this push; ask a project admin",
    GITLAB: "a protected branch rule may block this push; ask a maintainer",
    LOCAL: "check that you can write to the folder",
    OTHER: "the server may restrict pushes; ask a repo admin",
}

TOKEN_NAMES = {
    GITHUB: ["GITHUB_TOKEN"],
    BITBUCKET_CLOUD: ["BITBUCKET_EMAIL", "BITBUCKET_API_TOKEN"],
    GITLAB: ["GITLAB_TOKEN"],
}


class HostError(Exception):
    """A host call failed; the message never holds a token."""


class NetworkTimeout(HostError):
    """A server didn't answer within the network timeout."""

    def __init__(self, what, seconds):
        super().__init__(timeout_message(what, seconds))
        self.seconds = seconds


# ---------------------------------------------------------------- network calls

def network_timeout():
    """Seconds one network call may take: QA_AGENT_NETWORK_TIMEOUT when it is a positive number, else 120."""
    text = os.environ.get(NETWORK_TIMEOUT_ENV, "").strip()
    if text.isdigit() and int(text) > 0:
        return int(text)
    return NETWORK_TIMEOUT_DEFAULT


def timeout_message(what, seconds, hint=True):
    """The one message every network timeout stops with.

    hint False leaves out QA_AGENT_NETWORK_TIMEOUT: the session-start hook has
    its own shorter limit that the variable can't raise.
    """
    message = f"{what}: the server didn't answer in {seconds} s: check the VPN and your access to the repo"
    if not hint:
        return message + "; the next session tries again"
    return message + f", then try again (on a slow network set {NETWORK_TIMEOUT_ENV} to more seconds, e.g. 300)"


def capped_timeout(timeout=None):
    """The network timeout, or `timeout` when that is shorter (a caller with its own budget)."""
    seconds = network_timeout()
    if timeout is not None:
        seconds = max(1, min(seconds, int(timeout)))
    return seconds


def user_ssh_command(cwd=None):
    """True when the user chose how git runs ssh (env or core.sshCommand); then BatchMode isn't forced."""
    if os.environ.get("GIT_SSH_COMMAND") or os.environ.get("GIT_SSH"):
        return True
    command = ["git"]
    if cwd is not None and Path(cwd).is_dir():
        command += ["-C", str(cwd)]
    try:
        result = subprocess.run(command + ["config", "--get", "core.sshCommand"], capture_output=True,
                                text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return bool(result.stdout.strip())


def git_environment(cwd=None):
    """The environment for git and gh: no hidden password prompts, ssh in batch mode unless the user set it up."""
    environment = dict(os.environ)
    environment["GIT_TERMINAL_PROMPT"] = "0"
    environment.setdefault("GCM_INTERACTIVE", "never")
    environment.setdefault("GH_PROMPT_DISABLED", "1")
    if not user_ssh_command(cwd):
        environment["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return environment


def run_network(command, what, cwd=None, timeout=None):
    """Runs a git or gh command that reaches a server; NetworkTimeout when it doesn't answer in time.

    `what` names the call in the message ("fetch from URL"); `cwd` is the
    clone whose core.sshCommand counts; `timeout` caps the wait below the
    network timeout (the session-start hook), never above it.
    """
    seconds = capped_timeout(timeout)
    # Its own process group, so a timeout also stops what git started (ssh, a
    # credential helper), and no terminal, so nothing can ask for a password.
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, env=git_environment(cwd), start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired as error:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()
        process.communicate()
        raise NetworkTimeout(what, seconds) from error
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


@dataclass
class PullRequest:
    """One open pull request (or, on a local repo, one unmerged knowledge branch)."""
    number: str
    title: str
    author: str
    source: str
    url: str


# ---------------------------------------------------------------- URLs

def is_local_url(url):
    """True for a folder path or a file:// URL."""
    text = (url or "").strip()
    if text.startswith("file://"):
        return True
    if text.startswith(("/", "~", "./", "../")):
        return True
    return False


def local_path(url):
    """The folder of a local repo URL."""
    text = url.strip()
    if text.startswith("file://"):
        text = text[len("file://"):]
    return Path(os.path.expanduser(text)).resolve()


def current_ssh_host(url):
    """Bitbucket Cloud's SSH host is ssh.bitbucket.org; the old bitbucket.org refuses SSH."""
    text = (url or "").strip()
    text = re.sub(r"^([\w.-]+@)bitbucket\.org:", r"\1ssh.bitbucket.org:", text)
    return re.sub(r"^ssh://([\w.-]+@)bitbucket\.org([:/])", r"ssh://\1ssh.bitbucket.org\2", text)


def browser_link_to_clone_url(url):
    """A link copied from the browser (.../src/main/, .../tree/main) turned into the HTTPS clone URL; others unchanged."""
    text = (url or "").strip()
    match = re.match(r"^https://(bitbucket\.org|github\.com|gitlab\.com)/([^/]+)/([^/]+?)(\.git)?(/.+)$", text)
    if not match:
        return text
    host, owner, repo = match.group(1), match.group(2), match.group(3)
    return f"https://{host}/{owner}/{repo}.git"


def normalise_url(url):
    """The URL to clone: browser links turned into clone URLs, Bitbucket's current SSH host."""
    if is_local_url(url):
        return str(local_path(url))
    return current_ssh_host(browser_link_to_clone_url(url))


def remote_key(url):
    """host/path of a clone URL, the same for its SSH and HTTPS forms."""
    if is_local_url(url):
        return f"local{local_path(url)}"
    text = (url or "").strip().rstrip("/")
    if text.endswith(".git"):
        text = text[:-4]
    scheme = re.match(r"^[a-z+]+://", text)
    if scheme:
        rest = text[scheme.end():]
        host_part, _, path = rest.partition("/")
    else:
        host_part, _, path = text.partition(":")
    host = host_part.rsplit("@", 1)[-1].split(":", 1)[0].lower()
    if host == "ssh.bitbucket.org":
        host = "bitbucket.org"
    if path.startswith("scm/"):
        path = path[len("scm/"):]
    if re.match(r"^\d+/", path):
        path = path.split("/", 1)[1]
    return f"{host}/{path.lower()}"


def same_remote(first, second):
    """True when two URLs name the same repo."""
    return remote_key(first) == remote_key(second)


def host_and_path(url):
    """(host, owner/repo path with original case) of a remote URL."""
    text = url.strip().rstrip("/")
    if text.endswith(".git"):
        text = text[:-4]
    scheme = re.match(r"^[a-z+]+://", text)
    if scheme:
        rest = text[scheme.end():]
        host_part, _, path = rest.partition("/")
    else:
        host_part, _, path = text.partition(":")
    host = host_part.rsplit("@", 1)[-1].split(":", 1)[0].lower()
    if host == "ssh.bitbucket.org":
        host = "bitbucket.org"
    if path.startswith("scm/"):
        path = path[len("scm/"):]
    return host, path


def host_kind(url, override=None):
    """One of HOST_KINDS; `override` (sharedRepo.host) wins when it is one of them."""
    if override in HOST_KINDS:
        return override
    if is_local_url(url):
        return LOCAL
    host, _path = host_and_path(url)
    if host == "github.com" or host.endswith(".ghe.com"):
        return GITHUB
    if host == "bitbucket.org":
        return BITBUCKET_CLOUD
    if "bitbucket" in host or "/scm/" in url or ":7999/" in url:
        return BITBUCKET_SERVER
    if "gitlab" in host:
        return GITLAB
    return OTHER


def remote_branches(url):
    """(default branch or None, sorted branch names) read with git ls-remote."""
    result = run_network(["git", "ls-remote", "--symref", url, "HEAD", "refs/heads/*"], f"reading {url}")
    if result.returncode != 0:
        raise HostError(f"can't read {url}: {result.stderr.strip()}\nhint: {ACCESS_HINT[host_kind(url)]}")
    default = None
    branches = []
    for line in result.stdout.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            default = line.split()[1].replace("refs/heads/", "")
        elif "\trefs/heads/" in line:
            branches.append(line.split("\trefs/heads/", 1)[1])
    return default, sorted(branches)


def new_pull_request_link(url, kind, source, target):
    """The page where the user opens the pull request by hand, or None when the host has none."""
    if kind == LOCAL:
        return None
    host, path = host_and_path(url)
    quoted_source = urllib.parse.quote(source, safe="/")
    quoted_target = urllib.parse.quote(target, safe="/")
    if kind == GITHUB:
        return f"https://{host}/{path}/compare/{quoted_target}...{quoted_source}?expand=1"
    if kind == BITBUCKET_CLOUD:
        return f"https://bitbucket.org/{path}/pull-requests/new?source={quoted_source}&dest={quoted_target}"
    if kind == GITLAB:
        return (f"https://{host}/{path}/-/merge_requests/new?merge_request%5Bsource_branch%5D={quoted_source}"
                f"&merge_request%5Btarget_branch%5D={quoted_target}")
    if kind == BITBUCKET_SERVER:
        parts = path.split("/")
        if len(parts) == 2:
            return (f"https://{host}/projects/{parts[0]}/repos/{parts[1]}/pull-requests?create"
                    f"&sourceBranch=refs/heads/{quoted_source}&targetBranch=refs/heads/{quoted_target}")
    return None


# ---------------------------------------------------------------- tokens and HTTP

def user_token(name):
    """A value from the user-level .env.local only (never the product's), or None."""
    values = env_secrets.parse(env_secrets.user_file())
    return values.get(name) or None


def missing_token_names(kind):
    """The user-level names this host needs that aren't set (empty when it needs none or all are set)."""
    names = TOKEN_NAMES.get(kind, [])
    return [name for name in names if not user_token(name)]


def gh_ready(url, timeout=None):
    """True when the gh CLI is installed and signed in to the repo's host (github.com or a GitHub Enterprise one)."""
    if not shutil.which("gh"):
        return False
    host, _path = host_and_path(url)
    result = run_network(["gh", "auth", "status", "--hostname", host], f"gh auth status for {host}",
                         timeout=timeout)
    return result.returncode == 0


def gh_repo(url):
    """The --repo value for gh: OWNER/REPO on github.com, HOST/OWNER/REPO on GitHub Enterprise.

    Without the host, gh would look for the repo on its default host
    (github.com or GH_HOST), not on the one the team repo lives on.
    """
    host, path = host_and_path(url)
    if host == "github.com":
        return path
    return f"{host}/{path}"


def http_json(method, url, headers, body=None, timeout=None):
    """Calls a JSON API and returns the parsed answer; errors name the status, never the token.

    Waits at most the network timeout, or `timeout` when that is shorter.
    """
    seconds = capped_timeout(timeout)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    for key, value in headers.items():
        request.add_header(key, value)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=seconds) as response:
            text = response.read().decode("utf-8")
    except (socket.timeout, TimeoutError) as error:
        raise NetworkTimeout(f"{method} {url.split('?')[0]}", seconds) from error
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:300]
        raise HostError(f"{method} {url.split('?')[0]} answered {error.code}: {detail}") from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, (socket.timeout, TimeoutError)):
            raise NetworkTimeout(f"{method} {url.split('?')[0]}", seconds) from error
        raise HostError(f"{method} {url.split('?')[0]} failed: {error.reason}") from error
    if not text:
        return {}
    return json.loads(text)


def bitbucket_headers():
    """Basic auth from BITBUCKET_EMAIL and BITBUCKET_API_TOKEN."""
    pair = f"{user_token('BITBUCKET_EMAIL')}:{user_token('BITBUCKET_API_TOKEN')}"
    return {"Authorization": "Basic " + base64.b64encode(pair.encode("utf-8")).decode("ascii")}


def github_api_base(host):
    """api.github.com, or a GitHub Enterprise host's /api/v3."""
    if host == "github.com":
        return "https://api.github.com"
    return f"https://{host}/api/v3"


def gitlab_project_api(url):
    """https://<host>/api/v4/projects/<url-encoded path>."""
    host, path = host_and_path(url)
    return f"https://{host}/api/v4/projects/{urllib.parse.quote(path, safe='')}"


# ---------------------------------------------------------------- opening a pull request

def open_pull_request(url, kind, source, target, title, description):
    """Opens a pull request; returns (link or None, how). Raises HostError when the host call fails.

    `how` says what happened: "opened" (through the API or gh), or "link" (no
    token: the user opens it from the printed link), or "branch" (local repo:
    the pushed branch is the request).
    """
    if kind == LOCAL:
        return None, "branch"
    if kind == GITHUB and gh_ready(url):
        result = run_network(["gh", "pr", "create", "--repo", gh_repo(url), "--base", target, "--head", source,
                              "--title", title, "--body", description], "gh pr create")
        if result.returncode != 0:
            raise HostError(f"gh pr create failed: {result.stderr.strip()}")
        return result.stdout.strip().splitlines()[-1], "opened"
    if missing_token_names(kind) or kind not in TOKEN_NAMES:
        return new_pull_request_link(url, kind, source, target), "link"
    host, path = host_and_path(url)
    if kind == GITHUB:
        answer = http_json("POST", f"{github_api_base(host)}/repos/{path}/pulls",
                           {"Authorization": f"Bearer {user_token('GITHUB_TOKEN')}"},
                           {"title": title, "head": source, "base": target, "body": description})
        return answer.get("html_url"), "opened"
    if kind == BITBUCKET_CLOUD:
        answer = http_json("POST", f"https://api.bitbucket.org/2.0/repositories/{path}/pullrequests",
                           bitbucket_headers(),
                           {"title": title, "description": description, "close_source_branch": True,
                            "source": {"branch": {"name": source}},
                            "destination": {"branch": {"name": target}}})
        return ((answer.get("links") or {}).get("html") or {}).get("href"), "opened"
    answer = http_json("POST", f"{gitlab_project_api(url)}/merge_requests",
                       {"PRIVATE-TOKEN": user_token("GITLAB_TOKEN")},
                       {"source_branch": source, "target_branch": target, "title": title,
                        "description": description, "remove_source_branch": True})
    return answer.get("web_url"), "opened"


# ---------------------------------------------------------------- listing and merging

def unmerged_knowledge_branches(clone, target):
    """Knowledge branches on origin not merged into the team branch (the plain-git view of open requests)."""
    result = subprocess.run(["git", "-C", str(clone), "for-each-ref", "--format=%(refname:short)|%(authorname)|%(subject)",
                             f"refs/remotes/origin/{KNOWLEDGE_BRANCH_PREFIX}"],
                            capture_output=True, text=True)
    found = []
    for line in result.stdout.splitlines():
        ref, author, subject = (line.split("|", 2) + ["", ""])[:3]
        merged = subprocess.run(["git", "-C", str(clone), "merge-base", "--is-ancestor", ref, f"origin/{target}"],
                                capture_output=True)
        if merged.returncode == 0:
            continue
        branch = ref[len("origin/"):]
        found.append(PullRequest(number=branch, title=subject, author=author, source=branch, url=""))
    return found


def list_pull_requests(url, kind, clone, target, timeout=None):
    """Open pull requests into the team branch whose source is a knowledge branch.

    Returns (requests, how): how is "api", "gh" or "git" (unmerged knowledge
    branches, when there is no API or no token). `timeout` caps every host
    call below the network timeout (the session-start hook's budget).
    """
    host, path = host_and_path(url) if kind != LOCAL else ("", "")
    if kind == GITHUB and gh_ready(url, timeout):
        result = run_network(["gh", "pr", "list", "--repo", gh_repo(url), "--base", target, "--state", "open",
                              "--json", "number,title,author,headRefName,url"], "gh pr list", timeout=timeout)
        if result.returncode != 0:
            raise HostError(f"gh pr list failed: {result.stderr.strip()}")
        requests = []
        for entry in json.loads(result.stdout or "[]"):
            if entry["headRefName"].startswith(KNOWLEDGE_BRANCH_PREFIX):
                requests.append(PullRequest(str(entry["number"]), entry["title"],
                                            (entry.get("author") or {}).get("login", ""),
                                            entry["headRefName"], entry["url"]))
        return requests, "gh"
    if kind not in TOKEN_NAMES or missing_token_names(kind):
        return unmerged_knowledge_branches(clone, target), "git"
    requests = []
    if kind == GITHUB:
        query = urllib.parse.urlencode({"state": "open", "base": target, "per_page": 50})
        answer = http_json("GET", f"{github_api_base(host)}/repos/{path}/pulls?{query}",
                           {"Authorization": f"Bearer {user_token('GITHUB_TOKEN')}"}, timeout=timeout)
        for entry in answer:
            source = entry["head"]["ref"]
            if source.startswith(KNOWLEDGE_BRANCH_PREFIX):
                requests.append(PullRequest(str(entry["number"]), entry["title"], entry["user"]["login"],
                                            source, entry["html_url"]))
    elif kind == BITBUCKET_CLOUD:
        query = urllib.parse.urlencode({"state": "OPEN", "pagelen": 50})
        answer = http_json("GET", f"https://api.bitbucket.org/2.0/repositories/{path}/pullrequests?{query}",
                           bitbucket_headers(), timeout=timeout)
        for entry in answer.get("values", []):
            source = entry["source"]["branch"]["name"]
            if entry["destination"]["branch"]["name"] == target and source.startswith(KNOWLEDGE_BRANCH_PREFIX):
                requests.append(PullRequest(str(entry["id"]), entry["title"],
                                            (entry.get("author") or {}).get("display_name", ""), source,
                                            ((entry.get("links") or {}).get("html") or {}).get("href", "")))
    else:
        query = urllib.parse.urlencode({"state": "opened", "target_branch": target, "per_page": 50})
        answer = http_json("GET", f"{gitlab_project_api(url)}/merge_requests?{query}",
                           {"PRIVATE-TOKEN": user_token("GITLAB_TOKEN")}, timeout=timeout)
        for entry in answer:
            source = entry["source_branch"]
            if source.startswith(KNOWLEDGE_BRANCH_PREFIX):
                requests.append(PullRequest(str(entry["iid"]), entry["title"],
                                            (entry.get("author") or {}).get("username", ""), source,
                                            entry.get("web_url", "")))
    return requests, "api"


def merge_pull_request(url, kind, number):
    """Merges one pull request through the host. Raises HostError when it can't."""
    host, path = host_and_path(url)
    if kind == GITHUB and gh_ready(url):
        result = run_network(["gh", "pr", "merge", number, "--repo", gh_repo(url), "--merge", "--delete-branch"],
                             "gh pr merge")
        if result.returncode != 0:
            raise HostError(f"gh pr merge failed: {result.stderr.strip()}")
        return
    if kind not in TOKEN_NAMES or missing_token_names(kind):
        raise HostError("no API access for this host: merge it on the host's page, or use --via-git on a plain repo")
    if kind == GITHUB:
        http_json("PUT", f"{github_api_base(host)}/repos/{path}/pulls/{number}/merge",
                  {"Authorization": f"Bearer {user_token('GITHUB_TOKEN')}"}, {"merge_method": "merge"})
    elif kind == BITBUCKET_CLOUD:
        http_json("POST", f"https://api.bitbucket.org/2.0/repositories/{path}/pullrequests/{number}/merge",
                  bitbucket_headers(), {"type": "pullrequest", "close_source_branch": True,
                                        "merge_strategy": "merge_commit"})
    else:
        http_json("PUT", f"{gitlab_project_api(url)}/merge_requests/{number}/merge",
                  {"PRIVATE-TOKEN": user_token("GITLAB_TOKEN")}, {"should_remove_source_branch": True})


def pull_requests_supported(kind, url):
    """'api', 'link' or 'git': how pull requests work for this repo on this machine."""
    if kind == LOCAL:
        return "git"
    if kind == GITHUB and gh_ready(url):
        return "api"
    if kind in TOKEN_NAMES and not missing_token_names(kind):
        return "api"
    return "link"


def describe_access(kind, url) -> str:
    """One line on how pull requests will be opened for this repo on this machine."""
    support = pull_requests_supported(kind, url)
    if support == "git":
        return "local repo: a pushed knowledge branch is the request; merging is a git merge"
    if support == "api":
        return "pull requests are opened and merged through the host's API with your token"
    names = missing_token_names(kind)
    if names:
        return ("no token yet (" + ", ".join(names) + " in ~/.claude/environments/.env.local): "
                "the branch is pushed and you open the pull request from the printed link")
    return "this host has no API support here: the branch is pushed and you open the pull request yourself"
