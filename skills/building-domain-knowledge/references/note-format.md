# Domain note format

## A concept note

`concepts/<slug>.md`, slug in lowercase words joined by `-` (`audit-request`).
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
- NEW → PAID: the payment gateway confirms the payment (`POST /payments/callback`) {code: api@stage:OrderService.java#markPaid; observed: ABC-231 2026-11-12 stage}
- PAID → CANCELLED: the customer cancels before shipping; refused with 409 after SHIPPED {observed: ABC-424 2026-11-12 stage}

## Rules
- A customer holds at most 5 unpaid orders at once {code: api@stage:OrderLimits.java; ticket: ABC-458}

## Relations
- placed by [[customer]] {code: api@stage:Order.java}
- paid through [[payment]]: one payment per order {spec: Ordering process (Confluence 123456)}
- shown on [[customer-dashboard]] {observed: ABC-282 2026-11-27 stage}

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

Sources are of two sides, and the difference is the point of this format:

- **Intended**: how the product **should** work. The business decided it.
- **Actual**: how the product **does** work today. The code or an environment
  shows it, bugs included. Actual is evidence of the implementation, never of
  what's correct.

| Kind | Side | Format | Example |
| --- | --- | --- | --- |
| `spec` | intended | Page title (and id) or document | `spec: Order statuses (Confluence 98765)` |
| `ticket` | intended | Ticket key, what its description or AC says | `ticket: ABC-458` |
| `user` | intended | The user (or the PO/BA through them) confirmed it, with the date | `user: 2026-12-03` |
| `code` | actual | `repo@branch:path[#symbol]`, add `@commit` when it came from a sync | `code: api@stage:OrderService.java#cancel` |
| `observed` | actual | Ticket, date, environment where it was seen | `observed: ABC-424 2026-12-03 stage` |
| `bug` | actual | The actual behaviour is a known defect: always its `known-issues/` file (in `../testing-knowledge/`), and the bug key when one is filed | `bug: ABC-530 known-issues/order-cancel-409.md`, or `bug: known-issues/order-cancel-409.md` when not filed |
| `issue` | neither | A gap that is not a defect (work planned for later, agreed with the team), kept in a `known-issues/` file; goes with an intended source | `user: 2026-10-19; issue: known-issues/arabic-translations.md` |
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
- 2026-12-05 decision: Q-007 [[order]]: to bug, ABC-530 (user)
- 2026-12-09 fix: ABC-530 deployed on stage, [[order]] known-bug line removed, fact agreed
```

Kinds: `build` (a first build or an extension from new sources), `finding`
(a run's findings applied), `question` (an open question created), `decision`
(the user's answer), `refresh` (stale notes rechecked), `fix` (a deployed fix
changed a fact). Name the notes with `[[slug]]`, so lint catches a log line
pointing at a removed note.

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

A question that can't be settled until a ticket moves (a fix or a change
still in progress) gets a line under `Ask:`, ticket keys first, then what must
happen in brackets:

```markdown
- Waits for: ABC-505 (passes QA)
- Waits for: ABC-505, ABC-441 (both pass QA)
```

It stays open but is parked: `domain.py questions` leaves it out of the
user's, PO's and team's lists (one line says how many are parked),
`domain.py questions DIR --waiting` lists them with their keys, `related`
shows the keys next to the question, and `lint` fails on a token that isn't a
key such as `ABC-123`. The session-start reminder of the question's own kind
has Claude read those tickets' status and say when it can be revisited
(SKILL.md, "Questions that wait for a ticket"). The line goes when the
question is revisited, not when the ticket moves.

Only the user closes a question (SKILL.md, "Always ask"). Then:
`- Status: resolved`, a line `- Answer: ... {user: 2026-12-05}`, and the
concept note updated by the answer:

- **"Tak ma działać"** (the actual behaviour is right): the fact is rewritten
  to it with `user:` added, so it's agreed; the spec line that said otherwise
  goes as `- Spec is outdated: ...` under the question, for the BA.
- **"To bug"**: the intended fact stays; a line with the actual behaviour and
  `{bug: KEY known-issues/<slug>.md}` goes next to it. The known-issues file
  is written in the same step when it doesn't exist yet (testing-knowledge
  format, with a `Domain:` line back to this concept), also when no bug is
  filed (`{bug: known-issues/<slug>.md}`; the file's status says why);
  offer `reporting-bugs` when there's no bug yet.
- **"Nie wiem"**: the question stays open, with who to ask.
- **"Czekamy na ABC-505"**: the question stays open with a `- Waits for:`
  line (above).

Numbers are never reused.
