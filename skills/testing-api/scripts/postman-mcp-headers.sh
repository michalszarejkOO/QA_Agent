#!/usr/bin/env bash
# headersHelper for the Postman MCP server that only the postman-sync agent uses
# (agents/postman-sync.md). Claude Code runs it each time that agent connects and
# sends what it prints as HTTP headers.
#
# The key comes from postman-key.sh: the macOS Keychain copy when Postman still
# accepts it, otherwise 1Password (apiKeyRef in ~/.claude/environments/postman.json).
# Claude Code gives a helper 10 seconds, which a 1Password approval can exceed;
# the Keychain copy avoids that wait. The key is never shown in the chat.
#
# On any failure postman-key.sh prints the reason to stderr and this exits 1, so
# the server reports a failed connection instead of quietly falling back to a
# browser sign-in the agent can't complete.
set -euo pipefail

CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
key=$(bash "$CLAUDE_DIR/skills/testing-api/scripts/postman-key.sh") || exit 1

printf '{"Authorization": "Bearer %s"}\n' "$key"
