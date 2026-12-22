# 024: share QA projects with your team through a company repo

## What changed

Two testers' Claudes can now work on the same data: the same project skill,
notes, test cases and handoff of every ticket. The new `sharing-qa-projects`
skill connects this machine to one company repo (GitHub or Bitbucket, plain
git), one branch for the QA agent (e.g. `qa-agent`) and one top-level folder
per project, each a product's `workDir`. Only text is shared: credentials stay
in each tester's `config/`, collections in 1Password, and videos, screenshots
and data stay local because Jira holds the evidence. A project goes in after a
scan that proposes, group by group, what is shared and why. `setup.sh`
registers a SessionStart hook (`skills/sharing-qa-projects/scripts/sync_repo.py
hook`) that pulls or reports colleagues' changes and their new projects; it is
silent until `~/.claude/environments/project-repo.json` exists (shape:
`environments.example/project-repo.example.json`). At ticket start the ticket
is marked with its owner; pushes always ask first and warn when a colleague
changed the same ticket or the project skill.

## Is it needed

Needed if `~/.claude/environments/project-repo.json` (or
`$CLAUDE_CONFIG_DIR/environments/project-repo.json`) doesn't exist, or
`python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py --check`
exits 1. Once applied (also after "not now") it isn't asked again; connecting
later is "podłącz repo projektów".

## Fresh install

`skip`: configure-project already asks the same thing in its step 2b
("Shared QA projects repo"), on a new machine.

## Steps

1. **Explain (runs by itself).** In three lines: a team can share QA projects
   through one company repo, one branch for the QA agent and one folder per
   project; only text is shared (project skill, notes, handoff, test cases,
   bug drafts), credentials and evidence never go there; colleagues' changes
   arrive at session start and nothing is pushed without your yes.
2. **Ask (tappable options; default in bold).** "Does your team share QA
   projects through a company repo?"
   - **not now**: nothing changes (the hook stays silent); you can connect
     later with "podłącz repo projektów" → go to step 5;
   - yes, connect this machine → step 3.
3. **Connect (asks).** Follow `sharing-qa-projects`, "Connecting this
   machine" (repo URL, branch, checkout folder, `pull` and `pushWhen`, then
   colleagues' projects already in it).
4. **Your projects (asks).** For each product folder of this machine (the
   `workDir`s in `~/.claude/environments/*.json`), ask "Share <folder> with
   your team now?" (**later** / now). On "now" follow "Scanning a project
   folder" in that skill, ending with the move and the push question.
5. **Hook (runs by itself).** Run
   `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py`
   (`setup.sh` already does; this only makes sure). Say it takes effect in the
   next Claude session.

## Verify

- `python3 environments.example/validate_environments.py` passes (with
  `project-repo.json`: `project-repo.json: ok`).
- `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/register_sync_hook.py --check`
  exits 0.
- Connected: `python3 -I <QA_Agent>/skills/sharing-qa-projects/scripts/project_repo.py status`
  shows the checkout on the chosen branch.
