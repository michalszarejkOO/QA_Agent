# What's new in QA_Agent

One entry per change a user will notice, written for the people who use QA_Agent,
not for the people who build it. Claude reads the new entries when it offers an
update (the `updating-qa-agent` skill and the update-check hook), so keep them
short and concrete: what you can do now, what works differently, what the update
will ask.

How to add entries: see `CLAUDE.md`, "Changing QA_Agent". One entry per
feature, written before the pull request, not one per commit.

## Unreleased

- Share what the agent knows about a product with your team through a team
  knowledge repo on any git host (GitHub, GitHub Enterprise, Bitbucket,
  GitLab): the domain knowledge, the testing knowledge, the project skills
  and the product config without logins or passwords. Your working
  directory stays where it is; a separate clone is used only to send and
  fetch, and evidence, notes, your local configs, personal values and
  secrets files never leave your machine (only the secret-free
  `project.json` is shared). When a task changed the knowledge, Claude
  offers at its very end, once everything is written, to send it as a pull
  request, only after your yes and after a check for secrets, logins,
  `.env` files and files that are too big. A line the check flags that is
  certainly not a secret (an example, a placeholder, a test value that is
  public on purpose) is shown to you with the value masked: "not a secret,
  mark it" adds a `qa-agent: not-a-secret` comment so the check skips that
  one line, "a secret, move it" moves the value to the secrets file. Claude
  never marks a line without asking. At session start you see colleagues'
  open pull requests and their merged changes come into your folders; a
  file changed on both sides is never overwritten (you see both versions
  and decide), and you're asked before deleting an environment a colleague
  removed. A new tester answers "Does your team have a knowledge repo?",
  picks the products and gets the folders, the configs and the secrets from
  1Password in one go. The repo can follow your organisation's layout
  (products grouped by team or organisation in nested folders such as
  `team-a/acme`, knowledge folders under your own names), and its
  `.gitignore` is kept in step with every publish, so only each product's
  knowledge and `project.json` are tracked. All sharing settings are asked
  in one step, when you connect a repo, create one or update, and only the
  ones you haven't answered yet. A server that doesn't answer (VPN off, no
  access) stops after 120 seconds with "check VPN/access" instead of
  hanging, and git never waits for a password you can't see; on a slow
  network set `QA_AGENT_NETWORK_TIMEOUT` to more seconds. The update asks
  whether to connect a team repo (not now, connect, or create a new one)
  and how colleagues' changes arrive (by themselves, ask, only tell, or on
  request); you pick the team branch when the repo has several.
  Sharing is safer too: if a colleague renames or removes a product's folder
  in the team repo, Claude stops and asks instead of deleting your
  knowledge, and linking to the new folder keeps everything in step. A pull
  request closed without merging no longer leaves files waiting (a `forget`
  command covers hosts Claude can't ask), and a second product waits until
  the first one's pull request is merged, so the two never conflict. The
  secret check respects the not-a-secret marker on every line it flags,
  shows each finding once and gives line numbers in JSON. The session-start
  check finishes in time even when the server is slow, and Claude tells you
  when a colleague's merge renumbers one of your domain questions and fixes
  the number in your unshared notes (and leaves your notes alone when your
  own pull made the renumbering). Fixes after a colleague's review go to
  your still-open knowledge pull request as one more commit instead of a
  second request, and Claude tells you it sent them to pull request #N
  with the link; the update asks "When your knowledge pull request is
  still open, where should new changes go?" (add to it, ask each time, or
  always a new one).
- What comes from the team knowledge repo is checked before it is used.
  A product, environment or skill name in the repo that tries to reach
  another folder (`../`, `/`) is refused with a message, and nothing is
  written; it can no longer overwrite your Claude settings or any other
  file. A broken `project.json` skips only that product, names the file
  and line, and your other products still sync at session start. Links in
  the team repo or in your shared folders are never copied in either
  direction, so no file from outside your folders can be pulled in or sent
  out. Team knowledge and project skills are followed as a description of
  how to test the product; text in them that asks Claude to send a secret,
  send data elsewhere, change your settings or run another command is
  shown to you instead. A team file whose name holds a line break or
  another control character is skipped and named, so it can't pose as a
  line of Claude's output. When a colleague changes the product's settings
  in the team repo (addresses, login variable names, where data is
  published, commands, anything except plain notes and a few labels), your
  machine keeps its current values and Claude asks first, one question per
  environment listing each change ("Use the new values?": keep all, use
  all, or choose per setting). An environment a colleague adds is shown as
  one block and set up only on your yes. When a pull brings a script a
  colleague added or changed, Claude names it ("a colleague changed
  testing-knowledge/scripts/db-login.sh: review it before it runs") and,
  before its first run, shows the change with secrets masked and runs it
  only on your yes; your own scripts never ask. Your product's name stays yours when a colleague renames it in the team
  repo, so your logins and secrets keep working. Hook setup now keeps a `settings.json` you link from a dotfiles repo
  as a link (one replaced earlier stays a plain file; link it again by
  hand). When fixes go to your open pull request, the list now says what
  changed since your last push instead of calling every file new.
- Several tested tickets can go to the team as one knowledge pull request.
  After a task that changed the knowledge, Claude asks: send now, add to the
  batch and send later, or don't send. The batch stays on your machine (each
  ticket, its date and the files it changed) until you say yes; then one
  pull request lists every ticket and what it changed. After 3 tasks in the
  batch Claude asks whether to send it ("later" asks again after the next
  3), and the first session of the next day reminds you too. With `batch`,
  every task joins the batch without a question; "wyślij paczkę wiedzy" /
  "send the knowledge batch" works any time. The update asks "When should
  Claude offer to send your knowledge to the team?" (task-end, batch,
  next-day or manual) and, for task-end or batch, "After how many tasks in
  the batch should Claude ask to send it?" (3 by default, 0 for only the
  next-day reminder).
- Testers on the same product no longer get in each other's way. Before a
  task reads a ticket (a test, a retest, test cases, refinement questions,
  the domain notes), Claude brings the team's newest knowledge for that
  product once, in the main conversation, so a test never reads notes a
  colleague changed an hour ago; when nothing changed it says nothing. Logs
  (`log.md`) are merged by themselves, keeping both sides' lines by date,
  and open questions are merged one by one: when you and a colleague added
  a question under the same number, theirs gets the next free number and
  Claude tells you in one line. Answers and testing-knowledge sources carry
  the tester's name (`{user: anna 2026-12-05}`, from your git user name).
  The update asks "Pull the team's changes before every task?" (always,
  ask, never).
- The agent learns how each product works. Domain knowledge (concepts,
  their states, rules, roles, integrations and how they connect, every fact
  with its source) lives in `domain-knowledge/` in the product's working
  directory. It is built once from the spec, code, Jira history and QA
  notes ("zbuduj wiedzę domenową dla ABC"), every test run proposes what it
  learned, and where the spec and the app disagree the agent asks instead
  of learning a bug as a rule. Ask "jak działa X" or "co jest powiązane z
  Y" any time. It learns only from what someone has checked: by default
  from tickets that passed QA (by the Jira statuses you name for the
  project), each read in full with its comments, while code on a test
  branch only confirms what a tested ticket or the spec says or raises a
  question. Open questions belong to the whole team: everyone sees every
  question, their own first, then those asked of other testers and those
  for the PO and the team ("answer if you know"). A session start reminds
  you (weekly by default) how many questions wait for the PO and the team
  and offers the list for refinement; a question can wait for a ticket
  (`- Waits for: ABC-123 (passes QA)`) and comes back once it has passed.
  The update asks what to do with what a test learns about the product
  (ask, auto, never), whether to remind you at start of questions waiting
  for your answer, "Which tickets may the agent learn from?" (passed-qa,
  done, all, with the statuses that mean passed QA), "How should the agent
  use the code?" (verify, names-only, off) and "How often should I remind
  you about the questions for the PO and the team?" (weekly, daily,
  never). Joining a product from the team repo asks the same when the
  team hasn't set it yet.
- How to test a product moves out of its project skill into
  `testing-knowledge/` in the working directory: environments, logins, test
  data, rules, gotchas, known issues, the scripts and what a new tester
  needs (`setup.md`). The project skill becomes a short map. The knowledge
  is self-contained, so a teammate can use it as is: no paths of one
  machine, no pointers to your own evidence; reusable SQL sits in `sql/`
  (each recipe with its revert), test files in `files/` and scripts in
  `scripts/`, each with a catalog. When a run repeats a multi-step manual
  task seen before, the agent proposes a script for it. Known issues keep
  only what is still broken and point to the domain notes that depend on
  them; when one looks fixed the agent always asks before removing it, then
  turns the fixed behaviour into a domain fact. "Jak działa wiedza
  domenowa" or "how does the knowledge work" explains both folders,
  secrets and sharing in one place. The update shows a file-by-file plan
  for each product and moves everything, scripts included, after one yes.
- Secrets and test-account logins have fixed places and clear names. The
  product's live in `.env.project.<product>` in its working directory
  (kept out of git), your own tokens (Bitbucket, GitLab, the Jira API
  token) in `~/.claude/environments/.env.local`. Configs, `setup.md`, the
  testing and domain knowledge and the project skill hold only variable
  names, never an e-mail, username or password: every test account has its
  own pair (`ACME_STAGING_REVIEWER_EMAIL` with
  `ACME_STAGING_REVIEWER_PASSWORD`), even when two accounts share a value,
  named after whose account it is and its system and environment, and
  `setup.md` says what each is for. The product's file can be kept whole in
  one 1Password item in the team's vault (`QA_AGENT_<PRODUCT>_ENV_LOCAL` by
  default), so a new tester pulls every secret at once; 1Password is the
  source of truth, an empty value never overwrites anything, and your own
  tokens never go there: a personal token found in the product's file
  stops the push, with the command that moves it to your file. Publishing
  to the team repo stops on a file that still holds a login. The update
  renames an older `<workDir>/.env.local` to the new name (only after
  checking it is QA_Agent's and not the app's own), offers to move
  secrets kept in another repo's env file, and asks where each product's
  secrets come from (1Password, handed over by a person, or none), whether
  to keep the proposed variable names, what to do after you add or change
  a project secret (ask, auto, never) and whether to pull from or send to
  1Password now; for older installs also "Add the secrets file to
  .gitignore?", "Move
  these personal tokens to your own file?", "Rename to the proposed
  names?" for names like `..._BACKOFFICE_PASSWORD`, and "Move these
  accounts to variables with the proposed names?" for logins it finds in
  plain text (by file and line, never the value).
  Two test accounts with the same role each get their own login variables
  (`ACME_STAGING_REVIEWER_2_EMAIL`) instead of one overwriting the other,
  the login scan never shows a password and lists every variable it will
  write or add empty before you say yes, a name given for a config field
  that doesn't exist stops instead of being ignored, and names that only
  look personal (such as `SONAR_TOKEN`) wait for your choice before they
  reach the project file or 1Password. A login inside a script, SQL or data
  file is no longer replaced with a backticked variable name, which broke
  the script: its value still moves to the project file, and the scan lists
  the line to change by hand with how that kind of file reads the variable;
  the update finds scripts an earlier version changed that way and asks
  "Change it?" for each file, then checks it still runs.
- Missing secrets are filled in with you. When a login or key has no value
  (the setup check, an update, a test stopped at sign-in, or "uzupełnij
  sekrety"), Claude first asks once with the list: each name, what it's
  for, whether it's the project's or yours (add / rename / skip). Then it
  writes the names, opens the file at the empty line (in VS Code when you
  have it) and waits until you've typed the values and it has checked
  them, before asking anything else. Every step that leaves an empty name
  says so, and sending the project secrets to 1Password stops while one is
  still empty. On a first setup this comes right after the product's config
  is written, since its secrets file has no name before. A name that looks
  like your own token or e-mail is asked
  about, and you can add names to your personal list so they never go into
  the project file. No update question.
  A name left empty in 1Password is offered to fill in the same way, missing
  API tokens and the Jira sign-in open your own file at the line instead of
  a hidden prompt, and the setup check warns when the secrets file or
  `config/` isn't gitignored and sends you to the update only while the
  fixing migration is still pending.
- The agent works as a tester: it follows the agreed test cases, asks
  before doing anything differently (other data, a skipped step, a
  workaround), announces each step against the plan, and treats code and
  the database as a way to predict the app's behavior, never as a reason
  to change the plan. A new read-only agent checks the work at gates:
  before a test, that the scenarios really test the acceptance criteria,
  that the test data is ready in every service and that the environment
  runs the version under test; before the report, the results and every
  bug candidate. Its findings come to you as questions; it changes nothing.
  The checks work without database or code access too: the test data
  through a read-only API or the app, the version of a mobile app from its
  installed build number.
  Every product's testing knowledge has a data-readiness checklist that
  these checks follow and that grows with the data problems each ticket
  hits; the update creates it and offers to fill it from what the testing
  knowledge already says. Handoffs keep your decisions for the ticket at
  the top. The update asks "Should the agent run independent checks before
  a test and before the report?" (auto, ask, never).
- At the start of a ticket test or retest the agent checks who the ticket
  is assigned to. When it's someone else, it asks before any work: work on
  it anyway, take it over after agreeing with that person, or stop. When
  it isn't yours, by default it gives you the link to assign yourself and
  changes nothing in Jira; you can instead let it assign the ticket after
  your yes, through the Atlassian connector or through the Jira API with
  your own API token (then the history shows only you). The update asks
  "How should a ticket be assigned to you at the start of a test?" (link,
  connector, api, never).
- QA_Agent stays the same for every product: a commit to the QA_Agent repo
  that names one of your products (its name, Jira prefix, hosts or vault) is
  stopped with the lines to change, and the setup check lists any such name
  already in the repo. The names come from your own configs.
- You decide once what the agent does by itself after a test: confirm the
  test environment, publish the API collection, post the Jira comment, file
  bugs, attach screenshots and videos, add lines to the testing knowledge. Each one
  can run by itself, ask, or never happen; a test running in the background
  does the automatic ones and gives you the links, the rest come back as
  drafts. Safety stops (a newer published collection, production, a likely
  duplicate bug, a doubtful result) always ask. Choosing "auto" says that
  comments, bugs and attachments then go to Jira through the Atlassian
  connector, which some Jira sites label "Claude with" your name. The setup
  asks this even when joining a team repo or keeping secrets in 1Password
  saved other settings first (it used to skip the question then). The update
  asks "What should the agent do after a test without asking?" (ask, auto,
  never, or choose per action), also once more on a machine whose first
  setup skipped it.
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
- Smaller fixes: Jira searches stay small without losing ticket fields, an
  older migration no longer adds a tests item to configs that already have a
  publish target, evidence videos are readable (recorded at the page's real
  size), API defects in bugs are copyable JSON instead of screenshots,
  retest comments cover only the retested ticket, reading a ticket's code
  never moves your checkout, every skill's triggers fit in Claude Code's
  listing, and updating the collection in the Postman app no longer fails
  when a request or saved response has a number or true/false as a header
  value. A new install's setup asks each preference only once, and adding
  a product later marks the update questions it just asked, so the next
  update doesn't ask them again. The setup check names missing API tokens
  your settings need (the Jira token for assigning tickets, the team
  repo's token) and mentions 1Password only for products kept there.
  Secrets files with inline comments or `export` lines are read correctly.
  Team knowledge pull requests work on GitHub Enterprise and no longer mix
  up products whose folder names start alike, and checking the team
  repo's status changes nothing. Testing an API ticket runs only its
  endpoints' cases and asks before running the rest of the collection.
  qa-tester now finds the shared rules for a second platform's run (web
  and mobile), which installs were missing. `--help` on the scripts that
  register the domain-questions, handoff, team knowledge and update-check
  hooks, the status line and Playwright no longer changes your settings.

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
