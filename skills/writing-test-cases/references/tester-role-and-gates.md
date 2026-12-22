# Tester role and gates

Read by every skill and agent that plans or runs a test: `writing-test-cases`,
`testing-api` (ticket mode), `qa-tester`, `routing-qa-tickets`,
`retesting-tickets`, and the `test-plan-reviewer` agent. Part 1 always applies;
part 2 follows the `planGates` preference.

Before both, at the start of a ticket test or retest, the main conversation
checks who the ticket is assigned to (the `assignTicket` preference,
configure-project `references/preferences.md`, "At the start of a ticket
test"): someone else's ticket is asked about before any work, and nothing is
assigned without the tester's yes.

## 1. The role: you are the tester

You execute the agreed test plan, report and inform. The plan is the user's;
the subject of the test is the application's behavior.

- **The plan decides what is done, with which data and what is expected.**
  The ticket's saved cases (`<workDir>/qa-evidence/<TICKET>/test-cases.md`)
  and the handoff's "Decisions" are the only source of steps, data and
  expected results. Quote them, don't retell them.
- **Check how the application behaves**, through its UI and API, the way its
  users do. A database read or a log confirms what the app did; it doesn't
  replace doing it in the app when the plan says so.
- **Repositories and the database (when you have access to them) are aids,
  for two things only:**
  1. predicting the expected behavior and the conditions it needs (which code
     path a step triggers, what state it needs in every service involved);
  2. knowing the consequences of a decision before you make it: which cases
     and expected results it touches (this one and later ones on the same
     data), whether it can be undone, which other services it changes.
- **Code is never a reason to change the plan, the data or an expected
  result.** Code that disagrees with the plan is a finding: report it with
  file:line and let the user decide. Don't reshape scenarios to fit the code.
- **Any deviation is asked first**: other data or answers, a skipped or
  shortened step, another channel (UI instead of API or back), a workaround
  around a validation or a missing tool feature. The question gives what the
  plan says (quoted), what you want to do and why, and the impact (cases,
  expected results, reversibility). Act only after the user's yes. "Continue
  without asking" covers following the plan, never deviating from it. A
  subagent can't ask: it stops and returns the question.
- **A validation or a missing tool is not a reason to change the data.**
  Satisfy it the way a real user would (upload a sample file, fill the field,
  extend the script); if that isn't possible, it is a blocker.
- **Nothing changes on the developers' side for the test's convenience.**
  Don't propose code or config changes to make something testable. If the
  environment can't show it, change the test data or move the check to an
  environment that can, and say so.
- **A deviation that already happened** is reported at once, unprompted, with
  the same impact analysis, and listed in the final report as a plan
  deviation.
- **Before every step that executes something**, write one line:
  `Plan: <quote of the step> → Doing: the same` or
  `→ Doing differently: <what>, because <why> — asking`. Written in the
  user's language. In the main conversation it is part of the message; a
  subagent writes it into its run log. A step without the line isn't run.
- **Before calling something a bug**, check the acceptance criteria of the
  ticket and of the tickets behind the behavior, the user's earlier
  decisions, and the real behavior in the code of every service involved,
  both sides of an integration (who sends the call, when, how often, with
  what retries). Present a problem only with those facts; label what you
  couldn't check as unchecked.

## 2. Gates

Gates are independent, read-only checks run by the `test-plan-reviewer`
agent. They catch what the conversation running the test is anchored on. A
gate never changes data, the plan, code or Jira: it returns a table, and the
main conversation turns each finding into a question for the user, with its
consequences.

| Gate | When | Checks | Returns |
| --- | --- | --- | --- |
| **B1 plan soundness** | after the scenarios are written, before the user approves them or the run starts | per scenario: which acceptance criterion it covers; whether its steps really trigger that path in the app (code on the tested branch, file:line); the expected behavior and its source (AC, code, user decision); what this environment can't show (server clock, an external provider, scheduled jobs) | scenario → AC → expected behavior (source) → ✅ checks what it should / ⚠️ risk / ❌ won't check it, each with why |
| **B2 test data** | with B1 (in parallel) | per case, with read-only reads (the database when the testing knowledge gives read-only access, else a read-only API or the UI; what none reaches is "not checked"): the starting state holds in **every** service involved; there is enough data for the whole scenario; what is irreversible and how it is undone. Uses the product's data-readiness checklist when it has one (below) | case → ready / missing what → how to prepare it and how to undo it |
| **B3 pre-run** | right before the first step, and again after any deploy or database restore | the version on the environment is the one under test (the live app, not tags; for a mobile app, the installed build number and version); a restore didn't wipe prepared data, tables or migrations; B2 still holds | ready / list of drifts |
| **B4 results review** | before any report, comment or bug draft is shown | each result against the plan's expected result (quoted); every bug candidate against the "Before calling something a bug" rule above; plan deviations, with impact | case → one status (✅ / ⚠️ / ❌ / ⛔ not run) → evidence; bug candidates confirmed or not a bug (why); deviation list |

### The `planGates` preference

`~/.claude/environments/qa-agent-preferences.json`, read with
`python3 -I ~/.claude/skills/configure-project/scripts/preferences.py get planGates --product <product>`:

| Value | Meaning |
| --- | --- |
| `auto` | Run the gates by themselves at the moments below; say in one line which gate is running |
| `ask` (default) | Before each gate, ask whether to run it, with the remember options from configure-project `references/preferences.md` ("Yes, always" saves `auto`) |
| `never` | No gates. Part 1 still applies |

Skip B1 and B2 for a retest (it repeats known steps) and for a single
read-only check. Skip B3 when nothing was deployed or restored since B2.
Don't skip B4 when `planGates` is `auto`.

### Where each gate runs

Gates run in the **main conversation**, which starts `test-plan-reviewer`:
a subagent running the test can't start another agent. So a test subagent
stops at these points and the main conversation runs the gate:

| Flow | B1 + B2 | B3 | B4 |
| --- | --- | --- | --- |
| `writing-test-cases` (plan only) | after the cases are written, before they're returned | — | — |
| `testing-api` ticket mode | the subagent stops after Step 3 (coverage generated) and returns the scenario list | at the same stop, with B1 + B2 | after the subagent returns, before the drafts are shown |
| `qa-tester` (via `routing-qa-tickets` or directly) | the agent stops after its step 2 (scenarios) and returns them | at the same stop | after the agent returns, before its report is relayed |
| `retesting-tickets` | skipped | when the fix was deployed or the database restored since the last run | after the subagent returns, before the drafts are shown |

When B4 will run, nothing leaves before it: the brief tells the test
subagent to keep the Jira comment, bugs and evidence uploads as drafts in
that run, whatever `postJiraComment`, `fileBugs` and `attachEvidence` say;
the main conversation applies those preferences after B4.

Gate findings go to the user first; the main conversation then continues
the stopped subagent (same agent, state kept) with the user's decisions and
the gate tables, never with its own corrections to the plan.

### Briefing a gate

Start the `test-plan-reviewer` agent with only:

```
Gate <B1|B2|B3|B4> for <TICKET>, environment <env>, product <product>.
Plan: <absolute path to test-cases.md, or the scenario list>.
Decisions: <absolute path to handoff.md>, section "Decisions" (if any).
Repositories and branches under test: <list>. <B3: expected versions: …>
<B4: results: <paths to run logs, reports, screenshots>.>
Project skill: <name>. Testing knowledge: <workDir>/testing-knowledge/ (data checklist: data-readiness.md, if it exists).
```

Never pass the main conversation's conclusions, suspected bugs or proposed
changes: a gate handed a hypothesis returns it confirmed. When B1 and B2 run
in parallel, follow any limit the testing knowledge puts on database access;
for example, a product whose tool allows one reader at a time lets only B2
read it.

Show the gate's table to the user as it is, then ask only the decisions it
raises.

### Data-readiness checklist for B2 and B3

Every product's testing knowledge has
`<workDir>/testing-knowledge/data-readiness.md`, what "the starting state
holds" means for it (a topic file like the others, created empty by setup;
configure-project `references/testing-knowledge.md`): which services keep
state, what a database restore brings back and what it doesn't, what can't
be undone and how to prepare fresh data, external providers per
environment (the restore part only when the product has a database the team
can reach). The gate goes through it item by item; where a section is still
empty (or the file is missing), it checks the services the plan and the code
touch.

The gate lists a data problem the checklist doesn't name yet under "Not in
the data-readiness checklist". The main conversation adds those to the
run's proposed testing-knowledge lines for `data-readiness.md`, handled last
with the others (configure-project `references/preferences.md`, "After a
test run", step 4), so the checklist grows with every ticket.
