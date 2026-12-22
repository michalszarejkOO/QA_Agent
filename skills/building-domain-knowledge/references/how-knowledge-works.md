# How QA_Agent's product knowledge works

Read this when someone asks how the knowledge itself works: what the domain
knowledge and the testing knowledge are, how they grow, what happens after a
test, where secrets go, how a team shares it, or what to do with it. Answer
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
what it learned, so the next session starts knowing more. A team can share
the two folders and the project skills through a git repo; everything else
(evidence, run output, configs, secrets) stays on each tester's machine.

## Two folders, two kinds of knowledge

| | `domain-knowledge/` | `testing-knowledge/` |
| --- | --- | --- |
| Answers | How does the product work? | How do I test it? |
| Holds | Concepts (an order, a payment), their statuses and transitions, rules, roles, integrations, how concepts connect | Environments and their quirks, logins and test data, DB access, payments on test environments, the API collection, UI testing rules, project rules, what is not a bug, known issues, `setup.md`, SQL recipes, data files, scripts |
| Example | "An audit request can't be cancelled after it's paid" | "On stage, payments are mocked: pay with the callback script" |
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
concept list first. `testing-knowledge/` starts as a skeleton created by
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
   the options "Tak ma działać", "To bug", "Nie wiem / zapytam".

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
each marked for `user`, `po` or `team`. Preference `askDomainQuestions`
decides whether a session start reminds the user (at most once a day), or
the user says "zadaj mi pytania domenowe". The PO's questions can go to
refinement through `preparing-refinement-questions`.

## Secrets

- Two local files, read only through
  `~/.claude/skills/configure-project/scripts/env_secrets.py`:
  `<workDir>/.env.local` for the product (test-account passwords, API keys)
  and `~/.claude/environments/.env.local` for the person (their own
  Bitbucket, GitLab, Figma tokens).
- `testing-knowledge/setup.md` lists every name: level, what it's for, where
  to get it. Never a value.
- Environment configs hold the variable name of a password
  (`login.passwordEnv`, `basicAuth.passwordEnv`), never the password; the
  agent reads the value only when it types it. Migration 023 moved older
  configs.
- The product's `.env.local` can be kept in one item in the team's
  1Password vault (`project_secrets.py`), and then 1Password is the source
  of truth, like the published Postman collection:
  - setup pulls it, so a new tester gets every project secret at once;
  - a value changed only in 1Password is taken on the next pull; one
    changed on this machine too waits for the user's decision (names only,
    never values, are shown);
  - a new or changed project secret is pushed back per
    `publishProjectSecrets` (`ask`, `auto`, `never`), after a check that
    nobody changed the item in the meantime;
  - only names `setup.md` marks `project` go up; the user's own file never
    does.
- The source is a product setting: `1password`, `manual` (the agent lists
  the names from `setup.md` and whom to ask) or `none`.

## Sharing with a team

What is shared, per product: `domain-knowledge/`, `testing-knowledge/` and
the project skills. Never `qa-evidence/`, `api-runs/`, `notes/`, `postman/`,
`config/` or `.env.local`. Jira already keeps the evidence.

How it is organised (configure-project, references/team-repo.md):

- A team repo on any git host, with `products.json`, a `README.md`, an
  allowlist `.gitignore` and one folder per product holding the three
  folders.
- The working directory is never a clone of the team repo. The repo is
  cloned next to it and used only to send and fetch knowledge, so evidence
  can't reach git by accident.
- Files are copied, never git history, and a secret scan runs before every
  commit. Pushing is always the user's call.

What works now and what is planned:

| Works now | Planned |
| --- | --- |
| The repo layout, `products.json`, the templates, creating a team repo and copying a product's knowledge into it by hand ("załóż repo wiedzy zespołu") | The setup question "Does your team have a repo with project knowledge?", which clones it and fills a new tester's workDir |
| The secret scan and the allowlist | A sync script that records the last synced commit and tells a local change from a team change; a file changed on both sides is a conflict the user decides |
| | Publishing changed knowledge as a pull request, and a watcher that offers to review colleagues' pull requests and pulls the newest knowledge after a merge |

Until the planned part exists, nothing in QA_Agent reads or writes a team
repo on its own; knowledge changes land only in the working directory.

## What a tester does with it

- Nothing special during normal work: the agent reads and proposes. Answer
  the end-of-run questions; that is how the knowledge grows correctly.
- Answer domain questions when reminded, or say "zadaj mi pytania domenowe".
- Ask "jak działa X" or "co jest powiązane z Y" any time.
- A missing secret: the script or the agent names it; `setup.md` says where
  to get it, and it goes into the right `.env.local`.
- Never put a password, token or a real customer's data into either folder.

## Where the details are

| Topic | File |
| --- | --- |
| Domain notes: rules, reading, findings, always-ask, applying | this skill's SKILL.md |
| Note format, source tags, fact statuses | references/note-format.md |
| First build of the domain knowledge | references/bootstrap.md |
| Testing knowledge: layout, size, hard rules, writing after a run, skeleton | `configure-project` references/testing-knowledge.md |
| Preferences after a test run | `configure-project` references/preferences.md |
| Team repo contract | `configure-project` references/team-repo.md |
| Secrets, the 1Password item, `project_secrets.py` | `configure-project` references/testing-knowledge.md, "Sharing project secrets" |
| Moving an older project skill into the two folders | `updating-qa-agent` migrations/022-domain-knowledge.md |
