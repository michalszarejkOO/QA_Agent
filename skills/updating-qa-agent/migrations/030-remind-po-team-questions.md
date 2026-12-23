# 030: reminders of the domain questions for the PO and the team

## What changed

The session-start reminder of open domain questions
(`building-domain-knowledge`, `scripts/questions_hook.py`) used to speak only
about the questions waiting for the user. It now covers every audience, in
one message:

- the user's own questions, as before (`askDomainQuestions`, at most once a
  day);
- the questions only the PO or the team can answer, per a new preference,
  `remindPoTeamQuestions` in `~/.claude/environments/qa-agent-preferences.json`:
  `weekly` (the default, also when nothing is set), `daily` or `never`. It
  says how many wait for the PO and for the team per product, since when, and
  offers to prepare the list for refinement;
- questions parked until a ticket moves, a new line in `open-questions.md`,
  `- Waits for: ABC-123 (passes QA)`. They are left out of the lists; with the
  reminder of their own kind Claude reads the ticket's status, read-only, and
  says when the question can be revisited (passed = one of the product's
  `domainKnowledge.passedStatuses`). The hook itself never calls Jira.

Docs: configure-project `references/preferences.md`;
`building-domain-knowledge` SKILL.md, "Asking the open questions", and
references/note-format.md, "open-questions.md".

## Is it needed

Needed if `~/.claude/environments/qa-agent-preferences.json` (or under
`$CLAUDE_CONFIG_DIR`) is missing or has no `remindPoTeamQuestions` in
`actions`.

## Fresh install

`skip`: configure-project asks the same question in its step 5b
(`remindPoTeamQuestions`, right after `askDomainQuestions`, before step 7
marks this migration applied).

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language: the
   reminder of open domain questions now also covers the ones only the PO or
   the team can answer, which otherwise wait until someone asks for them; a
   regular list keeps them on the refinement agenda. Questions that wait for
   a ticket come back when that ticket passes QA.
2. **Ask (tappable options; default in bold).** "How often should I remind you
   of the questions for the PO and the team?" (in the user's language), with the options and
   descriptions from configure-project `references/preferences.md`,
   "Choosing in the setup wizard":
   - **weekly** (suggested, the same as when nothing is set): once a week, at
     the first session, Claude says how many wait for the PO and the team and
     offers to prepare the list for refinement.
   - daily: the same, at most once a day.
   - never: no reminder; the list comes when you ask or when refinement
     questions are prepared.
3. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py set
   remindPoTeamQuestions <weekly|daily|never>`. Show `preferences.py show`.
4. **Show (runs by itself).** Run `python3 -I
   ~/.claude/skills/building-domain-knowledge/scripts/questions_hook.py` and
   show its lines (per product: questions for the user, the PO, the team,
   waiting for a ticket, and both reminder settings). Products without domain
   knowledge say so; nothing else to do for them.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py get remindPoTeamQuestions` prints `weekly`, `daily` or
  `never`.
- `questions_hook.py` ends each product's line with `PO and team <value>`.
