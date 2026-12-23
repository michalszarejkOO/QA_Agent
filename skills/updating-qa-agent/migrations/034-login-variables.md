# 034: test-account logins are variables, never text in the knowledge

## What changed

A product config already named the password and the login of each test
account by variable (`login.passwordEnv`, `login.emailEnv` or
`login.usernameEnv`). The knowledge did not: `testing-knowledge/setup.md`
rows said "Password of the AUDITOR test account auditor@acme.test", and
account lists, domain notes and project skills kept e-mails in plain text.
That knowledge goes to the team knowledge repo.

Now every account's login is its own variable in
`<workDir>/.env.project.<product>`, next to its password:
`ACME_STAGE_AUDITOR_EMAIL` (or `_USERNAME` for a username login, the same
word as the config field that names it) with `ACME_STAGE_AUDITOR_PASSWORD`,
one pair per account even when two accounts share a value. The knowledge
names the account by its role and its variables; the value lives only in
the secrets file (and the team's 1Password item, when the product has one).
A `login` block with `passwordEnv` must also have `emailEnv` or
`usernameEnv` (`validate_environments.py` says so). Publishing to the team
repo stops on a login variable's value written in a file. Docs:
configure-project `references/testing-knowledge.md`, setup.md and "Hard
rules".

## Is it needed

Run
`python3 -I ~/.claude/skills/updating-qa-agent/scripts/plain_logins.py scan`
(product configs in `~/.claude/environments/`, or under
`$CLAUDE_CONFIG_DIR/environments/`). Needed when it exits 1: a login
variable's value or another e-mail address is written in
`testing-knowledge/`, `domain-knowledge/` or the project skill of a working
directory, or a `login` block has `passwordEnv` but no login variable.
Exit 0 ("nothing found" for every working directory) means not needed.
Read-only, safe to run any number of times.

## Fresh install

`skip`: configure-project asks the same thing for every new product, in
product-config.md step 4 (both variables for every account, the setup.md
rows by role in step 7), so a fresh install has no login in plain text to
move.

## Steps

Never read, print or repeat a value: the script moves values itself and
prints ids, names, files and lines only; the lines it shows have every
login and secret masked.

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: the testing and domain knowledge go to the team repo, so a
   test account's e-mail or username shouldn't be written there; each
   account gets its own login variable next to its password in
   `.env.project.<product>`, and the text names the variable. Nothing
   changes without a yes.
2. **Look (runs by itself).** Run `plain_logins.py scan` and show one short
   list per working directory, names only:
   - `known`: the value of an existing variable written in the text (id,
     variable, `file:line` list);
   - `e-mail with no variable`: id, `file:line` list, the masked line, and
     the proposed name with its reason, or "ask whose account it is";
   - `field`: a login block without a login variable and the proposed
     name.
   A working directory with nothing to do is one line ("ok").
3. **Ask (default in bold), once per working directory with findings.**
   - Known values: "Zastąpić te loginy nazwami zmiennych?" (in the user's
     language) **Tak** / Pokaż najpierw (a `--dry-run`) / Pomiń.
   - Each e-mail with no variable, in questions of up to four: **To login
     konta: użyj nazwy X** (the proposed name, with its reason) / Inna
     nazwa (the user types it; the account and environment rule of
     testing-knowledge.md, setup.md) / To nie login, zostaw (a support
     address, a sample in a spec: `--keep ID`, not asked again). With "ask
     whose account it is", ask whose account and which environment first,
     then propose the name. Never one name for two accounts.
   - Each missing login variable: **Dodaj X** (proposed, suggested) / Inna
     nazwa. The value is added empty: the user fills it in (step 5).
4. **Do it (runs by itself after the answers).** Per working directory one
   call, with `--dry-run` first when the user asked to see it:
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/plain_logins.py apply --workdir <workDir> --confirmed --name ID=NAME ... --keep ID ... --add-fields --field FILE:FIELD=NAME ...`
   It saves each moved value under its name (exit 3, nothing written, when
   the name already holds another value: ask for another name), checks it
   reads back the same, replaces the value in the text with the name in
   backticks, adds the config fields, an empty line in the secrets file for
   each new field, a `setup.md` row by role for each new name and a
   `log.md` line. Then commit the knowledge as configure-project
   `references/testing-knowledge.md` says for a write.
5. **Fill in and share (asks).** When a new name has no value yet, offer
   configure-project `references/testing-knowledge.md`, "Filling in missing
   secrets" (open the file for the user to type it, or later). When the
   product's `secrets.source` is `1password`, `publishProjectSecrets`
   decides whether the item is updated now (the new login names go to it
   with the rest of the file).
6. **Show the result.** Run `plain_logins.py scan` again and show per
   working directory: what was replaced, the names added, what the user
   kept, and `python3 environments.example/validate_environments.py`'s
   result.

## Verify

- `plain_logins.py scan` exits 0.
- `python3 environments.example/validate_environments.py` passes (no
  `login` block with `passwordEnv` but no `emailEnv` or `usernameEnv`).
- `env_secrets.py missing --workdir <workDir>` lists only the login names
  the user chose to fill in later.
