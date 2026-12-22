# 025: tester role and independent gates before and after a test

## What changed

Every skill and agent that plans or runs a test now follows one tester role:
execute the agreed plan, report and inform; code and data are aids for
predicting the app's behavior and the consequences of a decision, never a
reason to change the plan; every deviation is asked first, and each executed
step is announced as `Plan: … → Doing: …`. On top of that, a new read-only
agent, `test-plan-reviewer`, runs independent gates: B1 (the scenarios really
test the acceptance criteria), B2 (the test data is ready in every service),
B3 (the environment runs the version under test, prepared data survived), B4
(results, bug candidates and deviations hold up before the report). A new
preference, `planGates` in `~/.claude/environments/qa-agent-preferences.json`,
decides whether the gates run by themselves (`auto`), ask first (`ask`, the
default) or don't run (`never`). Docs: `writing-test-cases`
`references/tester-role-and-gates.md`.

## Is it needed

Needed if `~/.claude/environments/qa-agent-preferences.json` (or under
`$CLAUDE_CONFIG_DIR`) is missing or has no `planGates` in `actions`, or if
`~/.claude/agents/test-plan-reviewer.md` doesn't exist.

## Fresh install

`skip`: configure-project asks the same question in its step 5b (`planGates`,
before step 7 marks this migration applied), and `./setup.sh` in its step 1
links the `test-plan-reviewer` agent.

## Steps

1. **Link the agent (runs by itself).** If
   `~/.claude/agents/test-plan-reviewer.md` is missing, run `./setup.sh` from
   the QA_Agent repo root (it links every file in `agents/`). Say that the new
   agent is available after Claude Code restarts.
2. **Explain (runs by itself).** In three lines, in the user's language: the
   agent now acts as a tester (follows the plan, asks before any deviation,
   announces each step against the plan); a separate read-only agent can check
   the plan, the test data and the environment before a test, and the results
   before the report; its findings come back as questions, it changes nothing.
3. **Ask (tappable options; default in bold).** "Czy przed testem i przed
   raportem agent ma uruchamiać niezależne bramki kontrolne?" (in the user's
   language), with the three options and descriptions from configure-project
   `references/preferences.md`, "Choosing in the setup wizard":
   - **auto** (suggested): the gates run by themselves; 2–4 extra agent runs
     per ticket.
   - ask: the agent asks before each gate.
   - never: no gates; the tester rules still apply.
4. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py set planGates
   <auto|ask|never>`. Show `preferences.py show`.
5. **Data-readiness checklist (runs by itself, information only).** Say
   that a product's testing knowledge can add `data-readiness.md` in
   `<workDir>/testing-knowledge/` (what the starting state means for that
   product: services, restores, irreversible actions), which the B2 and B3
   gates read; nothing to do now.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py get planGates` prints `auto`, `ask` or `never`.
- `~/.claude/agents/test-plan-reviewer.md` exists and links into this repo.
