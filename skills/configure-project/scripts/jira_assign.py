#!/usr/bin/env python3
"""Assigns a Jira ticket to you through the Jira REST API, with your own API
token, so the ticket's history shows only you (no connector label).

Used when the `assignTicket` preference is `api`, and only after the user said
yes to "Assign ABC-123 to you?" (configure-project references/preferences.md,
"At the start of a ticket test: who the ticket is assigned to").

Secrets, both in your user-level file ~/.claude/environments/.env.local (read
through env_secrets.py, never printed):
  JIRA_<SITE>_EMAIL       the e-mail you sign in to the Jira site with
  JIRA_<SITE>_API_TOKEN   an API token created for that account at
                          https://id.atlassian.com/manage-profile/security/api-tokens

<SITE> is the site's host name without ".atlassian.net", in capitals, with
every character other than a letter or a digit turned into "_":
  acme.atlassian.net       -> JIRA_ACME_EMAIL, JIRA_ACME_API_TOKEN
  acme-labs.atlassian.net  -> JIRA_ACME_LABS_EMAIL, JIRA_ACME_LABS_API_TOKEN
  jira.acme.com            -> JIRA_JIRA_ACME_COM_EMAIL, JIRA_JIRA_ACME_COM_API_TOKEN
They go in through the file, never a prompt (run by the agent there is no
terminal): after the user's yes, `env_secrets.py add-names NAME... --user
--confirmed` writes empty lines, `env_secrets.py edit --user --name NAME`
opens the user's own file at the first one, the user types the values, and
the agent checks the names (configure-project references/testing-knowledge.md,
"Filling in missing secrets").

Usage:
  jira_assign.py names --site acme.atlassian.net          the two secret names for the site
  jira_assign.py whoami --site acme.atlassian.net         checks the secrets: prints who you are
  jira_assign.py assign ABC-123 --site acme.atlassian.net assigns ABC-123 to you

--site takes a host name or any URL on the site (a ticket link works). It
may stand before or after the command and the ticket key.

Exit codes: 0 done (also --help); 1 Jira refused, couldn't be reached or
answered something that isn't JSON (the message says why); 2 wrong usage; 3 a secret is missing (the message says which and how to
add it). Stdlib only, works on macOS system Python 3.9.
"""
import argparse
import base64
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env_secrets  # noqa: E402  (sits next to this script)

TOKEN_PAGE = "https://id.atlassian.com/manage-profile/security/api-tokens"
ATLASSIAN_SUFFIX = ".atlassian.net"
TICKET_KEY = re.compile(r"^[A-Z][A-Z0-9_]*-[0-9]+$")
TIMEOUT_SECONDS = 30

EXIT_OK = 0
EXIT_JIRA_ERROR = 1
EXIT_USAGE = 2
EXIT_MISSING_SECRET = 3


class JiraError(Exception):
    """Jira answered with an error, or couldn't be reached."""


class Credentials:
    """The e-mail and API token for one Jira site. The token is never printed."""

    def __init__(self, email, token):
        self.email = email
        self.token = token

    def authorization_header(self):
        pair = f"{self.email}:{self.token}".encode("utf-8")
        return "Basic " + base64.b64encode(pair).decode("ascii")


def site_host(site):
    """The host name from a host name or a URL: acme.atlassian.net."""
    text = site.strip()
    if "://" not in text:
        text = "https://" + text
    host = urllib.parse.urlparse(text).hostname
    if not host:
        raise ValueError(f"can't read a host name from {site!r}")
    return host.lower()


def site_key(host):
    """The <SITE> part of the secret names: ACME for acme.atlassian.net."""
    name = host
    if name.endswith(ATLASSIAN_SUFFIX):
        name = name[: -len(ATLASSIAN_SUFFIX)]
    return re.sub(r"[^A-Za-z0-9]", "_", name).upper()


def secret_names(host):
    """(e-mail name, token name) for the site."""
    key = site_key(host)
    return f"JIRA_{key}_EMAIL", f"JIRA_{key}_API_TOKEN"


def read_credentials(host):
    """The site's credentials from the user-level .env.local, or None with a message when one is missing."""
    email_name, token_name = secret_names(host)
    email = env_secrets.get(email_name)
    token = env_secrets.get(token_name)
    missing = []
    if not email:
        missing.append(email_name)
    if not token:
        missing.append(token_name)
    if not missing:
        return Credentials(email, token)
    print(f"Missing in {env_secrets.user_file()}: {', '.join(missing)}", file=sys.stderr)
    script = "~/.claude/skills/configure-project/scripts/env_secrets.py"
    present = env_secrets.parse(env_secrets.user_file())
    absent = [name for name in missing if name not in present]
    print("Fill them in through the file (ask the user first; they type the values, the agent checks the "
          "names):", file=sys.stderr)
    if absent:
        print(f"  python3 -I {script} add-names {' '.join(absent)} --user --confirmed", file=sys.stderr)
    print(f"  python3 -I {script} edit --user --name {missing[0]}", file=sys.stderr)
    print(f"{email_name} is the e-mail you sign in to {host} with.", file=sys.stderr)
    print(f"{token_name} is an API token created for that account here:", file=sys.stderr)
    print(f"  {TOKEN_PAGE}", file=sys.stderr)
    return None


def call_jira(host, credentials, method, path, body=None):
    """One Jira REST call. Returns the parsed JSON answer, or None for an empty one."""
    data = None
    headers = {
        "Authorization": credentials.authorization_header(),
        "Accept": "application/json",
    }
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"https://{host}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read()
            content_type = response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        raise JiraError(describe_http_error(error, host)) from None
    except urllib.error.URLError as error:
        raise JiraError(f"can't reach {host}: {error.reason}") from None
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise JiraError(not_json_message(host, content_type)) from None


def not_json_message(host, content_type):
    """A plain sentence for an answer that isn't JSON (a sign-in page, a proxy, a site that isn't Jira)."""
    shown = content_type.split(";")[0].strip() or "no content type"
    return (f"{host} answered with {shown}, not Jira's JSON. Check that --site is the Jira site "
            "(e.g. acme.atlassian.net) and that no VPN or proxy sign-in page is in the way.")


def describe_http_error(error, host):
    """A plain sentence for a Jira error, with Jira's own messages when it sent any."""
    details = ""
    try:
        answer = json.loads(error.read().decode("utf-8"))
        messages = list(answer.get("errorMessages") or []) + list((answer.get("errors") or {}).values())
        if messages:
            details = " Jira says: " + "; ".join(str(message) for message in messages)
    except (ValueError, AttributeError):
        pass
    if error.code == 401:
        email_name, token_name = secret_names(host)
        return (f"{host} rejected the e-mail or the API token (401). Check {email_name} and "
                f"{token_name}.{details} A new token can be created at\n  {TOKEN_PAGE}")
    if error.code == 403:
        return f"{host} doesn't allow this account to do that (403).{details}"
    if error.code == 404:
        return f"{host}: the ticket doesn't exist or this account can't see it (404).{details}"
    return f"{host} answered {error.code} {error.reason}.{details}"


def current_user(host, credentials):
    """(accountId, displayName) of the account the token belongs to."""
    me = call_jira(host, credentials, "GET", "/rest/api/3/myself")
    if not isinstance(me, dict) or not me.get("accountId"):
        raise JiraError(f"{host} answered /rest/api/3/myself without an accountId; check that --site is "
                        "the Jira site")
    return me["accountId"], me.get("displayName", me["accountId"])


def assign_to(host, credentials, ticket, account_id):
    """Sets the ticket's assignee. Jira answers 204 with no body."""
    path = f"/rest/api/3/issue/{urllib.parse.quote(ticket)}/assignee"
    call_jira(host, credentials, "PUT", path, {"accountId": account_id})


class UsageError(Exception):
    """The command line is wrong; the message says how."""


class Parser(argparse.ArgumentParser):
    """argparse that raises UsageError instead of exiting, so main() prints one usage line."""

    def error(self, message):
        raise UsageError(message)


def build_parser():
    """names | whoami | assign ABC-123, each with --site anywhere on the line."""
    site_option = argparse.ArgumentParser(add_help=False)
    site_option.add_argument("--site", default=argparse.SUPPRESS,
                             help="the Jira site: a host name or any URL on it (a ticket link works)")
    parser = Parser(prog="jira_assign.py", description=__doc__,
                    formatter_class=argparse.RawDescriptionHelpFormatter, parents=[site_option])
    commands = parser.add_subparsers(dest="command", parser_class=Parser)
    commands.add_parser("names", parents=[site_option], help="the two secret names for the site")
    commands.add_parser("whoami", parents=[site_option], help="checks the secrets: prints who you are")
    assign = commands.add_parser("assign", parents=[site_option], help="assigns the ticket to you")
    assign.add_argument("ticket", help="the ticket key, e.g. ABC-123")
    return parser


def usage_error(message):
    print(f"error: {message}", file=sys.stderr)
    print("usage: jira_assign.py names|whoami --site HOST, or jira_assign.py assign ABC-123 --site HOST "
          "(--help for more)", file=sys.stderr)
    return EXIT_USAGE


def main(arguments):
    try:
        options = build_parser().parse_args(arguments)
    except UsageError as error:
        return usage_error(str(error))
    if options.command is None:
        return usage_error("a command is required: names, whoami or assign")
    site = getattr(options, "site", None)
    if not site:
        return usage_error("--site is required")
    try:
        host = site_host(site)
    except ValueError as error:
        return usage_error(str(error))

    if options.command == "names":
        email_name, token_name = secret_names(host)
        print(email_name)
        print(token_name)
        return EXIT_OK

    ticket = None
    if options.command == "assign":
        ticket = options.ticket.upper()
        if not TICKET_KEY.match(ticket):
            return usage_error(f"assign needs a ticket key such as ABC-123, got {options.ticket!r}")

    credentials = read_credentials(host)
    if credentials is None:
        return EXIT_MISSING_SECRET
    try:
        account_id, display_name = current_user(host, credentials)
        if ticket is None:
            print(f"ok: the token for {host} belongs to {display_name}")
            return EXIT_OK
        assign_to(host, credentials, ticket, account_id)
    except JiraError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_JIRA_ERROR
    print(f"{ticket} assigned to {display_name}: https://{host}/browse/{ticket}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
