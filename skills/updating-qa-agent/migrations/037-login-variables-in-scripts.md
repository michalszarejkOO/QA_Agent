# 037: scripts where migration 034 put a variable name in place of a login

## What changed

Migration 034's first version (`plain_logins.py apply`) replaced a test
account's login with `` `NAME` `` in every text file of the knowledge,
scripts included. In a Markdown note that is right; in a script it breaks
it without a word: in `` curl -d "username=`ACME_STAGING_ADMIN_EMAIL`" `` the
shell runs the backticked name as a command and sends an empty username,
an SQL file looks for the literal text, a Python script logs in with it.
Now apply rewrites only `.md` and `.txt` files. In a script, SQL or a data
file it still saves the value under its variable, but leaves the line, and
the scan lists it as "a login inside a script: change it by hand", with how
that kind of file reads the variable at run time. This migration finds the
scripts the old apply already changed on this machine and fixes them with
the user, one file at a time.

## Is it needed

Run
`python3 -I ~/.claude/skills/updating-qa-agent/scripts/plain_logins.py check-scripts`
(product configs in `~/.claude/environments/`, or under
`$CLAUDE_CONFIG_DIR/environments/`). Needed when it exits 1: a script, SQL
or data file in `testing-knowledge/`, `domain-knowledge/` or a project
skill has a login variable in backticks on a line that isn't a comment.
Exit 0 ("ok" for every working directory) means not needed. Read-only,
names only, safe to run any number of times.

## Fresh install

`skip`: a fresh install has no script changed by the old apply; its scans
list logins in scripts to change by hand from the start (migration 034,
step 5).

## Steps

Never read, print or repeat a value. The lines this migration changes hold
a variable name, not a login.

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: an earlier update replaced logins with their variable names
   also inside scripts, and in a script that name in backticks doesn't
   work; the fix is to read the variable when the script runs. Nothing
   changes without a yes for each file.
2. **Look (runs by itself).** Run `plain_logins.py check-scripts` and show
   per working directory each `file:line`, the variable and the suggestion
   it prints. A working directory with nothing to fix is one line ("ok").
3. **Ask and fix, once per file (never automatic).** Read the file with
   `plain_logins.py show-script --workdir <workDir> <file>` (logins and
   secrets masked, a value that looks like a password shown as `<value>`;
   never open the file itself) and propose the
   change for its kind as a short before/after, in the user's language
   (the same as migration 034 step 5: a shell script sets
   `NAME="$(python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py get NAME --workdir "$WORKDIR")"`
   and uses `"$NAME"`; Python calls `env_secrets.get("NAME", workdir=WORKDIR)`;
   SQL takes the login as a parameter or keeps a placeholder with a comment
   naming the variable; JSON or YAML gets a placeholder filled from the
   variable where it is loaded). Ask: **Change it** / It's only a mention,
   leave it (a docstring or message naming the variable) / Not now. After a
   yes, edit the lines (they hold no value), then check: `bash -n <file>`,
   `python3 -m py_compile <file>`, or
   `python3 -c "import json,sys; json.load(open(sys.argv[1]))" <file>` for
   JSON, and say the result. When the check fails, show the error and fix
   it before the next file.
4. **Commit (runs by itself).** Commit the changed knowledge as
   configure-project `references/testing-knowledge.md` says for a write,
   with a `log.md` line: "setup: scripts read the login variables at run
   time instead of a backticked name (migration 037)".
5. **Show the result.** Run `plain_logins.py check-scripts` again and show
   what was changed, what the user left as a mention and what waits.

## Verify

- `plain_logins.py check-scripts` lists only the lines the user left as a
  mention or for later.
- Every changed file passes its check (`bash -n`, `py_compile`, a JSON
  parse).
