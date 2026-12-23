# 024: share product knowledge with your team through a team knowledge repo

## What changed

A team can now share what QA_Agent knows about each product through one git
repo on any host (GitHub, Bitbucket, GitLab or a plain git server): the
`domain-knowledge/` and `testing-knowledge/` folders, the project skills and
`project.json` (the product config without secrets or personal values). The
working directory stays where it is and is never the repo: a separate clone,
one per repo, is used only to send and fetch, and only those files are
copied. Your changes go out as a pull request after your yes, after a check
for secrets; colleagues' changes come in at session start; a file changed on
both sides is never overwritten until you decide. Each product records its
repo in a new `sharedRepo` block of its config; the sharing settings in the
preferences file (`sharing.pull`, `sharing.publishWhen`, and the later
`sharing.pullBeforeTask` and `sharing.batchRemindEvery`) say how colleagues'
knowledge arrives and when Claude offers to publish yours. `setup.sh`
registers a SessionStart hook (`skills/sharing-qa-projects/scripts/knowledge_sync.py
hook`), silent while no product is linked.

This replaces the earlier test version of `sharing-qa-projects`, where the
working directory moved into a checkout of a company repo
(`environments/project-repo.json`) and notes, handoffs and ticket owners
were shared. Nothing of that is used any more, and no folder is moved.

## Is it needed

Needed if any of these is true (run them in order; all are read-only):

- `~/.claude/environments/project-repo.json` (or under `$CLAUDE_CONFIG_DIR`)
  exists: the older test version is set up here;
- `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py --check`
  exits 1;
- no product config in `~/.claude/environments/*.json` has a `sharedRepo`
  block (the question below wasn't answered yet on this machine).

Once applied (also after "not now") it isn't asked again; connecting later is
"podłącz repo zespołu".

## Fresh install

`skip`: configure-project already asks the same thing in its step 2b ("Does
your team have a repo with project knowledge?"), including the sharing
settings when the answer is yes (`sharing-qa-projects`, "The sharing
settings", from "Connecting to a team repo" step 7 or "Creating a team
repo" step 5).

## Steps

1. **Explain (runs by itself).** In three short lines, in the user's
   language: the team can keep each product's domain knowledge, testing
   knowledge, project skills and secret-free config in one git repo; your
   working folders stay where they are, only those files are copied, never
   evidence, notes or a secrets file (`.env.project.<product>`); your
   changes go as a pull request after
   your yes, colleagues' arrive at session start.
2. **The older test version (runs by itself, asks once).** Only when
   `project-repo.json` exists: read its `remote`, `branch`, `path`, `pull`
   and `pushWhen`. Say that its checkout at `path` and the project folders
   inside it stay exactly where they are (configs keep pointing there), that
   ticket owners, notes and handoffs aren't shared any more, and that the
   new model needs the knowledge repo as a separate clone. Its `pull` value
   becomes the suggestion for `sharing.pull` and `pushWhen` for
   `sharing.publishWhen` in step 4 (put first as the suggestion). Ask "Remove `project-repo.json`? It isn't
   read any more" (**yes** / keep it); on yes delete only that file.
3. **Ask (tappable options; default in bold).** "Does your team have a repo
   with project knowledge?"
   - **not now**: nothing changes; say "podłącz repo zespołu" connects one
     later and "załóż repo wiedzy zespołu" creates one → go to step 5;
   - yes, connect it → follow `sharing-qa-projects`, "Connecting to a team
     repo" (URL, clone, products to join, link or share, then step 4);
   - not yet, I want to create it → follow `sharing-qa-projects`, "Creating
     a team repo", then step 4.
4. **Settings (asks, only after connecting or creating; never twice).**
   Follow `sharing-qa-projects`, "The sharing settings": it reads
   `preferences.py sharing` and asks only the lines marked `(default)`
   (`sharing.pull`, `sharing.publishWhen` with `batch`,
   `sharing.batchRemindEvery`, `sharing.pullBeforeTask`). "Connecting to a
   team repo" step 7 and "Creating a team repo" step 5 already ran it, so
   after them this usually asks nothing and only shows the four
   `(saved)` lines.
5. **Hook (runs by itself).** Run
   `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py`
   (`setup.sh` already does; this also replaces the older `sync_repo.py`
   entry). Say it takes effect in the next Claude session.

## Verify

- `python3 environments.example/validate_environments.py` passes (a linked
  product's `sharedRepo` is checked, and every config of one workDir has the
  same block).
- `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py --check`
  exits 0.
- Connected: `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/knowledge_sync.py
  status --workdir WORKDIR` prints the product's state for each linked
  product, and `preferences.py sharing` shows the chosen values.
