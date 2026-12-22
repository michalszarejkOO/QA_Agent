# Team knowledge repo

A git repo where a team shares what QA_Agent knows about its products: the
domain knowledge, the testing knowledge and the project skills. Nothing else
from a tester's machine goes there. This file is the contract: the layout,
`products.json`, what is copied out of a working directory and what never is.
Setup, publishing and pulling build on it.

Status: the layout and the templates below are fixed. The setup question,
the sync script, publishing as a pull request and the watcher for
colleagues' pull requests are planned, not built yet; until then nothing in
QA_Agent reads or writes a team repo on its own.

## Rules

- **The working directory is never the team repo.** The agent works in the
  product's `workDir` as always. The team repo is a separate clone (one per
  repo, not per product), used only to send and fetch knowledge. Evidence
  can't reach git by accident.
- **Only knowledge is shared**, per product: `domain-knowledge/`,
  `testing-knowledge/` and `skills/`. Never `qa-evidence/`, `api-runs/`,
  `notes/`, `postman/`, `config/`, `.env.local` or any other file of the
  working directory.
- **No names of products or companies in QA_Agent.** Everything about the
  products comes from the repo's `products.json`.
- **Secrets never go in.** Before every commit run
  `python3 -I ~/.claude/skills/testing-api/scripts/scan_secrets.py` on the
  copied folders and stop on any finding. Secrets live in `.env.local`
  (see [testing-knowledge.md](testing-knowledge.md), "setup.md"); the repo
  only has their names in `setup.md`.
- **Copy files, never git history.** A project skill's own git history may
  hold values removed later; the team repo starts from the files as they are.
- **Pushing is the user's call.** Show what goes out and push only after a
  yes; a shared branch is changed through a pull request.

## Layout

```
<team-repo>/
  products.json        the products in this repo
  README.md            what the repo is and how to join
  .gitignore           allowlist: only the files below are tracked
  <product-folder>/    one per product, also when there is only one
    domain-knowledge/
    testing-knowledge/
    skills/
      <project-skill>/ the product's project skill(s), as in the workDir
```

A product always has its own folder, so adding a second product later
changes nothing for the first.

## products.json

```json
{
  "version": 1,
  "products": [
    {
      "name": "Acme",
      "folder": "acme",
      "jira": { "prefix": "ABC", "site": "acme.atlassian.net" },
      "skills": ["acme"],
      "secrets": {
        "source": "1password",
        "onePassword": { "vault": "Acme QA", "item": "QA_AGENT_ACME_ENV_LOCAL" }
      }
    }
  ]
}
```

- `name`: the product as people say it; setup asks "which of these do you
  work on" with these names.
- `folder`: the product's folder in the repo.
- `jira`: the ticket prefix and site, so a configured product can be matched
  to its entry (checking-qa-agent can then say it isn't linked yet).
- `skills`: the project skill folders under `<folder>/skills/` that setup
  links into `~/.claude/skills/`.
- `secrets` (optional): where a tester gets the product's `.env.local`, the
  same block as the product config's `secrets` (names of the vault and item
  only, never a value). Setup writes it into the new product's config
  without asking and, for `1password`, offers to pull the item, so a new
  tester gets every variable the agent needs in one step. The first tester
  who publishes the product fills it from their config.

## What a working directory maps to

| In the workDir | In the team repo | Shared |
| --- | --- | --- |
| `domain-knowledge/` | `<folder>/domain-knowledge/` | yes |
| `testing-knowledge/` | `<folder>/testing-knowledge/` | yes, `known-issues/` included |
| `skills/<skill>/` | `<folder>/skills/<skill>/` | yes, for the skills in `products.json` |
| `config/`, `.env.local` | none | never |
| `qa-evidence/`, `api-runs/`, `notes/`, `postman/`, anything else | none | never |

The product config records where its knowledge comes from, planned as
`sharedRepo: { url, clone, branch, path, folders }` (`folders` maps other
folder names when a repo uses them; default the same names) plus the commit
of the last sync, which lets a sync tell a local change from a team change
and stop on a file changed on both sides.

## Creating a team repo

When a team has none yet (first tester to share, or "załóż repo wiedzy
zespołu" / "create the team knowledge repo"):

1. The user creates an empty repo on their git host (Bitbucket, GitHub,
   GitLab), or says yes to the agent creating it with the user's token from
   `~/.claude/environments/.env.local`.
2. Clone it next to the working directories (default `~/Projects/<repo>`).
3. Write the skeleton from `assets/team-repo/`: `README.md` (fill the
   placeholders), `gitignore.template` saved as `.gitignore`,
   `products.json` with one entry per product being shared.
4. For each product copy the three folders from its workDir into
   `<folder>/`, then run the secret scan above.
5. Show the file list and the commit, and push only after the user's yes.
