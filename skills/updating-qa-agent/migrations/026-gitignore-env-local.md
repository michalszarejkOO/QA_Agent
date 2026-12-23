# 026: the product's .env.local is gitignored, and read only with --workdir

> Since migration 033 the product's secrets file is
> `<workDir>/.env.project.<product>` (e.g. `.env.project.acme`). Where this
> migration says `<workDir>/.env.local`, the scripts it runs already use the
> new file; migration 033, later in the same update, renames an old
> `.env.local`. Your own `~/.claude/environments/.env.local` keeps its name.

## What changed

`<workDir>/.env.local` holds a product's secrets (test-account passwords,
API keys), but setup only gitignored `<workDir>/config/`. A working
directory inside a git repo could therefore commit its secrets. Setup now
gitignores `.env.local` together with `config/`. Also,
`configure-project/scripts/env_secrets.py` no longer looks for the nearest
`.env.local` in the current folder or above it when `--workdir` is missing:
that could pick up the tested app's own `.env.local` (Next.js, Vite). The
project file is read only when the product's working directory is named
(`--workdir <workDir>`, or `workdir=` in Python); without it only the user
file is read.

## Is it needed

Needed if, for any product file in `~/.claude/environments/` (or under
`$CLAUDE_CONFIG_DIR/environments/`), its `workDir` is inside a git repo
(`git -C <workDir> rev-parse --show-toplevel` succeeds) and
`git -C <workDir> check-ignore -q .env.local` fails (exit 1).

## Fresh install

`skip`: a fresh install has no working directory with an unignored
secrets file; configure-project gitignores `config/` and
`.env.project.*` (the product's secrets file, `.env.project.<product>`)
when it writes the product (product-config.md step 9).

## Steps

1. **Find them (runs by itself).** For each distinct `workDir` from the
   product files, run the two checks from "Is it needed". Note the repo root
   and whether `.env.local` is already tracked:
   `git -C <workDir> ls-files --error-unmatch .env.local` (exit 0 means it
   is in the repo already).
2. **Explain and ask (asks, once for all of them).** Say in two lines: the
   product's secrets file `.env.local` sits in a git repo without being
   ignored, so it could be committed; the fix adds one line to that repo's
   `.gitignore`. Show each repo root with the exact line to add (the path of
   `.env.local` relative to the repo root, e.g. `/.env.local` or
   `products/acme/.env.local`). Ask: **Dodaj do .gitignore** / Pokaż mi
   najpierw każdą zmianę / Pomiń (in the user's language).
3. **Write (runs by itself after the yes).** Append the line to each repo's
   `.gitignore` (create it if missing) and show the diff. Don't commit it
   unless the user asks; it is their repo.
4. **Already tracked.** When step 1 found `.env.local` tracked, say so
   plainly: the file stays in the repo's history even once ignored. Offer
   `git -C <repo root> rm --cached <path>` (keeps the file on disk) and
   point out that a value that was ever pushed should be rotated. Run it
   only after a yes; never rewrite history.
5. **Scripts (runs by itself).** Search the product's
   `testing-knowledge/scripts/` and project skill scripts for
   `env_secrets.get(` and `env_secrets.py get|where|names` without a
   workdir. List each one; a script without it now reads only the user file.
   Offer to add `workdir=` (the scripts' own working directory,
   `Path(__file__).resolve().parents[2]`) or `--workdir <workDir>`, and
   commit in that repo after a yes.

## Verify

- For every `workDir` inside a git repo,
  `git -C <workDir> check-ignore -q .env.local` exits 0.
- `python3 -I ~/.claude/skills/configure-project/scripts/env_secrets.py names --workdir <workDir>`
  shows the project file under `project:`.
- `python3 environments.example/validate_environments.py` passes.
