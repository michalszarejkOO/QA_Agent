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

Needed if any holds:
- `~/.claude/environments/qa-agent-preferences.json` (or under
  `$CLAUDE_CONFIG_DIR`) is missing or has no `planGates` in `actions`;
- `~/.claude/agents/test-plan-reviewer.md` doesn't exist;
- a product file in `environments/` has a `workDir` with
  `testing-knowledge/README.md` but without `testing-knowledge/data-readiness.md`.

## Fresh install

`skip`: configure-project asks the same question in its step 5b (`planGates`,
before step 7 marks this migration applied), its step 7 ("Testing knowledge
skeleton") creates `data-readiness.md`, and `./setup.sh` in its step 1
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
3. **Ask (tappable options; default in bold).** "Should the agent run independent
   check gates before a test and before the report?" (in the user's
   language), with the three options and descriptions from configure-project
   `references/preferences.md`, "Choosing in the setup wizard":
   - **ask** (suggested, the same as when nothing is set): the agent asks
     before each gate.
   - auto: the gates run by themselves; 2–4 extra agent runs per ticket.
   - never: no gates; the tester rules still apply.
4. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py set planGates
   <auto|ask|never>`. Show `preferences.py show`.
5. **Data-readiness checklist (per product whose `testing-knowledge/` has
   no `data-readiness.md`; a product without `testing-knowledge/` gets it
   from migration 022, step 4).**
   1. Say in two lines: every product now keeps
      `<workDir>/testing-knowledge/data-readiness.md`, what "the starting
      state holds" means for it (services that hold state, what a database
      restore brings back, what can't be undone and how to prepare fresh
      data, external providers per environment); the B2 and B3 gates go
      through it, and runs add the data problems they hit.
   2. Create it from the stub in configure-project
      `references/testing-knowledge.md`, "Creating it" (runs by itself), with
      its `README.md` index row and a `log.md` line.
   3. Read the product's testing knowledge (`README.md`, then the topic
      files about environments, logins and test data, the database,
      payments, known issues, `scripts/README.md`, `sql/README.md`) and its
      project skill, and propose the lines for the four sections, each with
      the source of the line it comes from and a link to the topic file that
      holds the details (one fact in one place). Ask once per product:
      **Fill in as proposed** / **I want to change it** / **Leave it empty** (the
      gates fill it over time). What nothing confirms is not guessed: it goes
      to the file's "Open questions" section.
   4. On the yes, write the lines, set the index date, add a `log.md` line
      (`- DATE data-readiness.md: filled from the testing knowledge
      (migration 025, approved by the user)`), and commit only the files
      under `testing-knowledge/` when it is in a git repo
      (`Testing knowledge: data-readiness checklist`). Never push.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py get planGates` prints `auto`, `ask` or `never`.
- `~/.claude/agents/test-plan-reviewer.md` exists and links into this repo.
- Every product's `workDir` with `testing-knowledge/README.md` has
  `testing-knowledge/data-readiness.md` and an index row for it.
