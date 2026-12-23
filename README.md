# QA_Agent

Overview of the agent and skills that drive Claude Code in a QA role. This repo is
the **source of truth** — it holds real files, not symlinks. `./setup.sh` links them
into `~/.claude/skills/` and `~/.claude/agents/` so they're visible to Claude Code
from any project on this machine; editing in the repo or through the symlink is
physically the same file.

## Setup on a new machine / after cloning

```
git clone <this-remote> && cd QA_Agent
./setup.sh
```

This links every agent under `agents/` and every folder under `skills/` into `~/.claude/`
(or `$CLAUDE_CONFIG_DIR`, if set). If something else already lives at those paths,
`setup.sh` backs it up to `.bak` before swapping in the symlink — safe to re-run.

It also creates `~/.claude/environments/` (global, never committed to any repo), the
index of products, plus `environments/` in this repo as a convenience link to it,
removes product links there whose project folder is gone, and installs the
1Password CLI (`op`) with Homebrew if a product needs it and it's missing. `op` is
required once you test an API and publish its collection with its environments
(which hold tokens) to 1Password, the default `configure-project` suggests; setups for
UI testing only don't need it. Turn on its sign-in once in the 1Password app (Settings > Developer >
Integrate with 1Password CLI); you always approve access yourself, Claude never
handles the password.

Then add your products: ask Claude to run the `configure-project` skill
(`skills/configure-project/`). It walks you through which Atlassian connectors are
authorized (Atlassian's own MCP server only: the claude.ai Atlassian connector or
`https://mcp.atlassian.com/v2/mcp`, see
[`connectors.md`](./skills/configure-project/references/connectors.md)) and which
products/repos you're testing, and for each product writes
`<workDir>/config/<product>-<env>.json` in the project's own working directory and
symlinks it into `~/.claude/environments/`. Shape and fields are documented in
[`environments.example/`](./environments.example/).

## Updating an existing install

```
git pull
./setup.sh
```

Or open Claude in this folder and say "set up QA_Agent" / "zrób setup": `CLAUDE.md`
tells it to run `setup.sh` and then whichever of `configure-project` (no products
yet) or `updating-qa-agent` (pending migrations) applies.

The first `setup.sh` also enables the repo's git hooks (`core.hooksPath=.githooks`):
from then on every `git pull` and branch switch re-runs `setup.sh` and prints
whether the setup needs an update, and every commit is checked for product
names from your own configs (product, Jira prefix, hostnames, vaults; see
`skills/updating-qa-agent/scripts/product_terms.py`), so the skills stay
product-agnostic. Git never enables hooks by itself, so that
first run is always manual. `setup.sh` also registers a Claude Code
SessionStart hook (`skills/updating-qa-agent/scripts/check_updates.py`): whatever
folder you open Claude in, it fetches the QA_Agent repo and, if there are new
changes, says a newer version is available and asks whether to see what's new
and update. It never pulls without your yes. It checks only on the days of the
week you choose (`checkDays` in `~/.claude/environments/qa-agent-updates.json`,
e.g. Monday, or Monday and Thursday; also "daily" or "never"; Monday by default),
at the first new, resumed or cleared (`/clear`) session that day, or the next
one if you skipped that day. On those days it also notices migrations you
pulled in the terminal but haven't applied yet, and offers to go through them.
`configure-project` asks once, and you can change it any time by saying "change
update settings" / "zmień ustawienia aktualizacji". `qa-tester`, `testing-apps` and `testing-api` also
check the setup at the start of a run and warn when it's out of date.

**What runs by itself.** `~/.claude/environments/qa-agent-preferences.json`
sets, per action, whether QA_Agent asks first (`ask`, the default), just does it
(`auto`) or never does it (`never`): confirming the ticket environment,
publishing the API collection, posting the Jira comment, filing bugs, attaching
evidence, adding lines to the testing knowledge. Each question offers "Yes, always"
and "No, never ask", which save the answer, so you're asked once. Safety stops (a
newer published version, a production environment, secrets, a likely duplicate
bug) always ask. `claudePermissions` in the same file lists which tool groups
Claude Code may use without its own prompt (`preferences.py permissions
--apply` adds them to `~/.claude/settings.json`). Say "zmień ustawienia
QA_Agent" / "change my QA_Agent preferences" to change it; details in
`skills/configure-project/references/preferences.md`. Whatever the settings,
every test run ends with the summary, the scenario table, the Jira comment draft
and the bug drafts in the chat.

To see whether everything a run needs is in place (links, hooks, configs, MCP
servers, tools, Jira access), say "check QA_Agent" / "sprawdź setup": the
`checking-qa-agent` skill prints a FAIL/WARN/OK report with a fix command for each
problem and changes nothing. `setup.sh` prints the same report minus the live Jira
check, and `configure-project` / `updating-qa-agent` end with it.

`setup.sh` does everything that needs no decision and lists any pending
**migrations**: changes that existing installs can't pick up from `git pull` alone
(a new required config field, files that move, an MCP server registered
differently). Apply them by telling Claude "update QA_Agent" / "aktualizuj skille":
the `updating-qa-agent` skill runs them in order, asks only what it can't work
out (e.g. a project's working directory), and records what's done, so every
machine ends up with the same setup however many updates it skipped.

## Context and token cost

Opus 4.7 and later, Sonnet 5 and later and the other current models run in
Claude Code with a 1M-token context window by default (there's no 200k variant
to pick in `/model`). With nothing else set, a session compacts only near 1M
tokens, and every turn (each message and each tool call) sends the whole
conversation again. A QA session easily has 200–300 turns, so the context size
is what drives the cost.

**Recommended: compact at 350k tokens.** In `~/.claude/settings.json`:

```json
"autoCompactWindow": 350000
```

For the current session only, run `/autocompact 350k`. For one long session where
every detail matters (a data migration, a long investigation), run
`/autocompact auto` in it to get the full 1M back. The environment variable
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` overrides the setting. `checking-qa-agent`
reports what's set; migrations 009 and 021 ask on existing installs.

What it changes, for one long day on Opus 5.5 (prices as of 30.10.2026: cache
read $0.20, 1-hour cache write $8, per million tokens). The example session has
300 turns and would grow to about 600k tokens without compaction:

| Compact at | How the context grows | Average per turn | Reading context, 300 turns | Coming back after a break (cache expired) |
| --- | --- | --- | --- | --- |
| 200k | saw-tooth up to 200k, ~3 compactions | ~100k | ~$6 | ~$1.60 each |
| 250k | saw-tooth up to 250k, ~2 compactions | ~125k | ~$7.50 | ~$2 each |
| 300k | saw-tooth up to 300k, ~2 compactions | ~150k | ~$9 | ~$2.40 each |
| 350k (recommended) | saw-tooth up to 350k, ~1 compaction | ~175k | ~$10.50 | ~$2.80 each |
| 1M (default) | straight up to 600k, no compaction | ~300k | ~$18 | ~$4.80 each |

With a few breaks a day that is roughly $6–10 at 200k, $7.50–12 at 250k, $9–14 at 300k, $10.50–16 at 350k and $18–35
at 1M. Output tokens cost about the same in all of them. A session that never
passes 200k costs the same whichever window is set. The 350k window costs a little more than the smaller ones but interrupts
long QA sessions less often, and it leaves room for the session-handoff hook,
which by default speaks at 250k, before Claude Code compacts. A longer context isn't
better quality either: the model keeps track of details less well at 600k than
after a fresh summary. QA_Agent keeps product knowledge in files in the product's working directory, so a
compaction rarely loses anything a ticket needs. Starting each new ticket with
`/clear` keeps sessions short as well.

Other things that add to every session and every subagent: plugins and MCP
connectors you don't use (their tool lists and skill descriptions load each
time). Check with `claude plugin list` and `claude plugin details <name>` (it shows
the token cost), and turn off unused claude.ai connectors in claude.ai → Settings
→ Connectors.

## Making changes to QA_Agent

Before every commit, decide whether the change affects machines that already use
QA_Agent (a config field, a user setting, an MCP registration, files that move, a
new choice the user should make). If it does, add a migration in the same commit:
`skills/updating-qa-agent/migrations/NNN-<slug>.md` with the sections "What
changed", "Is it needed", "Fresh install", "Steps" and "Verify" (details in
[`skills/updating-qa-agent/SKILL.md`](./skills/updating-qa-agent/SKILL.md)), then run
`python3 -I skills/updating-qa-agent/scripts/migrations.py lint`. Steps are written
as a wizard. "Fresh install" says whether new users get the same wizard during
their first setup (`ask`) or not (`skip`, it only fixes older installs). Existing
users get it at their next update: on their update-check days Claude offers it,
also when they already pulled in the terminal. End the commit message with
`Migration: NNN-<slug>` or `Migration: none (<why>)`. A change that only edits
skill text needs no migration.

Before opening a pull request, add the release note to
[`CHANGELOG.md`](./CHANGELOG.md) under "Unreleased": one bullet per feature (not
per commit), written for the people who use QA_Agent, the same text as the pull
request description. Claude shows these notes to everyone when it offers the
update. Removing or renaming a skill folder:
add its old name to `RETIRED_SKILLS` in `setup.sh`. Keep skills and the agent
product-agnostic (see "Generic skills here, project knowledge in the project").

## Contents

- `environments/` (symlink to `~/.claude/environments/`, in `.gitignore` — never
  commit) — per-product/per-environment config with access details (Basic Auth, test
  login; passwords only by name, the values sit in the product's `.env.project.<product>`, and
  the team can share that file through one 1Password item) for pinned staging
  environments, one JSON file per product/env — e.g.
  `acme-staging.json` for tickets with prefix `ACME-*`. Global location = the same
  config visible to `qa-tester`/`testing-api` regardless of which project/repo you
  happen to be working in — a new app arrives, you add another
  `<product>-<env>.json` file with a `ticketPrefixes` field, and both find it
  automatically by ticket prefix or repo, instead of waiting for details to be
  pasted in mid-session. Each product file also names a required working
  directory (`workDir`): the one folder where everything a run produces for that
  product lands (evidence, API run output, worktrees, reports), so dropping a
  project means deleting one folder. See [`environments.example/`](./environments.example/) for
  the exact JSON shape (separate examples for a product with a UI and a product with
  an API collection). `environments.example/validate_environments.py` checks the
  shape of these files (required fields, valid `api.client`, a product with neither
  `api` nor `surfaces`, a `workDir` that doesn't exist) and one cross-file consistency check: whether a product's
  `jira.connector` actually exists in `atlassian-connectors.json` and whether the two
  files agree on the site. It does not check whether a given connector is actually
  authorized live right now — that drifts independently of the files and needs a
  separate `getAccessibleAtlassianResources` check.

- `skills/configure-project/` — interactive setup wizard for a new clone: asks which
  Atlassian MCP connectors are authorized and for which sites, then asks about each
  product (ticket prefixes, working directory, repo path, web/mobile UI and/or API collection,
  credentials, where the collection goes: 1Password, local, both, or Confluence) and writes the resulting
  `environments/*.json` files. Never edits any other skill or agent file — config
  only.
- `skills/sharing-qa-projects/` — shares each product's knowledge with the
  team through a team knowledge repo: join a product, publish changes as a
  pull request, pull colleagues' changes, conflicts decided by you (see
  "Sharing the knowledge with your team").
- `agents/qa-tester.md` (rare cases it reads on demand in `agents/qa-tester/`; the ticket, PR and design link through `reading-jira-tickets`) —
  the subagent, on Sonnet (Opus for one run when you ask for it: "puść na
  Opusie"), that performs QA on a live application based
  on a Jira ticket, a PR diff, and (optionally) a Figma design — execution against
  the live app (Playwright for web, `agent-device` for iOS/Android) is delegated
  entirely to the `testing-apps` skill. It never edits code, and never publishes
  anything to Jira without the user's explicit approval. Additionally, when a
  ticket/diff plausibly touches accessibility (forms, custom controls, contrast,
  focus order, ARIA, screen-reader-dependent flows), it checks the affected
  screens: with the `auditing-accessibility` skill when that skill is installed
  (it isn't part of this repo), otherwise from the accessibility tree (labels,
  roles, focus order; contrast reported as not checked). Confirmed violations go
  into the "Bugs and deviations found" section, tagged with the WCAG criterion.
  The skill is deliberately left unbound in the frontmatter, so it isn't loaded
  on every agent run regardless of whether the ticket has anything to do with
  accessibility.
- `skills/writing-test-cases/` — writes static test cases (Title / Preconditions /
  Steps to reproduce / Expected result) from a ticket/diff, independent of
  execution. Preloaded into `qa-tester` (its "Derive scenarios" step).
- `skills/reading-jira-tickets/` — reads a ticket fully before a test or a
  document: picks the connector for its site, the issue with every comment,
  web link and the linked issues it relies on, the Figma link, the PR or branch
  and its diff, and how to search Jira with JQL. Read-only. Preloaded into
  `qa-tester`; testing-api ticket mode, `routing-qa-tickets`,
  `retesting-tickets` (with parent and related issues), `writing-test-cases`, `preparing-refinement-questions`,
  `find-duplicates` and `create-quality-metrics` use it too.
- `skills/writing-jira-comments/` — drafts the QA comment for a ticket in the
  product's own format (the project skill's "Jira QA comment" section) or the
  default template. Draft only; preloaded into `qa-tester`, used by testing-api
  ticket mode and `retesting-tickets`.
- `skills/retesting-tickets/` — retests tickets sent back to QA (a fixed bug, a
  task reworked after a failed test): reads each with its parent and related
  issues, checks the fix is deployed, repeats the failing steps plus a few
  checks around the fix through the API or the app, and returns Fixed, Not
  fixed, Fixed with a regression or Can't verify per ticket with comment
  drafts. Runs in a subagent; never posts or transitions.
- `skills/building-domain-knowledge/` — keeps how a product works as a
  business (concepts, statuses and transitions, rules, roles, integrations and
  the links between them) as linked notes in the product's
  `<workDir>/domain-knowledge/`, each fact with its source and status. Built once
  (in subagents) from the spec, QA's notes and the Jira tickets the product's
  `domainKnowledge` setting counts as tested (passed QA by default, each read in
  full with its comments; untested tickets stay out), with the code used only to
  check names and spot disagreements (`code`: verify / names-only / off), never
  as proof of how it should work. Then grown by every ticket run's domain
  findings per the `updateDomainKnowledge` preference; contradictions between
  spec, tickets and behaviour become open questions. Ticket runs, test cases and refinement questions read only the
  notes the ticket touches (`scripts/domain.py related`), and the links point
  to side effects worth checking.
  Open questions sit in one file, each marked with who answers it (`user`,
  `po`, `team`); a SessionStart hook reminds you at most once a day of the
  ones waiting for you (`askDomainQuestions`: ask / auto / never), weekly of
  the ones for the PO and the team with an offer of the refinement list
  (`remindPoTeamQuestions`: weekly / daily / never), and of questions parked
  until a ticket passes QA (`- Waits for: ABC-123`), whose status Claude then
  reads. "zadaj mi pytania domenowe" goes through yours any time.
- `skills/analyzing-recordings/` — looks at a screen recording or screenshot
  the user gives as a file path, in the context of its product and ticket,
  inside a subagent: extracts only the frames where the screen changes
  (`scripts/extract_frames.py`), returns a timeline, a verdict against the
  ticket and two or three key frames, so no image stays in the main
  conversation. Hands a defect on to `reporting-bugs`.
- `skills/reporting-bugs/` — drafts a bug report (Title / Steps to reproduce /
  Expected / Actual). `qa-tester` reads it only when a run finds a bug (its
  "Bug report draft" step), so it isn't loaded on every run. Never publishes on
  its own — draft only. Calls `find-duplicates` itself before drafting.
- `skills/find-duplicates/` — checks in Jira whether a similar bug/task already
  exists before a new one is filed; only searches and reports, never files/links
  anything itself. An automatic first step of `reporting-bugs`; `qa-tester`
  reads it through `reporting-bugs` only when a run finds a bug.
- `skills/testing-apps/` — executes scenarios against a live app: one skill, one
  adapter choice based on the shape of the target (URL → web/Playwright, bundle
  id/device name → mobile/`agent-device`), instead of two separate places carrying
  the same logic. The web adapter (`references/adapters/web.md`) carries what used
  to be written inline in `qa-tester.md`: a fresh session on every run,
  network-before-clicking, screenshot-then-judge discipline. The mobile adapter
  (`references/adapters/mobile.md`, formerly a standalone `testing-mobile-apps`
  skill) carries the `agent-device` mechanics: converting screenshot pixels to
  points for `press`, verifying a "dead button" both by ref and by coordinates (to
  catch real accessibility hit-frame mismatches instead of reporting a false
  alarm), the shared daemon that holds onto stale environment variables, and a
  separate reference file for one-time signing setup on a physical iPhone. Rules
  shared by both platforms (the real-account/real-payment boundary, "don't judge
  without examining the screenshot") live once, in `references/execution.md`,
  not duplicated per adapter. `SKILL.md` itself only picks the adapter and
  decides where a standalone run happens, so a conversation that hands the run
  to a subagent doesn't load the execution rules. Deliberately scoped to web + mobile (iOS/Android) —
  `agent-device` also supports macOS/TV, but this skill doesn't reach into that.
  Used by `qa-tester` in its "Execute" step, and also callable directly for
  exploration or dogfooding without a full ticket/PR context (a ticket retest
  is `retesting-tickets`).
  Such a direct run goes to a subagent, so its screenshots and snapshots don't
  stay in the main conversation and get sent again with every later turn.
- `skills/preparing-refinement-questions/` — generates refinement-session questions
  from a Jira ticket. **Standalone skill, deliberately unbound** from any agent
  (it applies before a feature is delivered, so `qa-tester` would never use it —
  binding it would only raise the context cost of every test run).
- `skills/testing-api/` — runs a repo's API test collection (Bruno, Postman, or
  Insomnia) via that tool's CLI against a live environment and produces a
  pass/fail report ready for a Jira comment (for a ticket, the endpoint, request
  and response of the happy path). It can publish the collection, the tests
  collection and the environments as one package to the product's
  `api.publish.target`: `1password` (one zip in one vault item), `local` (the
  `api.publish.apiCollectionsFolder`), `1password+local`, or `confluence` (the
  collection without environments on the page, the package in the local
  folder). It checks for a newer published version first and publishes after
  your yes, or by itself when your preferences say so. The run itself goes to a
  subagent on Sonnet (Opus for one run when you ask for it: "puść na Opusie"), so CLI output and
  response bodies stay out of the main conversation; the main conversation
  gathers the brief, asks what your preferences leave open, and posts, files or
  publishes as they say. **Standalone, deliberately
  unbound** from `qa-tester` — this is collection-level API testing, not manual QA
  against a live app. Product- and tool-agnostic: which repo/collection/client and
  (if applicable) where it's published comes from
  `environments/<product>-<env>.json` → the `api` key (`client`: `bruno` |
  `postman` | `insomnia`, plus repo, collectionPath, defaultEnvironment,
  optionally ticketEnvironment, knownCaveats, optionally publish and confluence). Tool-specific mechanics (how to package the
  collection, the exact CLI invocation, where per-case annotations/caveats live)
  live in one adapter file per client (`references/adapters/{bruno,
  postman,insomnia}.md`); everything else (report template, Confluence publishing,
  stateful-case detection) is shared and not duplicated. This skill generalizes a
  pattern first proven on a single project's local `.claude/skills/` collection
  runner, before Postman and Insomnia were added as further adapters once it became
  clear different projects use different API clients and separate skills would have
  duplicated the same reporting logic.
- `agents/postman-sync.md` — started by `testing-api` before it publishes a
  Postman collection: brings the repo's collection and environment files up to
  date with the user's Postman app. The Postman MCP server connects only inside
  this agent (inline `mcpServers`, the `minimal` tier), signed in with the user's
  Postman API key that `skills/testing-api/scripts/postman-key.sh` reads from
  1Password (`environments/postman.json` says where) and keeps in the macOS
  Keychain, so the 10-second connect limit never waits for 1Password, and
  none of its tools load into the main conversation. Its report always lists the
  variables without a Shared Value, with the reminder that only Shared Value
  reaches 1Password. Never commits, publishes or prints a value.

- `skills/routing-qa-tickets/` — a standalone skill invoked right at the start when
  a request only carries a bare Jira ticket and/or PR link, without saying whether
  the change is backend or frontend. Checks the config under
  `~/.claude/environments/` first (the config shape alone — only `api` or only
  `surfaces` — sometimes settles it immediately); if not, it looks at cheap signals
  (ticket labels/component, the PR's changed-file list, not the full diff) and
  classifies backend/frontend, and for frontend, web/mobile as well. Backend →
  hands off unchanged to `testing-api`. Frontend → resolves a concrete target (web:
  `surfaces.*.appUrl` from config; mobile: asks for a device/bundle id, since the
  current config shape doesn't carry one) and hands off to `qa-tester`. Conflicting
  signals (touched paths look like both backend and frontend) or none at all → it
  doesn't guess, it asks the user. Doesn't duplicate anyone else's context — it only
  classifies and hands off.

- `skills/creating-jira-tickets/` — turns a drafted bug or task into a real Jira
  issue: reconciles it with the project's required fields, asks for what's
  missing, and creates it only after explicit confirmation.
- `skills/create-quality-metrics/` — client-facing QA quality dashboard (HTML or
  Confluence) with a release-readiness verdict, from real Jira/test/CI numbers only.
  The HTML goes to the product's `<workDir>/reports/`.
- `skills/updating-qa-agent/` — brings an existing install up to date after a
  pull: runs `setup.sh`, then applies pending migrations from its `migrations/`
  folder in order (state in `~/.claude/environments/qa-agent-migrations.json`).
  Anyone changing QA_Agent in a way existing installs must act on adds a migration
  here (see "Making changes to QA_Agent").
- `skills/checking-qa-agent/` — read-only health check ("doctor"): links, hooks,
  migrations, configs, MCP servers, tools, and live Jira access, each problem with
  its fix command. Its script part (`updating-qa-agent/scripts/check_setup.py`) also
  runs quickly at the start of every test run and after every pull.
- `CLAUDE.md` and `.githooks/` — route "set up / update QA_Agent" requests to the
  right skill, and re-run `setup.sh` after every pull or branch switch.

## Origin notes

Several pieces of this repo grew out of real QA sessions rather than being designed
upfront — worth knowing the shape of that history even with identifying details
generalized:

`agents/qa-tester.md` picked up several of its rules (checking which Atlassian site
a connector is actually authorized for before assuming, handling a private repo on
an unreachable code-hosting API, an unusual login flow, a hard stop in front of a
real payment gateway) from a session that hit each of those as real blockers on a
live ticket — the fixes went into the agent, and the reusable parts became their own
skills.

The `testing-apps` mobile adapter grew out of an exploratory session on a physical
iOS device — initially as a standalone `testing-mobile-apps` skill. One-time signing
setup (device and macOS Developer Mode, a locally-keyed certificate in Xcode,
registering the device's UDID with a developer account) took up most of that
session and was moved into its own reference file so later runs wouldn't
re-discover it by trial and error. Two lessons from that session are worth knowing
regardless of project: the `agent-device` daemon holds onto the environment
variables from when it started (a later `export` doesn't reach it, and since every
session shares that daemon, a signed run gets one of its own through
`AGENT_DEVICE_STATE_DIR` instead of killing it), and `press <x> <y>` takes iOS
points, not screenshot pixels —
mixing up the units once produced a false "dead button" report for a control that
actually worked once tapped in the right place (and still surfaced a real bug: its
accessibility hit-frame was offset from its visible position — a serious issue in an
app used by people with disabilities). `testing-mobile-apps` then lived separately
from the web execution logic, which was still written inline in `qa-tester.md` — an
asymmetry with no real reason behind it, so both were moved together into
`skills/testing-apps/` as two adapters of one skill, the same pattern `testing-api`
later followed for Bruno/Postman/Insomnia.

## How it fits together

`qa-tester`'s frontmatter carries:

```yaml
skills:
  - reading-jira-tickets
  - writing-test-cases
  - writing-jira-comments
```

These three load in full on every run of the agent: `reading-jira-tickets`
(the ticket, PR and design link), `writing-test-cases` ("Derive scenarios") and
`writing-jira-comments` (the comment draft). The rest is read from `~/.claude/skills/` when a run needs it:
`testing-apps/references/execution.md` in "Execute" (it picks the web/mobile
adapter by the shape of the target; the skill's `SKILL.md` is only for
standalone runs, so it isn't preloaded), and `reporting-bugs` with
`find-duplicates` only when a run finds a bug, so a clean run doesn't pay for
them.
`preparing-refinement-questions` is invoked directly, independent of `qa-tester` —
e.g. "prepare refinement questions for ACME-1234".

## Generic skills here, project knowledge in the project

This repo's skills and agent stay product-agnostic: nothing in `skills/` or
`agents/` names a real product. Everything specific to one product lives
outside the repo, in the product's working directory (`workDir`), found
through its `environments/<product>-<env>.json`:

- **Config** (URLs, repos, collection, Jira connector, and the names of the
  login variables; the logins and passwords themselves are in
  `<workDir>/.env.project.<product>`): the JSON file itself, kept in `<workDir>/config/` and symlinked into `~/.claude/environments/`.
- **Project skill** (`projectSkill`, a folder inside `workDir`, symlinked into
  `~/.claude/skills/<product>`): a short map of the product, where things are,
  the steps before a task and its scripts. It points to the two folders below.
- **Testing knowledge** (how to test it: environments and their quirks,
  logins and test data, DB access, the API collection, rules, what a new
  tester needs, known issues): `<workDir>/testing-knowledge/`, one file per
  topic with an index (format:
  `skills/configure-project/references/testing-knowledge.md`).
- **Domain knowledge** (how the product works: concepts, statuses, rules, roles
  and how they connect): `<workDir>/domain-knowledge/`, written by
  `building-domain-knowledge`.

A normal session loads the project skill by its description. A subagent only
gets the skills in its frontmatter, so `qa-tester` (and `testing-apps` /
`testing-api` wherever they run) read `projectSkill/SKILL.md` and the testing
knowledge's index explicitly once they've matched the product. When a run
turns up something new about testing the product, it's proposed as an
addition to the testing knowledge (`updateProjectSkill`), and what it learned
about how the product works as domain findings (`updateDomainKnowledge`);
both are applied only after the user approves (or by the preference), and
never added to this repo or to Claude's memory. Dropping a project means
deleting its `workDir`, and the config, output and knowledge all go with it.

### Sharing the knowledge with your team

A team can share each product's `domain-knowledge/`, `testing-knowledge/`,
project skills and secret-free config (`project.json`) through one git repo
on any host. Your working directory stays separate; changes go out as pull
requests after your yes (one task at a time, or several tasks collected in
a knowledge batch and sent as one pull request) and colleagues' arrive when Claude starts and again
right before a task reads a ticket (`sharing.pullBeforeTask`, `always` by
default), so a test reads the newest knowledge. A file changed on both
sides is never overwritten, except the two every tester appends to:
`log.md` keeps the lines of both sides, and `open-questions.md` merges
question by question (a number both sides used gets renumbered on the
incoming side). Answers carry the tester's name (`{user: anna 2026-12-05}`),
and a question can be for one tester (`Ask: user (anna)`). Setup asks "Does
your team have a repo with project knowledge?" and the sharing settings: how
colleagues' changes arrive, when to offer publishing yours (including
`batch`), whether to pull before a task, after how many batched tasks
to ask about sending the batch, and whether fixes go to your still-open
pull request (by default they do, as one more commit).

How the knowledge works end to end (the two folders and how they grow,
known issues, secrets and the 1Password item, joining, publishing, pulling,
conflicts, the settings) is in one place:
[skills/building-domain-knowledge/references/how-knowledge-works.md](skills/building-domain-knowledge/references/how-knowledge-works.md).
Ask Claude "jak działa wiedza domenowa" or "jak działa udostępnianie wiedzy"
and it answers from that file.

## Eval suite

`.claude-plugin/plugin.json` and `evals/` exist solely so `claude plugin eval .` can
run — a minimal regression set for the two spots in this repo most prone to a silent
wrong answer: backend/frontend/mobile classification in `routing-qa-tickets`
(including two cases where the skill must ask rather than guess), and the "never
publish without approval" gate in `testing-api` ticket mode. The manifest doesn't
change how this repo is distributed — `setup.sh`'s symlinks still are — it's only
needed so a session launched by `claude plugin eval` can see this repo's skills by
name at all. See [`evals/README.md`](./evals/README.md) for scope, how to run it,
and a known, not-yet-polished edge case.
