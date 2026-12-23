# 032: the knowledge batch

## What changed

After a task that changed a product's knowledge, Claude used to offer to
publish it as a pull request with yes or no. A tester who tests several
tickets in a row and wants to share what they taught once had no way to say
so. Now the offer has three answers: send now as a pull request, add to the
batch and send later, or don't send. The knowledge batch is a local list of
finished tasks (ticket key, date, the files each changed) kept in
`~/.claude/environments/knowledge-sync/batches/`, never in the workDir or
the team repo; nothing leaves the machine until the user's yes. On that yes
the whole batch goes out as one pull request that lists every task, and the
batch is emptied.

Two settings in `~/.claude/environments/qa-agent-preferences.json` decide
it:

- `sharing.publishWhen` has a new value, `batch`: after a task that changed
  the knowledge there is no question; the task goes into the batch and
  Claude says it in one line.
- `sharing.batchRemindEvery` (new, default `3`): after that many tasks in
  the batch since the last reminder Claude asks "Send the knowledge batch
  (3 tasks) as a pull request now?"; a "later" starts the count again. `0`:
  never by count. At the first session of the next day a waiting batch is
  reminded either way.

Docs: `sharing-qa-projects` SKILL.md, "The knowledge batch"; configure-project
`references/preferences.md`, "Team knowledge repo" and "Offering to publish
the knowledge".

## Is it needed

Needed if a product config in `~/.claude/environments/*.json` (or under
`$CLAUDE_CONFIG_DIR`) has a `sharedRepo` block and
`~/.claude/environments/qa-agent-preferences.json` is missing or has no
`sharing.batchRemindEvery`. A machine with no linked product has nothing to
set: `sharing-qa-projects`, "The sharing settings" asks it when a product
gets linked ("Connecting to a team repo" step 7, "Creating a team repo"
step 5).

## Fresh install

`skip`: configure-project already asks the same question in its step 2b,
through `sharing-qa-projects`, "The sharing settings" (with `batch` and
`sharing.batchRemindEvery`), reached from "Connecting to a team repo" step
7 or "Creating a team repo" step 5, whenever a team repo is connected or
created.

## Steps

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: after a task Claude can now add its knowledge to a batch
   instead of sending it right away, so several tested tickets go to the
   team as one pull request, and only on your yes. Run `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py sharing` and
   say the current `sharing.publishWhen`.
2. **Ask about publishing (tappable options; default in bold).** First one
   line on why it matters (what you learned helps the team only once it's
   shared; publishing always asks), then "When should I offer to send your
   knowledge to the team?" (in the user's language). Put the current value
   first when it isn't task-end:
   - **task-end** (recommended): after a task that changed the knowledge
     Claude asks, with three answers: send now, add to the batch and send
     later, or don't send.
   - batch: no question after a task; it goes into the batch, which goes
     out as one pull request on your yes.
   - next-day: at the first session of the next day.
   - manual: only when you ask.
3. **Ask about the reminder (tappable options; default in bold).** Only when
   the answer was task-end or batch; with next-day or manual skip to step 4
   and save 3. First one line on why (a batch that waits for days keeps the
   team on old knowledge), then "After how many tasks in a batch should
   I ask to send it?" (in the user's language):
   - **3** (recommended): after 3 tasks Claude asks whether to send the
     batch; "later" starts the count again.
   - another number (Other): the same after that many tasks.
   - 0: never by count, only at the first session of the next day.
4. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py sharing
   --publish-when <task-end|batch|next-day|manual> --batch-remind-every <N>`.
5. **Show (runs by itself).** Run `preferences.py sharing` and show its four
   lines. Say which products it applies to (the ones with `sharedRepo`) and
   that "wyślij paczkę wiedzy" / "send the knowledge batch" sends the batch
   any time.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py sharing` prints `sharing.batchRemindEvery` with a whole
  number from 0 to 100, and `sharing.publishWhen` with task-end, batch,
  next-day or manual.
- For a linked product, `python3 -I
  ~/.claude/skills/sharing-qa-projects/scripts/knowledge_sync.py batch show
  --workdir <workDir>` ends with exit 0.
