# Domain note format

## A concept note

`concepts/<slug>.md`, slug in lowercase words joined by `-` (`purchase-order`).
Create it with `domain.py new`, which writes this shape:

```markdown
---
name: order
title: Order
kind: entity
aliases: purchase, zamówienie, OrderEntity
updated: 2026-12-03
---

# Order

A customer's purchase of one or more products, paid in one payment.
{spec: Ordering process (Confluence 123456)}

## Lifecycle
- NEW → PAID: the payment gateway confirms the payment (`POST /payments/callback`) {spec: Ordering process (Confluence 123456); code: api@stage:OrderService.java#markPaid; observed: ABC-231 2026-11-12 stage}
- PAID → CANCELLED: the customer cancels before shipping; refused with 409 after SHIPPED {ticket: ABC-424; observed: ABC-424 2026-11-12 stage}

## Rules
- A customer holds at most 5 unpaid orders at once {code: api@stage:OrderLimits.java; ticket: ABC-458}
- A cancelled order can't be paid again {user: anna 2026-12-05; observed: ABC-424 2026-12-05 stage}

## Relations
- placed by [[customer]] {spec: Ordering process (Confluence 123456); code: api@stage:Order.java}
- paid through [[payment]]: one payment per order {spec: Ordering process (Confluence 123456)}
- shown on [[customer-dashboard]] {ticket: ABC-282; observed: ABC-282 2026-11-27 stage}

## Where in the app
- API: `GET /orders`, `POST /orders/{id}/cancel` {code: api@stage:OrderController.java}
- Web app: My orders → row → Cancel {observed: ABC-424 2026-11-12 stage}
- DB: table `orders`, column `status` {code: api@stage:Order.java}

## Tested in
- ABC-231, ABC-424, ABC-458

## Open questions
- see Q-003
```

### Front matter

| Field | Meaning |
| --- | --- |
| `name` | The slug, same as the file name |
| `title` | The name the business uses, as in the UI or spec |
| `kind` | `entity` (a thing with data and states), `role` (who acts), `process` (a flow across concepts: onboarding, payment), `integration` (an outside system: an identity provider, a payment gateway), `term` (vocabulary only) |
| `aliases` | Other names, comma-separated: UI labels, code names, the user's language (`purchase, zamówienie, OrderEntity`). `related` matches on them |
| `updated` | `YYYY-MM-DD`, the last day a fact in the note was added or checked |

### Sections

All optional, in this order, so notes read alike. A section with nothing in
it can be left empty or removed.

| Section | Holds |
| --- | --- |
| (paragraph under the title) | The definition |
| Lifecycle | One line per transition: `FROM → TO: trigger, who, where` |
| Rules | Limits, validations, permissions, calculations |
| Relations | One line per link: `- <verb> [[slug]]: detail {source}`. The verb reads from this concept: `belongs to`, `placed by`, `created from`, `unlocks`, `blocks`, `triggers`, `shown on`, `paid through`. Write a link once, on the side where it reads naturally; `related` and `graph` show it from both sides |
| Where in the app | Endpoints, screens, DB tables, events that carry the concept |
| Tested in | Ticket keys, no sources needed |
| Open questions | `- see Q-NNN`, no sources needed |

`[[slug]]` anywhere in a note links concepts. Only lines under Relations get
a verb; elsewhere a link counts as "mentions".

## Sources: how it should work vs how it works

Every bullet in Lifecycle, Rules, Relations and Where in the app ends with its
sources in braces, separated by `;`. The definition paragraph ends with one too.
Where in the app only says where the concept lives, so `code` or `observed`
alone is enough there: lint doesn't count those lines as actual-only facts
to ask about.

Sources are of two sides, and the difference is the point of this format:

- **Intended**: how the product **should** work. The business decided it.
- **Actual**: how the product **does** work today. The code or an environment
  shows it, bugs included. Actual is evidence of the implementation, never of
  what's correct.

| Kind | Side | Format | Example |
| --- | --- | --- | --- |
| `spec` | intended | Page title (and id) or document | `spec: Order statuses (Confluence 98765)` |
| `ticket` | intended | Ticket key, what its description or AC says | `ticket: ABC-458` |
| `user` | intended | The tester (or the PO/BA through them) confirmed it: the tester's short name, then the date | `user: anna 2026-12-03` |
| `code` | actual | `repo@branch:path[#symbol]`, add `@commit` when it came from a sync | `code: api@stage:OrderService.java#cancel` |
| `observed` | actual | Ticket, date, environment where it was seen | `observed: ABC-424 2026-12-03 stage` |
| `bug` | actual | The actual behaviour is a known defect: always its `known-issues/` file (in `../testing-knowledge/`), and the bug key when one is filed | `bug: ABC-530 known-issues/order-cancel-409.md`, or `bug: known-issues/order-cancel-409.md` when not filed |
| `issue` | neither | A gap that is not a defect (work planned for later, agreed with the team), kept in a `known-issues/` file; goes with an intended source | `user: anna 2026-10-19; issue: known-issues/arabic-translations.md` |
| `inferred` | neither | Why you think so | `inferred: the FE hides the button for this role` |

### Status of a fact

Computed from its tag by `domain.py` (`stats`, `lint`, `related`). Say it
whenever you use or quote a fact.

| Status | Tag has | Meaning | May be an expected result in a test |
| --- | --- | --- | --- |
| **agreed** | intended and actual | Decided and implemented the same way | Yes |
| **intended-only** | intended, no actual | Decided, not yet seen in code or on an environment | Yes, and it's worth a test |
| **actual-only** | actual, no intended | Works like this; nobody has confirmed it should | **No.** Ask: "the app does X, nothing says it should; is that right?" |
| **known-bug** | `bug` | The actual behaviour is a defect; the intended line next to it says what's right | No (the intended line is) |
| **inferred** | only `inferred` | A guess with its reason | No |
| none | no tag | lint warns | No |

**Who confirmed it.** In a shared team repo several testers answer
questions, so a `user:` source names who did: `user: NAME YYYY-MM-DD`, NAME
being the tester's short name from `domain.py tester` (the first word of
`git config user.name`, in lower case). Without a git name it falls back
to the computer's login name (`$USER`), which teammates may not recognise:
when `domain.py tester` prints a login rather than a first name, suggest
`git config --global user.name "First Last"`; it prints nothing when
neither is set. The older form without a name, `user: 2026-12-03`,
stays valid; `lint` warns only when the date is missing.

A fact becomes **agreed** in two ways only: an intended source that already
says the same (spec, AC), or the user's confirmation (`user:`). Code and
behaviour never promote a fact on their own, however often they're seen.

Two sources that disagree are never one line with two tags. They are an open
question (below), and the user decides; see SKILL.md, "Always ask".

## log.md

Append only, oldest first, one line per event, written with `domain.py log`:

```markdown
- 2026-12-03 build: first build: 22 concepts from spec (12 pages), code (api@stage@aa9c102, spa@stage@41be0c2), Jira (182 done issues), QA notes; 9 open questions
- 2026-12-04 finding: ABC-424: [[order]] Lifecycle PAID to CANCELLED agreed (AC + stage)
- 2026-12-04 question: Q-007 [[order]] cancel after packing: spec allows, app refuses with 409
- 2026-12-05 decision: Q-007 [[order]]: to bug, ABC-530 (by anna)
- 2026-12-09 fix: ABC-530 deployed on stage, [[order]] known-bug line removed, fact agreed
```

Kinds: `build` (a first build or an extension from new sources), `finding`
(a run's findings applied), `question` (an open question created), `decision`
(the user's answer), `refresh` (stale notes rechecked), `fix` (a deployed fix
changed a fact). Name the notes with `[[slug]]`, so lint catches a log line
pointing at a removed note. `domain.py log DIR decision ...` ends the line
with `(by NAME)`, the tester who answered (`--by NAME` for someone else).

In a team repo every tester appends to the same log, so a pull that finds
it changed on both sides merges it by itself: every line of both sides,
identical lines once, sorted by date (`sharing-qa-projects`, "Conflicts").
Write one event per line, starting with its date, so the merge keeps it
whole.

## open-questions.md

```markdown
### Q-003 Can a customer cancel a PAID order that is being packed?
- Status: open
- Concepts: [[order]], [[customer]]
- Intended: cancelling is allowed until the order ships {spec: Ordering process (Confluence 123456)}
- Actual: refused with 409 once packing starts {code: api@stage:OrderService.java#cancel; observed: ABC-424 2026-11-12 stage}
- Possible bug or outdated spec: the user decides
- Ask: user, then po (refinement or the BA on the ticket)
```

`Ask:` starts with who answers it next: `user`, `po` or `team` (a leading
"the" is fine), then anything else in free text. `domain.py questions` and the
session-start reminder go by that first word; `lint` warns when an open
question has none. When the user doesn't know, move it on (`Ask: po (user:
don't know, 2026-12-15)`).

`Ask: user (anna)` names the tester who most likely knows: a question from
your own run (you saw it happen) gets your name (`domain.py tester`). Plain
`Ask: user` is for any tester. The name never hides a question: everyone
sees every open question and anyone who knows may answer, signing with their
own name. `domain.py questions` and the reminder show each tester their own
first (no name or theirs), then those asked of another tester ("answer if
you know"; any other text in the brackets, such as `Ask: user (BA)`, lands
here too), then the PO's and the team's ("answer if you know or already
heard it").

A question that can't be settled until a ticket moves (a fix or a change
still in progress) gets a line under `Ask:`, ticket keys first, then what must
happen in brackets:

```markdown
- Waits for: ABC-505 (passes QA)
- Waits for: ABC-505, ABC-441 (both pass QA)
```

It stays open but is parked: `domain.py questions` leaves it out of the
lists (one line says how many are parked),
`domain.py questions DIR --waiting` lists them with their keys, in the same
order (yours, other testers', the PO's and team's), `related`
shows the keys next to the question, and `lint` fails on a token that isn't a
key such as `ABC-123`. The session-start reminder of the question's own kind
has Claude read those tickets' status and say when it can be revisited
(SKILL.md, "Questions that wait for a ticket"). The line goes when the
question is revisited, not when the ticket moves.

Only the user closes a question (SKILL.md, "Always ask"). Then:
`- Status: resolved`, a line `- Answer: ... {user: anna 2026-12-05}`, and the
concept note updated by the answer:

- **"Works as intended"** (the actual behaviour is right): the fact is rewritten
  to it with `user:` added, so it's agreed; the spec line that said otherwise
  goes as `- Spec is outdated: ...` under the question, for the BA.
- **"It's a bug"**: the intended fact stays; a line with the actual behaviour and
  `{bug: KEY known-issues/<slug>.md}` goes next to it. The known-issues file
  is written in the same step when it doesn't exist yet (testing-knowledge
  format, with a `Domain:` line back to this concept), also when no bug is
  filed (`{bug: known-issues/<slug>.md}`; the file's status says why);
  offer `reporting-bugs` when there's no bug yet.
- **"Don't know"**: the question stays open, with who to ask.
- **"Waiting for ABC-505"**: the question stays open with a `- Waits for:`
  line (above).

Numbers are never reused. A new question takes the highest number in the
file plus one.

**Two testers, one number.** With a team repo, two testers can add a
different question under the same number before either has pulled. The
pull that brings the other one in keeps this machine's question under its
number and gives the team's one the next free number. Its references that
came with the pull (`- see Q-NNN` in the concept notes, `log.md` lines)
follow, Claude tells you in one line ("the team's Q-007 is now Q-009
here"), and the renumbered files go out with your next publish, so the team
repo gets the new number too. The same pull merges the rest of the file
question by question: a question only one side changed takes that side;
one both sides changed differently is shown to you as a conflict
(`sharing-qa-projects`, "Conflicts").
