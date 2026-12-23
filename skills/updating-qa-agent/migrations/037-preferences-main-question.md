# 037: ask the main preferences question that a first setup could skip

## What changed

The setup wizard asked its main question, "What should the agent do after a
test without asking?" (the four options `ask`, `auto`, `never`, `mix`), and
the Claude Code permission groups only when
`~/.claude/environments/qa-agent-preferences.json` didn't exist. Two earlier
steps of a first setup can create that file: joining or creating a team
knowledge repo saves the sharing settings in it, and a product whose secrets
come from 1Password saves `publishProjectSecrets` in it. On such a machine
the question was never asked, migration `015-preferences` found the file and
was marked applied, and no permission rules were written. Nothing ran by
itself (every action stayed at the safe default, `ask`), but the choice the
setup promises was never offered. configure-project step 5b and migration 015
now look at what the file holds, not whether it exists; this migration asks
the question once on machines that missed it.

## Is it needed

Needed if `~/.claude/environments/qa-agent-preferences.json` (or under
`$CLAUDE_CONFIG_DIR`) is missing, or its `actions` hold none of the seven
actions the four options set (`confirmTicketEnvironment`,
`publishCollection`, `postJiraComment`, `fileBugs`, `attachEvidence`,
`updateProjectSkill`, `updateDomainKnowledge`; `preferences.py show` lists
all seven as `(default)`) and it has no `claudePermissions`. A machine that
answered the question (any option, `ask` included, or any permission group)
doesn't need it.

## Fresh install

`skip`: configure-project asks the same question in its step 5b (the main
question and the permission groups, keyed on the same check), before step 7
marks this migration applied.

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language: the
   first setup on this machine skipped the question of what the agent may do
   by itself after a test, so everything still asks first; answer it once
   now. Show `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py show`.
2. **Ask (tappable options; default in bold).** The main question exactly as
   `configure-project` step 5b asks it, with the four options and their
   descriptions from `references/preferences.md`, "Choosing in the setup
   wizard": **ask** (suggested, the same as now), `auto`, `never`, `mix`.
   Say for `auto` what step 5b says: it posts comments, files bugs and
   attaches evidence in Jira through the Atlassian connector.
3. **Save (runs by itself).** `preferences.py set <action> <value>` for each
   of the seven actions of the chosen option, `ask` included. Show
   `preferences.py show`.
4. **Permissions (asks; default: read only).** The permission groups question
   exactly as `configure-project` `references/preferences.md`, "Asking about
   permissions" says; write `claudePermissions` by hand, then show
   `preferences.py permissions` and run `preferences.py permissions --apply`
   after the user's yes. If Claude Code blocks it, give them the command to
   run themselves (`! python3 -I ...`).

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py show` lists the seven actions as saved, not `(default)`.
- When groups were picked, `preferences.py permissions` prints "ok".
