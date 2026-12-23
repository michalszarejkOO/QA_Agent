# {{REPO_NAME}}

What QA_Agent knows about {{PRODUCTS}}: how each product works
(`domain-knowledge/`), how to test it (`testing-knowledge/`) and its project
skills (`skills/`). One folder per product; `products.json` lists them.

Only knowledge lives here. Test evidence, run output, configs and secrets
stay on each tester's machine; `.gitignore` lets nothing else in.

## Join

1. Install QA_Agent ({{QA_AGENT_URL}}) and run its setup.
2. When it asks whether your team has a repo with project knowledge, paste
   this repo's URL and pick the products you work on.
3. Fill `.env.project.<product>` in each product's working directory with the names
   listed in `testing-knowledge/setup.md`, from the places it gives. When
   the product keeps them in 1Password (its `secrets` in `products.json`,
   an item named like `QA_AGENT_<PRODUCT>_ENV_LOCAL`), the setup pulls them
   all at once.

## Changes

Knowledge changes come as pull requests to `{{BRANCH}}`. Never put a password,
token or key in a file here: `setup.md` names a secret and says where to get
it, the value stays in `.env.project.<product>` (or your own
`~/.claude/environments/.env.local` for personal tokens).
