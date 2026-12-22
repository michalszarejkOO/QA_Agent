---
name: sharing-qa-projects
description: Shares QA_Agent project folders between testers through one company repo (GitHub or Bitbucket) - one branch for the QA agent (e.g. qa-agent), one top-level folder per project, each folder a product's working directory. Connects this machine to that repo; moves a project folder into it after a scan that proposes group by group what is shared (text - project skill, notes, handoff, test cases, bug drafts, scripts) and what stays local (credentials, collections from 1Password, media and data that Jira already holds, code repos, tool output), each with the reason and the risk of the other choice; sets up a colleague's project asking only personal things, or merges it with a local copy asking about every difference; and keeps it in sync - colleagues' changes pulled at session start, the ticket owner marked at ticket start, pushes checked for overlaps with colleagues. Never pushes without the user's yes.
when_to_use: "Trigger on: 'podłącz repo projektów', 'współdziel projekt', 'wypchnij notatki', 'pull the QA projects', 'kto robi IP-123', 'connect the QA projects repo', 'share this project with my team', 'jakie pliki pójdą do repo', the shared-repo step of configure-project, migration 024, a session-start note about the shared QA projects repo, a ticket start or end in a shared project. Do NOT trigger for the QA_Agent repo itself (updating-qa-agent), for product code repos (they stay where they are) or for publishing an API collection (testing-api)."
---

# Sharing QA projects

Two testers' Claudes should work on the same data: the same project skill, the
same notes and the same state of every ticket. QA_Agent shares that through one
company repo:

```
company repo, branch qa-agent
├── takamol-ucp/     one project = one folder = that product's workDir
│   ├── project.json     shared, secret-free product config
│   ├── skills/ucp/      the project skill
│   ├── qa-evidence/…    text only (handoff.md, notes/, test-cases.md, bug drafts)
│   └── notes/ …
└── emtethal/
```

Jira is the source of truth for evidence: videos, screenshots and data dumps
never go to git (the important ones are attached to the ticket, and Claude can
download them). Credentials never go to git: `config/` stays local, and the
API collection with its environments is in 1Password, named in `project.json`.

## Non-negotiable rules

| Severity | Rule |
| --- | --- |
| NEVER | Push, create a remote branch or force-push without the user's yes in this conversation. The only pushes are `project_repo.py publish-branch`, `sync_repo.py push` and `sync_repo.py claim --push`; none of them ever forces. |
| NEVER | Share `config/`, environment files, files the secret scan flags, media or files over the size limit. The scan proposes them as local and the wizard doesn't offer otherwise for `config/` and secrets. |
| NEVER | Move, delete or overwrite a file without the user's yes for that group. Moves use `mv -n`. |
| MUST | Explain every proposal with its reason and the risk of the other choice, using this folder's numbers (sizes, counts, examples), in the user's language. |
| MUST | Say where every suggestion comes from: the scan, `git ls-remote`, the product config, or a guess. |

## Scripts

| Script | Does |
| --- | --- |
| `scripts/project_repo.py` | This machine's link to the repo and its projects: `branches`, `connect`, `publish-branch`, `set`, `projects`, `status`; `project-json`, `add`, `commit` (a project of this machine goes in); `join`, `compare`, `merge-local` (a colleague's project comes here). Settings in `~/.claude/environments/project-repo.json` (`environments.example/project-repo.example.json`). |
| `scripts/scan_workdir.py` | Read-only scan of a project folder: `scan` (groups with proposal, reason, risk, sizes), `gitignore` (the allowlist `.gitignore` for that folder). |
| `scripts/sync_repo.py` | Day to day: `hook` (session start), `pull`, `claim` (ticket owner), `check-push`, `push`. |
| `scripts/register_sync_hook.py` | Registers `sync_repo.py hook` as a SessionStart hook (`setup.sh` runs it). |

Run them with `python3 -I`.

## Connecting this machine (once per machine)

Skip if `project_repo.py show` prints settings with a `remote`: say which repo,
branch and folder are connected, and go on.

1. **Explain (by itself).** In three lines: one company repo, one branch for
   the QA agent, one folder per project; only text is shared, evidence stays
   in Jira; colleagues' new projects show up and can be set up with one yes.
2. **Ask for the repo URL** (the clone URL, SSH or HTTPS). The repo can be on
   GitHub, Bitbucket Cloud or Bitbucket Server / Data Center; everything goes
   through plain git, so no host CLI or API token for Claude is needed. Examples:
   `git@github.com:org/qa-projects.git`, `git@ssh.bitbucket.org:workspace/qa-projects.git`
   (Bitbucket Cloud's SSH host is `ssh.bitbucket.org`; the old `bitbucket.org`
   refuses SSH, so the scripts rewrite it and code repo URLs in `project.json`),
   `ssh://git@bitbucket.example.com:7999/proj/qa-projects.git`. A browser link
   such as `https://bitbucket.org/workspace/repo/src/main/` is not a clone URL:
   turn it into `git@ssh.bitbucket.org:workspace/repo.git` (or the HTTPS
   `https://bitbucket.org/workspace/repo.git`). Then run
   `project_repo.py branches <url>` and show what it found (`host`, the
   default branch and the branches; say it comes from the remote). If it fails,
   show the error and its `hint:` line (access for that host: an SSH key or an
   HTTPS token) and stop here until the user has fixed it. Use the same URL
   form (SSH or HTTPS) the user already uses for the product code repos
   (`git -C <code repo> remote get-url origin`), so the same key works.
3. **Ask for the branch** (tappable options; default in bold):
   - **`qa-agent`, existing**: when the remote already has it (someone set it
     up), suggest it first;
   - create `qa-agent`: when it doesn't exist yet. Then ask how to start it:
     **empty (only QA projects on it)** → `--create orphan`, or from the
     default branch's files → `--create from-default`;
   - another branch from the list, or a name the user types.
4. **Ask where the checkout goes**, suggesting
   `~/Documents/Projects/qa-projects` (a guess: next to the current project
   folders). It must be empty or not exist yet, or be a checkout of this repo
   on this branch.
5. **Ask how colleagues' changes arrive** (`pull`):
   - **auto** (suggested): pulled at session start, you get one line on what
     came in;
   - ask: Claude asks before pulling;
   - notify: Claude only says there are changes;
   - manual: nothing at session start, you pull by asking.
6. **Ask when Claude offers to push yours** (`pushWhen`; it always asks before
   pushing):
   - **task-end** (suggested): when a ticket is finished;
   - next-day: at the first session of the next day, for the day before;
   - manual: only when you ask.
7. **Connect.** `project_repo.py connect --remote <url> --branch <name> --path
   <dir> [--create orphan|from-default] --pull <mode> --push-when <when>`.
   Show its output and the written `project-repo.json`.
8. **A new branch only:** say it exists on this machine only, and ask "Push
   the new branch `qa-agent` to the company repo now?". On a yes run
   `project_repo.py publish-branch`; on a no, say the first project push will
   ask again.
9. **Projects already there.** `project_repo.py projects` lists project
   folders in the checkout. For each one that is NOT configured here and not
   ignored, ask "<colleague> added <folder> (<products>). Set it up here now?":
   **yes** (configure-project, joining that project), later, or not for me
   (`project_repo.py set --ignore <folder>`; never asked again).
   When the listing says `ALSO set up locally in <dir>`, this machine already
   has that product in another folder: say so, and joining follows "Joining a
   project you already have" instead of a fresh setup.

## Joining a project you already have

The repo holds a project (e.g. `emtethal/`) that this machine also has set up
in its own folder, found by product name or ticket prefix. Nothing is replaced
silently: compare the two, then ask about **every** difference, one at a time,
with no suggested answer. Show both values, where each comes from (the local
`config/` file or `project.json`, and who last changed it in the repo), and
what each choice means.

| Kind | Examples | Choices |
| --- | --- | --- |
| Project facts (one truth for the team) | ticket prefixes, Jira site, environment URLs, the 1Password vault and item of the collection, code repo URLs, target branch | take the repo's / make mine the team's (it goes into `project.json` and is pushed after a yes; colleagues are told what changed, old and new value) / decide later (the repo's value is used meanwhile and the difference is listed in the report). Never "keep mine only here": two Claudes would test against different facts. |
| Work settings (personal) | default environment, ticket environment, QA comment format | take the repo's / keep mine only here (local `config/`) / make mine the team's |
| Project skill | sections of `SKILL.md` and its references | per section that differs: take the repo's / take mine / combine the two (show the combined text first). A section only one side has: add it / leave it out. |
| Ticket folders | `qa-evidence/<TICKET>/` | a ticket only one side has: keep it. The same ticket on both sides: show the differences in its text files and ask whose is current; the other stays next to it as `<file>-<person>.md`, so nothing is lost. |

Credentials and local paths are never compared: they are always personal. Then
the local folder moves into the checkout (the old path stays a symlink) and the
result goes through the same scan, `.gitignore` and push rules as any project.

## Scanning a project folder (before it goes into the repo)

Used when a project of this machine is added to the repo. The folder may have
any structure; the scan works on what is there, not on what QA_Agent would
have created.

1. Run `scan_workdir.py scan <workDir>` (add `--json` to read every item).
2. **Say what the folder is** (the `Folder:` line):
   - `plain`: an ordinary folder; it moves into the checkout as it is;
   - `product-code-repo`: the project folder is the product's code repo
     itself. It can't also be the shared repo's folder: suggest a new project
     folder in the checkout and moving only the QA files into it (the code
     repo stays where it is);
   - `own-repo` or `inside-repo`: already in git. Show the remote and branch
     and ask whether that is the shared repo (then nothing moves) or another
     one (then treat it like `plain`, and keep its history out).
3. **Walk through the groups**, one question per group, biggest decisions
   first. For each, say in plain words: what's in it (size, file count, two or
   three example paths), the proposal, why (`why:`), and what happens with the
   other choice (`risk:`). Options:
   - `shared`, `custom`: share (suggested) / keep local / show the files;
   - `secrets`: keep local (suggested) / show which files (names only, never
     values) so the user can clean them and rescan; never share as they are;
   - `config`: no question, say it always stays local;
   - `media`, `data`, `large`, `collections`, `tool-output`, `personal`:
     keep local (suggested) / show the files. For `media`, say the important
     ones are in Jira; for `collections`, name the 1Password vault and item
     from the product config;
   - `code-repos`: keep local (suggested); list each with its remote, which
     goes into `project.json` so colleagues can clone it;
   - `skill-repo`: absorb with history (suggested) / absorb without history /
     keep it separate (the colleague doesn't get the skill).
4. **Show the result** before anything changes: the `.gitignore` from
   `scan_workdir.py gitignore <workDir> [--local PATH ...] [--share PATH ...]`
   with the user's choices, and what would be shared (file count and total
   size). Ask for the final yes.

5. **Move it in.** On the final yes:
   `project_repo.py add <workDir> --gitignore <file with the shown .gitignore>
   [--folder <name>] [--skills absorb|flat|separate]`. The folder name is the
   workDir's name unless the user picks another; products sharing one set of
   repos share one folder. When the project skill repo has uncommitted
   changes, `add` stops and lists them: ask "Commit these in the skill repo
   first, so they come along?" and on a yes rerun with
   `--commit-skill-changes`. If it stops at the size and secret gate, show the
   files, change the `.gitignore` with the user and run `project_repo.py
   commit <folder>`. Show what `add` printed: the move, every config, link and
   setting it repointed (the old path stays a link, so nothing breaks), and the
   commit. Then ask "Push <folder> to the company repo now?"; on a yes
   `sync_repo.py push <folder>`.

## Joining a colleague's project

`project_repo.py projects` (or the session-start note) shows a folder `NOT
configured here`.

1. `project_repo.py join <folder>` (add `--env` to set up only some
   environments; ask which the user tests on when there are many). It writes
   `config/<product>-<env>.json` from `project.json`, links them into
   `~/.claude/environments/`, links the project skill, adds the folder to
   `additionalDirectories`, and never overwrites a config that exists. Show its
   output.
2. **Only personal things are asked.** Each `ask:` line is a field holding
   `REPLACE_ME` (credentials, a path outside the folder). Ask for each, saying
   what it is for; the user can type it, point to where it is in 1Password, or
   leave it for later (then `checking-qa-agent` keeps reminding). Never ask
   about project facts: they come from `project.json`.
3. **Code repos.** For each `clone:` line ask "Clone <repo> now?" (all / pick /
   later) and run the printed `git clone` on a yes. Same access rules as the
   repo itself (an SSH key for that host).
4. **API collection.** For each `1password:` line offer to download the latest
   package now (testing-api, `references/onepassword-publish.md`, "Download"),
   into the product's `api.publish.apiCollectionsFolder` (or its `api.repo`).
5. Finish with `checking-qa-agent`. The new configs are local (`config/` never
   goes to git).

When `projects` says `ALSO set up locally in <dir>`, follow "Joining a project
you already have" instead.

## Merging a local copy (commands for "Joining a project you already have")

1. `project_repo.py compare <folder> --local-workdir <dir>` lists every
   difference: `[project-fact]`, `[work-setting]` (with repo and local
   values), and `[project-skill]` / `[notes]` / `[tickets]` files that differ
   or exist only locally. Ask about each one as the table above says, and
   apply each answer: the repo's value or file needs nothing; "make mine the
   team's" edits the file in the repo folder (for a fact: `project.json` and
   the local config); "keep mine only here" edits the local config; "decide
   later" goes into the final report. For a ticket file both sides changed,
   write the other version next to it as `<file>-<person>.md`.
2. `project_repo.py merge-local <folder> --local-workdir <dir>` moves into the
   repo folder everything it lacks (configs, code repos, tickets and notes only
   you had), keeps what both had in `<dir>-before-shared` (nothing is
   deleted; say so and where), leaves `<dir>` as a link to the repo folder and
   repoints configs, links and settings.
3. `project_repo.py join <folder>` creates configs for the environments you
   didn't have (it keeps the ones moved in).
4. Show `git status` of the repo folder, then ask "Push the merged project
   now?" (`sync_repo.py check-push`, then `sync_repo.py push <folder>`). Tell
   the user which project facts they changed for the team (old and new value),
   so they can tell colleagues.

## Pulling and pushing

**At session start** the hook (`sync_repo.py hook`) fetches, at most once per
10 minutes, and acts on `pull`:

- `auto`: pulls (fast-forward, or rebases your unpushed commits) and shows one
  line of what came in, per ticket and author. It never pulls over a file you
  changed that a colleague changed too, and stops a rebase that conflicts;
  then it says so, and you offer to sort it out: show both versions, and
  either commit yours and `sync_repo.py push --keep-both` (the colleague's
  stays, yours goes next to it as `<file>-<you>.md`) or drop yours after a yes.
- `ask`: asks the user, then `sync_repo.py pull`.
- `notify`: one line only; `manual`: nothing.

When a pull changes a `project.json`, the hook asks you to bring the local
configs' project facts up to date (`compare`) and tell the user each change.
It also lists colleagues' new projects (once a day each; see "Joining a
colleague's project").

**Ticket start.** When work starts on a ticket of a shared project (qa-tester,
testing-api ticket mode, retesting-tickets, writing-test-cases): run
`sync_repo.py claim <TICKET>`. It pulls first.

- `claimed`: ask once "Mark <TICKET> as yours in the shared repo, so
  colleagues see it?" and on a yes `sync_repo.py claim <TICKET> --push`
  (pushes only that commit; with other unpushed work it says so and doesn't
  push).
- `owned: <TICKET> by <name>` (exit 3): tell the user before doing anything
  else, and ask: work on it anyway (no claim), take it over
  (`claim --take`, after the user agreed it with that person) or stop.
- `yours`: go on.

**A project fact changes on this machine** (a URL, a prefix, the 1Password
item, a code repo, edited in a local `config/` file of a shared project): run
`project_repo.py init <folder> --update`, show the `project.json` diff (old
and new value), and push it with the next push; colleagues' hooks then ask
their Claudes to apply it.

**Pushing** (`pushWhen`):

- `task-end`: when the work on a ticket ends (the Jira comment is posted or
  drafted, or a retest verdict is given), ask "Push <TICKET>'s notes to the
  shared repo?".
- `next-day`: the session-start hook asks you to offer it once a day for work
  left from earlier days.
- `manual`: only when the user asks.

Before every push run `sync_repo.py check-push` and show it: what goes out per
ticket, and every `OVERLAP` (a colleague changed the same ticket, the project
skill or `project.json` since your last pull) or `OWNER` (the ticket is
someone else's) line. Then ask, and on a yes `sync_repo.py push`. It commits
through the size and secret gate, rebases onto colleagues' commits and
pushes; a conflict stops it with your commit kept (offer `--keep-both`).

