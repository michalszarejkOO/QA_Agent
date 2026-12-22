# Preferences: what runs by itself, what asks, what never happens

Every skill and the `qa-tester` agent read one file before an action that leaves
the machine or changes something shared (a Jira comment, a bug, a 1Password or
Confluence upload) or that stops the run for a question (which environment). The
user decides once, per action, and isn't asked again:

`~/.claude/environments/qa-agent-preferences.json` (or under `$CLAUDE_CONFIG_DIR`),
one file for this machine. Shape:
[`qa-agent-preferences.example.json`](../../../environments.example/qa-agent-preferences.example.json).
No file means every action is at its default, `ask`, which is how QA_Agent
behaved before the file existed.

## Values

| Value | Meaning |
| --- | --- |
| `ask` | Ask every time, with the "remember" options below |
| `auto` | Do it without asking, then say what was done (link, item, version) |
| `never` | Don't do it and don't ask. The draft or file is still shown in the chat |

Read a value with
`python3 -I ~/.claude/skills/configure-project/scripts/preferences.py get <action> --product <product>`
(`product` from the matched config). A `products.<product>` value wins over
`actions`, which wins over the default.

## Actions

| Action | Who reads it | `auto` means |
| --- | --- | --- |
| `confirmTicketEnvironment` | `testing-api` ticket mode, `retesting-tickets` | Run on `api.ticketEnvironment` (set in the setup wizard) without asking. With no `ticketEnvironment` it still asks. An environment named in the user's message always wins |
| `publishCollection` | `testing-api` (publishing.md step 4) | Publish once the check is clean |
| `postJiraComment` | after any test run (below) | Post the prepared comment on the tested ticket |
| `fileBugs` | after any test run (below) | Create a Jira bug for each bug draft |
| `attachEvidence` | with `postJiraComment` / `fileBugs` | Attach that bug's or run's screenshots and videos |
| `updateProjectSkill` | after any run that proposed lines for the testing knowledge (the name stays for compatibility) | Add the proposed lines to their topic files in `<workDir>/testing-knowledge/`, with a `log.md` line, and commit ([testing-knowledge.md](./testing-knowledge.md), "Writing to it after a run") |
| `updateDomainKnowledge` | after any run that returned domain findings (`building-domain-knowledge`) | Apply the findings that need no decision to `<workDir>/domain-knowledge/` and commit. A contradiction, or behaviour nothing says it should have, is asked in every mode (`building-domain-knowledge`, "Always ask") |
| `askDomainQuestions` | `building-domain-knowledge/scripts/questions_hook.py` (SessionStart hook, at most once a day) | Start asking the domain knowledge's open questions waiting for the user at the first reply. `ask` (default) offers it in one line, `never` stays silent until the user asks ("zadaj mi pytania domenowe"). Not part of the four options below: `configure-project` step 5b asks it separately |
| `updateLocalApp` | `testing-api` (publishing.md step 8) | After a publish, replace the collection and environments in this machine's Postman (through the Postman API) or Bruno (its folder). Default `never`, shown as **manual**: the user imports it |
| `publishProjectSecrets` | whoever adds or changes a value in `<workDir>/.env.local` for a product whose `secrets.source` is `1password` ([testing-knowledge.md](./testing-knowledge.md), "Sharing project secrets") | Update the product's 1Password item with `project_secrets.py push` (it still stops on a conflict). `ask` (default) shows the names and asks first; `never` only reminds that the item lacks them. Not part of the four options below: `configure-project` product-config.md step 7b asks it |
| `planGates` | `writing-test-cases`, `testing-api` ticket mode, `routing-qa-tickets` / `qa-tester`, `retesting-tickets` | Run the `test-plan-reviewer` gates (plan soundness, test data, environment, results review) at their points without asking. `ask` asks before each gate, `never` skips them. See `writing-test-cases` [references/tester-role-and-gates.md](../../writing-test-cases/references/tester-role-and-gates.md) |

Evidence recording keeps its own switch, `mode` in `evidence.json`.

## Choosing in the setup wizard

`configure-project` step 5b (and migration 015 for existing installs) asks one
question, "What should the agent do after a test without asking?", with four
options:

| Option | Writes |
| --- | --- |
| **ask** (suggested to start with) | nothing: every action asks the first time, and "Yes, always" / "No, never ask" save the answer for that one action |
| **auto**: "The agent does everything itself and only asks at the end whether to add what it learned to the testing knowledge and the domain knowledge" | `confirmTicketEnvironment`, `publishCollection`, `postJiraComment`, `fileBugs`, `attachEvidence` → `auto`; `updateProjectSkill`, `updateDomainKnowledge` → `ask` |
| **never**: the agent does the work (test, comment draft, bug drafts, collection) and keeps everything in the chat and on disk; it publishes, posts and files nothing and doesn't ask | all seven → `never` |
| **mix**: choose per action | asks about each action (`ask` / `auto` / `never`, one sentence each), in questions of up to four; `updateProjectSkill` and `updateDomainKnowledge` suggest `ask` |

Full `auto` for `updateProjectSkill` and `updateDomainKnowledge` too is set through **mix** or later with
"zmień ustawienia QA_Agent". End with one sentence: every action can be changed
later.

`updateLocalApp` is not part of these four options. When any product's
`api.client` is `postman` or `bruno`, ask it as its own question, "Jak
aktualizować kolekcję w Postmanie / Bruno po publikacji?" (in the user's
language), with two options:

| Option | Writes | Description |
| --- | --- | --- |
| **manual** (suggested to start with) | `never` | After a publish you import the collection yourself: in Postman Import with Replace, in Bruno open the collection folder. Nothing in your app changes without you |
| **auto** | `auto` | After a publish the agent replaces the collection and environments in your Postman workspace through the Postman API (or Bruno reloads them from the local folder), with the same names, so you never import. It stops and asks when something changed in your app after the check |

For Bruno, `auto` needs a local copy: with the target `1password` say so and
suggest `1password+local`. For Postman, it needs the Postman API key set up
(`postman.json`, migration 010); without it say auto will report "Postman not
connected" until the key is set.

`planGates` is not part of the four options either. Ask it as its own
question, "Czy przed testem i przed raportem agent ma uruchamiać niezależne
bramki kontrolne?" (in the user's language), with three options:

| Option | Writes | Description |
| --- | --- | --- |
| **auto** | `auto` | Before a test a separate read-only agent checks that the scenarios really test the acceptance criteria, that the test data is ready in every service and that the environment runs the version under test; before the report it checks results and bug candidates. Findings come to you as questions. Costs 2–4 extra agent runs per ticket |
| **ask** (suggested, also when nothing is set) | `ask` | The agent asks before each gate whether to run it, so you decide on the cost per ticket |
| **never** | `never` | No gates; the tester rules (follow the plan, ask before any deviation) still apply |

**`auto` never skips a safety stop.** These always ask, whatever the file says:
a newer published version than the run started from, a collection or
environment changed in the Postman app after the check (`updateLocalApp`), a
project secret changed both in 1Password and on this machine since the last sync, a
known issue that looks fixed (removing it and updating the domain line; `never` asks it too), or a
first upload that creates the product's secrets item (`publishProjectSecrets`), a
production environment in an upload, secret-scan findings for Confluence, a likely duplicate found by
`find-duplicates` before filing a bug, a required Jira field with no value, data
the testing knowledge (or the project skill) says must not be touched, and anything the user's message for
this run says to ask about. A run whose result
is in doubt (blocked, or the environment was unreachable) doesn't post or file
automatically either: it shows the drafts and asks.

## Asking, and remembering the answer

When an action is `ask`, ask with these four options (tappable when the session
can show options; in Polish when the user writes Polish):

1. **Yes** - this time only.
2. **Yes, always** - do it now, and save `auto`.
3. **No** - keep it as a draft this time.
4. **No, never ask** - save `never`; drafts are still shown.

Several actions due at the same moment (comment and bugs) go in one question
each, asked together, not one after another with work in between.

To save, run
`python3 -I ~/.claude/skills/configure-project/scripts/preferences.py set <action> <auto|never>`.
It saves for every product; add `--product <product>` only when the user says
"only for this project". Then tell the user in one line what changed and how to
undo it (the script prints the undo command). The user can also say at any time
"zmień ustawienia" / "change my QA_Agent preferences", or edit the file; `show`
lists everything.

A subagent (the test run of `testing-api`, `testing-apps`, `retesting-tickets`,
`qa-tester`) can't ask. It does the `auto` actions itself (publish, post, file,
attach) and returns what it did with links. Actions at `ask` or `never`, and any
`auto` action stopped by a safety stop, come back as drafts; the questions and
`preferences.py set` happen only in the main conversation, after it returns,
following the next section.

## Mobile devices: Wi-Fi or cable

`mobile.connection` says how `testing-apps` reaches a physical iOS/Android
device, in order of preference:

| Value | Meaning |
| --- | --- |
| `["wifi", "usb"]` | Wi-Fi first; the cable only when no device is ready over Wi-Fi |
| `["usb", "wifi"]` | Cable first; Wi-Fi only when no device is ready over the cable |
| `["wifi"]` / `["usb"]` | Only that one |
| not set | Any ready device, cable and Wi-Fi equal |

Read or set it with `preferences.py connection [<order>]`. `testing-apps`
applies it through `scripts/list_physical_devices.py --connect` (its `pick`
line); see its `references/adapters/mobile.md`, "Physical devices: cable or
Wi-Fi". Simulators and emulators don't use it.

## Team knowledge repo: pulling and publishing

`sharing` matters only for products linked to a team knowledge repo
(`sharedRepo` in their config, `sharing-qa-projects` skill). Read or set it
with `preferences.py sharing [--pull MODE] [--publish-when WHEN]`.

| Setting | Value | Meaning |
| --- | --- | --- |
| `sharing.pull` | `auto` (default) | At session start colleagues' knowledge is pulled into the workDir; you get one line. A file changed on both sides is never overwritten |
| | `ask` | Claude asks before pulling |
| | `notify` | Claude only says there is something new |
| | `manual` | Nothing at session start; you pull by asking |
| `sharing.publishWhen` | `task-end` (default) | At the end of a task that changed the knowledge (a ticket run, test cases, domain findings), Claude offers to publish it as a pull request ("Offering to publish the knowledge" below) |
| | `next-day` | At the first session of a day, Claude offers what wasn't published before |
| | `manual` | Only when you ask |

Publishing always asks first, whatever the setting; open pull requests from
colleagues are offered for review at session start unless `pull` is `manual`.

## After a test run: drafts in the chat, then post or file

This is the end of every ticket run, web, mobile or API (`qa-tester` via
`routing-qa-tickets` or invoked directly, and `testing-api` ticket mode):

1. **Show everything in the chat**, in this order, as text, never only as a file
   path: the summary (done / not done, and what the subagent already did by
   itself, with links), the scenario-results table, the Jira comment draft in a
   fenced block, and every bug draft in full (title, steps, expected, actual,
   and the paths of its screenshot and video). A report file such as
   `report.md`, `results.md` or an HTML report is at most a copy, saved only when
   `results.saveReportFiles` is `true`; never write one instead of showing it.
   A ticket's `qa-evidence/<TICKET>/test-cases.md` and `notes/` are always
   saved: they are the ticket's working files, not a report.
2. **`auto` actions first.** Everything at `auto` is done before any question:
   the subagent did it, or, when the run happened in this conversation, do it
   now (comment: the Atlassian tool for the ticket's site, see
   [connectors.md](./connectors.md); bugs: `creating-jira-tickets`; evidence:
   attached as connectors.md, "Attachments" says), then give the links.
3. **Then the `ask` questions, together.** Comment (`postJiraComment`), bugs
   (`fileBugs`, through `creating-jira-tickets`, which still asks for any
   required field it can't fill; no bugs found: skip), evidence
   (`attachEvidence`, when something was or will be posted or filed): one
   question each, asked together, as above. A `never` action asks nothing; its
   draft is above.
4. **Knowledge, always last.** If the run proposed lines for the testing
   knowledge, read `updateProjectSkill` and add them (to the topic files of
   `<workDir>/testing-knowledge/` named in each line, as
   [testing-knowledge.md](./testing-knowledge.md), "Writing to it after a
   run", says: the line with its source, the index date, a `log.md` line, a
   commit, never a push), ask (show the lines grouped by file), or leave them
   listed. A line that is really about how the product works goes to the
   domain findings instead; one holding a credential is rewritten as a
   `setup.md` entry by name. If
   it returned domain findings, read `updateDomainKnowledge` and handle them as
   `building-domain-knowledge`, "Collecting findings after a run", says. When
   both are `ask`, ask the two questions together. This comes after every other
   action and question, so the user answers it with the whole run in view.
5. **Offer to publish**, once the knowledge is written: "Offering to publish
   the knowledge" below. It doesn't depend on the Jira comment; a run without
   one gets the offer too.
6. Close with one line per action: what was done (with link), or "kept as draft".

## Offering to publish the knowledge

The last step of every task that wrote to a product's knowledge: a ticket run
(step 5 above), test cases (`writing-test-cases`), an answered question about
the product, domain findings or answers to open questions
(`building-domain-knowledge`), a first domain build, a testing-knowledge line
added on request. It comes after the files are written and committed, so the
check sees this task's changes.

1. Only for a product whose config has a `sharedRepo` and whose
   `sharing.publishWhen` (`preferences.py sharing`) is `task-end`, the
   default. `next-day` and `manual`: say nothing here.
2. Run
   `python3 -I ~/.claude/skills/sharing-qa-projects/scripts/knowledge_sync.py status --workdir <workDir>`.
   Nothing under "goes out with publish": say nothing.
3. Otherwise offer to publish those files as a pull request
   (`sharing-qa-projects`, "Publishing"). Nothing goes out without a yes;
   a no is recorded there (`knowledge_sync.py offered`), so the next-day
   reminder doesn't repeat it today.

## Claude Code permissions

`auto` in this file decides what QA_Agent does without asking. Claude Code
still shows its own permission prompt for a tool it hasn't been allowed to use,
so an `auto` action can still stop for one. `claudePermissions` lists which
groups of tools to allow, so those prompts stop too:

| Group | Allows |
| --- | --- |
| `1password-read` | `op.sh` (the testing-api wrapper) and `op` with `vault list`, `account list`, `item list`, `item get`, `read` |
| `1password-write` | the same for `item create`, `item edit` (never `item delete`) |
| `jira-read` / `jira-write` | read / comment, create, update tools of each Atlassian server in `atlassian-connectors.json` |
| `confluence-read` / `confluence-write` | read / create, update, upload tools of the same servers |

### Asking about permissions

Users mix these prompts up with QA_Agent's own questions, and a question that
names group ids (`jira-read`) or packs the suggestion into it gets cut off and
means nothing. Ask it like this, in the user's language:

- The question says, in plain words, that this is about Claude Code's own
  "allow this tool?" prompt, separate from the previous question, and asks
  which tools may skip it. About this length (Polish): "Claude Code sam pyta
  „pozwolić?” przy pierwszym użyciu narzędzia, niezależnie od pytań QA_Agent.
  Z których narzędzi może korzystać bez tego pytania?" No suggestion, no
  parentheses in the question: the recommendation goes in the option labels.
- Multi-select, four options, labels in plain words (no group ids), each
  description one sentence on what Claude can then do without the prompt:
  1. "Odczyt 1Password (zalecane)": look up items and read values, for
     example the collection or an environment; nothing is changed.
  2. "Odczyt Jiry (zalecane)": read tickets, comments and links on the Jira
     sites from `atlassian-connectors.json`; nothing is changed.
  3. "Odczyt Confluence (zalecane)": read pages on the same sites.
  4. "Zapis w 1Password, Jirze i Confluence", marked "(zalecane)" only when
     one of publishCollection, postJiraComment, fileBugs is `auto`: create
     and edit (publish the collection, post comments, file bugs, create
     pages), never delete. Its description adds: pick it only for actions set
     to `auto`; with `ask`, QA_Agent asks before every write anyway.
- Map the picks to `claudePermissions`: 1 `1password-read`, 2 `jira-read`,
  3 `confluence-read`, 4 the three write groups.
- After the answer, say in one line what was allowed and that removing the
  rule from `permissions.allow` in `~/.claude/settings.json` brings the prompt
  back. It doesn't stop 1Password's Touch ID; that's a separate step.

`preferences.py permissions` shows which allow rules are missing from
`~/.claude/settings.json`; `preferences.py permissions --apply` adds them (it
never removes any) and keeps `settings.json.bak`. Adding permissions is the
user's decision: run `--apply` only when they asked for it or agreed, and if
Claude Code blocks the command, give them the command to run themselves
(`! python3 -I ...` in the prompt). Removing a rule from `permissions.allow`
takes it back.

1Password's own approval (Touch ID in the 1Password app) is separate from both:
it comes from the 1Password app, not from Claude Code, so no rule here stops it.
A service-account token in the Keychain does; see `testing-api`'s
`references/onepassword-publish.md`, "Signing in".
