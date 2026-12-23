# 027: who the ticket is assigned to, at the start of a test

## What changed

At the start of every ticket test or retest (`writing-test-cases`,
`testing-api` ticket mode, `routing-qa-tickets` / `qa-tester`,
`retesting-tickets`), the agent now checks who the ticket is assigned to,
right after reading it and before any work. A ticket assigned to someone else
is asked about first: work on it anyway, take it over after agreeing it with
that person, or stop. A ticket not assigned to the tester is handled per a new
preference, `assignTicket` in `~/.claude/environments/qa-agent-preferences.json`:
`link` (the default, also when nothing is set) gives the ticket link so the
tester assigns themselves and writes nothing to Jira; `connector` assigns it
after the tester's yes through the Atlassian connector; `api` assigns it after
the tester's yes through the Jira REST API with the tester's own API token
(`configure-project/scripts/jira_assign.py`), so the history shows only them;
`never` skips the check. Docs: configure-project `references/preferences.md`,
"At the start of a ticket test".

## Is it needed

Needed if `~/.claude/environments/qa-agent-preferences.json` (or under
`$CLAUDE_CONFIG_DIR`) is missing or has no `assignTicket` in `actions`.

## Fresh install

`skip`: configure-project asks the same question in its step 5b
(`assignTicket`, before step 7 marks this migration applied).

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language: at the
   start of a test the agent now checks who the ticket is assigned to; when
   it's someone else it asks before any work, and when it isn't you it either
   gives you the link to assign yourself or, after your yes, assigns it for
   you.
2. **Ask (tappable options; default in bold).** "How should the ticket be assigned
   to you at the start of a test?" (in the user's language), with the four options
   and descriptions from configure-project `references/preferences.md`,
   "Choosing in the setup wizard":
   - **link** (suggested, the same as when nothing is set): Jira isn't
     changed; the agent gives the link and you assign yourself.
   - connector: after your yes the agent assigns it through the Atlassian
     connector (MCP). Some Jira sites show such a change with a "Claude with"
     label next to your name: pick it only when your team agreed that writes
     through MCP are allowed.
   - api: after your yes the agent assigns it through the Jira REST API with
     your own API token, so the history shows only you.
   - never: no check of the assignee.
3. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py set assignTicket
   <link|connector|api|never>`. Show `preferences.py show`.
4. **Only on api: the token (asks).** For each Jira site in
   `~/.claude/environments/atlassian-connectors.json` the user tests on:
   1. Print the two names with `python3 -I
      ~/.claude/skills/configure-project/scripts/jira_assign.py names --site
      <site>` (`JIRA_<SITE>_EMAIL`, `JIRA_<SITE>_API_TOKEN`; for
      `acme.atlassian.net` they are `JIRA_ACME_EMAIL` and
      `JIRA_ACME_API_TOKEN`).
   2. Ask whether to set them up now (**Now** / Later). Later: say the first
      assignment will say what is missing and use the link meanwhile; stop
      here.
   3. Now: write both names into your own file and open it at the first
      (`python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py add-names
      JIRA_<SITE>_EMAIL JIRA_<SITE>_API_TOKEN --user --confirmed`, then the `edit`
      command its `EMPTY` line prints), give the token page on its own line,
      https://id.atlassian.com/manage-profile/security/api-tokens
      and say: your Atlassian e-mail after the first `=`, the new token
      after the second, save, say when done (the token never goes through
      the chat). Wait for it (configure-project
      `references/testing-knowledge.md`, "Filling in missing secrets").
      `~/.claude/environments/.env.local` is never in a repo.
   4. Check with `python3 -I
      ~/.claude/skills/configure-project/scripts/jira_assign.py whoami --site
      <site>` and show its line (whose token it is). An error: show its
      message and offer to retry or leave it for later.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py get assignTicket` prints `link`, `connector`, `api` or
  `never`.
- With `api`: `jira_assign.py whoami --site <site>` prints `ok:` for every
  site the user set up.
