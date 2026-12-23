# 031: pull the team's knowledge before a task

## What changed

A product linked to a team knowledge repo (`sharedRepo`) used to get
colleagues' changes only when Claude started (`sharing.pull`). A session can
stay open for hours, so a test could read domain notes or testing knowledge a
colleague had changed in the meantime. Now, before a task reads a ticket (a
ticket test, a retest, test cases, refinement questions, the domain notes),
Claude fetches the team repo for that product once more and, when the team
changed something since the last pull, pulls it the same way (a file changed
on both sides is never overwritten) and says in one line what came in. When
nothing is new it says nothing; it costs one fetch and one `git diff`.

A new setting in `~/.claude/environments/qa-agent-preferences.json` decides
it: `sharing.pullBeforeTask`, `always` (the default, also when nothing is
set), `ask` or `never`. Docs: `sharing-qa-projects` SKILL.md, "Before a
task"; configure-project `references/preferences.md`, "Team knowledge repo".

## Is it needed

Needed if a product config in `~/.claude/environments/*.json` (or under
`$CLAUDE_CONFIG_DIR`) has a `sharedRepo` block and
`~/.claude/environments/qa-agent-preferences.json` is missing or has no
`sharing.pullBeforeTask`. A machine with no linked product has nothing to
set: `sharing-qa-projects`, "The sharing settings" asks it when a product
gets linked ("Connecting to a team repo" step 7, "Creating a team repo"
step 5).

## Fresh install

`skip`: configure-project already asks the same question in its step 2b,
through `sharing-qa-projects`, "The sharing settings" (the four sharing
settings), reached from "Connecting to a team repo" step 7 or "Creating a
team repo" step 5, whenever a team repo is connected or created.

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language: Claude
   used to bring colleagues' knowledge only when it started; a session can
   stay open for hours, so now it can check again right before a task reads
   a ticket, so the test uses the newest knowledge. Nothing changes when the
   team changed nothing.
2. **Ask (tappable options; default in bold).** First one line on why it
   matters (a colleague may change what the test reads while your session is
   open), then "Pobierać zmiany zespołu przed każdym zadaniem?" (in the
   user's language):
   - **always** (recommended, the same as when nothing is set): before a
     task reads a ticket, Claude pulls what the team changed and says it in
     one line.
   - ask: Claude asks before pulling.
   - never: only the pull when Claude starts, as before.
3. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py sharing
   --pull-before-task <always|ask|never>`.
4. **Show (runs by itself).** Run `preferences.py sharing` and show its
   four lines (`sharing.pull`, `sharing.publishWhen`,
   `sharing.pullBeforeTask`, `sharing.batchRemindEvery`, each `(saved)` or
   `(default)`). With `always` or `ask`, also say which
   products it applies to (the ones with `sharedRepo`).

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py sharing` prints `sharing.pullBeforeTask` with `always`,
  `ask` or `never`.
- For a linked product, `python3 -I
  ~/.claude/skills/sharing-qa-projects/scripts/knowledge_sync.py before-task
  --workdir <workDir>` ends with exit 0 or 3 (3: something waits for the
  user's decision), never 1.
