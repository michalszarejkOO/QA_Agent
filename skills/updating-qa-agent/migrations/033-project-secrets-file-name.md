# 033: the product's secrets file is .env.project.<product>

## What changed

A product's secrets used to live in `<workDir>/.env.local`, and your own
tokens in `~/.claude/environments/.env.local`: the same name on two levels.
A personal token (Bitbucket, GitLab, the Jira API token) put into the
product's file went to the team's 1Password item with the next push, and a
colleague's pull wrote it into their project file, where it shadowed their
own. Now the product's file is `<workDir>/.env.project.<product>`, with
`<product>` the config's `product` field in lower case (e.g.
`.env.project.acme`): the name says whose file it is, and `project` in the
middle keeps it apart from the tested app's own `.env.local` or
`.env.<mode>` when the workDir is also the app's repo. Your own file stays
exactly where it is, `~/.claude/environments/.env.local`; sync, push and
pull never touch it.

- `project_secrets.py push` sends exactly the product's
  `.env.project.<product>`, whole. A personal name in it (setup.md level
  `user`, or a known personal token name such as `GITLAB_TOKEN`,
  `BITBUCKET_API_TOKEN`, `JIRA_<SITE>_API_TOKEN`) stops the push, with the
  command that moves it to your own file. `pull` never writes such a name
  into the project file and says so; `status` lists the ones already in the
  item.
- `env_secrets.py add-names ... --user` writes to your own file, and
  `missing` says which file each name goes into, so "fill in the secrets"
  puts your tokens into your file. `env_secrets.py move-to-user` moves
  names without showing a value.
- The 1Password item doesn't change: the same item name
  (`QA_AGENT_<PRODUCT>_ENV_LOCAL` by default) and the same file inside it, so
  colleagues on an older QA_Agent keep pulling.
- The old `<workDir>/.env.local` is no longer read: the scripts and the
  setup check say so while it is still there.

Docs: configure-project `references/testing-knowledge.md`, "setup.md" and
"Sharing project secrets"; `skills/configure-project/scripts/env_secrets.py`.

## Is it needed

Run
`python3 -I ~/.claude/skills/updating-qa-agent/scripts/project_secrets_file.py scan`
(product configs in `~/.claude/environments/`, or under
`$CLAUDE_CONFIG_DIR/environments/`). Needed when it ends with "something
left to do": a working directory has an old `.env.local` and no
`.env.project.<product>`, or both with names only in the old one, a personal
name in the project file, the new file not gitignored inside a git repo, or
product files that still name `.env.local` as the product's file. It ends
with "nothing left to do" otherwise. Safe to run any number of times.

## Fresh install

`skip`: configure-project creates `.env.project.<product>` from the start
and gitignores `.env.project.*` (product-config.md step 9, `env_secrets.py
init --workdir <workDir>`), so a fresh install has no old `.env.local` to
rename.

## Steps

Never read, print or repeat a value: the scripts move values themselves and
print names only.

1. **Explain (runs by itself).** In two or three lines, in the user's
   language: the product's secrets file gets its own name,
   `.env.project.<product>`, so it can't be confused with your own
   `~/.claude/environments/.env.local` or the app's `.env.local`; only that
   file goes to the team's 1Password, whole, and your own tokens never do.
   The 1Password item stays the same. Nothing is moved without a yes.
2. **Look (runs by itself).** Run `project_secrets_file.py scan` and show one
   short table per working directory: new file name, old `.env.local` (and
   whose it looks: `qa-agent`, `mixed`, `unknown`), the names known and not
   known, personal names, the `.gitignore` line. Names only. A working
   directory with nothing to do is one line ("ok").
3. **Rename (asks once for every `qa-agent` file; one question per `mixed`
   or `unknown` file).**
   - `qa-agent` (the file has QA_Agent's header, or every name is one the
     product's configs or `setup.md` know): "Zmienić nazwę `.env.local` na
     `.env.project.<product>` w: ..." (in the user's language) with
     **Zmień nazwę** (suggested) / Pokaż mi najpierw nazwy / Pomiń.
   - `mixed` (some names are QA_Agent's, others not: the workDir is also the
     app's repo and its `.env.local` is shared): show both lists and ask
     **Przenieś tylko nazwy QA_Agent** (suggested, `--only-known`; the app's
     names stay in `.env.local`) / Przenieś cały plik (`--rename`) /
     Pomiń.
   - `unknown` (no name the product knows, no QA_Agent header: likely the
     app's own file): show the names and ask **To plik aplikacji, zostaw go**
     (suggested, `--app-file`: creates an empty `.env.project.<product>`, so
     the scripts stop pointing at `.env.local`) / To sekrety QA_Agent,
     zmień nazwę (`--rename`) / Pomiń.
   - Both files exist (an earlier step of this update already wrote the new
     one): `--rename` adds the names only the old file has and deletes it.
     When a name holds different values in the two files (exit 3), ask per
     name which one works, without showing either: **Nowy plik**
     (`--prefer-new NAME`, suggested: it was written last) / Stary plik
     (`--prefer-old NAME`).
4. **Personal tokens (asks, once per working directory with any).** List
   each personal name with its reason ("setup.md level user", "a personal
   Git host, Figma, Postman or Atlassian token", "your own Jira sign-in").
   Say they never go to the team's 1Password and belong in your own
   `~/.claude/environments/.env.local`. Ask **Przenieś do mojego pliku**
   (suggested, `--move-personal`) / Zostaw (then the push stops until they
   move) / To token zespołu (keep it, and add a `project` row for it to
   `setup.md`, which allows it). A name your own file already holds with
   another value is reported, not moved: ask which one works and rerun with
   `--replace-user NAME`, or open the project file
   (`env_secrets.py edit --workdir <workDir>`) and delete the line.
5. **Git (runs by itself after the yes in step 3).** When the scan shows the
   new file isn't ignored inside a git repo, add `--gitignore`: it appends
   the line (`/.env.project.*`, or `<path from the repo root>/.env.project.*`)
   where migration 026 added `.env.local`, and checks it with
   `git check-ignore`. Leave the `.env.local` line in place (the app may
   need it). Show the diff; don't commit unless the user asks, it is their
   repo.
6. **Do it (runs by itself after the answers).** Per working directory, one
   call with the flags chosen in steps 3 to 5, first with `--dry-run` when
   the user asked to see the names first:
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/project_secrets_file.py apply --workdir <workDir> --rename --move-personal --gitignore`
   It renames with `os.replace` and sets mode 600, verifies a merge reads
   back the same before deleting the old file, and prints names only.
   **When the output ends with `EMPTY (fill in before anything else)`**
   (empty lines carried over from the old file), run the `edit` command
   from that line, say which lines to fill and where each value comes
   from, wait, and check (configure-project `references/testing-knowledge.md`, "Filling in missing secrets", steps 4 to 6) before step 7; "later" leaves
   them empty.
7. **Mentions (asks).** When the scan listed product files that still name
   `.env.local` as the product's file (`testing-knowledge/setup.md`'s
   "Values go into" line, a script's "Add it to .../.env.local" message, the
   project skill), show the `file:line` list and offer to change each to
   `.env.project.<product>` (a mention of your own
   `~/.claude/environments/.env.local`, of another repo's `.env.local` and
   the lines of `log.md`, which is history, stay; the scan doesn't list them). Edit after a yes and add a
   `testing-knowledge/log.md` line ("secrets file renamed to
   .env.project.<product>, migration 033"); when the workDir is a git repo,
   commit there only if the user asks.
8. **1Password (asks).** Say in one line that the 1Password item is
   unchanged (same name, same file inside), so the rename alone needs no
   push and colleagues on an older QA_Agent keep pulling. When the
   product's `secrets.source` is `1password` and the user agrees that
   1Password may ask for approval, run `project_secrets.py status --workdir
   <workDir>` and:
   - report "personal name in the 1Password item" lines: those were pushed
     before this guard; the user removes them from the item in the
     1Password app (whoever added them keeps them in their own file);
   - when it lists names "not in 1Password yet" (often the ones the merge
     in step 6 brought over from the old file, which migration 023 left out
     of its first sync), show `project_secrets.py push --workdir <workDir>
     --dry-run` and ask **Wyślij do 1Password** (suggested) / Nie teraz,
     whatever `publishProjectSecrets` says; push after the yes, and on a
     conflict (exit 3) ask per name (`--onepassword NAME` / `--local
     NAME`);
   - when it says "behind 1Password", offer `project_secrets.py pull
     --workdir <workDir>` the same way;
   - when it lists "empty in 1Password, nobody filled it in", ask whether to
     add those names here and run configure-project
     `references/testing-knowledge.md`, "Filling in missing secrets".
9. **Show the result.** Run `project_secrets_file.py scan` again and show,
   per working directory: the file now used, its mode, names moved to your
   own file, the `.gitignore` line, and anything the user chose to leave.

## Verify

- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/project_secrets_file.py scan`
  ends with "nothing left to do", or only with what the user chose to leave.
- For every working directory: `ls -l <workDir>/.env.project.<product>`
  shows `-rw-------`, and
  `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py names --workdir <workDir>`
  lists it under `project:`.
- `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py personal --workdir <workDir>`
  prints "no personal names", or only names the user kept on purpose.
- Inside a git repo: `git -C <workDir> check-ignore -q .env.project.<product>`
  exits 0.
- `python3 environments.example/validate_environments.py` passes.
