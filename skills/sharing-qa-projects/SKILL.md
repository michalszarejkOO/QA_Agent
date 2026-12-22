---
name: sharing-qa-projects
description: Shares a product's knowledge with the team through a team knowledge repo on any git host - domain-knowledge, testing-knowledge, the project skills and project.json (the product config without secrets or personal values). The workDir is never the repo; a separate clone is used only to send and fetch, files are copied. Connects a product to a repo, joins a colleague's product from products.json, creates a new team repo, publishes this machine's changes as a pull request after the user's yes (secret, name and size check first), pulls colleagues' changes, offers colleagues' open pull requests for review at session start, and stops on a file changed on both sides until the user decides. Evidence, notes, configs and .env.local never leave the machine.
when_to_use: "Trigger on: 'podłącz repo zespołu', 'connect the team knowledge repo', 'załóż repo wiedzy zespołu', 'create the team knowledge repo', 'dołącz do projektu z repo zespołu', 'udostępnij wiedzę', 'wyślij wiedzę do zespołu', 'publish the knowledge', 'pobierz wiedzę', 'pull the knowledge', 'przejrzyj PR-y z wiedzą', 'review colleagues knowledge pull requests', the team-repo step of configure-project, migration 024, a session-start note about the team knowledge repo, the end of a ticket run that changed the knowledge. Do NOT trigger for the QA_Agent repo itself (updating-qa-agent), product code repos, the product's 1Password secrets (configure-project, project_secrets.py) or publishing an API collection (testing-api)."
---

# Sharing knowledge with the team

A team keeps what QA_Agent knows about its products in one git repo. The
contract (layout, `products.json`, what is shared and what never is) is
[configure-project references/team-repo.md](../configure-project/references/team-repo.md);
how the knowledge itself works is
[building-domain-knowledge references/how-knowledge-works.md](../building-domain-knowledge/references/how-knowledge-works.md).

```
workDir (where the agent works)        team repo clone (only to send and fetch)
~/Projects/Acme/                       ~/Projects/qa-knowledge/
  domain-knowledge/   <-- copy -->       acme/domain-knowledge/
  testing-knowledge/  <-- copy -->       acme/testing-knowledge/
  skills/acme/        <-- copy -->       acme/skills/acme/
  config/*.json       <- project.json ->  acme/project.json
  qa-evidence/ notes/ .env.local          (never)
                                         products.json, README.md, .gitignore
```

## Non-negotiable rules

| Severity | Rule |
| --- | --- |
| NEVER | Push, merge or open a pull request without the user's yes in this conversation. The only pushes are `knowledge_sync.py publish` (a new `knowledge/...` branch), `knowledge_sync.py merge` and `team_repo.py push-branch` (a brand-new team branch). Nothing force-pushes; the team branch changes only through a pull request (on a repo without pull requests, `merge --via-git` after a yes). |
| NEVER | Work inside the clone, edit files there or copy anything into it by hand. The agent works in the workDir; the scripts copy. |
| NEVER | Overwrite a file changed on both sides. Show both versions (`knowledge_sync.py diff`), the user decides, only then `pull --team FILE` or `--mine FILE`. |
| NEVER | Print a token or a secret. Host tokens are names in `~/.claude/environments/.env.local` (`GITHUB_TOKEN`, `BITBUCKET_EMAIL` + `BITBUCKET_API_TOKEN`, `GITLAB_TOKEN`), read by the scripts only. |
| MUST | Show what goes out (`publish --dry-run`) before asking to publish, and stop on anything the check flags (exit 4): the user fixes the file, the agent never bypasses it. |
| MUST | Say where every suggestion comes from: `git ls-remote`, `products.json`, the product config, or a guess. |

## Scripts

Run with `python3 -I ~/.claude/skills/sharing-qa-projects/scripts/<script>`.

| Script | Does |
| --- | --- |
| `team_repo.py` | `branches URL`, `clone`, `products`, `create`, `push-branch`, `join`, `link`, `add-product`, `unlink`, `project-json` (see its docstring) |
| `knowledge_sync.py` | `status`, `diff`, `pull`, `publish`, `requests`, `merge`, `environment`, `offered`, `hook` |
| `register_sync_hook.py` | Registers `knowledge_sync.py hook` as a SessionStart hook (`setup.sh` runs it) |

Settings: the product config's `sharedRepo` block (one per product), the
preferences file's `sharing.pull` and `sharing.publishWhen`
(`configure-project/scripts/preferences.py sharing`), the sync record in
`~/.claude/environments/knowledge-sync/`.

## Connecting to a team repo

Used by configure-project ("Does your team have a repo with project
knowledge?"), migration 024 and "podłącz repo zespołu".

1. **Ask for the URL** (SSH or HTTPS; a link copied from the browser works
   too). Run `team_repo.py branches URL` and show what it found: host,
   default branch, branches, and how pull requests will work from this
   machine. If it fails, show the error and its `hint:` (an SSH key or an
   HTTPS token for that host) and stop until the user fixed it. Suggest the
   same URL form (SSH or HTTPS) the user's code repos use
   (`git -C REPO remote get-url origin`).
2. **Pull requests need a token** (only for opening and merging them; git
   itself uses the SSH key). When the `pull requests:` line says a token is
   missing, explain which (GitHub: `gh auth login`, or `GITHUB_TOKEN`;
   Bitbucket Cloud: `BITBUCKET_EMAIL` and `BITBUCKET_API_TOKEN`, an Atlassian
   API token with pull request read and write; GitLab: `GITLAB_TOKEN` with
   `api` scope) and offer to save it with
   `configure-project/scripts/env_secrets.py set NAME --user` (hidden
   prompt). Without one, publishing prints the link to open the pull request.
3. **Clone once:** `team_repo.py clone --url URL --dir DIR`, suggesting
   `~/Projects/<repo name>` (a guess: next to the working directories). An
   existing clone of the same repo is reused. The clone stays on the team
   branch (ask which branch when the repo has several; the default branch
   is suggested).
4. **Empty repo** (no branches): follow "Creating a team repo".
5. **Products** (`team_repo.py products --clone DIR`), for each:
   - not on this machine: ask "Do you work on PRODUCT?" and on a yes follow
     "Joining a product";
   - configured here but not linked: ask to link it (`team_repo.py link
     --workdir W --clone DIR --folder F`), then `knowledge_sync.py status`
     and go through "Conflicts" for every file that differs (a first sync
     has no base, so a difference counts as changed on both sides);
   - linked: say so.
6. **A product of this machine the repo doesn't have:** ask "Share PRODUCT
   with the team?" (**later** / now). On now: `team_repo.py add-product
   --workdir W --clone DIR --folder FOLDER` (folder suggested: the product
   name in lower case; skills: the product's project skill), then
   "Publishing".
7. **The two settings**, when not set yet (`preferences.py sharing` prints
   the current values): ask how colleagues' knowledge arrives (**auto**
   pulled at session start, you get one line / ask / notify / manual) and
   when Claude offers to publish yours (**task-end** after a task that
   changed the knowledge / next-day / manual; publishing always asks). Save
   with `preferences.py sharing --pull MODE --publish-when WHEN`.

## Joining a product

`team_repo.py join --clone DIR --folder FOLDER --workdir W`, the workDir
suggested as `~/Projects/<Product>` (a guess; it must not have configs yet,
otherwise use `link`). It writes one config per environment from
`project.json` into `W/config/` (linked into `~/.claude/environments/`),
takes `secrets` from `products.json` without asking, links the product,
copies the knowledge in and links the project skills. Then go through its
output:

- `ask:` a personal field set to `REPLACE_ME` (the Atlassian connector name,
  a code repo path): ask for each, or leave it for later
  (`checking-qa-agent` keeps reminding). Write the answer into the config.
- `clone:` a code repo the product uses: ask whether to clone it now and
  where, then write the path into the config.
- `secrets: 1Password item ...`: offer `project_secrets.py pull --workdir W`
  (configure-project), which brings every project secret at once.
- `still missing in .env.local`: list the names with where to get each, from
  `testing-knowledge/setup.md`.

## Creating a team repo

"załóż repo wiedzy zespołu", or the URL points to an empty repo.

1. The user creates an empty repo on their host (or, with their token and
   after a yes, the agent creates it through the host's API).
2. `team_repo.py clone`, then `team_repo.py create --clone DIR --branch
   main --products "Acme, Beta"` writes README.md, the allowlist .gitignore
   and an empty products.json and commits them locally. Show the files.
3. Ask "Push the new team branch?" and on a yes `team_repo.py push-branch`.
4. Add the products with `add-product` and publish them ("Publishing").
   Until a colleague reviews, the first tester may merge their own pull
   request after a yes.

## Publishing

When `sharing.publishWhen` says so (task-end: a task changed the
knowledge, offered as configure-project `references/preferences.md`,
"Offering to publish the knowledge", says; next-day: the session-start note) or when the user asks:

1. `knowledge_sync.py publish --workdir W --dry-run`. Show the list: each
   file and whether it's new, changed or removed, the products.json entry
   when it is part of it, files kept local, and how the pull request will be
   opened.
   - Exit 3 "pull first": the team changed files this machine doesn't have
     yet; pull (and settle conflicts) first.
   - Exit 4: the check found a secrets file, a file over the size limit or
     a possible secret (`file:line`, never the value). Show it; the user
     fixes the file (a value goes to `.env.local`, `setup.md` names it).
2. Ask "Publish these N files as a pull request to BRANCH?". On a yes run it
   without `--dry-run`. Show the pull request link, or the link to open it
   by hand when there is no token, or (a repo without pull requests) that
   the branch waits for a merge.
3. On no, nothing changes. When the user said no to a task-end offer, run
   `knowledge_sync.py offered --workdir W` so next-day doesn't ask again today.

## Pulling

`knowledge_sync.py pull --workdir W`: the clone fast-forwards to the team
branch and every file changed only there is copied into the workDir;
`project.json` changes are written into the configs (personal values stay).
It lists what came in, created configs and their `ask:` lines.

**An environment a colleague removed.** When the team's `project.json` no
longer has an environment this machine still has (and hasn't changed since
the last sync), pull lists it under "removed in the team repo by a
colleague" and ends with exit 3; publish doesn't send it back meanwhile.
For each one, show its config paths and ask "Kolega usunął środowisko X z
repo zespołu. Usunąć je też tutaj?" (in the user's language, no default):

- **yes**: `knowledge_sync.py environment --workdir W --name X --delete
  --dry-run` lists the files (the link in `~/.claude/environments/` and the
  real file), then the same without `--dry-run` removes them;
- **no, keep it only here**: `--keep`. It stays on this machine, out of
  `project.json`, and isn't asked about again. Once its config changes
  here, it counts as this machine's change and goes out with the next
  publish.

## Conflicts

A file changed here and in the team since the last sync. Nothing was
overwritten. For each file:

1. `knowledge_sync.py diff --workdir W FILE` shows what each side changed
   against the agreed base.
2. Explain both changes in plain words and ask (no default): **take the
   team's** / **keep mine** (it goes out with the next publish) / **combine**
   (write the combined text into the workDir file, show it first).
3. `knowledge_sync.py pull --workdir W --team FILE` or `--mine FILE` (also
   after combining). The domain notes' index (`domain-knowledge/README.md`)
   is better regenerated than merged: take the team's (`--team`), then run
   `building-domain-knowledge/scripts/domain.py index W/domain-knowledge`;
   what it adds goes out with the next publish. An index table in `testing-knowledge/` is combined by
   keeping every row of both sides.

## Colleagues' pull requests

The session-start note (or "przejrzyj PR-y z wiedzą") lists open knowledge
pull requests into the team branch that this machine didn't send
(`knowledge_sync.py requests --workdir W`). Offer to review each: show its
changes (the link, or `git -C CLONE diff BRANCH...origin/KNOWLEDGE_BRANCH`)
and check them like a knowledge edit (sources present, no secrets, nothing
that contradicts the domain notes without saying so). Merge only after a yes:
`knowledge_sync.py merge --workdir W --request ID` (`--via-git` on a repo
without pull requests); it pulls afterwards. Without a token the user merges
on the host's page, then pull.

## At session start

`knowledge_sync.py hook` runs for every linked product, at most every 10
minutes, per `sharing.pull`:

- `auto`: pulls what changed only in the team and says how many files came in;
- `ask`: asks the user whether to pull now;
- `notify`: one line only; `manual`: nothing (no fetch, no pull requests).

It also names conflicts (go through "Conflicts"), environments a colleague
removed ("Pulling"), colleagues' open pull
requests ("Colleagues' pull requests") and, with `publishWhen` next-day,
knowledge of this machine not yet published ("Publishing").
