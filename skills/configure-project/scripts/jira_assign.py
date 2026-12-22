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
Save them with `env_secrets.py set NAME --user` (the value is asked without
showing it).

Usage:
  jira_assign.py names --site acme.atlassian.net          the two secret names for the site
  jira_assign.py whoami --site acme.atlassian.net         checks the secrets: prints who you are
  jira_assign.py assign ABC-123 --site acme.atlassian.net assigns ABC-123 to you

--site takes a host name or any URL on the site (a ticket link works).

Exit codes: 0 done; 1 Jira refused or couldn't be reached (the message says
why); 2 wrong usage; 3 a secret is missing (the message says which and how to
add it). Stdlib only, works on macOS system Python 3.9.
"""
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
    print("Add them (each value is asked without showing it):", file=sys.stderr)
    for name in missing:
        print(f"  python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py set {name} --user",
              file=sys.stderr)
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
    except urllib.error.HTTPError as error:
        raise JiraError(describe_http_error(error, host)) from None
    except urllib.error.URLError as error:
        raise JiraError(f"can't reach {host}: {error.reason}") from None
    if not raw:
        return None
    return json.loads(raw.decode("utf-8"))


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
    return me["accountId"], me.get("displayName", me["accountId"])


def assign_to(host, credentials, ticket, account_id):
    """Sets the ticket's assignee. Jira answers 204 with no body."""
    path = f"/rest/api/3/issue/{urllib.parse.quote(ticket)}/assignee"
    call_jira(host, credentials, "PUT", path, {"accountId": account_id})


def value_after(arguments, flag):
    """The value given after a flag, or None."""
    if flag not in arguments:
        return None
    position = arguments.index(flag)
    if position + 1 >= len(arguments):
        return None
    return arguments[position + 1]


def usage_error(message):
    print(message, file=sys.stderr)
    print("usage: jira_assign.py names|whoami --site HOST, or jira_assign.py assign ABC-123 --site HOST",
          file=sys.stderr)
    return EXIT_USAGE


def main(arguments):
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return EXIT_USAGE
    command = arguments[0]
    site = value_after(arguments, "--site")
    if site is None:
        return usage_error("--site is required")
    try:
        host = site_host(site)
    except ValueError as error:
        return usage_error(str(error))

    if command == "names":
        email_name, token_name = secret_names(host)
        print(email_name)
        print(token_name)
        return EXIT_OK

    if command == "whoami":
        ticket = None
    elif command == "assign":
        ticket = arguments[1].upper() if len(arguments) > 1 else ""
        if not TICKET_KEY.match(ticket):
            return usage_error(f"assign needs a ticket key such as ABC-123, got {ticket!r}")
    else:
        return usage_error(f"unknown command {command!r}")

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
