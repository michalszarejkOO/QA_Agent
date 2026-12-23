#!/usr/bin/env bash
# Symlinks this repo's skills/agent into ~/.claude/ so Claude Code picks them up
# from any project on this machine, while this repo stays the single source of
# truth (edit here, or edit through the symlink — same file either way).
# Also creates ~/.claude/environments/ (the index of product configs) and the
# repo's `environments` link to it, removes product-config symlinks whose
# project folder is gone, and installs the 1Password CLI (op) if a product
# publishes to 1Password (or keeps its project secrets there) and it's missing.
#
# Safe to re-run: already-correct symlinks are left alone, anything else in the
# way is backed up to <path>.bak before the symlink is created.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
ENV_DIR="$CLAUDE_DIR/environments"

link() {
  local src="$1" dest="$2"
  if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ]; then
    echo "ok:      $dest"
    return
  fi
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo "backing up existing $dest -> $dest.bak"
    rm -rf "$dest.bak"
    mv "$dest" "$dest.bak"
  fi
  mkdir -p "$(dirname "$dest")"
  ln -s "$src" "$dest"
  echo "linked:  $dest -> $src"
}

for skill_dir in "$REPO_ROOT"/skills/*/; do
  name="$(basename "$skill_dir")"
  link "$REPO_ROOT/skills/$name" "$CLAUDE_DIR/skills/$name"
done

for agent in "$REPO_ROOT"/agents/*.md; do
  link "$agent" "$CLAUDE_DIR/agents/$(basename "$agent")"
done

# Skills that were renamed or merged away. Their old links point at folders that
# no longer exist; remove them when they're dangling (never a real folder or a
# working link). Add a name here whenever a skill folder is removed or renamed.
RETIRED_SKILLS="testing-bruno-api testing-mobile-apps"
for name in $RETIRED_SKILLS; do
  old="$CLAUDE_DIR/skills/$name"
  if [ -L "$old" ] && [ ! -e "$old" ]; then
    rm "$old"
    echo "removed: $old (retired skill)"
  fi
done

# Product configs live in each project's <workDir>/config/; ENV_DIR only holds
# symlinks to them (plus the shared atlassian-connectors.json, evidence.json, qa-agent-updates.json,
# postman.json, qa-agent-preferences.json, handoff.json; project-repo.json only
# from an older QA_Agent, which migration 024 removes).
mkdir -p "$ENV_DIR"
link "$ENV_DIR" "$REPO_ROOT/environments"
# The user's own secrets (tokens used in every project), readable only by them.
python3 -I "$REPO_ROOT/skills/configure-project/scripts/env_secrets.py" init | grep -v '^exists:' || true
for cfg in "$ENV_DIR"/*.json; do
  if [ -L "$cfg" ] && [ ! -e "$cfg" ]; then
    echo "removed: $cfg (dangling, pointed at $(readlink "$cfg"))"
    rm "$cfg"
  fi
done

# Git hooks in .githooks/ re-run this script after every pull or branch switch
# and say when the setup needs an update. Git never installs hooks by itself, so
# this one-time setting is what turns them on.
if git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  current_hooks="$(git -C "$REPO_ROOT" config --get core.hooksPath || true)"
  if [ "$current_hooks" = ".githooks" ]; then
    echo "ok:      git hooks (.githooks) enabled"
  elif [ -z "$current_hooks" ]; then
    git -C "$REPO_ROOT" config core.hooksPath .githooks
    echo "linked:  git hooks enabled (core.hooksPath=.githooks): pulls and branch switches now re-run setup.sh, commits are checked for product names"
  else
    echo "skipped: git hooks: core.hooksPath is already '$current_hooks'; call .githooks/qa-agent-sync from your own hooks"
  fi
fi

# Playwright MCP starts through a wrapper that keeps its automatic output files
# out of whatever folder Claude was opened in.
echo
if command -v claude >/dev/null 2>&1; then
  python3 -I "$REPO_ROOT/skills/testing-apps/scripts/register_playwright_mcp.py"
else
  echo "skipped: Playwright MCP registration ('claude' CLI not on PATH); run"
  echo "         skills/testing-apps/scripts/register_playwright_mcp.py once it is"
fi

# Tell the user when the QA_Agent repo has new changes: a SessionStart hook in the
# user settings checks at most once a day, whatever folder Claude is opened in.
# It only informs; updating stays the user's call.
echo
python3 -I "$REPO_ROOT/skills/updating-qa-agent/scripts/register_update_hook.py" || true

# Keep products linked to a team knowledge repo in step (sharing-qa-projects):
# colleagues' knowledge and their open pull requests at session start. Silent
# until a product config has a sharedRepo block.
python3 -I "$REPO_ROOT/skills/sharing-qa-projects/scripts/register_sync_hook.py" || true

# Point out when a conversation grows large, so the work can be handed off to a
# fresh session (session-handoff skill). What it does is set in
# environments/handoff.json (ask / auto / never).
python3 -I "$REPO_ROOT/skills/session-handoff/scripts/register_handoff_hook.py" || true
# Remind of the domain knowledge's open questions (building-domain-knowledge):
# the user's at most once a day (askDomainQuestions: ask / auto / never), the
# PO's and team's weekly (remindPoTeamQuestions: weekly / daily / never).
python3 -I "$REPO_ROOT/skills/building-domain-knowledge/scripts/register_questions_hook.py" || true
# The context status line (ctx turns yellow at the handoff threshold, red 20k
# later), only for those who chose it ("statusLine": "qa-agent" in handoff.json).
if [ "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("statusLine",""))' "$ENV_DIR/handoff.json" 2>/dev/null)" = "qa-agent" ]; then
  python3 -I "$REPO_ROOT/skills/session-handoff/scripts/register_statusline.py" || true
fi

# The 1Password CLI is required once a product publishes its API collection with
# its environments (which hold tokens) to 1Password (api.publish.target), or keeps
# its project secrets (.env.project.<product>) in a 1Password item (secrets.source).
# configure-project and migrations 006 and 023 install it when that's chosen; this
# keeps it installed. Setups without such a product (e.g. UI testing only) don't need it.
needs_op=$(python3 -I - "$ENV_DIR" <<'PY'
import json, sys
from pathlib import Path
for f in Path(sys.argv[1]).glob("*.json"):
    try:
        data = json.loads(f.read_text())
        pub = (data.get("api") or {}).get("publish") or {}
        secrets = data.get("secrets") or {}
    except (ValueError, OSError, AttributeError):
        continue
    publishes = "1password" in str(pub.get("target", "")) or "1password" in (pub.get("collection"), pub.get("environments"))
    keeps_secrets = isinstance(secrets, dict) and secrets.get("source") == "1password"
    if publishes or keeps_secrets:
        print("yes")
        break
PY
)
echo
if [ -z "$needs_op" ]; then
  :
elif command -v op >/dev/null 2>&1; then
  echo "ok:      1Password CLI ($(op --version 2>/dev/null))"
elif [ -n "${QA_AGENT_HOOK:-}" ]; then
  # Run from a git hook: never install anything in the middle of a pull.
  echo "missing: 1Password CLI (op), required by a product that uses 1Password; run ./setup.sh"
elif command -v brew >/dev/null 2>&1; then
  echo "installing: 1Password CLI (brew install --cask 1password-cli)"
  if brew install --cask 1password-cli; then
    echo "installed: 1Password CLI. Turn on its sign-in once: 1Password app > Settings >"
    echo "           Developer > Integrate with 1Password CLI, then run 'op vault list'."
  else
    echo "FAILED:  1Password CLI install; run 'brew install --cask 1password-cli' yourself"
  fi
else
  echo "missing: 1Password CLI (op), required by a product that uses 1Password. Install it from"
  echo "         https://developer.1password.com/docs/cli/get-started/ (or via Homebrew),"
  echo "         then turn on 1Password app > Settings > Developer > Integrate with 1Password CLI."
fi

echo
echo "Skills and agents linked into $CLAUDE_DIR, and $ENV_DIR is ready."

product_files=$(find "$ENV_DIR" -maxdepth 1 -name '*.json' \
  ! -name atlassian-connectors.json ! -name evidence.json ! -name qa-agent-migrations.json \
  ! -name qa-agent-updates.json ! -name postman.json ! -name qa-agent-preferences.json \
  ! -name handoff.json ! -name project-repo.json | head -1)
MIGRATIONS_DIR="$REPO_ROOT/skills/updating-qa-agent/scripts"
MIGRATIONS="$MIGRATIONS_DIR/migrations.py"
if [ -z "$product_files" ]; then
  # Fresh install: configure-project builds the current layout, so nothing to migrate.
  echo "No products yet. Add one with the 'configure-project' skill: it writes the"
  echo "config into the project's own folder and links it into $ENV_DIR."
else
  pending=$(python3 -I "$MIGRATIONS" pending)
  if [ -n "$pending" ]; then
    echo
    echo "Pending migrations (this install predates them):"
    echo "$pending" | sed 's/^/  - /'
    echo "In Claude, say 'aktualizuj skille' / 'update QA_Agent' (the 'updating-qa-agent'"
    echo "skill) to apply them."
  else
    echo "All migrations applied."
  fi
fi

# Full read-only check (tools, MCP servers, config paths). Jira access is checked
# live by the checking-qa-agent skill inside Claude.
echo
python3 -I "$MIGRATIONS_DIR/check_setup.py" --full || true
echo "(Jira/Confluence access: in Claude, say \"check QA_Agent\" / \"sprawdź setup\".)"
