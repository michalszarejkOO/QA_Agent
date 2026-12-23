# 028: login variable names say whose account they are

> Since migration 033 the product's secrets file is
> `<workDir>/.env.project.<product>` (e.g. `.env.project.acme`). Where this
> migration says `<workDir>/.env.local`, the scripts it runs already use the
> new file; migration 033, later in the same update, renames an old
> `.env.local`. Your own `~/.claude/environments/.env.local` keeps its name.

## What changed

Login variable names used to be built from the part of the app the login is
typed into (`ACME_STAGING_BACKOFFICE_EMAIL`, `ACME_STAGING_BACKOFFICE_PASSWORD`),
which doesn't tell a tester whose account it is, and it could create a second
name for an account that already had one (`ACME_STAGING_REVIEWER_PASSWORD`).
Now a login's name says whose account it is:
`<PRODUCT>_<ENV>_<ACCOUNT>_EMAIL` / `_USERNAME` / `_PASSWORD`, e.g.
`ACME_STAGING_REVIEWER_EMAIL`, `ACME_STAGING_REVIEWER_PASSWORD`. The account
comes from a `setup.md` row already naming the same account (reused), the
login's role (`login.role`, or "Role REVIEWER" in `login.notes`), the role the
e-mail or username names (`reviewer@...`), or the user; the surface name only
as the last fallback. Basic Auth keeps `BASIC_AUTH`. The agent always shows a
proposed name with its reason and asks before using it; `config_passwords.py
apply` and `rename` refuse to write without `--confirmed`. Rule:
configure-project `references/testing-knowledge.md`, setup.md.

## Is it needed

Needed if
`python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py surface-names`
lists a name (an `emailEnv`, `usernameEnv` or `passwordEnv` in a `login`
block of a product config, or under `$CLAUDE_CONFIG_DIR`, whose part before
`EMAIL` / `PASSWORD` / `USERNAME` is a surface name such as `BACKOFFICE` or
`APP`, with a different name proposed). It prints "no login variable names a
part of the app instead of an account" when nothing is left.

## Fresh install

`skip`: configure-project proposes account names from the start
(product-config.md step 4 asks whose account each login is, writes
`login.role` and asks before using every name), so a fresh install has no
surface-named login variables.

## Steps

Never print, paste or repeat a login or a password: the script compares and
moves values itself and prints names only.

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: login variable names now say whose account they are (e.g.
   `ACME_STAGING_REVIEWER_PASSWORD` instead of
   `ACME_STAGING_BACKOFFICE_PASSWORD`), so nobody has to guess what a name is
   for and one account doesn't end up under two names. Nothing is renamed
   without their yes.
2. **Find the names (runs by itself).** Run
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py surface-names`
   and show one table per product: file, field, current name, proposed name
   and its reason ("account role REVIEWER from login.notes", "setup.md already
   names this account (the same e-mail or username): reused", "ask whose
   account it is"). Never a value. Nothing listed: say so and go to step 6.
3. **Whose account (asks only for rows marked "ask whose account it is";
   one question per login).** "Czyje to konto: `<field>`?" (in the user's
   language), with the roles the product's other logins and `setup.md` rows
   use as options and a free answer; **Nie wiem** keeps the surface name.
   Propose `<PRODUCT>_<ENV>_<ROLE>_<WHAT>` from the answer and offer to add
   `"role": "<role>"` to that `login` block (show the change, write it after a
   yes; the real file in `<workDir>/config/`).
4. **Confirm the names (asks once per product; tappable, default in bold).**
   Show the final list, each old name, new name and reason, and ask:
   **Zmień nazwy na proponowane** / Chcę zmienić (take the new names and show
   the list again) / Zostaw jak jest (nothing changes for this product). Then
   show
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py rename --product <product> [--name OLD=NEW]... --dry-run`:
   the renames, how many names `.env.project.<product>` holds, and every config and
   workDir file that mentions them (paths only).
   - Exit 3: a new name already holds a different value in
     `.env.project.<product>` (the
     same account saved twice, one of the values maybe outdated). Say so,
     without values, and ask which one to keep: **the value of `<NEW>`**
     (suggested: the name `setup.md` already uses; add `--keep-existing
     <OLD>`, the old value is dropped) / another name for the old one
     (`--name <OLD>=<NAME>`). When the user knows the old value is the right
     one: open the file at the new name's line
     (`python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py edit --workdir <workDir> --name <NEW>`),
     the user copies the old name's value over it and saves, check by name
     only (the dry run no longer stops on it), then the rename goes
     through. Show the dry run again.
   - Two accounts with the same role (two old pairs, e.g. the back office
     and the app signing in as two different reviewers) get their own new
     names: the second gets `_2_` (`ACME_STAGING_REVIEWER_2_EMAIL`,
     `ACME_STAGING_REVIEWER_2_PASSWORD`), even when the values are the same.
     A `--name` that would still put two accounts under one name stops the
     rename (exit 3): ask for another name.
   After the yes, run it with `--confirmed` instead of `--dry-run`. The script
   renames each name in `<workDir>/.env.project.<product>` (values untouched, mode 600),
   in every product config of that working directory, in
   `testing-knowledge/setup.md` (a second row for a name that already had one
   is dropped) and in every other text file of the working directory that
   mentions it, and adds a `log.md` line. **When the output ends with
   `EMPTY (fill in before anything else)`, stop here:** run the `edit`
   command from that line, say which lines to fill and where each value
   comes from, wait, and check (configure-project `references/testing-knowledge.md`, "Filling in missing secrets", steps 4 to 6) before step 5.
5. **setup.md text (asks).** For each renamed row, read its "What for": when
   it doesn't say whose account it is (its role, never the e-mail or
   username: setup.md goes to the team repo) and where it's used (the
   config field, e.g. `surfaces.backoffice.login.passwordEnv`), propose the
   new text, e.g. "Password of the REVIEWER test account on staging, used
   in config `surfaces.backoffice.login.passwordEnv`", and write it after a
   yes. A row that already names an e-mail or username: drop it from the
   text in the same edit (migration 034 makes the login a variable of its
   own). If the working directory is a git repo, commit only the changed
   files outside `config/` and the secrets files (`Testing knowledge: login
   names say whose account they are`); never push.
6. **1Password (asks only for a product whose `secrets.source` is
   `1password`; default: not now).** The item still holds the old names. Say
   1Password asks for approval and show
   `python3 -I ~/.claude/skills/configure-project/scripts/project_secrets.py push --workdir <workDir> --dry-run`
   (names only: the new names to add, the old ones "removed on this
   machine"). Ask **Nie teraz** (suggested) / **Wyślij do 1Password**. Push
   only after that explicit yes, whatever `publishProjectSecrets` says: run
   it again without `--dry-run`; when it asks about an old name (exit 3),
   `--local <OLD>` removes it from the item (this machine no longer has it),
   and any other name it asks about gets `--onepassword NAME` / `--local
   NAME` after asking. Not now: say teammates keep the old names until
   someone pushes, and the next `project_secrets.py status` shows the
   difference. The rename remembers the old names as removed on this
   machine (also when it never synced with 1Password before), so a later
   `pull` doesn't add them back by itself: it stops on each with "removed
   here on purpose?" and needs `--local <OLD>` (keep it removed, suggested)
   or `--onepassword <OLD>` (add it back).
7. **Validate and show the result (runs by itself).** Run
   `python3 environments.example/validate_environments.py` from the repo root,
   `config_passwords.py surface-names` and `env_secrets.py missing --workdir
   <workDir>` per product, and show per product the renamed names and
   whether 1Password was updated. Names still missing on this machine are
   not only listed: ask **Uzupełnij teraz** (suggested) / Później, and on
   yes run configure-project `references/testing-knowledge.md`, "Filling in
   missing secrets" (the add-names or edit command `missing` prints).

## Verify

- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py surface-names`
  prints "no login variable names a part of the app instead of an account",
  or lists only products the user chose to leave as they are.
- `python3 environments.example/validate_environments.py` passes.
- `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py missing --workdir <workDir>`
  lists no renamed name that had a value before, and the other missing
  names are filled in or the user said later.
- `grep -rn --exclude-dir=.git --exclude=log.md <OLD> <workDir>/testing-knowledge <workDir>/domain-knowledge <workDir>/config <projectSkill>`
  (each renamed old name; the folders the rename changes, `log.md` keeps
  the rename's history line) finds nothing.
