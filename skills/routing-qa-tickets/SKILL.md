---
name: routing-qa-tickets
description: Classifies a bare Jira ticket and/or PR link as a backend or frontend change — and, if frontend, as web or mobile — before any testing begins, then dispatches to the testing-api skill (backend) or the qa-tester agent (frontend, with the resolved web URL or mobile device target). Use when asked to test, QA, or verify a ticket/PR that doesn't already say which kind of change it is or already come with a target — a bare ticket key/link with a generic ask to test it, with no mention of API/backend/endpoint and no web URL or device/bundle id supplied.
when_to_use: "Trigger on: 'test MWA-123', 'QA this PR', a bare Jira ticket key/URL or PR link with a generic ask to test/verify/check it, before it's known whether the change is frontend or backend. Do NOT trigger when the request already says backend/API/an endpoint (goes straight to testing-api) or already supplies a web URL or a mobile device/bundle id (goes straight to qa-tester) — those are already unambiguous and routing them through here just adds a step. Also not for a retest of a fixed bug or a ticket sent back to QA (retesting-tickets)."
---

# Routing QA tickets

The first step for an untyped ticket or PR: decide backend vs. frontend, and for
frontend, web vs. mobile, using the cheapest signals available — before spending any
effort on the deeper context-gathering `qa-tester` or `testing-api` each do on their
own. This skill never tests anything itself; it classifies, resolves a concrete
target where one is needed, and hands off entirely to whichever existing skill/agent
owns that kind of testing. It doesn't duplicate their procedures, doesn't edit code,
and doesn't publish anywhere.

## Applicability and exclusions

- Skip this skill entirely when the request is already unambiguous — names the API,
  an endpoint, or "backend" (→ invoke `testing-api` directly), or already supplies a
  web URL or a mobile device/bundle id (→ invoke `qa-tester` directly).
- Classification only. Once a target is decided, `testing-api`'s and `qa-tester`'s own
  procedures (ticket/PR fetching, environment-config resolution, scenario writing,
  reporting) run unchanged — this skill does not re-fetch or re-derive anything they
  already own.
- Never guesses when the signals disagree or are absent — see steps 5 and 6.
- A retest (a fixed bug, a ticket sent back to QA, "sprawdź czy poprawione")
  goes to the `retesting-tickets` skill, which picks API or UI per ticket
  itself.

## Classification signals

| Direction | Signals |
| --- | --- |
| Backend | Ticket labels/components/summary mention "[BE]", "Backend", "API"; PR/branch diff touches only backend-shaped paths (`api/`, `server/`, `controllers/`, `services/`, `repositories/`, migrations, an API collection folder) and no recognizable UI file; the matched product's environment config (see step 0) has an `api` block and no `surfaces` block at all. |
| Frontend — web | Ticket labels mention "Web"/"UI"/"Frontend" with no mobile qualifier; diff touches web UI paths/extensions (`.tsx`, `.jsx`, `.vue`, `.css`/`.scss`, `pages/`, `components/`, `views/`) under a repo that appears as a `surfaces.*.repo` with an `appUrl` in the matched environment config. |
| Frontend — mobile | Ticket labels mention "Mobile"/"iOS"/"Android"; diff touches `ios/`, `android/`, native mobile file types (`.swift`, `.kt`, `.java`, `.m`), or a React Native/Expo-shaped repo (`package.json` naming `react-native`/`expo`, a `Podfile`, `build.gradle`). |

A repo whose environment config carries only one of `api` / `surfaces` settles backend
vs. frontend by itself, regardless of ticket wording — check that before reading any
diff.

## Procedure

0. **Resolve the product config.** Match the ticket key's prefix (or the repo, if a PR
   is given instead) against `~/.claude/environments/*.json`, the same way `qa-tester`
   and `testing-api` do. Note which blocks it has (`api`, `surfaces`, both) — this
   alone can already answer backend-vs-frontend for a single-surface product.
1. **Gather minimal signals** — cheap, not the full context-gathering step: the
   ticket's labels/components/summary (`getJiraIssue` with the default view,
   through the connector `reading-jira-tickets`, "Which connector", picks; the
   full read happens in `testing-api` or `qa-tester`), and the PR's changed-file list only (e.g. `gh
   pr diff <n> --name-only`, or `git diff --name-only <base>...<branch>` if resolving
   the branch directly) — not the full diff body.
   Then check who the ticket is assigned to, from the same `getJiraIssue`
   answer, as
   `~/.claude/skills/configure-project/references/preferences.md`, "At the start of a ticket test" says
   (`assignTicket`), before classifying; `testing-api` and `qa-tester` don't repeat it.
   When the config has `sharedRepo`, bring the team's news here too, once:
   `sharing-qa-projects`, "Before a task" (with `ask` the question comes now,
   before any test). Pass its `Team knowledge:` line on to `testing-api` or
   in the `qa-tester` brief, so neither runs it again.
2. **Classify backend vs. frontend** against the table above.
   - Touches paths from *only one* direction, or the config settles it alone (step 0)
     → that direction. Continue to step 3 or 4.
   - Touches recognizable paths from *both* directions → mixed, go to step 5.
   - No labels, no component, and an empty or unreachable file list → no signal, go to
     step 6.
3. **Backend → invoke the `testing-api` skill** with the ticket (its own ticket mode
   takes over from here: reading the PR/branch, resolving the collection, generating
   coverage, reporting). Stop here.
4. **Frontend → classify web vs. mobile** against the table above, then resolve a
   concrete target and invoke the `qa-tester` agent with the ticket, the PR, and that
   target:
   - **Web** → the matched product's `surfaces.<name>.appUrl`. If more than one
     surface exists (e.g. `app` and `backoffice`), disambiguate using which surface's
     `repo` the touched paths actually belong to, or that config's own `notes` field
     when the paths alone don't decide it.
   - **Mobile** → nothing in the environment config shape resolves this today (see
     `environments.example/`), so ask the user for the device name/bundle id if the
     original request didn't already supply one — never invent or guess a target.
     For a physical phone, also check the connection order
     (`python3 -I ~/.claude/skills/configure-project/scripts/preferences.py connection`);
     if none is saved, ask Wi-Fi or cable first and save it, since `qa-tester`
     can't ask (testing-apps mobile adapter, "Physical devices: cable or Wi-Fi").

   Before invoking, resolve evidence recording from
   `~/.claude/environments/evidence.json`, because `qa-tester` runs as a subagent
   and can't ask the user itself:
   - No file, or no `dir` → ask the user which folder to save run videos and bug
     screenshots to, write it to `evidence.json` (`mode: "auto"` unless they say
     otherwise), then continue.
   - `mode: "ask"` → ask the user which evidence to save for this run, with
     two options: videos and screenshots (default), or screenshots only. Pass
     the answer in the brief as its line from "Recorded evidence" in
     `~/.claude/skills/testing-apps/references/execution.md` ("evidence: record
     and save" or "evidence: screenshots only").
   - `mode: "auto"` or missing → nothing to ask; `qa-tester` records by default.

   Read `planGates` (`preferences.py get planGates --product <product>`) and
   put it in the brief. When it isn't `never`, `qa-tester` stops after writing
   its scenarios: run gates B1–B3 then
   (`~/.claude/skills/writing-test-cases/references/tester-role-and-gates.md`,
   "Where each gate runs"), show their tables, ask the decisions they raise,
   save the agreed cases, and continue the same `qa-tester` with the decisions
   and the gate tables. The brief also says to keep the comment and bug
   drafts as drafts in this run, so gate B4 reviews them first.

   `qa-tester` runs on Sonnet. If the user asks for Opus for this ticket ("puść
   na Opusie", "run it on Opus"), pass model `opus` in the Agent call; that
   applies to this run only.

   Stop here once `qa-tester` is invoked.
5. **Mixed signals** (both backend- and frontend-shaped paths touched) → don't pick
   one silently. Report the split plainly — which touched paths/areas read as backend,
   which as frontend — and ask whether to run `testing-api`, `qa-tester`, or both.
6. **No usable signal** → say so plainly and ask the user to state backend/frontend
   and, if frontend, web/mobile, rather than defaulting to either.

## Keeping the user informed

Before each step that takes a while or does something the user should know about
(fetching the ticket or PR, asking about evidence, starting `qa-tester` or
`testing-api`), write one short line saying what you're about to do and why.
Before invoking `qa-tester`, also say what it will do: target, ticket, and
whether it will record evidence and where. `qa-tester` runs as a subagent and
the user sees nothing until it returns. When it returns and `planGates` isn't
`never`, first run gate B4 (results review) on its report and evidence; show
B4's table with the report and let it correct statuses and bug candidates
only through the user's decisions. Then relay its **Summary**
(done, and not done/skipped with reasons) and its scenario-results table as-is,
then the rest of the report, with the **Jira-ready comment** and every **bug
report draft** printed in full in the chat (never only a file path). Save its
cases, test data and results to `<workDir>/qa-evidence/<TICKET>/test-cases.md` as
`~/.claude/skills/writing-test-cases/references/saved-file.md` says (update the
file if it exists, the run goes on top under "Runs") and give the file's path.
Do the same when you send `qa-tester` back to finish cases: the file then
holds every case with its latest result. Then finish as the `configure-project`
skill's [references/preferences.md](../configure-project/references/preferences.md),
"After a test run", describes: actions set to `auto` were already done by the
subagent (relay what it posted or filed, with links); ask about the `ask` ones
(with "always"/"never" options that are saved); show the `never` ones as drafts;
ask about the testing-knowledge lines last. If the report has no comment draft or no
bug drafts where bugs were found, write them yourself from its scenario results
before asking. When the comment is posted or a bug filed, put its screenshots
and videos on Jira as
`~/.claude/skills/creating-jira-tickets/references/jira-attachments.md` says:
through Atlassian's own server, from the run folder, never through
`mcp-atlassian` and never via a copy in another folder.

## Output

State the classification reached and the concrete signal(s) it rests on (a labeled
component, specific touched paths, which config block existed) before handing off —
the decision should be auditable, not a black box. Then either the downstream
skill/agent runs and its result is returned as-is, or (steps 5–6) the question posed
back to the user, clearly separated from any classification already settled.
