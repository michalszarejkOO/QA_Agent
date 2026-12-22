# Building the domain knowledge the first time

The sources are large (a spec space, an API, two front ends, hundreds of
tickets), so the reading happens in subagents and the main conversation only
sees findings. Expect a long run. Say so at the start, and say which sources
it will read.

`DIR` below is `<workDir>/domain-knowledge/` (`workDir` from the product config).

## 1. Skeleton and what's there already

- `DIR` already has concepts → this isn't a first build. Say how many, run
  `domain.py stats DIR`, and ask whether to extend it from the sources not
  read yet or refresh it (see SKILL.md, "Keeping it current"). Don't rebuild
  over it.
- Otherwise `domain.py index DIR` creates `README.md`, `open-questions.md` and
  `concepts/`.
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
question: **Zatwierdź listę** / **Chcę zmienić** (then take their changes). This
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
| Code, back end | Entities, status enums, the service methods that change a status, validation annotations and validators, permission checks (role annotations, guards), controllers per concept, scheduled jobs, outbound calls to integrations | Transitions with their trigger and endpoint, rules with their limit or message, who may call what, what a job changes. Tag `code: repo@branch:path#symbol` |
| Code, front ends | Routes and screens, what each role sees, the API calls a screen makes, client-side validation and messages | Where in the app, rules the UI enforces, role differences. Tag `code: repo@branch:path` |
| Jira history | `reading-jira-tickets`, JQL: the project's done stories and bugs, newest first, up to 200, read summary, description and AC | How behaviour was specified and changed, recurring bug areas (as "Where in the app" or rules), terms people use. Tag `ticket: KEY` |
| QA knowledge | The project skill, `testing-knowledge/` with its `known-issues/`, the saved `test-cases.md` files | What was seen on an environment. Tag `observed: KEY date env` when the file says where and when, else `ticket: KEY` |

Split a large source into two subagents (two back-end repos, or Jira by
year) rather than letting one cut its reading short.

## 4. Merge (main conversation)

For each approved concept, `domain.py new`, then write its definition and
the findings from all sources into the sections. While merging:

- The same fact from two sources → one line, both tags. Spec plus code, or
  anything plus `observed`, is confirmed.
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
  - the lines in the project skill or `testing-knowledge/` that are about
    how the product works and could move here (SKILL.md, "Keeping it
    current"); move none yet.
- If the project skill's SKILL.md doesn't mention `domain-knowledge/`, add a
  step to its "Before you start" list as `configure-project`
  `assets/project-skill-template.md` words it, so a session that loads the
  project skill knows the notes exist.
- Ask: **Commituj** / **Chcę coś poprawić**. After the yes, commit
  `domain-knowledge/` in the git repo that contains it (never push):
  `Domain: first build from spec, code, Jira and QA notes`.
- Close with how it's used from now on: ticket runs read the notes they
  need, return domain findings, and the `updateDomainKnowledge` preference
  decides what happens to them; questions such as "jak działa X" are answered
  from the notes with sources.
