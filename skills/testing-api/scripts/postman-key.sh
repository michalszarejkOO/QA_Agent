#!/usr/bin/env bash
# Prints the user's Postman API key for QA_Agent's Postman calls: the MCP
# server's headers helper (postman-mcp-headers.sh) and postman-push.py.
#
# The key's source is ~/.claude/environments/postman.json, field "apiKeyRef", a
# 1Password secret reference (op://<vault>/<item>/<field>); the field may hold
# the key alone or a note with the key in it, the first PMAK-... token is used.
#
# Reading 1Password through the app integration can take longer than the 10
# seconds Claude Code gives a headers helper (an approval dialog, a locked app),
# so the key is kept in the macOS Keychain after the first read (service
# "qa-agent-postman-api-key", account derived from apiKeyRef, so a new
# reference reads 1Password again). A cached key is checked against Postman
# (GET /me, a few seconds at most); when Postman rejects it (401/403) the cache
# is dropped and 1Password is read again. If Postman can't be reached the
# cached key is used as it is.
#
# 1Password is read through op.sh, so a service-account token in the Keychain
# works here too (references/onepassword-publish.md, "Signing in").
# The key never goes on a command line, to disk outside the Keychain, or to the
# chat. On any failure this prints the reason to stderr and exits 1.
#
# Usage: postman-key.sh            print the key
#        postman-key.sh --forget   remove the cached key from the Keychain
set -euo pipefail

CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
CONFIG="$CLAUDE_DIR/environments/postman.json"
OP_WRAPPER="$CLAUDE_DIR/skills/testing-api/scripts/op.sh"
SERVICE="qa-agent-postman-api-key"

fail() {
  echo "postman-key: $1" >&2
  exit 1
}

[ -f "$CONFIG" ] || fail "no $CONFIG; run 'update QA_Agent' to set where the Postman API key is"

ref=$(python3 -I - "$CONFIG" <<'PY'
import json, sys
try:
    ref = json.load(open(sys.argv[1])).get("apiKeyRef", "")
except (OSError, ValueError, AttributeError):
    ref = ""
print(ref if isinstance(ref, str) and ref.startswith("op://") else "")
PY
)
[ -n "$ref" ] || fail "$CONFIG has no apiKeyRef of the form op://<vault>/<item>/<field>"

account="ref-$(printf '%s' "$ref" | shasum -a 256 | cut -c1-16)"
has_keychain=false
if command -v security >/dev/null 2>&1; then
  has_keychain=true
fi

forget_cached_key() {
  if [ "$has_keychain" = true ]; then
    security delete-generic-password -s "$SERVICE" -a "$account" >/dev/null 2>&1 || true
  fi
}

if [ "${1:-}" = "--forget" ]; then
  forget_cached_key
  echo "postman-key: cached key removed" >&2
  exit 0
fi

# Postman's answer to the key: 200 accepted, 401/403 rejected, 000 unreachable.
postman_status() {
  printf 'X-Api-Key: %s\n' "$1" \
    | curl -s -o /dev/null -w '%{http_code}' --max-time 4 -H @- https://api.getpostman.com/me \
    || true
}

cached=""
if [ "$has_keychain" = true ]; then
  cached=$(security find-generic-password -s "$SERVICE" -a "$account" -w 2>/dev/null || true)
fi
if [ -n "$cached" ]; then
  status=$(postman_status "$cached")
  if [ "$status" = "401" ] || [ "$status" = "403" ]; then
    forget_cached_key
  else
    printf '%s\n' "$cached"
    exit 0
  fi
fi

if [ -x "$OP_WRAPPER" ]; then
  value=$("$OP_WRAPPER" read "$ref" 2>/dev/null) || fail "op read failed for the apiKeyRef; unlock 1Password and approve the CLI request"
else
  command -v op >/dev/null 2>&1 || fail "1Password CLI (op) not found"
  value=$(op read "$ref" 2>/dev/null) || fail "op read failed for the apiKeyRef; unlock 1Password and approve the CLI request"
fi
key=$(printf '%s\n' "$value" | grep -oE 'PMAK-[A-Za-z0-9-]+' | head -1 || true)
unset value
[ -n "$key" ] || fail "the 1Password field holds no Postman API key (PMAK-...)"

if [ "$has_keychain" = true ]; then
  # Through security's own command reader, so the key stays off the command line.
  printf 'add-generic-password -U -s %s -a %s -l "QA_Agent Postman API key" -w %s\n' \
    "$SERVICE" "$account" "$key" | security -i >/dev/null 2>&1 || true
fi

printf '%s\n' "$key"
