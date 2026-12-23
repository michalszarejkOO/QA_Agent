# How QA_Agent's product knowledge works

Read this when someone asks how the knowledge itself works: what the domain
knowledge and the testing knowledge are, how they grow, what happens after a
test, where secrets go, how a team shares it, or what to do with it
("jak działa wiedza domenowa", "jak działa udostępnianie wiedzy"). Answer
from here in plain words, then point to the detailed file for the part they
asked about (the table at the end). For a question about the product itself
("how does an order get cancelled?") use the notes, as this skill's
"Answering a question about the product" says, not this file.

## The picture in one paragraph

Every product has a working directory (`workDir` in its config) with two
knowledge folders next to each other. `domain-knowledge/` says how the
product works as a business. `testing-knowledge/` says how to test it. The
project skill is only a short map that points to both. Each test run reads
the parts of both folders that the ticket touches, and at the end proposes
what it learned, so the next session starts knowing more. Secrets stay in
two local files: the product's `.env.project.<product>` (it can live in one
1Password item for the team) and your own `~/.claude/environments/.env.local`
(never shared). A team shares the two folders, the project skills and the
product's secret-free config through a git repo, as pull requests; evidence,
notes, run output and secrets never leave a tester's machine.

## A new tester, step by step

1. Install QA_Agent and say "zrób setup". Setup asks "Does your team have a
   repo with project knowledge?"; paste its URL.
2. Pick the products you work on. For each, setup creates your working
   directory, your configs (from the team's `project.json`) and copies in
   the domain knowledge, testing knowledge and project skill.
3. Secrets: when the product keeps them in 1Password, setup pulls the item
   (`QA_AGENT_<PRODUCT>_ENV_LOCAL`) after your approval; anything still
   missing is listed with where to get it (`testing-knowledge/setup.md`),
   and Claude offers to add those names to the right file and open it
   for you to type the values (or later).
   Answer the few personal questions (your Atlassian connector, where your
   code repos are).
4. Work as usual. After a ticket, answer the questions about what the run
   learned; then Claude offers to publish the change to the team as a pull
   request: send now, add to the batch and send later (several tickets in
   one pull request), or don't send.
5. When Claude starts, colleagues' changes arrive by themselves, and their
   open knowledge pull requests are offered for review.

## Two folders, two kinds of knowledge

| | `domain-knowledge/` | `testing-knowledge/` |
| --- | --- | --- |
| Answers | How does the product work? | How do I test it? |
| Holds | Concepts (an order, a payment), their statuses and transitions, rules, roles, integrations, how concepts connect | Environments and their quirks, logins and test data, DB access, payments on test environments, the API collection, UI testing rules, project rules, what is not a bug, known issues, `setup.md`, SQL recipes, data files, scripts |
| Example | "An order can't be cancelled after it's paid" | "On stage, payments are mocked: pay with the callback script" |
| Layout | `README.md` (concept index), `concepts/<slug>.md`, `open-questions.md`, `log.md` | `README.md` (topic index), one file per topic, `log.md`, `setup.md`, `known-issues/`, `sql/`, `files/`, `scripts/` |
| Kept by | `building-domain-knowledge` (this skill) | `configure-project`, references/testing-knowledge.md |

The folder names are fixed, so every skill finds them as
`{workDir}/domain-knowledge/` and `{workDir}/testing-knowledge/`.

### The key idea: should vs does

The domain knowledge keeps how the product **should** work (spec, ticket
acceptance criteria, the user's answers) apart from how it **does** work
(code, what an environment shows). Every fact carries its source and a
status: `agreed` (both sides say the same), `intended-only`, `actual-only`,
`known-bug`, `inferred`. Only an agreed or intended fact can be an expected
result in a test. What the app does with nothing confirming it should is
never a rule; it becomes a question for the user. That's how a bug is never
learned as a rule.

### Testing knowledge rules worth knowing

- **Self-contained.** It never points to a file only one tester has
  (`qa-evidence/`, `api-runs/`, `notes/`). What a topic needs is copied in:
  an SQL recipe into `sql/<name>.sql` (with what it does, the environment,
  the ticket and the revert), a request body or mock into `files/`, a
  reusable script into `scripts/` with a row in `scripts/README.md`.
  Paths are written as `{workDir}/...`, never one machine's path.
- **Scripts** are named by purpose (`db-query.py`, not `bb.py`), find the
  working directory from their own location, and read secrets only through
  `env_secrets.py`. When a run repeats a multi-step manual task that was
  done before, it proposes a script.
- **Size.** A topic file stays under about 300 lines so Claude can read it
  whole; a long data list is marked "search, don't read whole".
- **No secrets.** Only the names of secrets, in `setup.md`.

## How it grows

### Built once

`domain-knowledge/` is built on request ("zbuduj wiedzę domenową dla ABC")
or from the setup wizard, from the spec, the code, Jira history and what QA
already knows, in subagents (references/bootstrap.md). The user approves the
concept list first. What may become a fact is a per-product setting asked in
setup (`domainKnowledge` in the product config, shared with the team):

| Setting | Options |
| --- | --- |
| Which tickets it learns from (`tickets`) | **passed-qa**: only tickets that passed QA, by the Jira statuses you name for this project (picked from its workflow, or typed); done: every closed ticket; all: every ticket, unfinished ones only as open questions |
| How it uses the code (`code`) | **verify**: names, and the code confirms a fact a passed ticket or the spec states or raises an open question, never a fact of its own; names-only; off |

Tickets are always read in full, with every comment; a later decision in a
comment beats the description. `testing-knowledge/` starts as a skeleton created by
`configure-project`, or is moved out of an older project skill by migration
022 after a file-by-file plan the user approves.

### Read on every ticket

The context step of `qa-tester`, `testing-api` ticket mode,
`retesting-tickets`, `writing-test-cases` and `preparing-refinement-questions`
reads `testing-knowledge/README.md` plus the topic files the task touches
(always `rules.md` before touching test data, `known-issues/` for a
regression or retest), and runs `domain.py related` on the ticket's key
nouns. It never reads a whole folder.

### After every test run

A run proposes two lists, handled at the very end, after the Jira comment
and bug questions:

1. **Testing knowledge lines** (a new environment quirk, a login rule, a
   script). Preference `updateProjectSkill` (the old name kept; it means the
   testing knowledge): `ask` shows the lines and asks, `auto` writes them,
   `never` only lists them.
2. **Domain findings** (a new fact, a confirmation, a contradiction).
   Preference `updateDomainKnowledge` decides only for findings that need no
   decision. A contradiction, behaviour nothing confirms, a changed spec or
   an answer to an open question is **always asked**, in every mode, with
   the options "Works as intended", "It's a bug", "Don't know / I'll ask" and, when a
   ticket still in progress will settle it, "Waiting for ABC-123" (the
   question is parked until that ticket passes QA, see below).

The defaults are `ask`. Nothing is written silently unless the user chose
`auto`, and `auto` never skips a question.

Every write updates the index, adds a `log.md` line (what, from where, who
decided) and is committed in the git repo that holds the folder, if there is
one. Never pushed by the agent.

### Known issues and bugs

- A defect found in a test goes to `testing-knowledge/known-issues/` (one
  file: what happens, how to recognise it, any workaround, the ticket or why
  there is none), so the next tester doesn't report it again and knows what
  to retest. It's tester logistics and it's temporary, so the defect itself
  isn't domain knowledge.
- The domain notes know about it: next to the intended fact they keep a
  `known-bug` line that points to the file, `{bug: ABC-530
  known-issues/order-cancel-409.md}`, or `{bug: known-issues/...}` when
  nothing is filed in Jira. The file points back with a `Domain:` line. A
  gap that isn't a defect (work agreed for later) uses `issue:` instead of
  `bug:`. `domain.py lint` warns when a bug line has no file, or cites a
  file that is gone.
- A defect is never a rule: only the intended line next to it is an
  expected result.
- When a known issue looks fixed (a retest confirms it, or a run no longer
  sees it), the user is **always asked**, in every mode, with no setting to
  turn it off. One question shows the known-issue file and index row that go,
  the workarounds that change and the domain line that becomes the agreed
  fact with the fix as its source. Options: update, not yet (e.g. fixed on
  one environment only), fixed only in part. `known-issues/` holds only what
  is still broken.

### Open questions

What only a person can settle sits in `domain-knowledge/open-questions.md`,
each marked for `user`, `po` or `team`. A session start reminds of all
three, in one message (`scripts/questions_hook.py`):

- **The testers'**: preference `askDomainQuestions`, at most once a day
  (`ask` offers, `auto` starts asking, `never` waits for "zadaj mi pytania
  domenowe"). It names your own by number and counts the ones asked of
  other testers, which you may know too.
- **The PO's and the team's**: preference `remindPoTeamQuestions`, `weekly`
  by default, `daily` or `never`. It says how many wait for each and since
  when, and offers the list for refinement (`domain.py questions --for po` /
  `--for team`, which `preparing-refinement-questions` can use).
- **Parked until a ticket moves**: a question with `- Waits for: ABC-123
  (passes QA)` isn't asked. With the reminder of its own kind (and when
  you say "zadaj mi pytania domenowe"), Claude checks the ticket read-only
  through the Atlassian connector with one JQL search (the hook itself never calls Jira) and, once it has passed through one
  of the product's `domainKnowledge.passedStatuses` and is still there or
  done (not reopened), says the question can be revisited. "Waiting for ABC-123" is one of the answers to
  a question, and parks it this way.

The questions are shared by the team: everyone sees every one, and anyone
who knows the answer may give it. `Ask: user (anna)` only says who most
likely knows (the name is the first word of your `git config user.name`,
or your computer's login name when git has none);
plain `user` is for anyone. "zadaj mi pytania domenowe" goes through them
in this order: yours (no name or yours), those asked of another tester
(answer if you know), those asked of the PO or the team (answer if you know
or already heard it). Answers carry the name of whoever answered
(`{user: anna 2026-12-05}`, and `(by anna)` on the `decision` line in
`log.md`), so in a team repo you see who decided what.

The last day each reminder spoke, per product, is kept in
`~/.cache/qa-agent/domain-questions.json`.

## Secrets

- Two local files, read only through
  `~/.claude/skills/configure-project/scripts/env_secrets.py`:
  `<workDir>/.env.project.<product>` for the product (test-account
  passwords, API keys; e.g. `.env.project.acme`) and
  `~/.claude/environments/.env.local` for the person (their own
  Bitbucket, GitLab, GitHub, Figma, Postman tokens, the Jira API token).
- A product secret's name says whose it is and where:
  `SYSTEM_ENVIRONMENT_WHAT`, e.g. `ACME_STAGING_DB_PASSWORD`,
  `ACME_ALL_SENTRY_TOKEN` (same on every environment). A personal one has no
  environment (`BITBUCKET_API_TOKEN`). A login names whose account it is,
  not the part of the app: `ACME_STAGING_REVIEWER_EMAIL`,
  `ACME_STAGING_REVIEWER_PASSWORD`, never `ACME_STAGING_BACKOFFICE_PASSWORD`.
  The agent proposes every new name with its reason and asks before using
  it.
- `testing-knowledge/setup.md` lists every name: level (`project` or
  `user`), environment, what it's for, where to get it. Never a value, and
  a test account's e-mail or username is a value too: each account has its
  own `_EMAIL` (or `_USERNAME`) and `_PASSWORD` pair, and the knowledge
  names the account by its role and those variables. Publishing stops on a
  login variable's value written in a file.
- Environment configs hold only the variable names of a test account's
  login and password (`login.emailEnv` or `login.usernameEnv`,
  `login.passwordEnv`, `basicAuth.usernameEnv`, `basicAuth.passwordEnv`),
  never the values; the agent reads each value only when it types it. So a
  login lives in one place, `.env.project.<product>` (and the 1Password item below).
  Migration 023 moved older configs.
- The product's `.env.project.<product>` can be kept in one Secure Note item in the
  team's 1Password vault, named `QA_AGENT_<PRODUCT>_ENV_LOCAL` by default
  (`project_secrets.py`). 1Password is then the source of truth, like the
  published Postman collection:
  - setup pulls it, so a new tester gets every project secret at once;
  - a value changed only in 1Password is taken on the next pull; one
    changed on this machine too waits for the user's decision (names only,
    never values, are shown);
  - a new or changed project secret is pushed back per
    `publishProjectSecrets` (`ask`, `auto`, `never`), after a check that
    nobody changed the item in the meantime;
  - that whole file goes up and nothing else; the user's own file never
    does. A personal token in the project file (setup.md level `user`, or
    a name like `GITLAB_TOKEN`) stops the push until it moves to the
    user's file, and pull never writes one into the project file.
- A missing value is never left as a bare command to run. Whenever names
  have no value (the setup check, the end of an update or of the setup
  wizard, a run stopped at a login, or "uzupełnij sekrety"), Claude lists
  them with what each is for and where to get it, and asks: add the names
  and open the file / later / paste the values here. On a yes,
  `env_secrets.py add-names` writes empty `NAME=` lines into
  `<workDir>/.env.project.<product>` (or, for a personal token, your own
  `.env.local`, with `--user`) and `env_secrets.py edit` opens it in the text
  editor; you type the values and save. Claude then checks which are
  filled in (an empty line counts as missing and is never pushed) and,
  for a product kept in 1Password, offers the push per
  `publishProjectSecrets`. Details: `configure-project`
  references/testing-knowledge.md, "Filling in missing secrets".
- Where a product's secrets come from is a product setting
  (`secrets.source`: `1password`, `manual` with the names from `setup.md`
  and whom to ask, or `none`). The team repo's `products.json` carries the
  same block, so a joining tester's setup takes it without asking.

## Sharing with a team

**What goes to the team repo**, per product: `domain-knowledge/`,
`testing-knowledge/`, the project skills, and `project.json` (the product
config without secrets or personal values: environment URLs, the Jira
prefix and site, the names of the login variables, where the collection is published,
the 1Password item's name). Never `qa-evidence/`, `api-runs/`, `notes/`,
`postman/`, `.env.project.<product>` or your personal paths and connector names. Jira
already keeps the evidence.

**How it is organised** (contract: `configure-project`
references/team-repo.md):

- One repo on any git host (GitHub, Bitbucket, GitLab or a plain git
  server) with `products.json` (each product's name, folder, Jira prefix,
  project skills, and where its secrets are), a `README.md`, an allowlist
  `.gitignore`, and one folder per product.
- Your working directory is never the repo. The repo is cloned once, next
  to your working directories, and used only to send and fetch; the agent
  copies files between the two, never git history.
- Each product's config says which repo and folder it uses (`sharedRepo`).

**Joining.** Setup (or "podłącz repo zespołu") clones the repo, asks which
products you work on and sets each one up from the repo, as in "A new
tester, step by step". A product you already had is linked instead, and the
first sync asks about every file that differs.

**Publishing your changes.** Claude shows what goes out, runs a check
(possible secrets, `.env` files, files that are too big) and, only after
your yes, pushes a new branch and opens a pull request to the team branch.
With your token (`gh` or `GITHUB_TOKEN`, `BITBUCKET_EMAIL` +
`BITBUCKET_API_TOKEN`, `GITLAB_TOKEN`, all in your own `.env.local`) Claude
opens it; without one it gives you the link to open it. The team branch
itself is never pushed to directly.

When the check flags a line that isn't really a secret (an example, a
placeholder, a test value that is public on purpose), Claude shows it
with the value masked and asks: mark it as not a secret (a
`qa-agent: not-a-secret` comment on that line, so the check skips that
line only) or move the value to the secrets file. It never marks a line
without asking.

**The knowledge batch.** You may test several tickets and share what they
taught once. Answer "Add to the batch, send later" after a task (or set
`publishWhen` to `batch`, and Claude adds every task without asking). The
batch is a local list on your machine: each task (ticket key), its date
and the files it changed; nothing leaves the machine. After 3 tasks in the
batch (`sharing.batchRemindEvery`) Claude asks "Send the knowledge batch
(3 tasks) as a pull request now?"; say later and it asks again after the
next 3. At the first session of the next day it reminds you once more.
On your yes the whole batch goes out as one pull request that lists every
task and what it changed, and the batch is emptied. Say "wyślij paczkę
wiedzy" to send it any time.

**Getting colleagues' changes.** Pulling updates the clone and copies what
the team changed into your working directory; a change to `project.json`
is written into your configs, and your personal values stay. When a
colleague removed an environment, Claude asks whether to delete it here
too; if you keep it, it stays only on your machine and isn't sent back.

**Conflicts.** After every sync Claude remembers what you and the team last
agreed on, per file (the base). Next time it compares each file with it:

- changed only by you: goes out with your next publish;
- changed only by the team: comes in with the next pull;
- changed on both sides: nothing is overwritten. Claude shows both changes,
  you decide (take the team's, keep yours, or combine), and only then it
  is merged.

Two files every tester appends to are merged by themselves, without a
question:

- `log.md` (both folders): every line of both sides is kept, identical
  lines once, sorted by date.
- `domain-knowledge/open-questions.md`: merged question by question. A
  question only one side changed takes that side. When you and a colleague
  each added a different question under the same number, yours keeps it
  and theirs gets the next free number; its `see Q-NNN` references and log
  lines that came with the pull follow, and Claude tells you in one line.
  Only a question both of you changed differently is shown as a conflict.

**The watcher.** When Claude starts, it fetches the team repo for each
linked product, pulls or tells you about new knowledge, names any
conflict, and offers colleagues' open knowledge pull requests for review;
it merges one only after your yes, then pulls.

**Before a task.** A session can stay open for hours, so before a task
reads a ticket (a test, a retest, test cases, refinement questions, the
domain notes) Claude fetches the team repo once more for that product. When
the team changed something since your last pull, it pulls it the same way
(a file changed on both sides is never overwritten) and says in one line
what came in; when nothing changed it says nothing. That way the test
cases and expected results come from the newest knowledge.

**Five settings** (asked in setup, changed with "zmień ustawienia QA_Agent";
publishing always asks first):

| Setting | Options |
| --- | --- |
| How colleagues' knowledge arrives (`sharing.pull`) | **auto**: pulled when Claude starts, you get one line; ask: Claude asks first; notify: Claude only says so; manual: only when you ask |
| When Claude offers to publish yours (`sharing.publishWhen`) | **task-end**: after a task that changed the knowledge (a ticket run, test cases, domain notes), with send now / add to the batch / don't send; batch: every such task goes into the knowledge batch without a question, sent as one pull request on your yes; next-day: at the first session of the next day; manual: only when you ask |
| Whether a task first pulls the team's news (`sharing.pullBeforeTask`) | **always**: pulled before the task reads the ticket, you get one line; ask: Claude asks first; never: only the pull when Claude starts |
| After how many batched tasks Claude asks to send the batch (`sharing.batchRemindEvery`) | **3**: asked after 3 tasks, a later starts the count again; any other number the same; 0: only the reminder at the first session of the next day |
| What a publish does while your own pull request is still open (`sharing.updateOpenRequest`) | **add**: the changes (say, fixes after a review) go as one more commit on that pull request and Claude tells you so with its link; ask: Claude asks each time; new: always a new pull request |

**Still planned:** sharing one ticket's handoff and test cases on request
("udostępnij ABC-123") so a colleague can take it over; until then a
ticket's notes stay on the machine where it was tested, and two testers on
the same ticket aren't warned about each other.

## What a tester does with it

- Nothing special during normal work: the agent reads and proposes. Answer
  the end-of-run questions; that is how the knowledge grows correctly.
- Answer domain questions when reminded, or say "zadaj mi pytania domenowe".
- Ask "jak działa X" or "co jest powiązane z Y" any time.
- A missing secret: the agent names it, says where to get it (`setup.md`)
  and offers to add the name to the right secrets file and open it; you type
  the value, and it goes on to 1Password. Or say "uzupełnij sekrety".
- Say "udostępnij wiedzę" to publish now, "wyślij paczkę wiedzy" to send
  the knowledge batch, "pobierz wiedzę" to pull now,
  "przejrzyj PR-y z wiedzą" to review colleagues' pull requests.
- Never put a password, token or a real customer's data into either folder.

## Where the details are

| Topic | File |
| --- | --- |
| Domain notes: rules, reading, findings, always-ask, applying | this skill's SKILL.md |
| Note format, source tags, fact statuses | references/note-format.md |
| First build of the domain knowledge | references/bootstrap.md |
| Testing knowledge: layout, size, hard rules, writing after a run, skeleton | `configure-project` references/testing-knowledge.md |
| Preferences after a test run | `configure-project` references/preferences.md |
| Team repo contract: layout, `products.json`, what is shared | `configure-project` references/team-repo.md |
| Joining, publishing, the knowledge batch, pulling, conflicts, the watcher | `sharing-qa-projects` SKILL.md |
| The five sharing settings | `configure-project` references/preferences.md, "Team knowledge repo" |
| Secrets, the 1Password item, `project_secrets.py` | `configure-project` references/testing-knowledge.md, "Sharing project secrets" |
| Filling in missing secret values | `configure-project` references/testing-knowledge.md, "Filling in missing secrets" |
| Moving an older project skill into the two folders | `updating-qa-agent` migrations/022-domain-knowledge.md |
