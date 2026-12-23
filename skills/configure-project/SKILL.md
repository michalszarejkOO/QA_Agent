---
name: configure-project
description: Interactive setup wizard that configures this repo's skills for a new team/product after cloning — asks which Atlassian MCP connectors are authorized and for which sites, then asks about each product (ticket prefixes, a required working directory where all of that product's QA output lands, repo path, web/mobile UI and/or API collection, credentials (by name, values in .env.project files, optionally in 1Password), where updated collections and environments are published (1Password, a local folder, 1Password + local, or Confluence), a project skill as a short router plus a testing-knowledge folder in the working directory), and writes the resulting ~/.claude/environments/*.json files the other skills already read. Never modifies skill files themselves, only generates config.
when_to_use: "Trigger on: 'set up QA_Agent', 'zrób setup', 'skonfiguruj QA_Agent', 'dodaj projekt', 'set up this project for my team', 'configure QA_Agent', 'onboard me onto this repo', 'uzupełnij sekrety', 'dopisz brakujące envy', 'fill in the secrets', 'I just cloned this, how do I set it up', running this after ./setup.sh for the first time, adding a new product's config to an existing setup, or any request to create/update files under ~/.claude/environments/. Do NOT trigger for updating an existing install after pulling QA_Agent changes (that's updating-qa-agent), for editing an existing environments/*.json file by hand (just edit it) or for questions about what a config field means (read environments.example/README.md instead)."
---

# Configure project

A one-time (or per-new-product) interactive wizard. This repo's skills never hardcode
which Jira site, which product, or which credentials to use — they all read
`~/.claude/environments/*.json` at runtime (see `environments.example/README.md`).
This skill is the guided path to producing those files correctly, instead of a new
user reverse-engineering the shape from the example templates and skill source by
hand.

This skill only asks questions, writes JSON config files under
`~/.claude/environments/` (and, optionally, `additionalDirectories` entries in the
user settings, `~/.claude/settings.json`), creates each product's working directory, and
scaffolds and links its project skill and its `testing-knowledge/` folder. It
never edits anything under this
repo's `skills/` or `agents/`.

## Non-negotiable rules

| Severity | Rule |
| --- | --- |
| MUST | Make sure `$CLAUDE_CONFIG_DIR/environments` (or `~/.claude/environments`) exists before writing any config: `./setup.sh` creates it, and if it's missing, create it yourself (`mkdir -p`) rather than stopping. |
| MUST | Write each product file to `<workDir>/config/<product>-<environment>.json` (the real file) and put only a symlink to it in `~/.claude/environments/`, the same way skills are linked into `~/.claude/skills/`. Everything about a product then lives in its working directory. Only the shared files (`atlassian-connectors.json`, `evidence.json`, `qa-agent-updates.json`, `postman.json`, `qa-agent-preferences.json`) are real files in `~/.claude/environments/`. |
| NEVER | Put `<workDir>/config/` or `<workDir>/.env.project.<product>` inside a git repo without gitignoring them: the configs hold test accounts and environment details, `.env.project.<product>` holds the product's secrets. If `git -C <workDir> rev-parse` succeeds, add `config/` and `.env.project.*` (as paths relative to that repo's root) to its `.gitignore` (show the change first); `git -C <workDir> check-ignore -q .env.project.<product>` confirms it. |
| MUST | Read `environments.example/README.md`, `environments.example/app-with-ui.example.json`, and `environments.example/api-collection.example.json` fresh at the start of every run, not from memory — the shape is the source of truth and this skill must never drift from it. |
| MUST | Resolve each Atlassian connector's site with a live call to its own `getAccessibleAtlassianResources` tool, never by asking the user to type a site/cloudId from memory — see [references/connectors.md](./references/connectors.md). |
| MUST | Ask one section at a time (connectors, then one product at a time) and show the generated JSON before writing it, so the user can correct it before it lands on disk. |
| MUST | Say where every suggestion in a question comes from, inside the question itself: the file (its path), the command (e.g. `op item list`), the tool call or the user's earlier answer. Write "I found the 1Password item `[X] [STG] Login` in `op item list`", never just "I see `[X] [STG] Login`". The user may see only the question dialog, and a suggestion with no source looks like knowledge the agent shouldn't have. If a suggestion is your own guess, say it's a guess. Show URLs and paths in full, never shortened with `…`. |
| MUST | Get a working directory (`workDir`) from the user for every product before writing its file — it's required, with no silent default. Create it if missing. Every file a run produces for that product (evidence, API run output, worktrees, reports) lands there, so the user can remove a whole project by deleting one folder. |
| MUST | Offer every product a project skill (`projectSkill`, a skill folder inside its `workDir`, symlinked into `~/.claude/skills/`) and create its `<workDir>/testing-knowledge/` skeleton. The skill is a short router; how to test the product goes to `testing-knowledge/`, how it works to `domain-knowledge/` (fixed names, both in `workDir`; see [references/testing-knowledge.md](./references/testing-knowledge.md)). So this repo's skills stay product-agnostic and the knowledge goes away with the project folder, or is shared through the team knowledge repo (`sharing-qa-projects`). |
| NEVER | Write a password, a test-account login (e-mail, username), token or key into a config file, `testing-knowledge/` (`setup.md` included), `domain-knowledge/` or the project skill. The config names the variable (`login.emailEnv` or `login.usernameEnv`, `login.passwordEnv`, `basicAuth.usernameEnv`, `basicAuth.passwordEnv`); the value goes into `<workDir>/.env.project.<product>` typed by the user in that file: after their yes the agent writes the empty name (`scripts/env_secrets.py add-names NAME --workdir DIR --confirmed`) and opens the file at that line (`scripts/env_secrets.py edit --workdir DIR --name NAME`), as the next rule says; never a bare `env_secrets.py set` the user has to run, and never a value as a command argument. Only when the user chooses to paste a value into the chat is it saved with `env_secrets.py set NAME --workdir DIR` from stdin. A value the user doesn't have yet stays missing there (listed by `env_secrets.py missing`), never invented. `REPLACE_ME` is only for a non-secret value nobody knows yet. |
| MUST | Ask before naming any secret variable, never pick a name silently. Show each proposed name with its reason (the account's role or e-mail it comes from, or the `setup.md` row it reuses for the same account) and ask: use it (suggested) / change it. A login's name says whose account it is (`ACME_STAGING_REVIEWER_PASSWORD`), never the part of the app (`ACME_STAGING_BACKOFFICE_PASSWORD`); Basic Auth keeps `BASIC_AUTH`. The rule is in [references/testing-knowledge.md](./references/testing-knowledge.md), setup.md. |
| MUST | When a value must be typed by hand (a secret, a login, any `NAME=` the user fills), first ask once with a list (each name, what it is for, project file or your own; **Add** / Rename / Don't add; a name that looks personal: **My own** / Project; labels in the user's language), then write the names into that file yourself (`env_secrets.py add-names ... --confirmed`, empty), open the file at that line (`env_secrets.py edit ... --name NAME`), say which lines to fill and where each value comes from, wait, check it's set (names only), and only then go on: no next question, no 1Password push while a value is still empty, never only the file's path. A script's `EMPTY (fill in before anything else): ...` line starts this at once. On a first setup the project file has no name until the product's config is linked (product-config.md step 9: `add-names` and `edit` exit 1 before that), so names agreed in product-config.md step 4 are only recorded there; right after step 9 links the config, runs `env_secrets.py init` and pulls the team's 1Password item (when there is one), write them, open the file at the first empty one and wait as above, before any push to 1Password. Flow: configure-project [references/testing-knowledge.md](./references/testing-knowledge.md), "Filling in missing secrets". |
| MUST | End every run by running `python3 environments.example/validate_environments.py` and showing the result, fixing anything it flags before declaring the run done. |
| NEVER | Write, stage, or suggest committing anything under `environments/` — it's gitignored on purpose (real credentials live there). Only `environments.example/*` is ever committed. |
| NEVER | Overwrite an existing `environments/*.json` file without showing the user the diff and getting confirmation first — a second run to add a product must not silently clobber the first. |

## Reference Loading

| Reference | Load when | Covers |
| --- | --- | --- |
| [references/connectors.md](./references/connectors.md) | Every run, before asking about products | Discovering which Atlassian MCP connectors are available this session, resolving each one's site live, writing `atlassian-connectors.json` |
| [references/product-config.md](./references/product-config.md) | For each product the user wants to configure | The question flow for one product (working directory, UI surfaces, API collection, credentials by variable name, where collections and environments are published, project skill and testing knowledge, where project secrets come from and pulling them) and how to assemble it into one `environments/<product>-<env>.json` file matching the example shapes exactly |
| [references/testing-knowledge.md](./references/testing-knowledge.md) | Creating a product's testing knowledge, or writing a run's proposed lines into it | The `testing-knowledge/` format (index, topic files, setup.md, known-issues/, log.md), the no-credentials rule, how lines are added and committed |
| [references/team-repo.md](./references/team-repo.md) | Step 2b (a team knowledge repo), or before any change to how knowledge is shared | The team repo contract: layout, `products.json`, what a working directory maps to and what is never shared, the allowlist `.gitignore` and README templates in `assets/team-repo/` |
| [references/local-settings.md](./references/local-settings.md) | After all products are configured, if the user wants it | Adding each product's working directory and repos to `additionalDirectories` in the user settings (`~/.claude/settings.json`), so runs can write there from any folder; an optional starter allowlist |

## Procedure

1. **Run `./setup.sh`** from the repo root yourself (don't send the user off to do
   it) and show its output. It links skills and the agent, enables the git
   hooks, creates `~/.claude/environments/` and the repo's `environments` link,
   and registers Playwright MCP through its wrapper. Then route:
   - It lists **pending migrations** (an existing install from before a change):
     run the `updating-qa-agent` skill first, then come back here only if the
     user also wants to add a product.
   - A skill this procedure needs isn't available in this session (it was just
     linked): tell the user to restart Claude Code and repeat the request.

2. **Discover and configure Atlassian connectors.** Follow
   [references/connectors.md](./references/connectors.md). Skip entirely if the user
   says this project has no Jira/Confluence integration — later steps then omit the
   `jira` field and `api.confluence` block for every product.

2b. **Team knowledge repo.** Always ask, never force (someone has to be
   first, and a product may have none): "Does your team have a repo with
   project knowledge?" (tappable; say in one line what it is: the domain and
   testing knowledge, project skills and secret-free config of each
   product, shared through git, your working folders stay separate):
   - **no** (suggested when unsure): go on with step 3 as usual; say
     "podłącz repo zespołu" connects one later and "załóż repo wiedzy
     zespołu" creates one;
   - yes: follow `sharing-qa-projects`, "Connecting to a team repo": paste
     the URL, clone it once (default `~/Projects/<repo name>`), read its
     `products.json`, ask which products the user works on and join each
     ("Joining a product": a workDir per product, default
     `~/Projects/<Product>`, configs from `project.json`, the knowledge and
     project skills copied in, `secrets` taken from `products.json` without
     asking and `project_secrets.py pull` offered, the base recorded, then
     the secret names from `setup.md` still missing), then the sharing
     settings (`sharing-qa-projects`, "The sharing settings", from
     "Connecting to a team repo" step 7: `sharing.pull`,
     `sharing.publishWhen`, `sharing.pullBeforeTask`, with task-end or
     batch `sharing.batchRemindEvery`, and `sharing.updateOpenRequest`
     (add to your open pull request, ask, or always new), each with why it
     matters and the
     recommended option first; only the ones not saved yet). A joined product
     needs no step 3; ask only what joining listed as `ask:`, plus
     product-config.md step 3b when the product has a `jira` block and its
     `project.json` brought no `domainKnowledge` (the team's choice comes
     with `project.json` and isn't asked again), then go on
     with step 3 for products the repo doesn't have;
   - we want one, nobody made it yet: follow "Creating a team repo" in
     the same skill after the products are configured (end of step 3); its
     step 5 asks the same sharing settings.
   Step 7 then marks migrations `024-project-repository`,
   `031-pull-knowledge-before-task` and `032-knowledge-batch` applied,
   on any run that asked this step (their "Fresh install" is skip: this
   step asks the same).

3. **Configure one product at a time.** Ask "which product/repo do you want to
   configure first?" then follow
   [references/product-config.md](./references/product-config.md) for that product.
   After writing its file, ask whether there's another product to add (a monorepo
   with several independently-ticketed apps, or a team supporting more than one
   product) — repeat until the user says they're done. Each product gets its own
   `<product>-<environment>.json` file (e.g. `acme-staging.json`) in its
   `<workDir>/config/`, symlinked into `environments/`; a
   product with both a UI and an API collection gets both shapes merged into one
   file, per the example.

4. **Configure evidence recording.** Ask whether `qa-tester` should record and save
   run evidence (a video per scenario, sorted into happy path, error handling and
   edge cases, plus a separate folder per bug with its screenshot and video) on
   every run automatically (default) or ask before each run. Don't ask for a
   folder: evidence goes to each product's `<workDir>/qa-evidence/`. Write
   `environments/evidence.json` following
   `environments.example/evidence.example.json`, with `mode` set to `"auto"` or
   `"ask"`. It's one file for all products. If it already exists, show the diff
   before overwriting; an existing `dir` there stays only as the fallback for runs
   that match no product.

5. **Configure update checks.** Skip if `environments/qa-agent-updates.json`
   already exists (say what it's set to). Otherwise ask one question with
   tappable options: "When should I check for a newer version of QA_Agent?"
   - **once a week** (default; ask which day, Monday suggested),
   - twice a week (ask which two days, Monday and Thursday suggested),
   - on days you pick, every day, or never (you update by asking).
   Write `environments/qa-agent-updates.json` with `checkDays` (`["mon"]`,
   `["mon", "thu"]`, `"daily"` or `"never"`) following
   `environments.example/qa-agent-updates.example.json`, and show it. Say how it
   works: the first Claude session on such a day checks (a new one, a resumed
   one, or after `/clear`; or the next one when there was none that day), and if there's something new, Claude asks
   whether to see what's new and update; nothing is pulled without a yes.

5b. **Choose what runs by itself.** Start with `scripts/preferences.py
   show`. Which questions come depends on what the file already holds:

   | Question | Asked |
   | --- | --- |
   | What runs by itself (the four options) and the permission groups | when `actions` holds none of the seven actions the four options set (`confirmTicketEnvironment`, `publishCollection`, `postJiraComment`, `fileBugs`, `attachEvidence`, `updateProjectSkill`, `updateDomainKnowledge`; `show` lists all seven as `(default)`) and the file has no `claudePermissions`. Not keyed on the file: step 2b (the sharing settings) and product-config.md step 7b (`publishProjectSecrets`) may already have created it |
   | `askDomainQuestions` | when it isn't in `actions` |
   | `remindPoTeamQuestions` | when it isn't in `actions` |
   | `planGates` | when it isn't in `actions` |
   | `assignTicket` | when it isn't in `actions` |
   | `mobile.connection` | when a product has a mobile surface and it isn't set |
   | `updateLocalApp` | when a product's `api.client` is `postman` or `bruno` and it isn't in `actions` |

   A question that isn't asked is shown with its current value from
   `show`. Every answer is saved right away, before step 7 marks the
   migration that asks the same thing.
   The main question, tappable: "What should the agent do after a test
   without asking?" (in the user's language), the four options in
   [references/preferences.md](./references/preferences.md), "Choosing in the
   setup wizard", each with its one-sentence description:
   - **ask** (suggested to start with): asks before every action that leaves
     the computer; "Yes, always" / "No, never ask" remember the answer for that
     one action;
   - **auto**: the agent does everything itself and only asks at the end
     whether to add what it learned to the testing knowledge and the domain
     knowledge; say in the option that it posts comments, files bugs and
     attaches evidence in Jira through the Atlassian connector (MCP), so some
     Jira sites label them "Claude with" your name: only when the team
     allows writes through MCP (as for `assignTicket` `connector` below);
   - **never**: the agent does the work and keeps the drafts; it publishes,
     posts and files nothing and doesn't ask;
   - **mix**: one question per action (`ask` / `auto` / `never`), in
     questions of up to four, the same connector note on `auto` for
     `postJiraComment`, `fileBugs` and `attachEvidence`; suggest `ask` for `updateProjectSkill` (what
     a run learned about how to test the product, written to
     `<workDir>/testing-knowledge/`) and `updateDomainKnowledge` (what it
     learned about how the product works, written to
     `<workDir>/domain-knowledge/`).
   Then ask which Claude Code permission groups to allow so its own prompts stop
   too, exactly as [references/preferences.md](./references/preferences.md),
   "Asking about permissions" says: plain labels, read suggested, write only
   when a writing action is `auto`. Write the file with `scripts/preferences.py set`
   for every action of the chosen option, `ask` included: the seven actions
   must be in the file after this step even when everything stays at the
   default, otherwise migrations `015-preferences` and
   `035-preferences-main-question` in step 7 see them missing and ask the
   same question again (and `claudePermissions` / `results` by hand, following
   `environments.example/qa-agent-preferences.example.json`), run
   `scripts/preferences.py permissions --apply` if they picked any group, and
   say they can change any of it later by saying "zmień ustawienia QA_Agent" /
   "change my QA_Agent preferences".
   Then ask about the open domain questions: the domain notes keep what only a person can settle (spec and app
   disagree, nothing says how it should work) in `open-questions.md`, and a
   reminder when Claude starts can bring the ones for the user. "Should I
   remind you of the questions waiting for your answer?" (in the user's
   language): **ask**
   (suggested: at most once a day, offer to go through them) / `auto` (start
   asking them at the first reply) / `never` (only when you say "zadaj mi
   pytania domenowe"). Save with `scripts/preferences.py set
   askDomainQuestions <value>`.
   Right after it, ask about the questions for the PO and the team
   (`remindPoTeamQuestions`, same reference, "Choosing in the setup wizard"),
   with one line on why: they otherwise wait until someone asks for them; a
   regular list keeps them on the refinement agenda. "How often should I
   remind you of the questions for the PO and the team?" (in the user's
   language): **weekly** (suggested, the same as when
   nothing is set) / `daily` / `never` (only when you ask). Save with
   `scripts/preferences.py set remindPoTeamQuestions <value>`.
   Then ask about the gates (`planGates`, same reference, "Choosing in the
   setup wizard"): **ask** (suggested, the same as when nothing is set; asks
   before each gate), **auto** (an independent read-only agent checks the
   plan, the test data and the environment before a test, and the results
   before the report, without asking) or **never**. Save it
   with `scripts/preferences.py set planGates <auto|ask|never>`.
   Then ask how a ticket gets assigned to the tester at the start of a test
   (`assignTicket`, same reference, "Choosing in the setup wizard"), "How
   should a ticket be assigned to you at the start of a test?" (in the
   user's language): **link** (suggested, the
   same as when nothing is set; Jira isn't changed, the agent gives the link
   and you assign yourself), `connector` (assigns after your yes through the
   Atlassian connector; some Jira sites label such changes "Claude with" your
   name, so only when the team allows writes through MCP), `api` (assigns
   after your yes through the Jira REST API with your own API token, so the
   history shows only you) or `never` (no check). Save it with
   `scripts/preferences.py set assignTicket <link|connector|api|never>`; on
   `api`, set up the token as that section says.
   If any product has a mobile surface (a `surfaces.*.platform`), also ask how
   physical devices are reached (`mobile.connection`, see
   [references/preferences.md](./references/preferences.md), "Mobile devices"):
   Wi-Fi first with the cable as fallback (suggested), cable first with Wi-Fi as
   fallback, Wi-Fi only, or cable only. Save it with
   `scripts/preferences.py connection <order>`.
   If any product's `api.client` is `postman` or `bruno`, also ask how its
   collection reaches the app after a publish (`updateLocalApp`, see
   [references/preferences.md](./references/preferences.md), "Choosing in the
   setup wizard"): **manual** (suggested; you import it, with Replace in
   Postman) or **auto** (the agent replaces it in Postman or Bruno, same names,
   no import). Save it with `scripts/preferences.py set updateLocalApp
   <never|auto>`.

6. **Offer folder access from anywhere.** Ask whether Claude may read and write
   the working directories and repo path(s) just configured without asking, from
   whatever folder it's opened in. If yes, follow
   [references/local-settings.md](./references/local-settings.md): it merges them
   into `permissions.additionalDirectories` of the user settings
   (`~/.claude/settings.json`), never overwriting the user's other settings.

7. **Validate.** Run `python3 environments.example/validate_environments.py` (from
   the repo root) and show the output. If it reports errors, fix the specific file
   and field it names and re-run until clean. On a first install (no product
   files existed before this run), then run
   `python3 -I skills/updating-qa-agent/scripts/migrations.py fresh-install`. It
   records as applied every migration that only fixes older installs (this run
   already built the current layout) and prints the ones a new machine needs too,
   because the user decides something in them (e.g. `009-auto-compact-window`).
   Run each printed migration now as a wizard, the way `updating-qa-agent` does
   (its step 3): read the file, run "Is it needed", then "Steps" (explain, ask with
   the suggested default), then "Verify", and mark it applied with
   `migrations.py mark <id>`. When products already existed, leave the
   other migrations to the `updating-qa-agent` skill.
   On every run, first install or not, then mark the migrations this run
   already asked, so `updating-qa-agent` never asks them again. For each
   row whose step asked its question in this run and whose migration
   `migrations.py status` shows as `PENDING`: run the migration's "Is it
   needed"; when it is no longer needed, `migrations.py mark <id>`; when it
   still is (it has more to do than this question), leave it for
   `updating-qa-agent` and say so.

   | Asked in | Migration |
   | --- | --- |
   | step 2b (any answer, also "no") | `024-project-repository`, when `environments/project-repo.json` (its older test version) doesn't exist: marked even though no product has `sharedRepo` after a "no", because once answered it isn't asked again |
   | step 2b, "The sharing settings" | `031-pull-knowledge-before-task`, `032-knowledge-batch` |
   | step 5b, the main question | `015-preferences`, `035-preferences-main-question` |
   | step 5b, `askDomainQuestions` | `022-domain-knowledge` |
   | step 5b, `remindPoTeamQuestions` | `030-remind-po-team-questions` |
   | step 5b, `planGates` | `025-plan-gates` |
   | step 5b, `assignTicket` | `027-assign-ticket` |
   | step 5b, `mobile.connection` | `017-mobile-connection-order` |
   | step 5b, `updateLocalApp` | `020-update-local-app` |

8. **Post-setup check.** Run the `checking-qa-agent` skill and include its report:
   it shows what's still missing on this machine (tools, playwright-video, Jira
   sites not reachable yet) with the command for each.

9. **Summarize.** List every file written or updated, every working directory,
   project skill and `testing-knowledge/` folder created, and every symlink
   made (full paths), and remind the
   user of anything still marked `REPLACE_ME` and of every secret name still
   missing on this machine (`scripts/env_secrets.py missing --workdir
   <workDir>`, each with where to get it) before the config is fully live,
   and fill them in ([references/testing-knowledge.md](references/testing-knowledge.md),
   "Filling in missing secrets": write the names, open the file at the
   first empty line, wait, check, only then 1Password; "later" is the
   user's option). Note explicitly that connector *authorization*
   (whether a connector is actually live for its site right now) can drift
   independently of these files — that's checked live by each skill at run time, not
   by this wizard.

10. **Offer the domain knowledge.** For each product configured in this run
   with no `<workDir>/domain-knowledge/README.md`, say in two
   sentences what it is: notes on how the product works (concepts, statuses,
   rules, roles and how they connect), built from the spec, the code, the Jira
   history and what QA already knows, then grown by every ticket run. It reads
   a lot and takes a while. Ask per product, in the user's language: **Later** (suggested; say the
   phrase "zbuduj wiedzę domenową dla PRODUCT" / "build the domain
   knowledge for PRODUCT" starts it any time) / **Now**. On **Now**, ask which sources to read (multi-select: spec,
   code, Jira history, what QA already knows; all suggested) and follow
   `building-domain-knowledge`, references/bootstrap.md, with the sources
   the product's `domainKnowledge` allows (asked in references/product-config.md
   step 3b). (The reminder about
   open domain questions, `askDomainQuestions`, was already asked in step 5b.)
