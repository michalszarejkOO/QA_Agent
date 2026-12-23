# environments/ config shape

`~/.claude/environments/` (created by `./setup.sh`; `environments/` in this repo
is a gitignored link to it) is the index of products: one JSON file per
product/environment, e.g. `acme-staging.json` or `beta-demo.json`. `qa-tester`
and `testing-api` match a ticket key or a repo name against each file's
`ticketPrefixes` to find the right one — never hardcode credentials or
environment facts into the skills/agent themselves.

Each product file is a **symlink** to the real file in that product's working
directory, `<workDir>/config/<product>-<env>.json`, the same way skills are linked
into `~/.claude/skills/`. So everything about a product (config, project skill,
testing and domain knowledge, evidence, run output) lives in its own folder and
goes away with it. Deleting
a project folder leaves a dangling link: the validator reports it and
`./setup.sh` removes it. Only the shared files, `atlassian-connectors.json`,
`evidence.json`, `handoff.json`, `qa-agent-updates.json`, `postman.json`,
`qa-agent-preferences.json` and `qa-agent-migrations.json`, are real files in
`~/.claude/environments/` (plus `.env.local` and `secrets-sync/`, see
"Secrets", and `knowledge-sync/`, see "Team knowledge repo").

Run `./setup.sh` first, then add products with the `configure-project` skill (or by
hand: write `<workDir>/config/<product>-<env>.json` and symlink it into
`~/.claude/environments/`), following the two shapes below (mix and match fields — both examples in one file is fine for
a product that has both a UI and an API collection).

- [`app-with-ui.example.json`](./app-with-ui.example.json) — a product `qa-tester`
  drives through a browser or a mobile app via the `testing-apps` skill: app/
  backoffice surfaces, login method, Basic Auth, pools of test credentials
  (logins and passwords only by name: `login.emailEnv` or `login.usernameEnv`,
  `login.passwordEnv`, `basicAuth.usernameEnv` and `basicAuth.passwordEnv`,
  see "Secrets" below), where the product's secrets come from
  (`secrets`), which tickets and how much code the domain knowledge may
  learn from (`domainKnowledge`: `tickets` passed-qa, done or all,
  `passedStatuses` the Jira statuses that mean passed QA, `code` verify,
  names-only or off; one block per product, shared in `project.json`,
  asked for every product with Jira) and, optionally, the team knowledge
  repo it shares its knowledge through (`sharedRepo`, see "Team knowledge
  repo" below). A
  mobile surface sets `platform` instead of `appUrl`, plus `installMode`. Runs
  test the installed TestFlight/Google Play/App Tester build by default;
  `installMode` only applies when the request asks for a local build: `clean`
  (default, uninstall and rebuild) or `update` (fresh build over the existing
  app, data kept).
- [`api-collection.example.json`](./api-collection.example.json) — a product
  `testing-api` runs an API collection against: which client (Bruno, Postman, or
  Insomnia), repo path (optional when the collection lives only where it is
  published), default environment, the environment ticket mode
  proposes for confirmation (`ticketEnvironment`, optional; without it, it asks),
  known stateful-case caveats, where updated collections and environments are
  published (`publish.target`: `1password`, `local`, `1password+local` or
  `confluence`; the collection always travels with its environments as one
  package, except to Confluence, which gets the collection alone),
  (optionally) a Confluence tracker page to publish results to, and the same
  `domainKnowledge` block as above.

- [`evidence.example.json`](./evidence.example.json) — one file for all products,
  saved as `environments/evidence.json`. It sets whether `qa-tester` records run
  evidence (a video per scenario, sorted into happy path, error handling and
  edge cases, plus a separate folder per bug with its screenshot and video)
  automatically (`"mode": "auto"`, the default) or asks first (`"ask"`). The
  evidence itself goes to the product's `workDir` (below), not to a folder set
  here; an optional `"dir"` is only a fallback for runs that match no product
  config. Web videos need a Playwright MCP server named
  `playwright-video` started with `--caps=devtools`. Add it once with
  `claude mcp add --scope user playwright-video -- ~/.claude/skills/testing-apps/scripts/playwright-mcp.sh --isolated --caps=devtools`.
  The wrapper gives each Claude window its own folder for Playwright's
  automatic output files instead of the folder Claude was opened in (see
  `skills/testing-apps/references/adapters/web.md`).
  Mobile videos use `agent-device record`.

- [`handoff.example.json`](./handoff.example.json) — one file for this machine,
  saved as `environments/handoff.json`. It sets what the `session-handoff`
  context hook does once a conversation's context passes `thresholdTokens`
  (default 250000): `"mode": "ask"` (the default) offers to save the work state
  to `<workDir>/qa-evidence/<TICKET>/handoff.md` and continue after `/clear`,
  `"auto"` saves it without asking, `"never"` stays silent. It speaks again only
  after the context grows by `repeatTokens` (default 40000).
  `"statusLine": "qa-agent"` sets the QA_Agent status line, whose `ctx` part
  shows the context in percent and tokens and turns green, purple (from 100k),
  yellow (from `thresholdTokens`) and red with `/clear!` (20k later); `"own"`
  keeps your own status line.

- [`qa-agent-updates.example.json`](./qa-agent-updates.example.json) — one file
  for this machine, saved as `environments/qa-agent-updates.json`. `checkDays`
  sets on which days of the week QA_Agent checks for a newer version of itself:
  a list such as `["mon"]` (the default) or `["mon", "thu"]`, `"daily"`, or
  `"never"`. The check runs at the first Claude session on a check day (new,
  resumed, or after `/clear`), or the next one if there was none that day; when there are new changes, Claude
  says so and asks whether to see what's new and update. Nothing is ever pulled
  without a yes.

- [`postman.example.json`](./postman.example.json) — one file for this machine,
  saved as `environments/postman.json`, needed once a product has
  `"client": "postman"`. `apiKeyRef` is a 1Password secret reference,
  `op://<vault>/<item>/<field>`, to the field holding your Postman API key (the
  key alone, or a note with the key in it). `skills/testing-api/scripts/postman-key.sh`
  reads it once and keeps the key in the macOS Keychain (service
  `qa-agent-postman-api-key`), reading 1Password again only when Postman rejects
  it; `postman-key.sh --forget` removes that copy. The `postman-sync` agent gets
  it through `postman-mcp-headers.sh` each time it connects to the Postman MCP
  server, so the server's tools never load into the main conversation. Migration 010 writes it.
- [`qa-agent-preferences.example.json`](./qa-agent-preferences.example.json) — one
  file for this machine, saved as `environments/qa-agent-preferences.json`. Per
  action (`confirmTicketEnvironment`, `publishCollection`, `postJiraComment`,
  `fileBugs`, `attachEvidence`, `updateProjectSkill` (adds a run's proposed
  lines to the product's `testing-knowledge/`; the name stays for
  compatibility), `updateDomainKnowledge`, `askDomainQuestions`,
  `updateLocalApp`, `planGates`, `publishProjectSecrets` (after a value is
  added or changed in `<workDir>/.env.project.<product>`, update the product's
  1Password item with `project_secrets.py push`; only for a product whose
  `secrets.source` is `1password`)): `ask` (the default; `updateLocalApp`
  defaults to `never`), `auto` or `never`, in `actions` for every product and in
  `products.<product>` for one. `assignTicket` has its own values: `link` (the
  default: the ticket link, you assign yourself), `connector`, `api` (assign
  after your yes) or `never`. `remindPoTeamQuestions` too: `weekly` (the
  default), `daily` or `never`, how often a session start lists the domain
  questions waiting for the PO and the team. `mobile.connection` is how
  `testing-apps` reaches a physical iOS/Android device, in order of
  preference: `["wifi", "usb"]` (the cable only when no device is ready over
  Wi-Fi), `["usb", "wifi"]`, or `["wifi"]` / `["usb"]` for only that one; not
  set, any ready device counts, cable and Wi-Fi equal. Simulators and emulators
  don't use it (`preferences.py connection` reads or sets it).
  `results.saveReportFiles` also saves reports as files (they're always
  shown in the chat); test cases and notes for a ticket are always saved to its
  folder. `claudePermissions` lists the Claude Code tool groups to allow.
  `sharing.pull` (`auto`, the default, `ask`, `notify`, `manual`),
  `sharing.publishWhen` (`task-end`, the default, `next-day`, `batch`,
  `manual`), `sharing.pullBeforeTask` (`always`, the default, `ask`, `never`),
  `sharing.batchRemindEvery` (default `3`, `0`: only the next-day
  reminder) and `sharing.updateOpenRequest` (`add`, the default, `ask`,
  `new`) set how colleagues' knowledge arrives, when Claude offers to
  publish yours, whether a task pulls the team's news before it reads a
  ticket, after how many tasks in the knowledge batch Claude asks to
  send it, and whether a publish adds to your still-open knowledge pull
  request or opens a new one
  (see "Team knowledge repo"; `preferences.py sharing` sets them).
  Written by `configure-project`, and by
  `skills/configure-project/scripts/preferences.py set` whenever the user
  answers "always" or "never"; see
  `skills/configure-project/references/preferences.md`.

## Working directory (`workDir`)

Every product file has a required top-level `"workDir"`: one folder per product
where every file a run produces lands, so switching projects means deleting one
folder instead of hunting across the machine. Several files for the same product
(one per environment) share the same `workDir`. Skills create the subfolders
on demand:

```
<workDir>/
  qa-evidence/<ticket or session>/                                  everything about one ticket
    test-cases.md                                                   writing-test-cases table, test data, results of every run and retest
    <YYYY-MM-DD>-<web|ios|android>/                                 testing-apps videos and bug screenshots
    notes/                                                          SQL, notes, scripts, data and API calls made to prepare this ticket's tests
  api-runs/<ticket or YYYY-MM-DD-<env>>/                            testing-api CLI results, report, exported collection and environments zips
    published-collection/                                           the published collection (1Password, local folder or Confluence); ticket runs work from here
  worktrees/<ticket or branch>/                                     fresh checkouts for mobile builds and branch API runs
  reports/                                                          create-quality-metrics HTML dashboards
  notes/, scripts/                                                  only what applies to the whole product, not to one ticket
```

A product with no collection repo the team shares leaves out `api.repo`, and
every `testing-api` run downloads the collection from where it is published
into its run folder. `api.publish.apiCollectionsFolder` (e.g.
`<workDir>/postman/`, required for the targets `local`, `1password+local` and
`confluence`) holds the last published package: runs update it after each
publish and start from it when the target can't be read. Code
repos may live inside `workDir` or anywhere else; `repo` fields keep pointing at
them either way.

## Old files (`legacyFileKeywords`)

Optional top-level list of words that appear in names of this product's files
outside `workDir` (e.g. `["Assessment Invoice"]`), besides ticket keys and the
product name. `configure-project`, migration 007 and `checking-qa-agent` use it to
find such files (`skills/updating-qa-agent/scripts/find_project_files.py`) and
offer to move them into `workDir`, always asking first.

## Project skill (`projectSkill`)

Optional but offered for every product: the folder of a skill that is the
product's map (what it is, where things are, the steps before a task, its
scripts). It lives inside `workDir` (usually `<workDir>/skills/<product>/`)
and is symlinked into `~/.claude/skills/`, so it loads in any session.
`configure-project` scaffolds it from
`skills/configure-project/assets/project-skill-template.md`.

The knowledge itself is in two folders of `workDir` with fixed names, not
config fields: `testing-knowledge/` (how to test the product: environments,
logins and test data, rules, setup, known issues; format in
`skills/configure-project/references/testing-knowledge.md`) and
`domain-knowledge/` (how it works as a business; `building-domain-knowledge`).
`qa-tester`, `testing-apps` and `testing-api` read the project skill and the
testing knowledge's index once they've matched the product, and propose
additions to the testing knowledge instead of to this repo's skills or
Claude's memory.

Runs without a ticket (generic API runs, standalone app runs) test the
product's staging-like branch. They detect it from merged MRs/PRs with
`skills/testing-apps/scripts/detect_env_branch.py`. To skip detection, set an
optional top-level `"targetBranch"` (e.g. `"staging"`) in the product's file.
Leave it out to keep detection on.

## Secrets (`.env.project.<product>` and your `.env.local`)

Passwords, tokens and keys are never in a config file, a project skill or
the knowledge folders. They live in two local files, `NAME=value` per line,
readable only by you:

- `<workDir>/.env.project.<product>` (e.g. `.env.project.acme`, from the
  config's `product` in lower case): what belongs to one product (test
  account passwords, peppers, environment API keys, DB access). Before
  migration 033 it was `<workDir>/.env.local`; that name isn't read any more.
- `~/.claude/environments/.env.local` (or under `$CLAUDE_CONFIG_DIR`): your
  own tokens that work in every project (Bitbucket, GitLab, GitHub, Figma, Postman, and the
  Jira API token for `assignTicket` `api`: `JIRA_<SITE>_EMAIL` and
  `JIRA_<SITE>_API_TOKEN`, see `skills/configure-project/scripts/jira_assign.py`).

`skills/configure-project/scripts/env_secrets.py` reads a name from the
project file first, then the user file (`get`, `where`, `names`, `init`,
`set`, `missing`, `add-names`, `move-to-user`, `personal`). The project file
is read only with `--workdir <workDir>`; an env file in the current folder is
never picked up, since it may be the tested app's own. When the workDir is
inside a git repo, `.env.project.*` is in its `.gitignore`. A personal token
(setup.md level `user`, or a name such as `GITLAB_TOKEN`,
`BITBUCKET_API_TOKEN`, `JIRA_<SITE>_API_TOKEN`) never goes into the project
file: the scripts refuse it there and point to the user file. Each product's `testing-knowledge/setup.md` lists the
names it needs, their level and where to get them.

**A test-account login and password in a config are names, not values.**
`surfaces.<surface>.login.emailEnv` (or `usernameEnv`),
`surfaces.<surface>.login.passwordEnv`, `basicAuth.usernameEnv` and
`basicAuth.passwordEnv` hold variable names (e.g.
`ACME_STAGING_REVIEWER_EMAIL`, `ACME_STAGING_REVIEWER_PASSWORD`,
`ACME_STAGING_BASIC_AUTH_USERNAME`); runs read each value with
`env_secrets.py get NAME --workdir <workDir>` right before typing it, and
never print it. The validator rejects a `password` key anywhere in a config
and an `email` or `username` in a `login` or `basicAuth` block; migration 023
moves old ones into `<workDir>/.env.project.<product>`
(`skills/updating-qa-agent/scripts/config_passwords.py`). So the login data
of a product lives in one place, `.env.project.<product>` (and the product's 1Password
item when its `secrets.source` is `1password`), and a config can be shared
with the team. A login's name says whose account it is, never the surface it
is typed into (`ACME_STAGING_REVIEWER_PASSWORD`, not
`ACME_STAGING_BACKOFFICE_PASSWORD`); the optional `login.role` (e.g.
`"reviewer"`) records it, and the agent proposes every name with its reason
and asks before writing it. Migration 028 renames older surface names.

**Where a new tester gets the project secrets: `secrets`** (top level, the same
block in every environment file of one `workDir`):

| `source` | Meaning |
| --- | --- |
| `1password` | One Secure Note item in the team's vault (`onePassword.vault`, `onePassword.item`) holds the product's secrets file (called `.env.local` inside the item, so older installs keep pulling it). `skills/configure-project/scripts/project_secrets.py pull --workdir <workDir>` writes it to `<workDir>/.env.project.<product>`, `push` sends that whole file to the item, `status` compares the two, names only |
| `manual` | A person hands the values over; `setup.md`'s "Where to get it" column says who |
| `none` | The product has no secrets |

Only the product file goes to 1Password, whole, never your own
`~/.claude/environments/.env.local`; a personal token in the product file
stops the push, and pull never writes one into it. 1Password is the source of truth: pull takes a value
changed only there, and never overwrites one that also changed on this
machine without your decision, and push stops when the item changed since this
machine last synced it (a small record per product in
`~/.claude/environments/secrets-sync/`, hashes only). After a project secret
is added or changed, the `publishProjectSecrets` preference (`ask`, `auto`,
`never`) decides whether the item is updated.

## Team knowledge repo (`sharedRepo`)

Optional, per product: the git repo where the team shares the product's
`domain-knowledge/`, `testing-knowledge/`, project skills and `project.json`
(the config without secrets and personal values). `url` is any git remote,
`clone` this machine's clone of it (one per repo, next to the working
directories, never the `workDir` itself), `branch` the team branch, `path`
the product's folder in the repo (nested when the repo groups products by
team, e.g. `team-a/acme`); `folders` and `host` are optional. `folders`
gives the repo's names for the shared folders when they differ
(`{"testing-knowledge": "testing"}`); it comes from the product's entry in
the repo's `products.json`, so every tester of a product has the same one. Every
config of one working directory carries the same block. What this machine
last agreed with the team (one hash per file, the team commit, pull requests
still waiting) is kept in `~/.claude/environments/knowledge-sync/`, never in
the config. Written by `skills/sharing-qa-projects/scripts/team_repo.py`;
the contract is `skills/configure-project/references/team-repo.md`.

Never commit real credentials, even to a private repo — that's exactly why
`environments/` itself stays gitignored and only these scrubbed examples are
tracked.

## Validating your files

`validate_environments.py` checks every `environments/*.json` file for the
structural mistakes above (missing required fields, a bad `api.client`, a
product with neither `api` nor `surfaces`, an incomplete `confluence` block,
a login or password written into a config, a `passwordEnv` / `emailEnv` /
`usernameEnv` that isn't a variable name,
a bad `secrets` or `sharedRepo` block) and two cross-file consistency checks: that a product's
`jira.connector` names a connector that actually exists in
`atlassian-connectors.json` and that the two files agree on which site it
points at, and that every config of one working directory has the same
`secrets` block and the same `sharedRepo` block.

```
python3 environments.example/validate_environments.py
```

Defaults to `$CLAUDE_CONFIG_DIR/environments` if set, else
`~/.claude/environments` (the same resolution `qa-tester`/`testing-api`/
`routing-qa-tickets` use) — or pass a directory explicitly. This only checks
that the files agree with each other; it can't tell you whether a connector
is actually authorized for the site it claims right now — that drifts
independently of the files and needs a live check with that connector's own
`getAccessibleAtlassianResources` tool.
