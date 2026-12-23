#!/usr/bin/env python3
"""Finds this machine's product names in the QA_Agent repo. Never changes anything.

QA_Agent's skills and agents must stay product-agnostic: whatever is true for
one product belongs in that product's working directory. A session opened in a
product's folder edits the symlinked skills without seeing the repo's
CLAUDE.md, so product names can slip in. This script reads the names this
user's own product configs use and looks for them in the repo, so the check
itself holds no product name.

Usage:
  product_terms.py --staged   lines added in the staged changes (the pre-commit hook);
                              exit 1 and list them when any is found
  product_terms.py --tree     every tracked or new file in the repo (checking-qa-agent);
                              exit 1 and list them when any is found
  product_terms.py --terms    print the terms that are looked for

Terms come from every product config in ~/.claude/environments: the product
name, the Jira connector name, the hostnames of its URLs and Jira site, the
1Password vault names, the Jira ticket prefixes (as PREFIX-123) and the home
folder path. In CHANGELOG.md --tree checks only `## Unreleased` (released
entries are history).
A deliberate exception: commit with `git commit --no-verify`.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[3]
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
ENV_DIR = CLAUDE_DIR / "environments"
SHARED_FILES = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json",
                "qa-agent-migrations.json", "qa-agent-updates.json", "qa-agent-preferences.json",
                "project-repo.json"}

# Hostnames every product may use; they say nothing about one product.
GENERIC_HOSTS = {"github.com", "gitlab.com", "bitbucket.org", "localhost", "127.0.0.1",
                 "mcp.atlassian.com", "api.atlassian.com", "example.com", "example.org",
                 # The git hosts' own SSH and API hostnames (a team repo URL may use them).
                 "ssh.github.com", "api.github.com", "altssh.gitlab.com", "ssh.bitbucket.org",
                 "altssh.bitbucket.org", "api.bitbucket.org"}
# Shared hosting and SaaS domains: a product's subdomain on them names the product,
# the domain itself doesn't.
SHARED_DOMAINS = {"atlassian.net", "atlassian.com", "github.com", "github.io", "gitlab.com",
                  "bitbucket.org", "amazonaws.com", "cloudfront.net", "azurewebsites.net",
                  "herokuapp.com", "vercel.app", "netlify.app", "web.app", "firebaseapp.com",
                  "appspot.com", "run.app", "onrender.com", "example.com", "example.org"}
# Words too common to block even when a product is named after them.
GENERIC_WORDS = {"app", "api", "web", "test", "demo", "stage", "staging", "acme", "example"}
# The ticket prefix the repo's examples use.
EXAMPLE_PREFIXES = {"ABC"}
# Files whose released sections are history: --tree checks only the part before
# the first released version heading (## 1.2.0).
HISTORY_FILES = {"CHANGELOG.md"}
RELEASED_HEADING = re.compile(r"^## (?!Unreleased)")
MIN_LENGTH = 3


def product_configs():
    """Every product config on this machine, as parsed JSON."""
    if not ENV_DIR.is_dir():
        return []
    configs = []
    for path in sorted(ENV_DIR.glob("*.json")):
        if path.name in SHARED_FILES:
            continue
        try:
            configs.append(json.loads(path.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    return configs


def string_values(node):
    """Every string inside a JSON value."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from string_values(value)
    elif isinstance(node, list):
        for value in node:
            yield from string_values(value)


def hostname_of(text):
    """The hostname of a URL or an SSH git address, or None."""
    ssh_match = re.match(r"^[\w.-]+@([\w.-]+):", text)
    if ssh_match:
        return ssh_match.group(1).lower()
    if "://" not in text:
        return None
    return (urlparse(text).hostname or "").lower() or None


def is_generic_host(host):
    if host in GENERIC_HOSTS:
        return True
    return host.endswith(".example.com") or host.endswith(".example.org")


def words_from(config):
    """Plain names: product, Jira connector, vaults, hostnames."""
    words = set()
    words.add(str(config.get("product") or ""))
    jira = config.get("jira") or {}
    words.add(str(jira.get("connector") or ""))
    site = str(jira.get("site") or "")
    if "." in site:
        words.add(hostname_of("https://" + site) or "")
    for vault_holder in (config.get("secrets") or {}, (config.get("api") or {}).get("publish") or {}):
        one_password = vault_holder.get("onePassword") or {}
        words.add(str(one_password.get("vault") or ""))
    for text in string_values(config):
        host = hostname_of(text)
        if host and not is_generic_host(host):
            words.add(host)
            domain = base_domain(host)
            if domain not in SHARED_DOMAINS:
                words.add(domain)
    return words


def base_domain(host):
    """The last two labels of a hostname (api.acme.example.net -> example.net), so other subdomains match too."""
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    return ".".join(labels[-2:])


def collect_terms():
    """(words, ticket prefixes) to look for."""
    words = set()
    prefixes = set()
    for config in product_configs():
        words |= words_from(config)
        for prefix in config.get("ticketPrefixes") or []:
            prefix = str(prefix).strip().upper()
            if prefix and prefix not in EXAMPLE_PREFIXES:
                prefixes.add(prefix)
    kept_words = set()
    for word in words:
        word = word.strip()
        if len(word) < MIN_LENGTH:
            continue
        if word.lower() in GENERIC_WORDS:
            continue
        kept_words.add(word)
    home = str(Path.home())
    if home not in ("/", ""):
        kept_words.add(home)
    return kept_words, prefixes


def build_pattern(words, prefixes):
    """One case-insensitive pattern; None when there is nothing to look for."""
    parts = []
    for word in sorted(words, key=len, reverse=True):
        parts.append(r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])")
    for prefix in sorted(prefixes):
        parts.append(r"(?<![A-Za-z0-9])" + re.escape(prefix) + r"-\d+")
    if not parts:
        return None
    return re.compile("|".join(parts), re.IGNORECASE)


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)


def staged_matches(pattern):
    """(file, line number, found text) for every added line in the staged diff."""
    diff = git("diff", "--cached", "--unified=0", "--no-color", "--no-ext-diff").stdout
    matches = []
    current_file = None
    line_number = 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current_file = line[6:] if line.startswith("+++ b/") else None
            continue
        hunk = re.match(r"^@@ -\S+ \+(\d+)", line)
        if hunk:
            line_number = int(hunk.group(1))
            continue
        if current_file is None:
            continue
        if line.startswith("+"):
            found = pattern.search(line[1:])
            if found:
                matches.append((current_file, line_number, found.group(0)))
            line_number += 1
    return matches


def tree_matches(pattern):
    """(file, line number, found text) in every tracked or new, not ignored file."""
    listed = git("ls-files", "--cached", "--others", "--exclude-standard").stdout.splitlines()
    matches = []
    for relative in listed:
        path = REPO / relative
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        is_history = Path(relative).name in HISTORY_FILES
        for number, line in enumerate(text.splitlines(), start=1):
            if is_history and RELEASED_HEADING.match(line):
                break
            found = pattern.search(line)
            if found:
                matches.append((relative, number, found.group(0)))
    return matches


def find(mode):
    """Matches for 'staged' or 'tree'; an empty list when no product config exists."""
    words, prefixes = collect_terms()
    pattern = build_pattern(words, prefixes)
    if pattern is None:
        return []
    if mode == "staged":
        return staged_matches(pattern)
    return tree_matches(pattern)


def print_matches(matches, heading):
    print(heading)
    for file_name, number, found in matches:
        print(f"  {file_name}:{number}  {found}")


def main():
    if "--terms" in sys.argv:
        words, prefixes = collect_terms()
        for word in sorted(words):
            print(word)
        for prefix in sorted(prefixes):
            print(f"{prefix}-<number>")
        return 0
    if "--staged" in sys.argv:
        matches = find("staged")
        if matches:
            print_matches(matches, "QA_Agent must stay product-agnostic. These added lines name a product "
                                   "from your configs; use a neutral example (Acme, ABC-123, acme.atlassian.net) "
                                   "or move the rule to that product's project skill:")
            print("A deliberate exception: git commit --no-verify")
            return 1
        return 0
    if "--tree" in sys.argv:
        matches = find("tree")
        if matches:
            print_matches(matches, "Product names from your configs found in the QA_Agent repo:")
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
