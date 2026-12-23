# 034: test-account logins are variables, never text in the knowledge

## What changed

A product config already named the password and the login of each test
account by variable (`login.passwordEnv`, `login.emailEnv` or
`login.usernameEnv`). The knowledge did not: `testing-knowledge/setup.md`
rows said "Password of the REVIEWER test account reviewer@acme.test", and
account lists, domain notes and project skills kept e-mails in plain text.
That knowledge goes to the team knowledge repo.

Now every account's login is its own variable in
`<workDir>/.env.project.<product>`, next to its password:
`ACME_STAGING_REVIEWER_EMAIL` (or `_USERNAME` for a username login, the same
word as the config field that names it) with `ACME_STAGING_REVIEWER_PASSWORD`,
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
prints ids, names, files and lines only; the lines it shows keep only plain
words and variable names (logins become `<login-ID>`, anything else with a
digit, a symbol or mixed case becomes `<value>`).

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: the testing and domain knowledge go to the team repo, so a
   test account's e-mail or username shouldn't be written there; each
   account gets its own login variable next to its password in
   `.env.project.<product>`, and the text names the variable. Nothing
   changes without a yes.
2. **Look (runs by itself).** Run `plain_logins.py scan` and show its
   groups per working directory, names, ids and `file:line` only:
   - **will move**: values of existing variables (`known`), and e-mails
     with the proposed pair. The proposal follows the password named on
     the same lines (`X_PASSWORD` gives `X_EMAIL`, with that variable's
     environment, so a line naming the REH password gives a REH name). A
     second account that shares a password with one that already has
     `X_EMAIL` gets its own pair, `X_2_EMAIL` and `X_2_PASSWORD` (a copy of
     the shared password); a line where it is the only account then names
     the new password, a line naming several accounts keeps the shared one.
     A password name with no value yet is added empty with a `setup.md`
     row; the scan says so in the proposal, so the user's yes covers it.
     A value held by several variables (one login on stage and on demo) is
     replaced on each line by the variable paired with the password that
     line names, else by the one whose environment it names (the scan
     lists which variable each line gets); a line that says neither is
     listed under "needs a decision". "also a value that
     looks like a password next to it" marks a line with a password typed
     in clear: apply doesn't move it (step 3);
   - **needs a decision**: e-mails with no proposal (whose account, which
     environment);
   - **personal**: addresses on your git e-mail's domain (yours or a
     teammate's). Not test accounts: they get no project variable;
   - **too generic**, checked by hand: Basic Auth and values too short or
     common to look for (a product name, a folder name);
   - **not a login**: git SSH addresses, example and pattern addresses,
     service accounts, ids kept before;
   - **field**: a login block without a login variable;
   - **a login inside a script: change it by hand**: the lines above that
     are in a script, SQL or a data file (anything but `.md` and `.txt`),
     each with `file:line`, `<login-ID>`, the variable it gets and how that
     kind of file reads it at run time. apply saves the value under that
     name like any other, but never edits these files: a backticked name
     there breaks them (the shell runs it as a command, SQL and Python take
     it as literal text). Step 5 changes them, one file at a time.
   A working directory with nothing to do is one line ("ok").
3. **Ask (default in bold), once per working directory with findings.**
   - Will move: "Move these accounts to variables with the proposed names?"
     (in the user's language) with the list of pairs: **Yes** (`--accept
     ID` for each e-mail) / Change the names (`--name ID=NAME` or `--name
     ID:PASSWORD_VAR=NAME` for one pair, `--password ...` for its password
     name) / Show first (`--dry-run`) / Skip. Every account keeps its
     own pair; never one name for two accounts.
   - Each e-mail that needs a decision, in questions of up to four: whose
     account and which environment, then the proposed name
     (`--name ID=NAME`), or **Not a login, leave it** (`--keep ID`, not asked
     again). A known value held by several variables: which of them the
     listed lines are about (`--name ID=NAME`, one of those names).
   - Each line with a password typed in clear: **Move to a variable**
     (suggested): ask which account's password it is and the name (that
     account's `_PASSWORD`, or ask before adding a new one), run
     configure-project `references/testing-knowledge.md`, "Filling in
     missing secrets" for it (the user types the value into the file),
     then open the text file at that line so the user replaces the value
     with the variable name / Leave it for now. Never copy the value
     yourself.
   - Personal addresses: say they are people's addresses, not test
     accounts, and must not go to the team repo: **I'll remove them / replace
     them with a role myself** (open the file at that line; afterwards `--keep ID` only if
     the user decided it may stay) / Leave it for now. No project variable.
   - Each missing login variable: **Add X** (proposed, suggested) / Another
     name. The value is added empty: the user fills it in right after
     step 4.
4. **Do it (runs by itself after the answers).** Per working directory one
   call, with `--dry-run` first when the user asked to see it:
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/plain_logins.py apply --workdir <workDir> --confirmed --accept ID ... --name ID=NAME ... --keep ID ... --add-fields`
   It saves each e-mail under its name and each new password as a copy of
   the shared one (exit 3, nothing written, when a name already holds
   another value: ask for another name), checks they read back the same,
   replaces the values in `.md` and `.txt` files with the names in backticks (and the
   password name on a second account's lines), adds the config fields, an
   empty line in the secrets file for each name with no value yet, a
   `setup.md` row for each new name (whose account, its environment, where
   to get it) and a `log.md` line. Then commit the knowledge as
   configure-project `references/testing-knowledge.md` says for a write.
   **When its output ends with `EMPTY (fill in before anything else)`,
   stop here:** run the `edit` command from that line, say which lines to
   fill and where each value comes from, wait until the user says it's
   done, and check (configure-project `references/testing-knowledge.md`, "Filling in missing secrets", steps 4 to 6). Step 5 only after that.
5. **Scripts (asks, once per file; never automatic).** For each file under
   "a login inside a script" (apply printed them as `script: ... not
   changed`):
   - Read it with
     `python3 -I ~/.claude/skills/updating-qa-agent/scripts/plain_logins.py show-script --workdir <workDir> <file>`
     (logins and secrets masked, a value that looks like a password shown
     as `<value>`; never open the file itself).
   - Propose the change the scan names for its kind, in the user's
     language, as a short before/after of the lines involved: a shell
     script sets `NAME="$(python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py get NAME --workdir "$WORKDIR")"`
     and uses `"$NAME"`; a Python script calls `env_secrets.get("NAME",
     workdir=WORKDIR)` (configure-project `references/testing-knowledge.md`,
     "Hard rules": the working directory from the script's own location);
     SQL takes the login as a parameter or keeps a placeholder with a
     comment naming the variable; JSON or YAML gets a placeholder that the
     script or collection loading it fills from the variable.
   - Ask: **Change it** / Not now (the scan keeps listing it, and publishing
     stops on it).
   - After a yes: replace the line holding the login with
     `plain_logins.py replace-line --workdir <workDir> --file <file> --line N --id ID --text '<new line>' --confirmed`
     (it keeps the indentation and refuses text that holds a login or a
     secret); add the other lines (reading the variable, an import) with a
     normal edit, since they hold no value.
   - Check it and say the result: `bash -n <file>` for a shell script,
     `python3 -m py_compile <file>` for Python,
     `python3 -c "import json,sys; json.load(open(sys.argv[1]))" <file>` for
     JSON. When the check fails, show the error and fix it before the next
     file.
6. **Share (asks, only once no name is empty or the user said "later").**
   When the product's `secrets.source` is `1password`,
   `publishProjectSecrets` decides whether the item is updated now (the
   new login names go to it with the rest of the file).
7. **Show the result.** Run `plain_logins.py scan` again and show per
   working directory: what was replaced, the names added, which scripts
   were changed and which wait, what the user kept, and `python3 environments.example/validate_environments.py`'s
   result.

## Verify

- `plain_logins.py scan` exits 0.
- `python3 environments.example/validate_environments.py` passes (no
  `login` block with `passwordEnv` but no `emailEnv` or `usernameEnv`).
- `env_secrets.py missing --workdir <workDir>` lists only the login names
  the user chose to fill in later.
