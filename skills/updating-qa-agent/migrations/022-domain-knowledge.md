# 022: domain knowledge that grows with every ticket

## What changed

QA_Agent can now keep how each product works as a business (its concepts,
statuses and transitions, rules, roles, integrations and how they connect) in
linked notes in the project skill's `references/domain-knowledge/`, every fact with its
source and confidence. The new `building-domain-knowledge` skill builds them
once from the spec, the code, the Jira history and QA's notes, and every ticket
run (`qa-tester`, `testing-api` ticket mode, `retesting-tickets`) now returns
"Domain findings" next to the project-skill lines. A new preference,
`updateDomainKnowledge` (`ask` / `auto` / `never`), decides what happens to
them. Test cases and refinement questions read the notes on the concepts a
ticket touches. Everything that only a person can settle is kept in one place,
`open-questions.md`, each question marked with who answers it (`user`, `po`,
`team`), and a SessionStart hook reminds the user at most once a day of the
ones waiting for them; a second new preference, `askDomainQuestions` (`ask` /
`auto` / `never`), decides what that reminder does.

## Is it needed

Needed if either holds:
- `~/.claude/environments/qa-agent-preferences.json` (or under
  `$CLAUDE_CONFIG_DIR`) exists and has no `updateDomainKnowledge` in `actions`;
- `askDomainQuestions` isn't set in that file's `actions`;
- a product file in `environments/` has a `projectSkill` whose folder has no
  `references/domain-knowledge/README.md`.

## Fresh install

`skip`: a fresh install asks both in configure-project: the preference in
step 5b (the **mix** option, and the **auto**/**never** options set it) and
the first build and `askDomainQuestions` in step 10.

## Steps

1. **Explain (runs by itself).** Say in two or three lines: the agent can now
   build notes on how each product works and add to them after every ticket;
   ticket runs, test cases and refinement questions then use them, and the
   links between concepts point to side effects worth checking.
2. **Preference (asks only if the preferences file exists without
   `updateDomainKnowledge`; tappable, default in bold).** "Co robić z tym,
   czego test nauczył się o działaniu produktu?" (in the user's language):
   **ask** (show the changes to the notes and write them after a yes), `auto`
   (write and commit them, then list what changed), `never` (only list them).
   Say that whatever they pick, a disagreement between how the product should
   work and how it works is always asked, so a bug is never learned as a rule.
   Save with `python3 -I ~/.claude/skills/configure-project/scripts/preferences.py
   set updateDomainKnowledge <value>` (for `ask`, `set` it too, so the file
   says it).
3. **First build (asks per product without `references/domain-knowledge/README.md`;
   default: later).** Name the product and ask: **Później** (the phrase
   "zbuduj wiedzę domenową dla PRODUCT" starts it any time) / **Teraz**. It
   reads a lot and takes a while, so suggest later when several products are
   waiting. On **Teraz**, ask which sources to read (multi-select: spec, code,
   Jira history, what QA already knows; all suggested) and follow
   `building-domain-knowledge`, references/bootstrap.md, before marking this
   migration applied.
4. **Pointer in the project skill (runs by itself for each product whose
   `references/domain-knowledge/README.md` exists after step 3).** If its SKILL.md
   doesn't mention `references/domain-knowledge/`, add a step to its "Before you start"
   list, worded as `configure-project` `assets/project-skill-template.md` has
   it (read the notes on the concepts the ticket touches with
   `building-domain-knowledge`), show the added lines and commit them in the
   project skill's repo when it is one. A product built later gets it from
   bootstrap.md, step 5.
5. **Reminder of open questions (asks only if `askDomainQuestions` isn't set;
   tappable, default in bold).** Say that questions only a person can settle
   are kept in `open-questions.md` and that a reminder when Claude starts can
   bring the ones waiting for them. "Czy przypominać o pytaniach, które czekają
   na Twoją odpowiedź?": **ask** (at most once a day, offer to go through
   them) / `auto` (start asking them at the first reply) / `never` (only when
   you say "zadaj mi pytania domenowe"). Save with `preferences.py set
   askDomainQuestions <value>`. The hook itself is registered by `setup.sh`
   (`register_questions_hook.py`); show
   `python3 -I ~/.claude/skills/building-domain-knowledge/scripts/questions_hook.py`
   so they see how many questions wait now.

## Verify

- `preferences.py show` lists `updateDomainKnowledge` with the chosen value
  (or `ask (default)` when there's no preferences file).
- `preferences.py show` lists `askDomainQuestions`.
- `python3 -I ~/.claude/skills/building-domain-knowledge/scripts/register_questions_hook.py --check`
  prints `ok`.
- `python3 environments.example/validate_environments.py` passes.
- Each product with `references/domain-knowledge/README.md` has the pointer in its
  SKILL.md.
- For a product built now, `python3 -I
  ~/.claude/skills/building-domain-knowledge/scripts/domain.py lint
  <projectSkill>/references/domain-knowledge` prints no ERROR.
