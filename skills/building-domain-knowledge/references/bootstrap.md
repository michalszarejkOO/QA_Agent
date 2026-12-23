# Building the domain knowledge the first time

The sources are large (a spec space, an API, two front ends, hundreds of
tickets), so the reading happens in subagents and the main conversation only
sees findings. Expect a long run. Say so at the start, and say which sources
it will read.

`DIR` below is `<workDir>/domain-knowledge/` (`workDir` from the product config).

## Which sources count

The product config's `domainKnowledge` block (one per product, written by
`configure-project`, references/product-config.md step 3b; missing block =
the defaults below) decides what may become a fact. Read it before step 1
and give it to every subagent.

- `tickets`:
  - `passed-qa` (default): only tickets that are in, or have passed through,
    one of `passedStatuses` (JQL `status WAS IN ("A", "B")`). Such a ticket
    counts only when it also is now in one of `passedStatuses` or in a
    status of Jira's done category (JQL `AND (status IN ("A", "B") OR
    statusCategory = Done)`). Any other current status means it was
    reopened (sent back to development or QA): it is left out until it
    passes again, and when the notes already hold facts from it that its
    reopening puts in doubt (the reopen comment or the new AC disagree with
    them), each one becomes an open question with both sides. Missing `passedStatuses` with `passed-qa`:
    ask the user which statuses mean "passed QA" (step 3b's question) and
    save the answer before reading.
  - `done`: tickets in a status of Jira's done category.
  - `all`: every ticket; one not finished gives open questions only.

  A ticket outside the chosen set doesn't enter the notes at all: no fact,
  no marker. The existing tested facts it would change stay as they are.
  List such tickets in the summary (step 5), so a refresh picks them up once
  they pass.
- Every ticket that counts is read in full: description, acceptance
  criteria, every comment and the linked issues it relies on
  (`reading-jira-tickets`). A later decision in a comment (the PO's
  clarification, an accepted deviation, "as intended") beats the
  description; a comment that disagrees without a decision is an open
  question. Only a decision is intended: a comment counts as
  `ticket: KEY comment YYYY-MM-DD` when someone who decides (PO, BA, the
  client, the team agreeing) states how it should work, or when it names
  who decided ("PO confirmed ..."). A QA report in a comment ("passed in
  QA", "tested on stage: ...", retest results, "QA pass of ...") is what
  was seen: tag it `observed: KEY YYYY-MM-DD [env]`, the actual side, even
  when the ticket passed. A developer's note on how it was built ("returns
  409 now", "implemented as ...") is the actual side too, like code: only a
  second source (`inferred: dev comment KEY YYYY-MM-DD` when it stands
  alone, so it never becomes a fact by itself).
- `code`:
  - `verify` (default): names (entities, statuses, endpoints, routes, roles)
    are taken as they are. Each behaviour read from code (rule, limit,
    transition, permission, message) is a candidate with the ticket that
    introduced it (`git log` / `git blame` on the branch read). It may only
    add a second source to a fact a counted ticket or the spec states, and
    only when that ticket counts too. Code that disagrees with such a fact
    → open question with both sides. Code alone never makes a fact: the
    branch may hold changes nobody tested. This is a read, not a retest.
  - `names-only`: names only, no behaviour candidates.
  - `off`: no code subagent.
- Spec pages, QA notes with `observed:` and the user's recorded answers
  count as before.

## 1. Skeleton and what's there already

- `DIR` already has concepts → this isn't a first build. Say how many, run
  `domain.py stats DIR`, and ask whether to extend it from the sources not
  read yet or refresh it (see SKILL.md, "Keeping it current"). Don't rebuild
  over it.
- Otherwise `domain.py index DIR` creates `README.md`, `open-questions.md`,
  `log.md` and `concepts/`.
- Find the sources from the project skill, `testing-knowledge/` and the
  product config: the spec pages (Confluence page index, space, or
  documents), the code repos and the branch that's current (the project
  skill or testing knowledge says which; never assume `main` or `master`),
  the Jira project key and connector, and the QA material in the working
  directory (`testing-knowledge/`, its `known-issues/`,
  `qa-evidence/*/test-cases.md`).
  A source the user didn't pick for this build is left out.

## 2. The concept list (the user approves it)

Before any deep reading, make the list of concepts, cheaply:

- names from the project skill, `testing-knowledge/` and the spec page titles,
- the main entities and enums of statuses in the code (entity classes,
  `enum ...Status`, DB migrations), and the front ends' top-level routes,
- the roles (security config, role enums, the accounts
  `testing-knowledge/auth-and-test-data.md` lists).

Show it as a table: slug, title, kind, one line on what it is, where the name
came from. Aim for 10 to 30. Merge synonyms into one concept with aliases (UI
label vs code name). Ask the user to approve, rename, add or drop, in one
question: **Approve the list** / **I want to change it** (in the user's language;
then take their changes). This
list is what every subagent works to, so later findings land in the right
notes.

## 3. Read the sources: one subagent per source, in parallel

Start them in one message (`general-purpose`, model `sonnet`), read-only. Each
gets: the product, the approved concept list, its source with exact paths or
page ids and the branch, the finding format from SKILL.md ("Collecting
findings"), the source-tag format from note-format.md, and these instructions:

> Read only your source. Return findings, one per fact, in the finding format,
> each with its source tag. Group them by concept. A fact about something not
> on the list goes under "New concepts" with a proposed slug, title and kind.
> Don't write files, don't ask the user, don't guess: a fact the source
> doesn't state goes out or is tagged `inferred` with why. No secrets, tokens
> or personal data. Keep it under 150 findings; prefer transitions, rules,
> roles and relations over field lists. End with what you couldn't read.

What each source subagent looks for:

| Source | Reads | Brings back |
| --- | --- | --- |
| Spec | The Confluence pages or documents from the index, through the product's Atlassian connector | Definitions, statuses and transitions, business rules, roles and what they may do, integrations. Tag `spec: title (id)` |
| Code, back end (`code` not `off`) | Entities, status enums, the service methods that change a status, validation annotations and validators, permission checks (role annotations, guards), controllers per concept, scheduled jobs, outbound calls to integrations | Names; with `verify` also transitions, rules, permissions and jobs as candidates, each with the ticket that introduced it. Tag `code: repo@branch:path#symbol` |
| Code, front ends (`code` not `off`) | Routes and screens, what each role sees, the API calls a screen makes, client-side validation and messages | Where in the app (names); with `verify` also UI rules and role differences as candidates with their ticket. Tag `code: repo@branch:path` |
| Jira history | `reading-jira-tickets`, JQL for the tickets `tickets` allows (above), newest first, up to 200 (split the list between two subagents when longer), each read in full: description, AC, every comment, the linked issues it relies on | How behaviour was specified and changed, decisions made in comments, recurring bug areas (as "Where in the app" or rules), terms people use, and the list of tickets that count. Tag `ticket: KEY`, `ticket: KEY comment YYYY-MM-DD` for a decision in a comment; a QA report in a comment is `observed: KEY YYYY-MM-DD`, a developer's note `inferred: dev comment KEY YYYY-MM-DD` ("Which sources count") |
| QA knowledge | The project skill, `testing-knowledge/` with its `known-issues/`, the saved `test-cases.md` files | What was seen on an environment: always the actual side, tag `observed: KEY date env`, or `observed: KEY` when the file doesn't say where and when (never `ticket:`: a sighting, bugs included, is not how the product should work). An expected result in a test case comes from its ticket's AC: tag it `ticket: KEY` only when that ticket counts ("Which sources count"), else leave it out |

Split a large source into two subagents (two back-end repos, or Jira by
year) rather than letting one cut its reading short.

## 4. Merge (main conversation)

For each approved concept, `domain.py new`, then write its definition and
the findings from all sources into the sections. While merging:

- Only what "Which sources count" allows becomes a fact. A code candidate
  joins a line as its second tag, never as its only one; a candidate with
  nothing else behind it is left out (listed in the summary).
- The same fact from two sources → one line, both tags. An intended source
  (spec, a counted ticket, the user) plus an actual one (code with `verify`,
  `observed`) is confirmed (agreed). Code plus `observed` stays actual-only:
  both show the same implementation, bugs included.
- Two sources disagree (the spec says 10, the code says 5; the spec allows it,
  the code returns 409) → `open-questions.md`, as note-format.md shows. These
  are the most useful output of the whole build: they are spec gaps, likely
  bugs, or outdated pages.
- "New concepts" from the subagents: add the ones two sources mention, or
  that hold a transition or rule; list the rest in the summary for the user.
- Every concept gets at least one relation. A concept nothing links to
  usually means a relation is missing: look for it in the findings.

## 5. Check and show

- `domain.py log DIR build "first build: N concepts from spec (pages), code (repo@branch@commit), Jira (JQL, count), QA notes; M open questions"`,
  then a `question` line per open question.
- `domain.py index DIR`, `domain.py lint DIR` until there are no ERRORs.
- Show the user, in the chat:
  - `domain.py stats DIR` (concepts, relations, facts per status),
  - the concept map from `domain.py graph DIR --mermaid` in a mermaid block,
  - every open question, one line each with its Q number,
  - what couldn't be read (a page without access, a repo not cloned),
  - what was left out under "Which sources count": tickets outside the
    chosen set, code-only candidates (one line each, so a later refresh can
    pick them up),
  - the lines in the project skill or `testing-knowledge/` that are about
    how the product works and could move here (SKILL.md, "Keeping it
    current"); move none yet.
- If the project skill's SKILL.md doesn't mention `domain-knowledge/`, add a
  step to its "Before you start" list as `configure-project`
  `assets/project-skill-template.md` words it, so a session that loads the
  project skill knows the notes exist.
- Ask, in the user's language: **Commit** / **I want to fix something**. After the yes, commit
  `domain-knowledge/` in the git repo that contains it (never push):
  `Domain: first build from spec, code, Jira and QA notes`.
- Close with how it's used from now on: ticket runs read the notes they
  need, return domain findings, and the `updateDomainKnowledge` preference
  decides what happens to them; questions such as "jak działa X" are answered
  from the notes with sources.
