# What's new in QA_Agent

One entry per change a user will notice, written for the people who use QA_Agent,
not for the people who build it. Claude reads the new entries when it offers an
update (the `updating-qa-agent` skill and the update-check hook), so keep them
short and concrete: what you can do now, what works differently, what the update
will ask.

How to add entries: see `CLAUDE.md`, "Changing QA_Agent". One entry per
feature, written before the pull request, not one per commit.

## Unreleased

- When a secret or login has to be typed in by hand, Claude first asks
  once with the list (each name, what it's for, the project file or your
  own: add / rename / skip), then writes the names, opens the file at the
  empty line (in VS Code when you have it, at the exact line) and waits
  until you've filled them in and it has checked, before asking anything
  else. Every step that leaves an empty name says so, and sending the
  project secrets to 1Password stops while one is still empty. A name that
  looks like your own token or e-mail is asked about (yours or the
  project's), and you can add names to your personal list so they never
  go into the project file. Updating test-account logins now keeps a
  shared password's name on lines that name several accounts and writes
  short `setup.md` rows with the right environment.
- Test-account e-mails and usernames no longer sit in plain text in the
  knowledge you share with the team. Every account has its own login
  variable next to its password in the product's `.env.project.<product>`
  (`ACME_STAGE_REVIEWER_EMAIL` with `ACME_STAGE_REVIEWER_PASSWORD`), even
  when two accounts share a value, and `setup.md`, the testing and domain
  knowledge and the project skill name the account by its role and those
  variables. Setup creates both names for every account, also when the
  product keeps its secrets without 1Password, and publishing to the team
  repo stops when a file still holds a login. The update lists every login
  it finds by file and line (never the value), asks which are test
  accounts and under which names, moves them into the secrets file and
  replaces them with the variable names.
- Several tested tickets can now go to the team as one knowledge pull
  request. After a task that changed the knowledge, Claude asks: send now,
  add to the batch and send later, or don't send. The batch stays on your
  machine (each ticket, its date and the files it changed) until you say
  yes; then one pull request lists every ticket and what it changed. After
  3 tasks in the batch Claude asks whether to send it ("later" asks again
  after the next 3), and the first session of the next day reminds you too.
  You can also choose `batch`, where every task joins the batch without a
  question, and say "wyślij paczkę wiedzy" / "send the knowledge batch" any
  time. The update asks "When should Claude offer to send your knowledge to
  the team?" (task-end, batch, next-day or manual) and, for task-end or
  batch, "After how many tasks in the batch should Claude ask to send it?"
  (3 by default, 0 for only the next-day reminder).

- Missing secrets are now filled in with you, not left as a command to
  copy. When a login or key has no value on your machine (the setup check,
  the end of an update, a test stopped at sign-in, or when you say
  "uzupełnij sekrety"), Claude lists the names with what each is for and
  where to get it, and asks whether to add them to the right file (the
  product's `.env.project.<product>`, or your own `.env.local` for your
  personal tokens) and open it, or leave it for later. You type the
  values in your editor and save; Claude checks what's filled in and then
  offers to update the team's 1Password item. An empty line counts as
  missing and is never sent to 1Password. No update question.
- Before a task reads a ticket (a test, a retest, test cases, refinement
  questions, the domain notes), Claude now brings the team's newest
  knowledge for that product, not only when it starts, so a test never
  reads notes a colleague changed an hour ago. When nothing changed it says
  nothing; when something came in you get one line. The update asks "Pull
  the team's changes before every task?" (always, ask, never).
- Two testers adding to the same product no longer block each other. The
  logs (`log.md`) are merged by themselves, keeping both sides' lines by
  date, and open questions are merged one by one: when you and a colleague
  both added a question under the same number, theirs gets the next free
  number and Claude tells you in one line. Answers now carry the tester's
  name (`{user: anna 2026-12-05}`, taken from your git user name). Open
  questions are shared by the whole team: a question can name the tester
  who most likely knows (`Ask: user (anna)`), but everyone sees it and
  anyone who knows may answer. You see your own first, then those asked of
  other testers ("answer if you know"), then the PO's and the team's
  ("answer if you know or already heard it").
- Open domain questions are now reminded for everyone who has to answer
  them, not only you. Besides your own daily reminder, a session start
  says (weekly by default) how many questions wait for the PO and for the
  team, since when, and offers to prepare the list for refinement. A
  question can now wait for a ticket (`- Waits for: ABC-123 (passes QA)`):
  it drops out of the lists, and when the reminder comes Claude reads the
  ticket's status (read-only) and tells you once it has passed QA, so the
  question can be revisited. "Czekamy na ABC-123" is now one of the
  answers to a question, and "zadaj mi pytania domenowe" also brings back
  the parked questions whose ticket has passed. The update asks "How often should I remind
  you about the questions for the PO and the team?" (weekly, daily,
  never).
- The domain knowledge now learns only from what someone has checked. By
  default it takes facts only from tickets that passed QA, by the Jira
  statuses you name for the project (picked from its workflow, or typed),
  and reads each ticket in full with its comments, so a later decision in a
  comment counts. Code on a test branch can hold untested changes, so it
  only confirms what a tested ticket or the spec says, or raises an open
  question; it never makes a fact on its own. Both are per-product settings,
  shared with the team. The update asks, for each product with Jira, "Which
  tickets may the agent learn from?" (passed-qa, done, all, with the
  statuses that mean passed QA) and "How should the agent use the code?"
  (verify, names-only, off). Joining a product from the team repo asks the
  same when the team hasn't set it yet, and the setup check warns about a
  product with Jira that has no answer.
- Login secret names now say whose account they are, not which part of the
  app uses them: `ACME_STAGING_REVIEWER_PASSWORD` instead of
  `ACME_STAGING_BACKOFFICE_PASSWORD`. The agent takes the account from an
  existing `setup.md` row for it, the login's role or its e-mail, and
  always shows each proposed name with the reason and asks before using it.
  Every account gets its own name, even when two accounts share a password
  (two names holding the same value, never one shared name).
  `setup.md` rows say whose account it is and where the config uses it.
  The update lists old names like `..._BACKOFFICE_PASSWORD`, proposes the
  new ones and asks "Rename to the proposed names?"; on yes it renames them
  in the product's secrets file, the configs, `setup.md`, the testing and domain knowledge and the project skill (never
  the product's own repos), and
  offers to update the 1Password item.
- At the start of a ticket test or retest the agent checks who the ticket
  is assigned to. When it's someone else, it asks before any work: work on
  it anyway, take it over after agreeing with that person, or stop. When
  it isn't yours, by default it gives you the link to assign yourself and
  changes nothing in Jira; you can instead let it assign the ticket after
  your yes, through the Atlassian connector or through the Jira API with
  your own API token (then the history shows only you). The update asks
  "How should a ticket be assigned to you at the start of a test?" (link,
  connector, api, never).
- The agent now works as a tester: it follows the agreed test cases, asks
  before doing anything differently (other data, a skipped step, a
  workaround), announces each step against the plan, and treats code and the
  database as a way to predict the app's behavior, never as a reason to change
  the plan. A new read-only agent checks the work at gates: before a test,
  that the scenarios really test the acceptance criteria, that the test data
  is ready in every service and that the environment runs the version under
  test; before the report, the results and every bug candidate. Its findings
  come to you as questions; it changes nothing. Every product's testing
  knowledge now has a data-readiness checklist (services that hold state,
  what a restore brings back, what can't be undone and how to prepare fresh
  data, external providers) that these checks follow and that grows with
  the data problems each ticket hits; the update creates it and offers to
  fill it from what the testing knowledge already says. Handoffs keep your decisions for
  the ticket at the top. The update asks "Should the agent run independent
  checks before a test and before the report?" (auto, ask, never).
- Share what the agent knows about a product with your team through a team
  knowledge repo on any git host (GitHub, Bitbucket, GitLab): the domain
  knowledge, the testing knowledge, the project skills and the product
  config without logins or passwords. Your working directory stays where it
  is; a separate clone is used only to send and fetch, and evidence, notes,
  your local configs, personal values and secrets files never leave your
  machine (only the secret-free `project.json` is shared). When a task changed
  the knowledge (a ticket, test cases, domain notes), Claude offers at its
  very end, once everything is written, to send it as a pull request (only
  after your yes, with a secret check first), shows colleagues' open pull
  requests when it starts, and brings their merged changes into your
  folders. A file changed on both sides is never overwritten: you see both
  versions and decide. When a colleague removes an environment, you're asked
  whether to delete it here too. A new tester answers "Does your team have
  a knowledge repo?", picks the products and gets the folders, the configs
  and the secrets from 1Password in one go. The update asks whether to
  connect a team repo (not now, connect, or create a new one), how
  colleagues' changes arrive (by themselves, ask, only tell, or on request),
  when to offer sending yours (after a ticket, in a batch, the next day, or
  on request), after how many batched tasks to remind you and whether to
  pull before a task. Connecting a repo and creating a new one ask these
  the same way, only the ones you haven't answered yet, and you pick the
  team branch when the repo has several. The team repo can follow your organisation's layout: products
  grouped by team in nested folders (`team-a/acme`) and knowledge folders
  under your team's own names. Its `.gitignore` is kept in step with the
  products by every publish, so only each product's knowledge and
  `project.json` are tracked and notes, evidence or stray files never are.
- Your product's secrets file (`.env.project.<product>` in the working
  directory) is now kept out of git: setup adds `.env.project.*` to
  `.gitignore` next to `config/` when the working directory is inside a git
  repo, and scripts read it only for the product they are told about, never
  an app's own `.env.local` found nearby. The update checks your working
  directories and asks "Add .env.local to .gitignore?" for older installs,
  warns when the file is already in a repo, and
  lists your scripts that need to name the working directory.
- You decide once what the agent does by itself after a test: confirm the
  test environment, publish the API collection, post the Jira comment, file
  bugs, attach screenshots and videos, add lines to the testing knowledge. Each one
  can run by itself, ask, or never happen; a test running in the background
  does the automatic ones and gives you the links, the rest come back as
  drafts. Safety stops (a newer published collection, production, a likely
  duplicate bug, a doubtful result) always ask. The update asks "What should
  the agent do after a test without asking?" (ask, auto, never, or choose per
  action).
- An API collection is published as one package: the collection, the tests
  collection and the environments together, to one place per product
  (1Password, a local folder, both, or Confluence). In 1Password that's one zip
  in one item; the local folder always holds the last published version, and
  your hand edits there are protected. The update moves each product to the new
  setting, asking only when it isn't clear, and lists the old Environments and
  Tests items in 1Password that are no longer updated: archive them yourself
  once everyone on the team has updated. Update before the first publish with
  this version, since older versions can't read the new package.
- Every publish says what changed: the 1Password item's note and the top of
  the collection's description show the new version, when it was published,
  the requests added, removed and changed per folder, and the environment
  variables added, removed or with a new value (names only, never values).
  The tests collection gets its own note in its description, listing only
  the endpoints whose tests changed, not every test request. The rest of
  each description stays as it was.
- After a publish, Claude can also update the collection and environments in
  your Postman app, or keep the folder Bruno has open current, so you don't
  import anything by hand. Names stay the same, so no copy appears, and a
  collection you changed in the app since is never replaced without asking.
  The update asks whether to do this by itself, ask, or leave it to you
  (the default).
- Jira comments: an API ticket gets "QA result" with the endpoint, request and
  response of the happy path, a UI ticket "Checked with status". Screenshots
  sit inside the comment where they belong. The update asks, for each API
  product with its own comment format, whether its comments include the
  endpoint, request and response.
- Testing on a physical phone: you choose whether Wi-Fi or the cable comes
  first, and Claude finds a phone that is actually reachable, waking Wi-Fi
  devices when it can. The update asks this when a product has a mobile app.
- 1Password without Touch ID prompts: a service-account token stored in the
  Keychain lets Claude read and publish on its own (optional).
- Sessions cost less. Test runs (API, app exploration, qa-tester) happen in a
  subagent on Sonnet, so responses, screenshots and diffs no longer stay in
  the main conversation; ask for Opus ("puść na Opusie") when one run needs
  it. Skills load less on every run and Jira tickets are read with lighter
  calls.
- Two limits keep a long conversation in check, and they do different things:
  - Compact (Claude Code, 350k tokens recommended): Claude Code squeezes the
    whole conversation into a summary it writes itself and carries on in the
    same session. You do nothing, but you don't choose what the summary
    keeps, so exact requests, responses, decisions or whether a comment was
    already posted can get lost.
  - Handoff (QA_Agent, 250k tokens by default): Claude saves the state of the
    ticket to `handoff.md` in the ticket's folder: what was checked, the
    findings, decisions, drafts and whether they were posted, open questions
    and the next step. It's a short file (about 80 lines) that points to the
    files holding the details (drafts, test cases, evidence), so Claude reads
    it in seconds. You run `/clear`, and "continue ABC-123" starts a fresh,
    small session from that file. Unlike a compact summary, it's written for
    carrying on with this ticket, so what the next step needs is kept, and
    the file stays after you close Claude Code. "Save the state" does it at
    any time.
  The handoff comes first, so you can start clean before Claude Code compacts.
  Past the handoff limit Claude offers the handoff or saves it on its own, and
  never while an agent is still working. The update asks at what size Claude
  Code should compact, how the handoff should behave (ask, auto or never) and
  at what size, and whether to install a status line that shows the context
  size in colour. The status line shows the real context size even when
  Claude Code compacts earlier than the model's window (it used to show about
  three times too much with a 350k compact limit on a 1M model).
- New skills: retest fixed bugs and reworked tickets ("retest ABC-330"),
  analyse a screen recording or screenshot you point to, and draft the QA
  comment for Jira in your product's format. Every skill now reads the whole
  ticket, comments included, which often change the acceptance criteria. The
  update asks which Jira comment format each product uses.
- Postman no longer loads its 233 tools into every session: syncing with the
  Postman app runs in its own agent, signed in with your Postman API key from
  1Password. The update asks for that key's 1Password reference. Its warning
  lists only the variables the collection really needs. Postman products can
  keep their test cases in a separate tests collection; the update asks
  whether to use one.
- Everything about one ticket is in its folder: test cases, notes, SQL,
  scripts and the handoff. The update offers to move existing ticket files
  there.
- New users get the same setup questions as existing ones, an update shows
  this list before it starts, and the setup wizards say where every suggested
  answer comes from.
- QA_Agent stays the same for every product: a commit to the QA_Agent repo
  that names one of your products (its name, Jira prefix, hosts or vault) is
  stopped with the lines to change, and the setup check lists any such name
  already in the repo. The names come from your own configs.
- Smaller fixes: Jira searches stay small without losing ticket fields, an
  older migration no longer adds a tests item to configs that already have a
  publish target, evidence videos are readable (recorded at the page's real
  size), API defects in bugs are copyable JSON instead of screenshots, retest
  comments cover only the retested ticket, reading a ticket's code never
  moves your checkout, every skill's triggers fit in Claude Code's
  listing, and updating the collection in the Postman app no longer fails
  when a request or saved response has a number or true/false as a header
  value, and a new install's setup asks each preference only once. Adding
  a product later also marks the update questions it just asked, so the
  next update doesn't ask them again. The setup check names missing API
  tokens your settings need (the Jira token for assigning tickets, the team
  repo's token) and mentions 1Password only for products kept there; team
  knowledge pull requests work on GitHub Enterprise and no longer mix up
  products whose folder names start alike.
- The agent learns how each product works. Domain knowledge (concepts, their
  states, rules, roles, integrations and how they connect, every fact with its
  source) lives in `domain-knowledge/` in the product's working directory. It
  is built once from the spec, code, Jira history and QA notes ("zbuduj wiedzę
  domenową dla ABC"), every test run proposes what it learned, and where the
  spec and the app disagree the agent asks instead of learning a bug as a
  rule. Ask "jak działa X" or "co jest powiązane z Y" any time. The update
  asks what to do with what a test learns about the product (ask, auto,
  never) and whether to remind you at start of questions waiting for your
  answer.
- How to test a product moves out of its project skill into
  `testing-knowledge/` in the working directory: environments, logins, test
  data, rules, gotchas, known issues, the scripts and what a new tester needs
  (`setup.md`). The project skill becomes a short map. Files are kept short
  enough for Claude to read them whole, and long data lists are searched
  instead. The knowledge is self-contained, so a teammate can use it as is:
  no paths of one machine and no pointers to your own evidence; reusable SQL
  sits in `sql/` (each recipe with its revert), test files in `files/` and
  scripts in `scripts/`, each with a catalog. When a run repeats a
  multi-step manual task seen before, the agent proposes a script for it.
  The update shows a file-by-file plan for each product and moves
  everything, scripts included, after one yes.
- Known issues and domain notes point to each other: a rule that only holds
  because of a known bug names its known-issue file, and the file names the
  concept back. Known issues keep only what is still broken. When one looks
  fixed, the agent always asks before removing it, whatever your settings,
  and then turns the fixed behaviour into a domain fact and updates the
  workarounds that existed because of the bug. "Jak działa wiedza domenowa"
  or "how does the knowledge work" explains both folders, secrets and
  sharing in one place.
- Secrets have two fixed places: the product's in `.env.project.<product>`
  in its working directory (e.g. `.env.project.acme`), your own tokens
  (Bitbucket, GitLab, the Jira API token) in
  `~/.claude/environments/.env.local`. Only the product's file goes to the
  team's 1Password item, whole; your own tokens stay in your file and never
  go. A personal token found in the product's file stops the push, with
  the command that moves it to your file, and a pull never writes one into
  the product's file. The update renames an older `<workDir>/.env.local`
  to the new name (only after checking it is QA_Agent's and not the app's
  own), gitignores it, and asks "Move these personal tokens to your own
  file?" before moving any; the 1Password item stays the same, so
  colleagues on an older version keep pulling. Scripts read them through one helper
  and never hold a value; `setup.md` lists every name, whether it is the
  product's or yours, and where to get it. The update offers to move secrets
  kept in another repo's env file.
- Test-account logins and passwords leave the product configs: a config
  names the variables (e-mail, username, password, Basic Auth), the values
  live only in the product's `.env.project.<product>`. That file can be kept in one 1Password item in the team's vault, so a
  new tester pulls all its secrets at once; 1Password is the source of
  truth, and a value that differs on both sides is never overwritten without
  your decision. Your own tokens never go to 1Password. A project secret's
  name says which system and environment it belongs to (for example
  `ACME_STAGE_DB_PASSWORD`), and `setup.md` has an Environment column, so
  nobody has to guess what a value is for. The 1Password item is named
  `QA_AGENT_<PRODUCT>_ENV_LOCAL` by default, one per product, holding every
  variable the agent may read for it. The update moves
  each login and password from the config into the product's secrets file (names only, values never
  shown) and asks where each product's secrets come from (1Password, handed
  over by a person, or none), whether to keep the proposed variable names,
  what to do after you add or change a project secret (ask, auto, never),
  and whether to pull from or send to 1Password now (sending always needs
  your yes).

## 1.1.0

- Everything about a product lives in its own working directory: its config,
  test evidence, API runs, reports and a project skill with what Claude has
  learned about it. Nothing lands on the Desktop or in the folder Claude was
  opened in, and Claude can write there from any folder.
- Setup updates itself: after `git pull` the setup re-runs on its own, and
  "update QA_Agent" applies the steps your machine still needs, asking only
  what you have to decide. "Check QA_Agent" prints a health report with a fix
  command for each problem.
- Claude tells you at session start, on the days you pick, when QA_Agent has
  a newer version, shows what's new and updates only after your yes.
- API collections no longer leave the machine with live tokens inside:
  environments are exported separately and published to 1Password (several
  tools per product) or Confluence, only after you confirm, with a warning
  when someone published a newer version.
- Ticket mode in `testing-api` asks which environment to test on instead of
  always using `demo`.
- Confluence publishing and Jira work through Atlassian's own MCP server.
- Web tests run in your normal window size. Figma is the reference for the
  look, not for the window size, so Claude no longer resizes the browser.
- Parallel mobile runs no longer break each other (the shared agent-device
  daemon is never killed).
- Old product files left outside their working directories can be found and
  moved ("gather project files").
- Smaller fixes: Bruno collections run from their own folder, scripts work on
  the macOS system Python, files with live tokens are no longer tracked in git.
