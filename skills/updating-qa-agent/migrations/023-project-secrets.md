# 023: logins and passwords out of the configs, project secrets shareable through 1Password

> Since migration 033 the product's secrets file is
> `<workDir>/.env.project.<product>` (e.g. `.env.project.acme`); before it,
> it was `<workDir>/.env.local`. The scripts this migration runs use the new
> file. An old `<workDir>/.env.local` is not read: migration 033, later in
> the same update, merges it into the new file, so steps 6 and 7 below wait
> for it. Your own `~/.claude/environments/.env.local` keeps its name.

## What changed

Test-account logins and passwords sat in plain text in the product configs
(`surfaces.<surface>.login.email`, `surfaces.<surface>.login.username`,
`surfaces.<surface>.login.password`, `basicAuth.username`,
`basicAuth.password`), so login data lived in two places (the config and
the product's secrets file) and the config could never be shared. Now a config
holds only the variables' names, `emailEnv` / `usernameEnv` / `passwordEnv`
(e.g. `"emailEnv": "ACME_STAGING_REVIEWER_EMAIL"`,
`"passwordEnv": "ACME_STAGING_REVIEWER_PASSWORD"`: the name says whose
account it is, see migration 028), the values live only in
`<workDir>/.env.project.<product>` (and the product's 1Password item,
below), and runs
read them with `env_secrets.py get NAME --workdir <workDir>` right before
typing them. The validator rejects a `password` left anywhere in a config
and an `email` or `username` left in a `login` or `basicAuth` block.

Each product also says where a tester gets its secrets, in a new top-level
`secrets` block (the same in every environment file of the product):
`1password` (one Secure Note item in the team's vault holds the product's
secrets file; `configure-project/scripts/project_secrets.py` pulls it into
`<workDir>/.env.project.<product>` and pushes changes back, names only, never
overwriting a value that differs without a decision), `manual` (a person
hands the values over; `setup.md` says who) or `none`. A new preference,
`publishProjectSecrets` (`ask` / `auto` / `never`), decides what happens
after a project secret is added or changed. The user's own
`~/.claude/environments/.env.local` never goes to 1Password.

## Is it needed

Needed if any holds:
- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py scan`
  prints a finding (a `password` key in a product config, or an `email` or
  `username` in a `login` or `basicAuth` block);
- a product file in `~/.claude/environments/` (or under `$CLAUDE_CONFIG_DIR`)
  has no `secrets` block;
- a product's `secrets.source` is `1password` and
  `preferences.py show` lists `publishProjectSecrets` as `(default)`.

## Fresh install

`skip`: a fresh install has no login or password in a config, and
configure-project asks the same questions: product-config.md step 4 writes
`emailEnv` / `usernameEnv` / `passwordEnv` and asks how each value reaches
`.env.project.<product>`, step 7b asks where project secrets
come from and `publishProjectSecrets`, and step 9 pulls from 1Password.

## Steps

Run every command with the real paths; never print, paste or repeat a
login or a password. The scripts compare and move values themselves.

1. **Explain (runs by itself).** Say in three or four lines: test-account
   logins (e-mail, username) and passwords no longer sit in the product
   configs; each config names a variable and the value stays only in the
   product's `<workDir>/.env.project.<product>`, so the config can be shared and a login
   lives in one place. Each product also gets a
   setting for where a new tester gets its secrets, so with 1Password a new
   person on the team pulls them all at once.
2. **Find the logins and passwords (runs by itself).** Run
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py scan`
   and show its findings as one table per product: file, field, `value` or
   `placeholder (no value yet)`, proposed variable name, and its reason (a
   `setup.md` row for the same account is reused; otherwise the account's
   role from the config or the e-mail; "ask whose account it is" when
   nothing says, with the surface name only as a fallback), plus a name
   taken by a different value. Every account gets its own variable: two
   accounts with the same password become two names with the same value,
   never one shared name.
   Never a value. No findings: say so and go to step 3 for products without
   a `secrets` block.
3. **Where project secrets come from (asks once per working directory;
   tappable, default in bold).** Skip a product whose configs already share
   a `secrets` block. Ask as `configure-project` product-config.md step 7b
   does, "Where does a new person on the team get the project's secrets?" (in the user's
   language): **1Password** (suggested when the product publishes its
   collection to 1Password, `api.publish.onePassword`; otherwise **manual**
   is suggested), `manual`, `none` (not when step 2 found logins for it).
   For 1Password ask the vault (default: `api.publish.onePassword.vault` from
   the product config, say so; otherwise `op.sh vault list --format json`)
   and the item (default `QA_AGENT_<PRODUCT>_ENV_LOCAL`, e.g.
   `QA_AGENT_ACME_ENV_LOCAL`: one per product, holding every variable
   QA_Agent may read for it); look it up with
   `~/.claude/skills/testing-api/scripts/op.sh item list --vault "<vault>" --format json`
   (say 1Password asks for approval) and remember whether it exists. If `op`
   is missing, install it as product-config.md step 5 says. Show
   `python3 -I ~/.claude/skills/configure-project/scripts/project_secrets.py configure --workdir <workDir> --source <source> [--vault "<vault>" --item "<item>"] --dry-run`,
   then run it without `--dry-run`.
4. **Variable names (asks once per product; default: the proposed names).**
   Always ask, never apply names silently. Show the product's rows from
   step 2 with each name's reason; for a row marked "ask whose account it
   is", ask whose login it is first and propose `<PRODUCT>_<ENV>_<ROLE>_...`
   from the answer (a login names the account, never the part of the app;
   configure-project testing-knowledge.md, setup.md). Then ask: **Use these
   names** / **I want to change them** (take the new names, e.g. one name for an
   account shared by every environment, and show the list again). Then show
   `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py apply --product <product> [--name <file>:<field>=<NAME>]... --where "<where to get it>" --dry-run`
   and, after the yes, run it with `--confirmed` instead of `--dry-run`
   (without it the script refuses to write). `--where` is the "Where to get it" text
   for the new `setup.md` rows: with 1Password `1Password, item "<item>"
   (vault <vault>)`; with `manual` ask whom (one question, default "ask the
   QA lead", a guess). The script saves each value in
   `<workDir>/.env.project.<product>` (mode 600) unless the variable already holds it, checks it reads back the
   same, replaces `email` / `username` / `password` with `emailEnv` /
   `usernameEnv` / `passwordEnv` in the config (the real file
   in `<workDir>/config/`, the link stays), and adds the `setup.md` rows and
   a `log.md` line. Exit 3 lists a variable that already holds a different
   value: ask for another name and run again; nothing changed for that
   product. A product without `testing-knowledge/setup.md` (migration 022
   deferred): the script says which names wait; tell the user they get
   their rows when the testing knowledge is built (the configs keep them
   listed by name), and don't stop. Placeholders (`REPLACE_ME`) get
   a name and an empty line in the project file. **When the output ends
   with `EMPTY (fill in before anything else)`, stop here:** run the
   `edit` command from that line, say which lines to fill and where each
   value comes from, wait, and check (configure-project `references/testing-knowledge.md`, "Filling in missing secrets", steps 4 to 6) before step 5. If the
   working directory is a git repo, commit only the `testing-knowledge/`
   files (`Testing knowledge: secret names from the product config`), never
   `config/` or a secrets file; never push.
5. **After a project secret changes (asks only when a product's source is
   `1password` and `preferences.py show` lists `publishProjectSecrets` as
   `(default)`; tappable, default in bold).** "What should happen when you add or
   change a project secret?" (in the user's language): **ask** (show the names and ask before
   updating the 1Password item), `auto` (update it by itself; a conflict
   still asks), `never` (only remind that the item lacks them). Save with
   `python3 -I ~/.claude/skills/configure-project/scripts/preferences.py set publishProjectSecrets <value>`.
6. **First sync with 1Password (asks per product with source `1password`;
   default: not now).** First, when the working directory still has an old
   `<workDir>/.env.local` (any script prints "note: ... .env.local is not
   read"), don't sync here: its names aren't in the new file yet, so a push
   would leave them out and `missing` would ask for values the user already
   has. Say migration 033 merges it later in this update and offers the push
   there; skip steps 6 and 7's `missing` for that working directory.
   Otherwise say that 1Password asks for approval, then run
   `project_secrets.py status --workdir <workDir>` and show its table (names
   only).
   - **The item exists** (a teammate migrated first): offer **Pull
     now** (suggested) / **Not now**. On yes run `project_secrets.py pull
     --workdir <workDir>`; for each name it lists (exit 3), ask whether to
     keep 1Password's value (suggested: it's the source of truth) or this
     machine's, and run it again with `--onepassword NAME` /
     `--local NAME`. Then, if `status` still shows names "not in 1Password
     yet", offer the push below.
   - **No item yet, or names only here:** show `project_secrets.py push
     --workdir <workDir> --dry-run` (which names go up: every name of the
     project file with a value; an empty name stops it until it is filled
     in, and a personal name, or one that looks personal, stops it until
     the user moves it to their own file or says it is the project's) and ask **Not now** (suggested) /
     **Send to 1Password**. Push only after that explicit yes, whatever
     `publishProjectSecrets` says. On a conflict (exit 3) ask per name and run
     it again with `--onepassword NAME` / `--local NAME`. Show the item and
     its new version.
7. **Validate and show the result (runs by itself).** Run
   `python3 environments.example/validate_environments.py` from the repo root
   and `config_passwords.py scan` (it must print no finding), then
   `env_secrets.py missing --workdir <workDir>` per product (not while an
   old `.env.local` waits for migration 033, step 6) and `ls -l
   <workDir>/.env.project.<product>`. Show per product: the fields that now hold
   `emailEnv` / `usernameEnv` / `passwordEnv` with their names, the
   `secrets` source, and whether 1Password was synced. Names still missing
   on this machine are not only listed: ask **Fill in now** (suggested)
   / Later, and on yes run configure-project
   `references/testing-knowledge.md`, "Filling in missing secrets" (the
   add-names or edit command `missing` prints, the user types the values,
   check names only).

## Verify

- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/config_passwords.py scan`
  prints "no logins or passwords in the product configs".
- `python3 environments.example/validate_environments.py` passes.
- Every product file has a `secrets` block, the same within one working
  directory (the validator checks it).
- `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py where NAME... --workdir <workDir>`
  finds every `emailEnv`, `usernameEnv` and `passwordEnv` name of the
  product, or the user said to fill the rest in later.
- Each `<workDir>/.env.project.<product>` that got values shows
  `-rw-------` in `ls -l`.
- With any `1password` source, `preferences.py show` lists
  `publishProjectSecrets` with the chosen value.
- `python3 -I ~/.claude/skills/updating-qa-agent/scripts/check_setup.py --full`
  shows no "a login or password is written in the config" and no "where project
  secrets come from isn't set" line.
