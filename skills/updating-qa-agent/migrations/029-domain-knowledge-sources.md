# 029: what the domain knowledge may learn from

## What changed

Building or refreshing a product's domain knowledge (`building-domain-knowledge`)
now follows a per-product setting, the `domainKnowledge` block in the product
config (shared with the team in `project.json`):

- `tickets`: `passed-qa` (the default) learns only from tickets that passed QA,
  that is tickets that are in, or have passed through, one of
  `passedStatuses` (the Jira statuses that mean "passed QA" in this project);
  `done` from every closed ticket; `all` from every ticket, an unfinished one
  only as an open question. A ticket outside the set doesn't enter the notes
  at all.
- `code`: `verify` (the default) takes names from the code and lets it confirm
  a fact a counted ticket or the spec states, or raise an open question, never
  make a fact of its own; `names-only`; `off`.

Tickets are now always read in full, with every comment and the linked issues
they rely on; a later decision in a comment beats the description. Docs:
`building-domain-knowledge` references/bootstrap.md, "Which sources count";
configure-project references/product-config.md step 3b.

## Is it needed

Needed if a product config in `~/.claude/environments/*.json` (or under
`$CLAUDE_CONFIG_DIR`) has a `jira` block and no `domainKnowledge` block.
A product without Jira has nothing to set.

## Fresh install

`skip`: configure-project already asks the same thing in
references/product-config.md step 3b, for every product with a Jira site, and
in step 2b for a product joined from a team repo whose `project.json` has no
`domainKnowledge` yet (one that has it brings the team's choice, not asked
again).

## Steps

1. **Explain (runs by itself).** In two lines, in the user's language: the
   domain knowledge should hold only behaviour someone has checked, so it now
   learns by default only from tickets that passed QA, read in full with
   their comments; the code on a test branch may hold untested changes, so it
   only confirms what a tested ticket or the spec says.
2. **Ask, per product with a `jira` block and no `domainKnowledge` (one
   product at a time; a workDir with several environment files is asked once
   and the block goes into each of them).** The two questions of
   configure-project references/product-config.md step 3b, word for word,
   each opened with its "why", tappable, default in bold:
   - Tickets: **passed-qa** / done / all. On passed-qa, the statuses: read
     the project's statuses through the product's Atlassian connector and
     offer them as a multi-select, the last option **Type your own** (in the user's language;
     the user types one or more names); no connector: ask for the names as text.
   - Code: **verify** / names-only / off.
3. **Save (runs by itself).** Add
   `"domainKnowledge": { "tickets": ..., "passedStatuses": [...], "code": ... }`
   (`passedStatuses` only with passed-qa) to every environment file of the
   product, after `ticketPrefixes`. Show the diff of one of them.
4. **Existing notes (only says).** When the product already has
   `<workDir>/domain-knowledge/`, say that the notes built before keep their
   facts; "odśwież wiedzę domenową" checks them against the new rules (a fact
   whose only ticket doesn't count any more becomes an open question there,
   after the user's yes). Nothing is changed now.

## Verify

- `python3 environments.example/validate_environments.py` passes for every
  product config.
- Every product config with a `jira` block has a `domainKnowledge` block, and
  one with `"tickets": "passed-qa"` has a non-empty `passedStatuses`.
