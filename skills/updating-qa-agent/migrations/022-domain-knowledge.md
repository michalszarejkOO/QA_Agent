# 022: domain knowledge and testing knowledge in the working directory

> Since migration 033 the product's secrets file is
> `<workDir>/.env.project.<product>` (e.g. `.env.project.acme`). Where this
> migration says `<workDir>/.env.local`, the scripts it runs already use the
> new file; migration 033, later in the same update, renames an old
> `.env.local`. Your own `~/.claude/environments/.env.local` keeps its name.

## What changed

Each product now keeps two kinds of knowledge as two folders in its working
directory (`workDir`), next to each other, instead of inside the project skill:

- `{workDir}/domain-knowledge/`: how the product works as a business (its
  concepts, statuses and transitions, rules, roles, integrations and how they
  connect), as linked notes, every fact with its source and confidence. The
  new `building-domain-knowledge` skill builds them once from the spec, the
  code, the Jira history and QA's notes, and every ticket run (`qa-tester`,
  `testing-api` ticket mode, `retesting-tickets`) returns "Domain findings".
  A new preference, `updateDomainKnowledge` (`ask` / `auto` / `never`),
  decides what happens to them. Test cases and refinement questions read the
  notes on the concepts a ticket touches. Everything only a person can settle
  is kept in `open-questions.md`, each question marked with who answers it
  (`user`, `po`, `team`), and a SessionStart hook reminds the user at most
  once a day of the ones waiting for them; a second new preference,
  `askDomainQuestions` (`ask` / `auto` / `never`), decides what that reminder
  does.
- `{workDir}/testing-knowledge/`: how to test it (environments and their
  quirks, logins and test data, DB access, payments, the API collection, UI
  testing rules, what a new tester needs, project rules, what is not a bug,
  known issues), one file per topic with an index, a `log.md` and
  `known-issues/` (format: `configure-project`,
  references/testing-knowledge.md). The lines a run proposes after a test go
  there now, under the same `updateProjectSkill` preference (the name stays;
  it now means the testing knowledge).

The project skill becomes a short router: what the product is, where things
are, the steps before a task (pointing to both folders), its scripts. Both
folders and the project skill are what the team shares (copied to the team
knowledge repo by `sharing-qa-projects`; the working directory itself is
never that repo), and the skill stays small. The folder names are
fixed. Notes built earlier in `<projectSkill>/references/domain-knowledge/`
move to `{workDir}/domain-knowledge/`.

## Is it needed

Needed if any holds:
- `~/.claude/environments/qa-agent-preferences.json` (or under
  `$CLAUDE_CONFIG_DIR`) exists and has no `updateDomainKnowledge` in `actions`;
- `askDomainQuestions` isn't set in that file's `actions`;
- a product file in `environments/` has a `projectSkill` whose folder has
  `references/domain-knowledge/` (notes in the old place);
- a product file has a `workDir` without `domain-knowledge/README.md`;
- a product file has a `workDir` without `testing-knowledge/README.md`.

## Fresh install

`skip`: a fresh install has no notes in the old place, and configure-project
asks the rest: it creates the `testing-knowledge/` skeleton in
product-config.md step 7, asks the preference in step 5b (the **mix**
option, and the **auto**/**never** options set it) and `askDomainQuestions`
in step 5b, before step 7 marks this migration applied, and offers the
domain knowledge's first build in step 10.

## Steps

1. **Explain (runs by itself).** Say in three or four lines: each product now
   keeps how it works (`domain-knowledge/`) and how to test it
   (`testing-knowledge/`) as two folders in its working directory, which the
   team knowledge repo shares; the project skill becomes a short map that points
   to them; ticket runs, test cases and refinement questions read both, and
   add to them after every ticket (with your yes, per the preferences).
   Secrets never go into either: they live in two local files, the product's
   `<workDir>/.env.local` and your own `~/.claude/environments/.env.local`
   for tokens you use in every project.
2. **Preference (asks only if the preferences file exists without
   `updateDomainKnowledge`; tappable, default in bold).** "What should I do
   with what a test learned about how the product works?" (in the user's language):
   **ask** (show the changes to the notes and write them after a yes), `auto`
   (write and commit them, then list what changed), `never` (only list them).
   Say that whatever they pick, a disagreement between how the product should
   work and how it works is always asked, so a bug is never learned as a rule.
   Save with `python3 -I ~/.claude/skills/configure-project/scripts/preferences.py
   set updateDomainKnowledge <value>` (for `ask`, `set` it too, so the file
   says it). Also say that the lines a run proposes about how to test go to
   `testing-knowledge/` now, under the existing "add to the project skill"
   setting (`updateProjectSkill`, its value doesn't change).
3. **Move the domain notes (runs by itself, for each product whose
   `<projectSkill>/references/domain-knowledge/` exists).** Show both paths
   and move the folder to `<workDir>/domain-knowledge/`:
   - If `<workDir>/domain-knowledge/` already exists, stop for that product
     and ask which one to keep (show `domain.py stats` of each); never merge
     or overwrite on your own.
   - Both inside the same git repo (`git rev-parse --show-toplevel` gives the
     same folder for the project skill and `workDir`): `git mv`, so the history
     follows the files.
   - Otherwise `mv -n`, then `git rm -r --cached` the old path in the project
     skill's repo when it is one, and say that its history stays in that repo
     (`git log -- references/domain-knowledge` there).
   - In the project skill's SKILL.md, change every `references/domain-knowledge`
     to `<workDir>/domain-knowledge` (full path in the "Where things are"
     table, `domain-knowledge/` in the "Before you start" step), and show the
     changed lines.
   - Run `domain.py index` and `domain.py lint` on the new folder; no ERROR.
   - Commit what moved in each repo involved
     (`Domain knowledge: move to the working directory`). Never push.
4. **Build the testing knowledge from the project skill (asks; per product
   without `<workDir>/testing-knowledge/README.md`).**
   1. Create the skeleton as product-config.md step 7, "Testing knowledge
      skeleton", says (the stubs of testing-knowledge.md, "Creating it":
      `README.md`, `log.md`, `setup.md`, `environments.md`, `rules.md`,
      `scripts/README.md`, `known-issues/README.md`, `data-readiness.md`
      with its four empty sections); the next steps fill them.
      Runs by itself.
   2. Read the project skill's SKILL.md and every `references/*.md` (not
      `scripts/`), and propose a plan as one table, file by file and section
      by section: `What` (section or file) / `Goes to` (a topic file such as
      `environments.md`, `auth-and-test-data.md`, `database.md`,
      `payments.md`, `api-collection.md`, `ui-testing.md`, `setup.md`,
      `rules.md`, `data-readiness.md` (what the skill says about services
      that hold state and must agree, what a database restore brings back or
      loses, actions that can't be undone and how fresh data is prepared,
      external providers real or mocked per environment), `scripts/` (each script of the skill's `scripts/` moves there, renamed by purpose when its name doesn't say it, with a `scripts/README.md` row: what it does, how to run it, what it needs), `known-issues/<slug>.md`; or `domain-knowledge` for how the
      product works; or `stays` for router content: the product paragraph,
      "Where things are", "Environments" with names and URLs, "Before you
      start", "Jira QA comment", the scripts list) / `Why` (one line). Keep
      each section whole unless parts clearly belong to different files.
      Plan the files to the size rules in testing-knowledge.md, "Size": no
      topic file over about 300 lines (split a big reference by sub-topic),
      a contents list over 100 lines, and long data lists as
      "search, don't read whole" files.
   3. **Credentials.** Every `emailEnv`, `usernameEnv` and `passwordEnv` in
      the product's config files gets a `project` row in `setup.md`
      (migration 023 moved those logins and passwords out of the configs). Scan the skill's `scripts/` too: a script that holds a value, reads another repo's env file or needs a variable set by hand is switched to `env_secrets.py` (testing-knowledge.md, "Hard rules"). Scan what would move and what stays (passwords, tokens,
      API keys, peppers, JWT secrets, private keys; also run
      `python3 -I ~/.claude/skills/testing-api/scripts/scan_secrets.py` on the
      skill folder when it's there). List each finding by file and line,
      never its value, and propose replacing it with a `setup.md` row: the
      variable's name, what it's for and where to get it (1Password item,
      Vault path, a person) and its level: `project` for what belongs to
      the product, `user` for the person's own tokens that work in every
      project (Bitbucket, GitLab, Figma). The value itself goes into that
      level's file (testing-knowledge.md, "setup.md"): `<workDir>/.env.local`
      or `~/.claude/environments/.env.local`, both created by
      `env_secrets.py init --workdir <workDir>`. Offer to write it there from
      the old place, and point the scripts that used it at `env_secrets.py`.
      When the user already keeps such values in another repo's env file (an
      automation repo's `.env` or `.env.local`), list those names (never the
      values), find where each is used (`grep -rl NAME` in the workDirs and
      that repo, skipping env files), propose a level for each, and offer to
      move them: written to the new file, removed from the old one only when
      that repo's own code doesn't read them. Say that the old value
      stays in the skill repo's git history and suggest rotating it if that
      repo is shared. Personal data (own e-mail, own VPN profile) is marked as
      personal or left out.
   4. Ask once for the whole plan, labels in the user's language: **Move as
      planned** / **I want to change it**
      (take their changes, show the plan again) / **Not now** (keep the
      skeleton, move nothing; say "przenieś wiedzę testową do
      testing-knowledge" starts it again). Move nothing without the yes.
   5. On the yes: write each topic file (`# Title`, `Read when:`, the moved
      lines as bullets with a source where the old text had one; an unsourced
      line gets `(project skill, DATE)`), add its index row, add the
      `setup.md` rows, write known issues one file each with their index row
      (only what is still broken: an issue the old text marks fixed is left
      out, and listed in the plan so the user sees it go). `data-readiness.md`
      gets a line in its section for each such fact; when the fact's details
      live in another topic file (a payment rule in `payments.md`, a restore
      in `environments.md`), the line says it in one sentence and links
      there instead of copying it, and the preparation points to the
      script or SQL recipe that does it. A section the skill says nothing
      about keeps `(none yet)`. Lines for `domain-knowledge` go
      through `building-domain-knowledge`, "Applying a finding" (with no
      domain notes yet, list them for the first build in step 5 instead).
      Move the skill's scripts into `testing-knowledge/scripts/` under
      their planned names: each finds the working directory as
      `Path(__file__).resolve().parents[2]` and its sibling scripts next to
      itself, every mention of an old name or path (the skill, the topic
      files, SQL headers) is updated, and each one is checked with
      `python3 -I <script> --help` (or `bash -n` for a shell script).
      Then shrink the project SKILL.md to the router: rewrite it along
      `configure-project` `assets/project-skill-template.md` (keep its
      frontmatter, product paragraph, "Where things are" plus the two
      knowledge rows, "Environments", "Before you start" from the template,
      "Jira QA comment", and the scripts list), and delete the `references/`
      files whose content moved. One `log.md` line per topic file
      (`- DATE environments.md: moved from the project skill (migration 022,
      approved by the user)`).
   6. Show the result: the tree of `testing-knowledge/`, the new SKILL.md's
      line count against the old one, and the `setup.md` table. Commit in each
      repo involved (`Testing knowledge: built from the project skill`, and in
      the skill's repo `Project skill: router to testing and domain
      knowledge`). Never push.
5. **First domain build (asks per product without
   `<workDir>/domain-knowledge/README.md` after step 3; default: later).**
   Name the product and ask, in the user's language: **Later** (the phrase
   "zbuduj wiedzę domenową dla PRODUCT" / "build the domain knowledge for
   PRODUCT" starts it any time) / **Now**. It reads a lot and takes a
   while, so suggest later when several products are waiting. On **Now**,
   ask which sources to read (multi-select: spec, code, Jira history, what QA
   already knows; all suggested) and follow `building-domain-knowledge`,
   references/bootstrap.md, before marking this migration applied.
6. **Pointers in the project skill (runs by itself for each product).** If
   its SKILL.md doesn't yet point to `testing-knowledge/README.md`, or to
   `domain-knowledge/` when that folder exists, add the "Before you start"
   steps and "Where things are" rows worded as `configure-project`
   `assets/project-skill-template.md` has them, show the added lines and
   commit them in the project skill's repo when it is one. A product built
   later gets the domain pointer from bootstrap.md, step 5.
7. **Reminder of open questions (asks only if `askDomainQuestions` isn't set;
   tappable, default in bold).** Say that questions only a person can settle
   are kept in `open-questions.md` and that a reminder when Claude starts can
   bring the ones waiting for them. "Should I remind you of the questions waiting
   for your answer?" (in the user's language): **ask** (at most once a day, offer to go through
   them) / `auto` (start asking them at the first reply) / `never` (only when
   you say "zadaj mi pytania domenowe"). Save with `preferences.py set
   askDomainQuestions <value>`. The hook itself is registered by `setup.sh`
   (`register_questions_hook.py`); show
   `python3 -I ~/.claude/skills/building-domain-knowledge/scripts/questions_hook.py`
   so they see how many questions wait now.

## Verify

- `~/.claude/environments/.env.local` exists and only its owner can read it
  (`ls -l` shows `-rw-------`); so does each `<workDir>/.env.local` that got
  values.
- `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py where
  NAME... --workdir <workDir>` finds every name in the product's `setup.md`
  (missing ones are listed for the user to fill in).
- `preferences.py show` lists `updateDomainKnowledge` with the chosen value
  (or `ask (default)` when there's no preferences file).
- `preferences.py show` lists `askDomainQuestions`.
- `python3 -I ~/.claude/skills/building-domain-knowledge/scripts/register_questions_hook.py --check`
  prints `ok`.
- `python3 environments.example/validate_environments.py` passes.
- No product's project skill has `references/domain-knowledge/` any more.
- Every product's `workDir` has `testing-knowledge/README.md`, `log.md`,
  `known-issues/README.md` and `data-readiness.md`, and its project SKILL.md points to
  `testing-knowledge/README.md` (and to `domain-knowledge/` where it exists).
- No credential values in `testing-knowledge/` or the project skill
  (`scan_secrets.py` on both prints no finding).
- For each product with domain notes, `python3 -I
  ~/.claude/skills/building-domain-knowledge/scripts/domain.py lint
  <workDir>/domain-knowledge` prints no ERROR.
- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/check_setup.py --full`
  shows no "domain notes are still in the project skill" and no "no testing
  knowledge yet" line.
