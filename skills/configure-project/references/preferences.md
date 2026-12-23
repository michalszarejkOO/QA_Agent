# Preferences: what runs by itself, what asks, what never happens

Every skill and the `qa-tester` agent read one file before an action that leaves
the machine or changes something shared (a Jira comment, a bug, a 1Password or
Confluence upload) or that stops the run for a question (which environment). The
user decides once, per action, and isn't asked again:

`~/.claude/environments/qa-agent-preferences.json` (or under `$CLAUDE_CONFIG_DIR`),
one file for this machine. Shape:
[`qa-agent-preferences.example.json`](../../../environments.example/qa-agent-preferences.example.json).
No file means every action is at its default, `ask` (`assignTicket`: `link`,
`remindPoTeamQuestions`: `weekly`),
which is how QA_Agent behaved before the file existed.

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
| `askDomainQuestions` | `building-domain-knowledge/scripts/questions_hook.py` (SessionStart hook, at most once a day) | Start asking the domain knowledge's open questions for the testers at the first reply: the user's own first (`Ask: user` with their name or none), then those asked of another tester, which they may know. `ask` (default) offers it in one line, `never` stays silent until the user asks ("zadaj mi pytania domenowe"). Not part of the four options below: `configure-project` step 5b asks it separately |
| `remindPoTeamQuestions` | the same hook, per product | Its own values, not `ask` / `auto` / `never`: `weekly` (default) on the first session 7 or more days after the last one, `daily` at most once a day, `never` only on request. It says how many open domain questions wait for the PO and for the team (and the oldest one's date from `log.md`) and offers the list for refinement (`domain.py questions --for po` / `--for team`). Questions parked with `- Waits for: ABC-123` are checked with the reminder of their own kind (the user's with `askDomainQuestions`, the PO's and team's with this one): Claude reads those tickets' status read-only and says which question can be revisited. Not part of the four options below: `configure-project` step 5b asks it |
| `updateLocalApp` | `testing-api` (publishing.md step 8) | After a publish, replace the collection and environments in this machine's Postman (through the Postman API) or Bruno (its folder). Default `never`, shown as **manual**: the user imports it |
| `publishProjectSecrets` | whoever adds or changes a value in `<workDir>/.env.project.<product>` for a product whose `secrets.source` is `1password` ([testing-knowledge.md](./testing-knowledge.md), "Sharing project secrets") | Update the product's 1Password item with `project_secrets.py push` (it still stops on a conflict). `ask` (default) shows the names and asks first; `never` only reminds that the item lacks them. Not part of the four options below: `configure-project` product-config.md step 7b asks it |
| `planGates` | `writing-test-cases`, `testing-api` ticket mode, `routing-qa-tickets` / `qa-tester`, `retesting-tickets` | Run the `test-plan-reviewer` gates (plan soundness, test data, environment, results review) at their points without asking. `ask` asks before each gate, `never` skips them. See `writing-test-cases` [references/tester-role-and-gates.md](../../writing-test-cases/references/tester-role-and-gates.md) |
| `assignTicket` | the same flows, at the start of a ticket test ("At the start of a ticket test" below) | Its own values, not `ask` / `auto` / `never`: `link` (default) gives the ticket link so the tester assigns themselves, `connector` and `api` assign it after the tester's yes, `never` skips the check. Not part of the four options below: `configure-project` step 5b asks it |

Evidence recording keeps its own switch, `mode` in `evidence.json`.

## Choosing in the setup wizard

`configure-project` step 5b (and migration 015 for existing installs) asks one
question, "What should the agent do after a test without asking?", with four
options:

| Option | Writes |
| --- | --- |
| **ask** (suggested to start with) | all seven → `ask` (the same as the default, but written, so migrations `015-preferences` and `035-preferences-main-question` see the choice and don't ask again); every action asks, and "Yes, always" / "No, never ask" save the answer for that one action |
| **auto**: "The agent does everything itself and only asks at the end whether to add what it learned to the testing knowledge and the domain knowledge" | `confirmTicketEnvironment`, `publishCollection`, `postJiraComment`, `fileBugs`, `attachEvidence` → `auto`; `updateProjectSkill`, `updateDomainKnowledge` → `ask`. Say it in the option: comments, bugs and attachments are written to Jira through the Atlassian connector (MCP), so they appear under your name and some Jira sites add a "Claude with <your name>" author label; pick it only when your team agreed that writes through MCP are allowed (the same warning as `assignTicket` **connector**) |
| **never**: the agent does the work (test, comment draft, bug drafts, collection) and keeps everything in the chat and on disk; it publishes, posts and files nothing and doesn't ask | all seven → `never` |
| **mix**: choose per action | asks about each action (`ask` / `auto` / `never`, one sentence each), in questions of up to four; `updateProjectSkill` and `updateDomainKnowledge` suggest `ask`. The sentence for `auto` of `postJiraComment`, `fileBugs` and `attachEvidence` carries the same connector note as **auto** |

Full `auto` for `updateProjectSkill` and `updateDomainKnowledge` too is set through **mix** or later with
"zmień ustawienia QA_Agent". End with one sentence: every action can be changed
later.

`updateLocalApp` is not part of these four options. When any product's
`api.client` is `postman` or `bruno`, ask it as its own question, "How
should the collection reach Postman / Bruno after a publish?" (in the user's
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
question, "Should the agent run independent check gates before a test and
before the report?" (in the user's language), with three options:

| Option | Writes | Description |
| --- | --- | --- |
| **auto** | `auto` | Before a test a separate read-only agent checks that the scenarios really test the acceptance criteria, that the test data is ready in every service and that the environment runs the version under test; before the report it checks results and bug candidates. Findings come to you as questions. Costs 2–4 extra agent runs per ticket |
| **ask** (suggested, also when nothing is set) | `ask` | The agent asks before each gate whether to run it, so you decide on the cost per ticket |
| **never** | `never` | No gates; the tester rules (follow the plan, ask before any deviation) still apply |

`assignTicket` is not part of the four options either. Ask it as its own
question, "How should a ticket be assigned to you at the start of a test?" (in the
user's language), with four options:

| Option | Writes | Description |
| --- | --- | --- |
| **link** (suggested, also when nothing is set) | `link` | Jira isn't changed: when the ticket isn't yours, the agent gives its link and asks you to assign yourself |
| **connector** | `connector` | The agent asks "Assign ABC-123 to you?" and on a yes assigns it through the Atlassian connector (MCP). Some Jira sites show such a change with a "Claude with <your name>" author label: pick it only when your team agreed that writes through MCP are allowed |
| **api** | `api` | The agent asks the same and on a yes assigns it through the Jira REST API with your own API token, so the history shows only you. Needs the token once (below) |
| **never** | `never` | No check of who the ticket is assigned to |

On **api**, set up the token right away for each Jira site the user tests
on (the sites in `atlassian-connectors.json`): `scripts/jira_assign.py names
--site <site>` prints the two names, `JIRA_<SITE>_EMAIL` and
`JIRA_<SITE>_API_TOKEN` (`acme.atlassian.net` gives `JIRA_ACME_EMAIL` and
`JIRA_ACME_API_TOKEN`); the user creates the token at
https://id.atlassian.com/manage-profile/security/api-tokens; the agent writes
both names with `scripts/env_secrets.py add-names NAME... --user --confirmed` and opens
`~/.claude/environments/.env.local` (never in a repo) at the first with the
`edit` command it prints, the user types both values and says when done
([testing-knowledge.md](./testing-knowledge.md), "Filling in missing
secrets"); then
`scripts/jira_assign.py whoami --site <site>` shows whose token it is. Skipped
now: the first assignment says what is missing and uses **link** meanwhile.

The answer is saved for every product; a different way for one product
("only for this project") is saved with `--product <product>`.

`remindPoTeamQuestions` is not part of the four options either. Ask it right
after `askDomainQuestions`, as its own question, "How often should I remind
you of the questions for the PO and the team?" (in the user's language), with one line on why:
questions only the PO or the team can answer otherwise wait until someone
asks for them; a regular list keeps them on the refinement agenda.

| Option | Writes | Description |
| --- | --- | --- |
| **weekly** (suggested, also when nothing is set) | `weekly` | Once a week, at the first session, Claude says how many questions wait for the PO and for the team and offers to prepare the list for refinement |
| **daily** | `daily` | The same, at most once a day |
| **never** | `never` | No reminder; the list comes when you ask ("pytania do PO") or when refinement questions are prepared |

Save it with `scripts/preferences.py set remindPoTeamQuestions
<weekly|daily|never>`.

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
with `preferences.py sharing [--pull MODE] [--publish-when WHEN]
[--pull-before-task MODE] [--batch-remind-every N]
[--update-open-request MODE]`. Without options it prints the five values, each marked `(saved)` (the file holds it) or
`(default)` (not in the file yet, so the default applies); `preferences.py
show` marks them the same way.

| Setting | Value | Meaning |
| --- | --- | --- |
| `sharing.pull` | `auto` (default) | At session start colleagues' knowledge is pulled into the workDir; you get one line. A file changed on both sides is never overwritten |
| | `ask` | Claude asks before pulling |
| | `notify` | Claude only says there is something new |
| | `manual` | Nothing at session start; you pull by asking |
| `sharing.publishWhen` | `task-end` (default) | At the end of a task that changed the knowledge (a ticket run, test cases, domain findings), Claude offers to publish it as a pull request: send now, add to the batch and send later, or don't send ("Offering to publish the knowledge" below) |
| | `batch` | No question after a task: it is added to the knowledge batch and Claude says so in one line; the batch goes out as one pull request on your yes, when the count reminder or the next-day reminder asks, or when you say "wyślij paczkę wiedzy" |
| | `next-day` | At the first session of a day, Claude offers what wasn't published before |
| | `manual` | Only when you ask |
| `sharing.pullBeforeTask` | `always` (default) | Before a task reads a ticket (a ticket test, a retest, test cases, refinement questions, the domain notes), Claude pulls what the team changed for that product since your last pull and says it in one line; silent when nothing is new (`sharing-qa-projects`, "Before a task") |
| | `ask` | Claude asks before pulling |
| | `never` | Only the session-start pull (`sharing.pull`) |
| `sharing.batchRemindEvery` | `3` (default) | After 3 tasks added to the knowledge batch since the last reminder, Claude asks "Send the knowledge batch (3 tasks) as a pull request now?"; a "later" starts the count again. Any whole number up to 100 works the same |
| | `0` | Never by count; only the reminder at the first session of the next day, which comes with any value when the batch holds a task from an earlier day |
| `sharing.updateOpenRequest` | `add` (default) | While your own knowledge pull request for the product is still open (typically fixes after a colleague's review), a publish adds one more commit to it instead of opening a new one, and Claude tells you it sent the fixes to pull request #N with its link. Never force-pushed: when someone else pushed to that branch, Claude stops and offers a new request |
| | `ask` | Claude asks each time: add to the open pull request, or open a new one |
| | `new` | Always a new pull request |

Publishing always asks first, whatever the setting; open pull requests from
colleagues are offered for review at session start unless `pull` is `manual`.

## At the start of a ticket test: who the ticket is assigned to

The first step of every ticket test or retest, before any other work:
`writing-test-cases` for a ticket, `testing-api` ticket mode,
`routing-qa-tickets` (before it starts `qa-tester` or `testing-api`; they skip
it when it was done), `qa-tester` started directly, and `retesting-tickets`
(each ticket of the run). It runs in the main conversation, since a subagent
can't ask: where the full read happens in a subagent, read only the issue here
(`getJiraIssue`, default view, through the connector `reading-jira-tickets`,
"Which connector", picks). Once per ticket in a conversation.

1. **Read `assignTicket`** (`preferences.py get assignTicket --product
   <product>`). `never`: skip this section.
2. **Read the assignee and the current user.** The assignee is in the issue
   (`fields.assignee`: `accountId` and `displayName`; empty when nobody has
   it). The current user is `atlassianUserInfo` of the same connector (its
   account id). Same account: nothing to say, carry on.
3. **Assigned to someone else:** say so before any work, with the name, and
   ask (tappable options, in the user's language):
   - **Work on it anyway**: the assignee stays, Jira isn't changed;
   - **Take it over**: after agreeing it with that person; continue with
     step 4;
   - **Stop**: no work on the ticket.
4. **Not assigned to you** (nobody has it, or "Take it over"), per
   `assignTicket`:

   | Value | What happens |
   | --- | --- |
   | `link` | Nothing is written to Jira. Give the ticket link on its own line and ask the tester to assign themselves ("przypisz się" in Polish), then carry on |
   | `connector` | Ask "Assign ABC-123 to you?" (Yes / No). On a yes, assign it through the Atlassian connector: `editJiraIssue` with `fields: {"assignee": {"accountId": "<current user>"}}`, or the assign operation `discover` returns for "assign a Jira issue to a user" (connectors.md, "Atlassian tool names"). Say it's done, with the link |
   | `api` | Ask the same. On a yes, run `python3 -I ~/.claude/skills/configure-project/scripts/jira_assign.py assign ABC-123 --site <site>` (the site of the ticket's connector). It assigns the ticket to the token's owner through the Jira REST API, so the history shows only the tester. Exit 3 (a secret is missing): show its message, offer to set the token up ("Choosing in the setup wizard", on **api**) and give the link as `link` does meanwhile. Exit 1: show its message and give the link |

   A No leaves Jira as it is; give the link and carry on.
5. **Never write without that yes.** This step only assigns: it never
   transitions the ticket or comments on it. `link` and `never` never write
   to Jira. A comment still waits for the end of the run and
   `postJiraComment` ("After a test run" below).

For several tickets (a retest of a few), check them all first and ask in one
message.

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
   attached as `creating-jira-tickets`
   [references/jira-attachments.md](../../creating-jira-tickets/references/jira-attachments.md)
   says), then give the links.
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
   `sharing.publishWhen` (`preferences.py sharing`) is `task-end` (the
   default) or `batch`. `next-day` and `manual`: say nothing here.
2. Run
   `python3 -I ~/.claude/skills/sharing-qa-projects/scripts/knowledge_sync.py status --workdir <workDir>`.
   Nothing under "goes out with publish": say nothing.
3. **`task-end`:** ask (tappable options, in the user's language), naming
   the files:
   - **Send now as a pull request**: `sharing-qa-projects`, "Publishing"
     (dry run, the check, then the push). With a batch waiting, its tasks
     go in the same pull request. While your own knowledge pull request is
     still open, the dry run says the changes go to it as one more commit
     (`sharing.updateOpenRequest` add): name it "Send to your open pull
     request #N".
   - **Add to the batch, send later**: nothing leaves the machine;
     `knowledge_sync.py batch add --workdir <workDir> --task ABC-123`
     (the ticket key, or a short label for a task without one) and say its
     line, e.g. "Knowledge batch for acme: 2 tasks (ABC-101, ABC-123), sent
     on your yes". For testing several tickets and sharing once.
   - **Don't send**: nothing to run; the files stay unpublished and are
     offered again after the next task that changes the knowledge.
4. **`batch`:** no question. Run the same `batch add` and say its line.
5. **The count reminder** (both 3 and 4): when `batch add` ends with exit 3
   and an `ask:` line, ask "Send the knowledge batch (N tasks) as a pull
   request now?" (**Send** / Later). Send: "Publishing"; later:
   `knowledge_sync.py batch later --workdir <workDir>`, and the question
   comes again after the next `sharing.batchRemindEvery` tasks (or at the
   first session of the next day). Details: `sharing-qa-projects`, "The
   knowledge batch".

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
