# 036: fixes go to your open knowledge pull request

## What changed

Every knowledge publish used to open a new pull request. After a
colleague's review asked for fixes, the fixes went out as a second pull
request next to the first one, and the reviewer had to match the two up.
Now, while this machine's own knowledge pull request for the product is
still open (its branch is on the team repo, not merged, and open on the
host when Claude can ask it), `knowledge_sync.py publish` adds the changes
as one more commit to that pull request and Claude says plainly that it
sent the fixes to pull request #N, with the link. The branch is fetched
first and never force-pushed: when someone else pushed to it, the publish
stops and offers a new pull request. The files sent in the extra commit
count as waiting in that request; once it is merged or closed they are
handled like any other request's files.

A new per-machine setting in `~/.claude/environments/qa-agent-preferences.json`
decides it: `sharing.updateOpenRequest` with `add` (default: add to the
open request), `ask` (Claude asks each time: add to it, or a new one) or
`new` (always a new pull request, as before). `publish --to-request` and
`publish --new-request` override it once.

Docs: `sharing-qa-projects` SKILL.md, "The sharing settings" and
"Publishing"; configure-project `references/preferences.md`, "Team
knowledge repo: pulling and publishing".

## Is it needed

Needed if a product config in `~/.claude/environments/*.json` (or under
`$CLAUDE_CONFIG_DIR`) has a `sharedRepo` block and
`~/.claude/environments/qa-agent-preferences.json` is missing or has no
`sharing.updateOpenRequest` (`preferences.py sharing` marks it
`(default)`). A machine with no linked product has nothing to set:
`sharing-qa-projects`, "The sharing settings" asks it when a product gets
linked ("Connecting to a team repo" step 7, "Creating a team repo" step 5).

## Fresh install

`skip`: configure-project already asks the same question in its step 2b,
through `sharing-qa-projects`, "The sharing settings" (with
`sharing.updateOpenRequest`), reached from "Connecting to a team repo" step
7 or "Creating a team repo" step 5, whenever a team repo is connected or
created.

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language:
   when your knowledge pull request is still open and you publish fixes
   (say, after a colleague's review), Claude can now add them to that pull
   request as one more commit instead of opening a second one, and it tells
   you it sent them there. Run `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py sharing` and
   say the current `sharing.updateOpenRequest`.
2. **Ask (tappable options; default in bold).** First one line on why it
   matters (one pull request per change keeps the review in one place),
   then "When your knowledge pull request is still open, where should new
   changes go?" (in the user's language):
   - **add** (recommended): one more commit on that pull request; Claude
     tells you it sent the fixes to pull request #N, with the link.
   - ask: Claude asks each time: add to the open pull request, or open a
     new one.
   - new: always a new pull request, as before.
3. **Save (runs by itself).** `python3 -I
   ~/.claude/skills/configure-project/scripts/preferences.py sharing
   --update-open-request <add|ask|new>`.
4. **Show (runs by itself).** Run `preferences.py sharing` and show its
   five lines; `sharing.updateOpenRequest` is `(saved)` now. Say that
   "open a new pull request for it" or "add it to my pull request" before
   a publish overrides the setting once.

## Verify

- `python3 environments.example/validate_environments.py` passes and prints
  `qa-agent-preferences.json: ok`.
- `preferences.py sharing` prints `sharing.updateOpenRequest` with add,
  ask or new, marked `(saved)`.
- For a linked product, `python3 -I
  ~/.claude/skills/sharing-qa-projects/scripts/knowledge_sync.py publish
  --workdir <workDir> --dry-run` names where the changes go (`opens a new
  pull request` or `adds a commit to your open pull request`).
