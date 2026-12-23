# Configuring one product

Produces one `<workDir>/config/<product>-<environment>.json` file, symlinked into
`~/.claude/environments/`. Re-read
`environments.example/app-with-ui.example.json` and
`environments.example/api-collection.example.json` before generating anything — this
file describes the question flow, those two files are the actual field-shape
contract.

## Question flow

Ask these in order; skip a whole block the moment the user says it doesn't apply
(e.g. no UI → skip the `surfaces` block entirely, no API collection → skip `api`
entirely — a product needs at least one of the two, per `validate_environments.py`).

1. **Identity**
   - Product name (short, lowercase-hyphenated — becomes part of the filename and
     the `product` field, e.g. `acme`, `acme-api`).
   - Environment this file targets (`staging`, `demo`, `local`, etc. — one file per
     environment; a product tested against two environments gets two files).
   - Ticket prefix(es) — the Jira project key(s) this repo's tickets use (e.g.
     `["ACME"]`). This is the field every other skill matches a ticket against to
     find this file, so get it exactly right (case-sensitive, matches the Jira
     project key, not the repo name).

2. **Working directory (required).** Ask for the path of this product's working
   directory: the one folder where everything a run produces for it lands, so the
   user can later remove the whole project by deleting that folder. Don't skip
   this and don't fill it in silently. You may suggest a path (the common parent
   of the product's repos, or `~/Projects/<product>`), but the user confirms or
   types their own.
   - If this product already has a file for another environment, reuse its
     `workDir` and just confirm it: one product, one working directory.
   - Never suggest a folder inside a team knowledge repo clone: the workDir
     is always a separate folder (the clone only sends and fetches).
   - Create it with `mkdir -p` once the user confirms. Skills create its
     subfolders on demand (`qa-evidence/`, `api-runs/`, `worktrees/`,
     `reports/` — see `environments.example/README.md`), so don't pre-create them.
   - Write it as top-level `"workDir"`, keeping `~` as typed.
   - An existing product file without `workDir` (written before the field
     existed) fails validation. When the user re-runs this wizard for that
     product, ask for its working directory the same way and add only that field,
     showing the diff first.
   - In the questions below, when the product has no repo yet for something the
     skills read, suggest a folder inside `workDir` for it, so that also goes
     away with the project. An API collection is the exception: one that is
     published needs no local folder at all (step 5, "Where the collection
     lives").

3. **Jira site** (skip if the user opted out of Atlassian integration in
   [connectors.md](./connectors.md)) — which registered connector name (from
   `atlassian-connectors.json`) reaches this product's Jira, and what its site is
   (read straight from that file, don't re-ask/re-derive). Write both:
   ```json
   "jira": { "site": "<site>", "connector": "<connector-name>" }
   ```

3b. **What the domain knowledge may learn from** (only with a Jira site; one
   block per product, the same in every environment file of the workDir and
   shared with the team in `project.json`; skip when an environment file of
   the same workDir already has it and copy that block). Two questions,
   tappable, default in bold, each opened with why it's asked, in the user's
   language:
   1. **Tickets.** "The domain knowledge should hold only behaviour someone
      has checked. A ticket that passed QA is the proof it was tested and
      works; an open or untested ticket may still change or be wrong. Which
      tickets may the agent learn from?"
      - **passed-qa** (suggested): only tickets that passed QA.
      - done: every closed ticket, without checking that QA passed it.
      - all: every ticket; one not finished only becomes an open question,
        never a fact.

      On **passed-qa**: "Each Jira project names this step differently (e.g.
      Done, Closed, Ready for release, Client acceptance). Which status means
      a ticket passed QA here?" Read the project's statuses through the
      product's Atlassian connector (the statuses of its ticket prefix's
      project; `discover` names the operation) and offer them as a
      multi-select, the last option always **Type your own** (in the user's language),
      so a status the list misses or a name only one workflow uses can be
      given. Several may be picked (e.g. the first status after QA and the
      ones after it). No connector or no answer: ask for the names as text.
   2. **Code.** "The code on a test branch can hold changes nobody has tested
      yet, so it can't say how the product should work. It can still confirm
      that a tested ticket was built as described, or show where it was
      changed later. How should the agent use the code?"
      - **verify** (suggested): the code confirms a fact a passed ticket or the
        spec states, or raises an open question; never a fact of its own.
      - names-only: only names (entities, statuses, endpoints, routes).
      - off: the code isn't read for the domain knowledge.

   Write:
   ```json
   "domainKnowledge": { "tickets": "passed-qa", "passedStatuses": ["<status>"], "code": "verify" }
   ```
   (`passedStatuses` only with `passed-qa`.) Tickets are always read in full,
   with comments; that isn't a choice.

4. **Does this product have a UI you'd drive with a browser or a mobile app?**
   If yes, for each surface (there may be more than one — e.g. a customer app and an
   internal backoffice):
   - Surface name (`app`, `backoffice`, etc.), its URL, and its repo path
     (`~/Projects/<repo>`).
   - For a mobile surface: no URL. Capture `platform` (e.g. `expo-react-native`),
     the build command, and `installMode`. Explain that runs test the installed
     TestFlight/Google Play/App Tester build by default, and `installMode` only
     applies when a run asks for a local build. Default to `clean`: `clean`
     uninstalls and rebuilds, `update` installs a fresh build over the existing
     app and keeps its data, and `installed` skips the build.
   - Sign-in method: a single fixed test account, or a pool of interchangeable test
     credentials (e.g. multiple valid test IDs grouped by category)? Either is fine —
     `qa-tester` already knows to pick randomly from a pool vs. use a fixed
     role-labeled account; just capture which shape this product actually has and any
     role labels that exist (admin vs. reviewer, etc.). For a fixed account ask
     whose it is (its role, e.g. reviewer) and write it to `login.role`
     (`"role": "reviewer"`): the variable names come from it.
   - Is there a server-level Basic Auth wall in front of the whole environment,
     separate from the app's own sign-in form? If yes, capture `basicAuth`
     (`usernameEnv` and `passwordEnv`).
   - **Logins and passwords never go into the config, nor into any
     knowledge file.** For a fixed account
     write, instead of the login and the password, the names of the
     variables that hold them in `<workDir>/.env.project.<product>`: always
     both, `login.emailEnv` (or `login.usernameEnv` for a username login)
     and `login.passwordEnv`, one pair per account even when values repeat,
     whatever `secrets.source` is (with `manual` or `none` the names are
     still added to the file, empty, for the user to fill; a later push to
     1Password takes the file as it is). An account no config uses (another
     role the tests need) gets its pair the same way, with its `setup.md`
     rows. Names:
     `<PRODUCT>_<ENV>_<ACCOUNT>_<WHAT>` in upper case, where the account says
     whose login it is, never the surface it's typed into (e.g.
     `ACME_STAGING_REVIEWER_EMAIL` and `ACME_STAGING_REVIEWER_PASSWORD` for the
     reviewer account used on `backoffice`, not `ACME_STAGING_BACKOFFICE_*`;
     Basic Auth isn't a person's account: `ACME_STAGING_BASIC_AUTH_USERNAME`
     in `basicAuth.usernameEnv` and `ACME_STAGING_BASIC_AUTH_PASSWORD` in
     `basicAuth.passwordEnv`). Take the account, in this order, from a row of
     `testing-knowledge/setup.md` that already names the same account (the
     same e-mail or username, or the same role: reuse that name), the role
     from `login.role`, the role the e-mail or username names
     (`reviewer@...`), and otherwise ask whose account it is; the surface name
     only when the user can't say (testing-knowledge.md, setup.md). **Always
     ask, never pick silently**: show each proposed name with its reason
     ("role reviewer from login.role", "setup.md already has a row for the
     reviewer account"; never the e-mail itself) and ask **Use these names** (suggested) / **I want to
     change them** (in the user's language). When one account works on every
     environment, one name without the environment part
     (`ACME_REVIEWER_EMAIL`) serves every file. Then ask how the values
     get there, in the user's language, three options. Only remember the
     answer here: the secrets file is named after the linked config
     (`.env.project.<product>`), so nothing can be written to it before
     step 9, and step 9 does what was chosen right after creating it,
     before any 1Password push (and, when the workDir is inside a git repo,
     after gitignoring `.env.project.*`, as SKILL.md's rule says):
     1. **Add the names and open the file** (suggested): step 9 adds the
        names with empty values, opens `<workDir>/.env.project.<product>` at
        the first empty line, waits until the user typed them, checks, and
        only then offers the 1Password update, as testing-knowledge.md,
        "Filling in missing secrets", steps 3 to 7 say. **Later** is fine
        too: the names stay missing and the next check offers it again.
     2. **It's in the team's 1Password item**: step 7b points the product at
        the item and step 9 pulls it.
     3. **I'll paste it here**: say it then stays in this conversation's
        history; in step 9 save it with `env_secrets.py set <NAME> --workdir
        <workDir>` reading it from stdin (a pipe), never as a command
        argument, and don't repeat it.
     Each name gets its `setup.md` row in step 7.
   - Anything non-obvious a future test run would need to know (which surface a given
     kind of ticket usually touches, how to find the feature branch if the platform's
     PR API is unreachable, which credential group to prefer by default) → the free-form
     `notes` field. Don't leave this blank if there's anything at all worth saying —
     it's the field `qa-tester` explicitly relies on to disambiguate.

5. **Does this product have a committed API test collection?**
   If yes:
   - Which tool: Bruno, Postman, or Insomnia (`api.client`).
   - Where the collection lives. Ask: "Is the collection in a git repo the team
     shares (e.g. inside the backend repo)?"
     - **Yes** → the repo path and the collection's path within it (`api.repo`,
       `api.collectionPath` — for Postman a directory containing both the
       `.postman_collection.json` and an `environments/` folder of
       `.postman_environment.json` files).
     - **No, it's published to 1Password or Confluence** (or loose exported
       files that will be) → no `repo`: the published copy is the source,
       and every run downloads it (`testing-api`'s config-fields.md, "No
       `repo`"). Leave `api.repo` out and set `api.collectionPath` to the
       collection's path inside the published copy (`.` for files at its top).
       In the target question below, suggest **1Password + local**: the local
       folder is where a run starts when 1Password can't be read. Loose files
       that aren't published yet go into that folder, and the first run's
       publish uploads them.
   - Which environment a plain "run the API tests" should use when no
     staging-like branch can be resolved (`api.defaultEnvironment`). Offer the
     names of the collection's environment files as choices; never assume one is
     called `demo`.
   - Which environment backend tickets are usually tested on: the **shared,
     stakeholder-visible one** that reviewers, the ticket and a tracker page can
     verify results against (`api.ticketEnvironment`). Offer the collection's
     environment names, plus "none, ask every time" for teams whose tickets land
     on different environments. Tell the user that `testing-api`'s ticket mode
     tests on it: with the `confirmTicketEnvironment` preference at `auto`
     (step 5b) without asking, otherwise it proposes it and asks; without the
     field it always asks. An environment named in the request always wins.
   - Any known stateful/order-dependent test cases worth flagging up front
     (`api.knownCaveats`) — optional, skip if none come to mind yet.
   - **Where updated collections go** (`api.publish.target`, see
     `testing-api`'s `references/publishing.md`, "The four targets"). The
     **package** is the collection, the tests collection (when there is one)
     and the environments in one import (Postman and Bruno: one zip;
     Insomnia: the export).
     Ask as one question, with exactly these four options:
     1. **1Password** (suggested): the package in one vault item, shared with the
        team → `target: "1password"`.
     2. **Local**: the package in a folder on this machine, nothing shared →
        `target: "local"`.
     3. **1Password + local**: the package in both places →
        `target: "1password+local"`.
     4. **Confluence**: the collection **without environments** on a Confluence
        page, the package in a local folder (environments hold tokens and never
        go to Confluence) → `target: "confluence"`, plus the `api.confluence`
        block. Not offered for Insomnia: its export holds the environments and
        can't be split.
     With no `repo`, suggest 3 instead of 1.
     For 2, 3 and 4 ask for the folder (`api.publish.apiCollectionsFolder`),
     suggesting `<workDir>/postman/` for Postman and `<workDir>/<client>/`
     otherwise. It must be outside the QA_Agent repo and any git repo (the
     package holds live values); write it with `~` for the home folder. Say that
     it always holds the last published package, unpacked, written without
     asking (with 1Password + local, after the upload), that hand edits there
     are never overwritten without a question, and that no other copy is kept
     (not in the run folders either).
     Tell the user that `testing-api` shows what goes to 1Password or
     Confluence and, unless the `publishCollection` preference is `auto` (step
     5b), waits for their yes before any upload, and always checks first that
     nobody published a newer version.
   - **For 1Password:** one item per product, named `<Product> <Client>
     Collection` with the tool name capitalized as `Postman`, `Bruno` or
     `Insomnia` (e.g. `Acme Postman Collection`); offer it and let the user
     change it. Say what will go in, per the tool chosen above: Postman and
     Bruno, one zip with the collection, the tests collection and the
     environments; Insomnia, the export file. Then find the
     vault:
     1. If `op` isn't installed (`command -v op`), install it:
        `brew install --cask 1password-cli` (without Homebrew, give the user
        https://developer.1password.com/docs/cli/get-started/). It's required
        from now on for this product. Ask the user to unlock 1Password and turn
        on Settings > Developer > Integrate with 1Password CLI, then run
        `op vault list` and tell them to approve the 1Password dialog it opens
        (not `op whoami`: it reports "not signed in" even when this works).
        Never ask for their password.
     2. Look for the item already: `op item list --format
        json`, matching `title` exactly. If a teammate created it before, take
        its vault without asking, and say so. If the vault holds this
        product's items for another tool (e.g. `<Product> Bruno Collection` while
        this setup is Postman), tell the user, as information only: teammates
        publish that collection separately, both are allowed, and changes don't
        pass between them. Take that item's vault as the suggestion.
     3. Otherwise list `op vault list --format json` and ask which vault this
        product uses; it must be one the whole team can open.
     Write `api.publish.onePassword` with `vault` and `item`. Don't create the
     item now: the first upload does, after the user's yes.
   - **For a Postman collection with any target:** publishing first syncs the
     collection files with the Postman app through the `postman-sync` agent (see
     `testing-api`'s `adapters/postman.md`). It connects with the user's Postman
     API key from 1Password; migration 010 (run with the other `ask` migrations
     in the first setup) asks where that key is. Tell the user the team rule: variables everyone needs,
     keys included, are plain (`default`-type) variables with their value in
     Shared Value, because values in the Value column or the Postman Vault never
     leave their app.
   - **For a Postman collection: a separate tests collection?** Explain:
     test cases that `testing-api` generates for tickets can go into a
     collection of their own, which every run executes, so the main collection
     keeps one request per endpoint and stays readable in the app (see
     `testing-api`'s `references/config-fields.md`, "The tests collection").
     Ask "Keep test cases in a separate tests collection?" with **yes**
     suggested. On yes, ask its name (suggest the main collection's name
     with `_TESTS`, e.g. `ACME_TESTS` next to `ACME`, so the two are easy to tell
     apart after an import) and write it as `api.testsCollection`; it is
     published in the same package and item as the main one. On no, write
     nothing: cases go into the main collection.
   - **For a Bruno collection with any target:** values in the collection's
     `.env` file are never published (it stays on each person's machine). Tell
     the user that anything the team needs must be in the environment files
     (`environments/<env>.yml`), or come from an `envRefreshProcedure`.
   - **For Confluence** (`target: "confluence"`): cloudId (the resolved site from step 3),
     space key, parent page id, a fixed page title, and a fixed attachment
     filename for the exported collection zip, as the `api.confluence` block.
     For any other target, leave that block out.

6. **Staging-like branch.** For the main repo captured above, run
   `python3 -I skills/testing-apps/scripts/detect_env_branch.py <repo>` and show
   the suggested branch and its reason. Runs without a ticket test that branch.
   If the user says it's wrong, write their branch as top-level `"targetBranch"`.
   Otherwise leave the field out so runs keep detecting it.

7. **Project skill and the two knowledge folders.** Everything specific to
   this product that isn't config lives inside `workDir`, never in this repo's
   skills and never in Claude's memory, in three places:
   the project skill (a short router: what the product is, where things are,
   the steps before a task, its scripts), `<workDir>/testing-knowledge/` (how
   to test it: environments, logins and test data, rules, setup, known
   issues; format in [testing-knowledge.md](./testing-knowledge.md)) and
   `<workDir>/domain-knowledge/` (how it works as a business, kept by
   `building-domain-knowledge`). The folder names are fixed. Ask whether the
   product already has a project skill.
   - **It has one:** ask for its folder (the one holding `SKILL.md`). If it
     still keeps testing facts in its SKILL.md or `references/`, or has
     `references/domain-knowledge/`, say that migration
     `022-domain-knowledge` moves them into the two folders, and offer to run
     it after this product is written.
   - **It doesn't:** offer to create `<workDir>/skills/<product>/SKILL.md` from
     [../assets/project-skill-template.md](../assets/project-skill-template.md).
     Fill every `{{…}}` placeholder from the answers already collected:
     `{{REPO_ROWS}}` one table row per repo (`| <name> repo | <path> |`), or
     delete that line when the product has none; `{{ENVIRONMENT_ROWS}}` one row
     per environment file (`| stage | <app URL> | <config file> |`); the Jira
     site. Never the connector's name: the skill is shared through the team
     repo and each tester's connector is personal (`jira.connector` in their
     own config, see team-repo.md). Leave `{workDir}` as it is: the skill is shared, so
     it never gets one machine's absolute path; repo rows and config files are
     written relative to it too (`{workDir}/acme-api/`). Ask the user for the one-paragraph product description. Keep
     the frontmatter within the skill listing rules (see "Skill descriptions"
     in this repo's `CLAUDE.md`): `description` plus `when_to_use` at most 1536
     characters, no `<` or `>`. Show the result before writing. Offer
     `git init` and a first commit in `<workDir>/skills/`, so later additions
     are tracked.
   - **Testing knowledge skeleton** (runs by itself when
     `<workDir>/testing-knowledge/README.md` is missing; show the files
     after): create the files of [testing-knowledge.md](./testing-knowledge.md),
     "Creating it", from its stubs: `README.md` (intro and an index with a
     row for each topic file created here), `log.md`, `setup.md`,
     `environments.md` (one section per environment from the config),
     `rules.md`, `scripts/README.md`, `known-issues/README.md` and
     `data-readiness.md` (the four empty sections). The project
     skill points to all of them, so none may be missing. The two secrets
     files are created in step 9, once the config is linked (the product's
     file is named after the config's `product`). `setup.md` gets a `project` row for every
     `emailEnv`, `usernameEnv` and `passwordEnv` from step 4, whose "What
     for" says whose account it is (its role, never the e-mail or username)
     and the config field that uses it. What the user
     told the wizard about environments, logins or rules (beyond the config
     fields) goes into the matching topic file with `(user: NAME, DATE)`, never
     into the project skill; credentials by name only.
   - **7b. Where project secrets come from** (asks once per working
     directory; another environment file of the same product already has a
     `secrets` block → reuse it and say so). Say in two sentences that the
     product's secrets (every login variable from step 4 and the `project` rows of
     `setup.md`) live in `<workDir>/.env.project.<product>` on each tester's machine, and
     that the team can keep that file in one 1Password item so a new tester
     gets everything at once. Ask "Where does a new person on the team get the
     project's secrets?" (in the user's language):
     - **1Password** (suggested when the product publishes its collection to
       1Password or `op` is installed): one Secure Note item in the team's
       vault holds the product's secrets file; setup pulls it, and changes are
       pushed back (that file whole; the user's own tokens never go). → `"secrets": {"source": "1password", "onePassword":
       {"vault": ..., "item": ...}}`.
     - **Manual**: someone hands the values over; `setup.md` says
       who. → `{"source": "manual"}`.
     - **None**: the product has no secrets. → `{"source": "none"}`.
       Don't offer it as the suggestion when the config names a login variable.
     For **1Password**: the vault defaults to `api.publish.onePassword.vault`
     of this product (say it comes from that field), otherwise list
     `~/.claude/skills/testing-api/scripts/op.sh vault list --format json`
     and ask (one the whole team can open; install `op` first as step 5 says).
     The item defaults to `QA_AGENT_<PRODUCT>_ENV_LOCAL` (e.g.
     `QA_AGENT_ACME_ENV_LOCAL`): one item per product, and the prefix says
     it holds every variable QA_Agent may read for that product. When the
     product came from a team repo whose `products.json` names the item,
     take it from there (say so) instead of asking.
     Look for it with `op.sh item list --vault "<vault>" --format json`
     (exact `title`; say 1Password will ask for approval) and remember
     whether it exists for step 9. The block goes into the JSON of step 8, the
     same in every environment file of this product. For a product whose
     files already exist (re-running the wizard), write it with
     `python3 -I ~/.claude/skills/configure-project/scripts/project_secrets.py configure --workdir <workDir> --source <source> [--vault "<vault>" --item "<item>"]`
     instead (show its `--dry-run` output first; it updates every config of
     this working directory). A linked product shares the block in
     `project.json`; a colleague's later change to it is never taken by a
     pull without the user's answer (sharing-qa-projects, "Pulling"). The
     same holds for every other field of the config except a short
     allowlist that can't send data, run anything, pick a credential or
     point at another app (`notes`, `api.knownCaveats`,
     `surfaces.*.login.role`, the `domainKnowledge` choices), and the
     product name is never taken from the team after the first join. A new
     field added to this schema is held the same way until it is put on
     that list (`TEAM_ALLOWED` in sharing-qa-projects'
     `product_link.py`) on purpose.
     Finally, when the source is **1Password** and `preferences.py show`
     lists `publishProjectSecrets` as `(default)` (not chosen yet), ask "What should happen when you add or
     change a project secret?" (in the user's language): **ask** (suggested:
     show the names and ask before updating the 1Password item), **auto**
     (update the item by itself; a conflict still asks), **never** (only
     remind that the item lacks them). Save with
     `python3 -I ~/.claude/skills/configure-project/scripts/preferences.py set publishProjectSecrets <value>`.
   - The domain knowledge folder is created by its first build (SKILL.md step
     10 offers it), not here.
   - Either way, link it so it loads in any session:
     `ln -s <skill folder> ~/.claude/skills/<product>` (if something else is at that
     path, show it and ask before replacing it).
   - Write the folder as top-level `"projectSkill"`. Every environment file of
     the same product points at the same skill.
   - If the user declines a project skill, leave `projectSkill` out.
   - **Jira QA comment format** (only with a project skill and a Jira site).
     Say that after testing, the agent drafts a comment for the ticket
     (`writing-jira-comments`), and that QA_Agent always has two defaults:
     for an API ticket "QA result" with the endpoint, request and response of
     the happy path
     (`skills/writing-jira-comments/references/api-comment-default-template.md`),
     for a UI ticket "Checked with status"
     (`skills/writing-jira-comments/references/ui-comment-default-template.md`).
     Show the short form of the one(s) this product uses. Ask
     "Which format should QA comments for this product use?":
     - **Default template** (recommended): add a "## Jira QA comment" section
       to the project skill with the line "Default template.";
     - **Default with changes**: ask what to change (heading, statuses,
       language, sections) and write the section as those changes on top of
       the default template;
     - **Our own format**: ask the user to paste an example comment or point
       to a file; write the section describing it (or linking that file, kept
       inside the skill folder).
     - Only for a product with an `api` block that chose **Default with
       changes** or **Our own format**, ask "Should an API task's comment
       include the endpoint, request and response?" (in the user's language):
       - **Yes, always** (recommended): add the line "API tickets: always
         include endpoint, request and response (happy path)." to the section.
         Every API ticket comment then has them, placed where the format says
         or at the end, with tokens, passwords and personal data redacted.
       - **No**: add "API tickets: no endpoint, request or response." The
         comment holds only what the format says.
       The default API template always has them, so don't ask with
       **Default template**.

8. **Assemble and confirm.** Merge `workDir`, `projectSkill` and whichever of `surfaces`/`api`
   blocks apply into one JSON object shaped exactly like the example files (both together if the
   product has both), show it to the user, and only write it after they confirm.
   It never holds a login or a password, only `emailEnv` / `usernameEnv` /
   `passwordEnv` names; `REPLACE_ME` is only for a non-secret value the user
   doesn't know yet. Tell them plainly which fields still need editing and
   which of those names have no value in
   `<workDir>/.env.project.<product>` yet (`env_secrets.py where <NAME>... --workdir <workDir>`).
   The `secrets` block is added in step 7b.

9. **Write the file and link it.** The real file goes to
   `<workDir>/config/<product>-<environment>.json` (`mkdir -p <workDir>/config`);
   `~/.claude/environments/` gets only a symlink to it:
   ```
   ln -s <workDir>/config/<product>-<environment>.json ~/.claude/environments/<product>-<environment>.json
   ```
   - If a file with that name already exists in either place, show the diff and
     confirm before overwriting.
   - If `~/.claude/environments/<name>.json` is a real file (written before this
     layout), move it into `<workDir>/config/` and replace it with the symlink,
     after showing the user both paths.
   - If `<workDir>` is inside a git repo, gitignore `config/` and `.env.project.*`
     there first (see the rule in SKILL.md), before any secret is written.
   - **Secrets files** (once the files are linked: the script finds the
     product, and so the file name, through them): run
     `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py init --workdir <workDir>`.
     It creates the product's `<workDir>/.env.project.<product>` (e.g.
     `.env.project.acme`, from the config's `product` in lower case) and
     your own `~/.claude/environments/.env.local` when missing, readable
     only by you.
   - **The login names from step 4** (right after `init`, before any
     1Password push): with option 1 run
     `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py add-names <NAME>... --workdir <workDir> --confirmed`
     (the user already said yes in step 4), then the `edit` command from its
     `EMPTY (fill in before anything else)` line, and wait and check as
     testing-knowledge.md, "Filling in missing secrets", steps 4 to 6 say;
     with option 3 save the pasted values now (step 4, option 3); with
     option 2 the pull below brings them.
   - **Project secrets** (with `secrets.source` `1password`, once the files
     are linked, since the script finds the product through them):
     - **The item exists** (a teammate set it up): run
       `python3 -I ~/.claude/skills/configure-project/scripts/project_secrets.py pull --workdir <workDir>`.
       It writes `.env.project.<product>` (mode 600) and skips any personal
       token it finds in the item (it says which). 1Password is the source of truth:
       a value changed only there is taken; one that also changed here is
       never overwritten: for each name it lists (exit 3), ask which to keep,
       1Password's (suggested) or this machine's, and run it again with
       `--onepassword NAME` / `--local NAME`.
     - **No item yet** (first on the team): say the first push creates it,
       run `project_secrets.py push --workdir <workDir> --dry-run`, show the
       names and the place from its `target:` line (vault and item), and push
       only after an explicit yes; otherwise it happens
       later, when a secret is added (testing-knowledge.md, "Hard rules").
     Then, whatever the source, list what is still missing with
     `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py missing --workdir <workDir>`,
     each name with its level and "Where to get it" from `setup.md` (with
     `manual`, that is whom to ask), and fill them in as
     testing-knowledge.md, "Filling in missing secrets", says (write the
     names, open the file at the first empty line, wait, check, only then
     1Password; "later" is the user's option).

10. **Gather the product's files from elsewhere (asks before every move).** Files
   from before this setup often sit outside `workDir`: collection exports on the
   Desktop, invoices or screenshots in Downloads, run folders (`api-runs/`,
   `qa-evidence/`) in other projects, staged uploads in the QA_Agent repo.
   - Ask for words that appear in such file names besides the ticket prefix and
     the product name (e.g. `Assessment Invoice`); write them as top-level
     `"legacyFileKeywords"` (optional, skip if none).
   - Run
     `python3 -I <QA_Agent>/skills/updating-qa-agent/scripts/find_project_files.py --product <product> --workdir <workDir> --prefix <PREFIX> ... --name <repo folder> ... --keyword "<word>" ...`.
     It only reads: it looks on the Desktop, in Downloads, Documents, the
     QA_Agent repo and run folders under `~/Projects`, and prints each match with
     its size, why it matched, where it would go, and `[SECRETS]` when the secret
     scan flags it. It never prints file contents.
   - Show the list grouped by suggested destination, and **ask before every
     move**, per group, with the choices: move, leave, or pick files. Never move
     anything without that yes and never delete anything. Move with `mv -n` (never
     overwrite); a name already taken at the destination gets a `-2` suffix.
   - Point out `[SECRETS]` files on the Desktop or in Downloads: moving them into
     `workDir` (which isn't shared) or deleting them is the user's call.
   - "unassigned" lines match no product: mention them, don't move them here.
11. **Team knowledge repo (only when this machine has one).** When another
   product's config has a `sharedRepo`, or step 2b connected one, ask "Share
   PRODUCT with your team through REPO?" (**later** / now). On now follow
   `sharing-qa-projects`, "Connecting to a team repo", step 6 (`team_repo.py
   add-product`, then publishing as a pull request after a yes). On later,
   say "udostępnij wiedzę" does it any time.
