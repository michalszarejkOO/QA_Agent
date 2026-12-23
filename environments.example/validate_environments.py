#!/usr/bin/env python3
"""Structural + cross-file consistency checks for ~/.claude/environments/*.json.

Usage: python3 validate_environments.py [environments_dir]
Defaults to $CLAUDE_CONFIG_DIR/environments if that's set, else
~/.claude/environments — the same resolution qa-tester/testing-api/
routing-qa-tickets use.

Catches config-shape mistakes (missing required fields, wrong types, a
'workDir' that doesn't exist on disk, an
`api`/`surfaces` block with the wrong nested shape, a product with neither
block at all) and one class of live drift: a product's `jira.connector`
naming a connector that either isn't in atlassian-connectors.json at all, or
is mapped there to a different site than the product's own `jira.site` says.

A `login` block with `passwordEnv` must also name its login (`emailEnv` or
`usernameEnv`): every account's login is a variable next to its password.
It also rejects login data written into a config: a `password` key anywhere,
and an `email` or `username` in a `login` or `basicAuth` block (e.g.
`surfaces.<surface>.login.email`, `basicAuth.username`). The config names the
variable instead (`passwordEnv`, `emailEnv`, `usernameEnv`), and the value
lives in the product's <workDir>/.env.project.<product> (migration 023 moves old ones). And it checks
the product-level `secrets` block (where the project secrets come from), which
every config of one working directory must carry the same, and the same for
the `sharedRepo` block (the product's link to a team knowledge repo).

It does NOT check whether that connector is actually authorized right now —
only that the files agree with each other. Confirm live authorization
separately with that connector's own getAccessibleAtlassianResources tool.
"""
import json
import os
import re
import sys
from pathlib import Path

VALID_CLIENTS = {"bruno", "postman", "insomnia"}
VALID_PUBLISH_TARGETS = {"1password", "local", "1password+local", "confluence"}
VALID_EVIDENCE_MODES = {"auto", "ask"}
VALID_HANDOFF_MODES = {"ask", "auto", "never"}
VALID_INSTALL_MODES = {"clean", "update", "installed"}
VALID_CHECK_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
VALID_SECRET_SOURCES = {"1password", "manual", "none"}
VALID_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
META_FILES = {"atlassian-connectors.json", "evidence.json", "handoff.json", "postman.json", "qa-agent-migrations.json",
              "qa-agent-updates.json", "qa-agent-preferences.json", "project-repo.json"}


def resolve_environments_dir():
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    base = Path(override) if override else Path.home() / ".claude"
    return base / "environments"


def load_json(path):
    with open(path) as f:
        return json.load(f)


def check_product_config(data, connectors):
    errors = []

    def require(field, typ, container=data, label=None):
        label = label or field
        if field not in container:
            errors.append(f"missing required field '{label}'")
            return None
        value = container[field]
        if not isinstance(value, typ):
            errors.append(f"'{label}' should be {typ.__name__}, got {type(value).__name__}")
            return None
        return value

    require("product", str)
    work_dir = require("workDir", str)
    if work_dir is not None:
        if not work_dir.strip():
            errors.append("'workDir' must be a non-empty path string")
        elif not Path(work_dir).expanduser().is_dir():
            errors.append(f"'workDir' ({work_dir}) doesn't exist — create it (mkdir -p)")
    if "legacyFileKeywords" in data:
        kw = data["legacyFileKeywords"]
        if not isinstance(kw, list) or not all(isinstance(k, str) and k.strip() for k in kw):
            errors.append("'legacyFileKeywords' must be a list of non-empty strings")
    if "projectSkill" in data:
        skill = data["projectSkill"]
        if not isinstance(skill, str) or not skill.strip():
            errors.append("'projectSkill' must be a non-empty path string when present")
        elif not (Path(skill).expanduser() / "SKILL.md").is_file():
            errors.append(f"'projectSkill' ({skill}) has no SKILL.md")
    prefixes = require("ticketPrefixes", list)
    if prefixes:
        if not all(isinstance(p, str) for p in prefixes):
            errors.append("'ticketPrefixes' items must all be strings")
    elif prefixes is not None:
        errors.append("'ticketPrefixes' must be a non-empty list")

    has_api = "api" in data
    has_surfaces = "surfaces" in data
    if not has_api and not has_surfaces:
        errors.append(
            "neither 'api' nor 'surfaces' present — routing-qa-tickets has no "
            "signal to classify this product at all"
        )

    if has_api:
        api = data["api"]
        if not isinstance(api, dict):
            errors.append("'api' must be an object")
        else:
            client = api.get("client")
            if client not in VALID_CLIENTS:
                errors.append(f"'api.client' must be one of {sorted(VALID_CLIENTS)}, got {client!r}")
            if "repo" in api and "collectionPath" not in api:
                errors.append("'api.collectionPath' is required when 'api.repo' is present")
            if "repo" not in api:
                # No repo: the published package is the source, so a run needs
                # a place to download it from.
                pub_block = api.get("publish") if isinstance(api.get("publish"), dict) else {}
                if pub_block.get("target") not in VALID_PUBLISH_TARGETS:
                    errors.append("'api.publish.target' is required when 'api.repo' is absent "
                                  "(the published package is the source)")
            tests_name = api.get("testsCollection")
            if tests_name is not None:
                if not isinstance(tests_name, str) or not tests_name.strip():
                    errors.append("'api.testsCollection' must be a non-empty string (the tests collection's name)")
                elif client != "postman":
                    errors.append("'api.testsCollection' is only supported with api.client \"postman\"")
                elif tests_name.endswith(".json"):
                    errors.append("'api.testsCollection' is the collection's name, without .postman_collection.json")
            if "localCopy" in api:
                errors.append("'api.localCopy' moved to 'api.publish.apiCollectionsFolder'; "
                              "run 'update QA_Agent' (migration 016)")
            for f in ("defaultEnvironment", "ticketEnvironment"):
                if f in api and (not isinstance(api[f], str) or not api[f].strip()):
                    errors.append(f"'api.{f}' must be a non-empty string")
            pub = api.get("publish")
            if pub is not None:
                if not isinstance(pub, dict):
                    errors.append("'api.publish' must be an object")
                else:
                    target = pub.get("target")
                    if "localFolder" in pub:
                        errors.append("'api.publish.localFolder' is now 'api.publish.apiCollectionsFolder'; "
                                      "run 'update QA_Agent' (migration 016)")
                    if "target" not in pub and ("collection" in pub or "environments" in pub):
                        errors.append("'api.publish' has the old shape (collection/environments per part); "
                                      "run 'update QA_Agent' (migration 016) to move it to 'target'")
                    elif target not in VALID_PUBLISH_TARGETS:
                        errors.append(f"'api.publish.target' must be one of {sorted(VALID_PUBLISH_TARGETS)}, got {target!r}")
                    else:
                        if "1password" in target:
                            op = pub.get("onePassword")
                            if not isinstance(op, dict):
                                errors.append(f"'api.publish.onePassword' is required for target {target!r}")
                            else:
                                old_items = [f for f in ("collectionItem", "environmentsItem", "testsItem") if f in op]
                                if old_items:
                                    errors.append(f"'api.publish.onePassword' has {old_items}: one 'item' holds the whole package now; "
                                                  "run 'update QA_Agent' (migration 016)")
                                for f in ("vault", "item"):
                                    if not isinstance(op.get(f), str) or not op[f].strip():
                                        errors.append(f"'api.publish.onePassword.{f}' is required for target {target!r}")
                        if target in ("local", "1password+local", "confluence") and "apiCollectionsFolder" not in pub:
                            errors.append(f"'api.publish.apiCollectionsFolder' is required for target {target!r}")
                        if target == "confluence":
                            if "confluence" not in api:
                                errors.append("'api.confluence' is required for target 'confluence'")
                            if client == "insomnia":
                                errors.append("target 'confluence' isn't available for insomnia: its export holds the environments")
                    for extra in pub.get("extraEnvironmentFiles", []):
                        if not isinstance(extra, dict) or "name" not in extra or "sourcePath" not in extra:
                            errors.append("each 'api.publish.extraEnvironmentFiles[]' entry needs 'name' and 'sourcePath'")
                    lf = pub.get("apiCollectionsFolder")
                    if lf is not None:
                        if not isinstance(lf, str) or not lf.strip():
                            errors.append("'api.publish.apiCollectionsFolder' must be a non-empty path")
                        elif not (lf.startswith("/") or lf.startswith("~")):
                            errors.append(f"'api.publish.apiCollectionsFolder' must be an absolute path or start with ~, got {lf!r}")
                        else:
                            lfp = Path(lf).expanduser().resolve()
                            qa_repo = Path(__file__).resolve().parent.parent
                            if lfp == qa_repo or qa_repo in lfp.parents:
                                errors.append("'api.publish.apiCollectionsFolder' must be outside the QA_Agent repo (it holds environments with live values)")
            conf = api.get("confluence")
            if conf is not None:
                if not isinstance(conf, dict):
                    errors.append("'api.confluence' must be an object")
                else:
                    for f in ("cloudId", "spaceKey", "parentId", "pageTitle", "attachmentName"):
                        if f not in conf:
                            errors.append(f"'api.confluence.{f}' is required when 'api.confluence' is present")
                    if "secondaryAttachments" in conf or "envRefreshProcedure" in conf:
                        errors.append("'api.confluence.secondaryAttachments' / 'envRefreshProcedure' moved to "
                                      "'api.publish.extraEnvironmentFiles' / 'envRefreshProcedure'; run 'update QA_Agent' (migration 016)")

    if has_surfaces:
        surfaces = data["surfaces"]
        if not isinstance(surfaces, dict) or not surfaces:
            errors.append("'surfaces' must be a non-empty object")
        else:
            for name, surface in surfaces.items():
                if not isinstance(surface, dict):
                    errors.append(f"'surfaces.{name}' must be an object")
                    continue
                if "platform" in surface:
                    # Mobile surface: no URL, but installMode must be a known value.
                    mode = surface.get("installMode", "clean")
                    if mode not in VALID_INSTALL_MODES:
                        errors.append(
                            f"'surfaces.{name}.installMode' must be one of "
                            f"{sorted(VALID_INSTALL_MODES)}, got {mode!r}"
                        )
                else:
                    app_url = surface.get("appUrl")
                    if not isinstance(app_url, str) or not app_url.startswith("http"):
                        errors.append(
                            f"'surfaces.{name}.appUrl' must be an http(s) URL string "
                            f"(or set 'platform' for a mobile surface)"
                        )
                if "repo" not in surface:
                    errors.append(f"'surfaces.{name}.repo' is required")

    if "targetBranch" in data:
        tb = data["targetBranch"]
        if not isinstance(tb, str) or not tb.strip():
            errors.append("'targetBranch' must be a non-empty branch name string")

    if "basicAuth" in data:
        ba = data["basicAuth"]
        has_username = isinstance(ba, dict) and ("usernameEnv" in ba or "username" in ba)
        has_password = isinstance(ba, dict) and ("passwordEnv" in ba or "password" in ba)
        if not has_username or not has_password:
            errors.append("'basicAuth' needs 'usernameEnv' and 'passwordEnv' (variables in <workDir>/.env.project.<product>)")

    for path, key in plaintext_login_paths(data):
        errors.append(f"'{path}' holds login data in the config; it belongs in <workDir>/.env.project.<product>, "
                      f"with '{LOGIN_KEYS[key]}' naming it here. Run 'update QA_Agent' (migration 023)")
    for path in login_blocks_without_login(data):
        errors.append(f"'{path}' has 'passwordEnv' but no 'emailEnv' or 'usernameEnv': the account's login is a "
                      f"variable too, next to its password. Run 'update QA_Agent' (migration 034)")
    for path, name in login_env_fields(data):
        if not isinstance(name, str) or not VALID_ENV_NAME.match(name):
            errors.append(f"'{path}' must be a variable name (letters, digits and _, not starting with a digit), "
                          f"got {name!r}")

    if "secrets" in data:
        errors += check_secrets_block(data["secrets"])
    if "sharedRepo" in data:
        errors += check_shared_repo_block(data["sharedRepo"])
    if "domainKnowledge" in data:
        errors += check_domain_knowledge_block(data["domainKnowledge"])

    if "jira" in data:
        jira = data["jira"]
        if not isinstance(jira, dict):
            errors.append("'jira' must be an object")
        else:
            site = jira.get("site")
            connector = jira.get("connector")
            if not site:
                errors.append("'jira.site' is required when 'jira' is present")
            if not connector:
                errors.append("'jira.connector' is required when 'jira' is present")
            elif connectors is not None:
                mapped = connectors.get(connector)
                if mapped is None:
                    errors.append(
                        f"'jira.connector' names '{connector}', which isn't a key in "
                        f"atlassian-connectors.json's 'connectors' map"
                    )
                elif site and mapped.get("site") != site:
                    errors.append(
                        f"'jira.site' ({site!r}) disagrees with atlassian-connectors.json's "
                        f"mapping for '{connector}' ({mapped.get('site')!r}) — one of the two "
                        f"files is stale"
                    )

    return errors


# Login data a config never holds as a value: key -> the key naming its variable.
LOGIN_KEYS = {"password": "passwordEnv", "email": "emailEnv", "username": "usernameEnv"}
# Blocks where "email" and "username" are login data ("password" is, anywhere).
LOGIN_BLOCKS = {"login", "basicAuth"}


def plaintext_login_paths(node, prefix="", block=""):
    """(dotted path, key) of every login value written in the config.

    A "password" key anywhere; "email" and "username" inside a login or
    basicAuth block.
    """
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key == "password":
                found.append((path, key))
            elif key in ("email", "username") and block in LOGIN_BLOCKS and not isinstance(value, (dict, list)):
                found.append((path, key))
            elif isinstance(value, (dict, list)):
                found += plaintext_login_paths(value, path, key)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += plaintext_login_paths(value, f"{prefix}[{index}]", block)
    return found


def login_blocks_without_login(node, prefix=""):
    """Dotted paths of `login` blocks that name a password variable but no login variable."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key == "login" and isinstance(value, dict):
                if "passwordEnv" in value and "emailEnv" not in value and "usernameEnv" not in value:
                    found.append(path)
            elif isinstance(value, (dict, list)):
                found += login_blocks_without_login(value, path)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += login_blocks_without_login(value, f"{prefix}[{index}]")
    return found


def login_env_fields(node, prefix=""):
    """(dotted path, value) of every passwordEnv, emailEnv and usernameEnv key in the config."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if key in LOGIN_KEYS.values():
                found.append((path, value))
            elif isinstance(value, (dict, list)):
                found += login_env_fields(value, path)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += login_env_fields(value, f"{prefix}[{index}]")
    return found


def check_secrets_block(block):
    """The product-level "secrets" block: where a new tester gets the project secrets."""
    if not isinstance(block, dict):
        return ["'secrets' must be an object"]
    errors = []
    source = block.get("source")
    if source not in VALID_SECRET_SOURCES:
        errors.append(f"'secrets.source' must be one of {sorted(VALID_SECRET_SOURCES)}, got {source!r}")
    if source == "1password":
        one_password = block.get("onePassword")
        if not isinstance(one_password, dict):
            errors.append("'secrets.onePassword' with 'vault' and 'item' is required for source '1password'")
        else:
            for f in ("vault", "item"):
                if not isinstance(one_password.get(f), str) or not one_password[f].strip():
                    errors.append(f"'secrets.onePassword.{f}' is required for source '1password'")
    return errors


SHARED_FOLDERS = {"domain-knowledge", "testing-knowledge", "skills"}
VALID_HOSTS = {"github", "bitbucket-cloud", "bitbucket-server", "gitlab", "local", "other"}


DOMAIN_TICKETS = {"passed-qa", "done", "all"}
DOMAIN_CODE = {"verify", "names-only", "off"}


def check_domain_knowledge_block(block):
    """The product's "domainKnowledge" block: which tickets and how much code feed the domain
    notes (building-domain-knowledge, references/bootstrap.md, "Which sources count")."""
    if not isinstance(block, dict):
        return ["'domainKnowledge' must be an object"]
    errors = []
    tickets = block.get("tickets", "passed-qa")
    if tickets not in DOMAIN_TICKETS:
        errors.append(f"'domainKnowledge.tickets' must be one of {sorted(DOMAIN_TICKETS)}, got {tickets!r}")
    code = block.get("code", "verify")
    if code not in DOMAIN_CODE:
        errors.append(f"'domainKnowledge.code' must be one of {sorted(DOMAIN_CODE)}, got {code!r}")
    statuses = block.get("passedStatuses")
    if statuses is not None and (not isinstance(statuses, list) or not statuses
                                 or not all(isinstance(s, str) and s.strip() for s in statuses)):
        errors.append("'domainKnowledge.passedStatuses' must be a non-empty list of Jira status names")
    if tickets == "passed-qa" and statuses is None:
        errors.append("'domainKnowledge.passedStatuses' is required when 'tickets' is passed-qa "
                      "(the Jira statuses that mean a ticket passed QA)")
    return errors


def is_repo_path(text):
    """A relative path in the team repo that its generated .gitignore can name (no wildcards, no '..')."""
    if not text or text.startswith("/") or text.endswith("/"):
        return False
    for part in text.split("/"):
        if part in ("", ".", "..") or part != part.strip() or re.search(r"[*?\[\]\\!#\"]", part):
            return False
    return True


def check_shared_repo_block(block):
    """The product's "sharedRepo" block: where its knowledge is shared (sharing-qa-projects)."""
    if not isinstance(block, dict):
        return ["'sharedRepo' must be an object"]
    errors = []
    for key in ("url", "clone", "branch", "path"):
        if not isinstance(block.get(key), str) or not block[key].strip():
            errors.append(f"'sharedRepo.{key}' is required (a non-empty string)")
    clone = block.get("clone")
    if isinstance(clone, str) and clone.strip() and not (Path(clone).expanduser() / ".git").exists():
        errors.append(f"'sharedRepo.clone' {clone} is not a clone of the team repo "
                      "(team_repo.py clone, or fix the path)")
    path = block.get("path")
    if isinstance(path, str) and path.strip() and path != "." and not is_repo_path(path):
        errors.append(f"'sharedRepo.path' {path!r} must be a relative folder in the repo such as acme or "
                      "team/acme (no leading or trailing '/', no '..', no * ? [ ] \\ ! #)")
    folders = block.get("folders", {})
    if not isinstance(folders, dict) or any(key not in SHARED_FOLDERS or not isinstance(value, str)
                                            or not is_repo_path(value) for key, value in folders.items()):
        errors.append(f"'sharedRepo.folders' maps {sorted(SHARED_FOLDERS)} to folder names in the repo")
    if "host" in block and block["host"] not in VALID_HOSTS:
        errors.append(f"'sharedRepo.host' must be one of {sorted(VALID_HOSTS)}, got {block['host']!r}")
    return errors


def without_notes(block):
    """The secrets block without its free-text 'notes', which may differ between files."""
    if not isinstance(block, dict):
        return block
    return {key: value for key, value in block.items() if key != "notes"}


def secrets_disagreements(products, field="secrets"):
    """Config files of one working directory whose `field` blocks differ, as error lines per file.

    products: (file name, data) pairs. The "secrets" and "sharedRepo" blocks are
    per product (one .env.project.<product> and one team repo link per working directory),
    so every environment file of it carries the same one.
    """
    by_workdir = {}
    for name, data in products:
        work_dir = data.get("workDir")
        if not isinstance(work_dir, str) or not work_dir.strip():
            continue
        key = str(Path(work_dir).expanduser().resolve())
        by_workdir.setdefault(key, []).append((name, json.dumps(without_notes(data.get(field)), sort_keys=True)))
    errors = {}
    for work_dir, entries in by_workdir.items():
        if len({block for _name, block in entries}) > 1:
            names = ", ".join(name for name, _block in entries)
            for name, _block in entries:
                errors[name] = (f"'{field}' differs between the configs of {work_dir} ({names}); "
                                "one product, one block")
    return errors


def check_connectors_file(data):
    errors = []
    connectors = data.get("connectors")
    if not isinstance(connectors, dict) or not connectors:
        errors.append("'connectors' must be a non-empty object")
        return errors, {}
    for name, entry in connectors.items():
        if not isinstance(entry, dict) or "site" not in entry:
            errors.append(f"connectors.{name} needs a 'site' field")
    return errors, connectors


def check_evidence_file(data):
    errors = []
    # 'dir' is optional: evidence goes to each product's workDir, and 'dir' is only
    # the fallback for runs that match no product config.
    if "dir" in data:
        folder = data["dir"]
        if not isinstance(folder, str) or not folder.strip():
            errors.append("'dir' must be a non-empty path string when present")
    mode = data.get("mode", "auto")
    if mode not in VALID_EVIDENCE_MODES:
        errors.append(f"'mode' must be one of {sorted(VALID_EVIDENCE_MODES)}, got {mode!r}")
    return errors


def check_updates_file(data):
    errors = []
    days = data.get("checkDays", ["mon"])
    if days not in ("daily", "never") and not (
            isinstance(days, list) and days and all(d in VALID_CHECK_DAYS for d in days)):
        errors.append(f"'checkDays' must be \"daily\", \"never\" or a non-empty list of {VALID_CHECK_DAYS}, "
                      f"got {days!r}")
    return errors


def check_handoff_file(data):
    errors = []
    mode = data.get("mode", "ask")
    if mode not in VALID_HANDOFF_MODES:
        errors.append(f"'mode' must be one of {sorted(VALID_HANDOFF_MODES)}, got {mode!r}")
    for key in ("thresholdTokens", "repeatTokens"):
        if key in data and not (isinstance(data[key], int) and not isinstance(data[key], bool) and data[key] > 0):
            errors.append(f"'{key}' must be a positive whole number of tokens, got {data[key]!r}")
    if data.get("statusLine", "own") not in ("qa-agent", "own"):
        errors.append(f"'statusLine' must be \"qa-agent\" or \"own\", got {data['statusLine']!r}")
    return errors


VALID_PULL_MODES = {"auto", "ask", "notify", "manual"}
VALID_PUBLISH_WHEN = {"task-end", "next-day", "batch", "manual"}
VALID_PULL_BEFORE_TASK = {"always", "ask", "never"}
VALID_UPDATE_OPEN_REQUEST = {"add", "ask", "new"}


def check_postman_file(data):
    ref = data.get("apiKeyRef") if isinstance(data, dict) else None
    parts = ref[len("op://"):].split("/") if isinstance(ref, str) and ref.startswith("op://") else []
    if len(parts) < 3 or not all(parts):
        return [f"'apiKeyRef' must be a 1Password reference op://<vault>/<item>/<field>, got {ref!r}"]
    return []


PREF_ACTIONS = {"confirmTicketEnvironment", "publishCollection", "postJiraComment", "fileBugs",
                "attachEvidence", "updateProjectSkill", "updateDomainKnowledge", "askDomainQuestions",
                "updateLocalApp", "publishProjectSecrets",
                "planGates", "assignTicket", "remindPoTeamQuestions"}
PREF_VALUES = {"ask", "auto", "never"}
# Actions with their own values instead of ask/auto/never.
PREF_ACTION_VALUES = {"assignTicket": {"link", "connector", "api", "never"},
                      "remindPoTeamQuestions": {"weekly", "daily", "never"}}
PERMISSION_GROUPS = {"1password-read", "1password-write", "jira-read", "jira-write", "confluence-read",
                     "confluence-write"}


def check_preferences_file(data):
    errors = []

    def check_actions(block, label):
        if not isinstance(block, dict):
            errors.append(f"'{label}' must be an object")
            return
        for action, value in block.items():
            if action not in PREF_ACTIONS:
                errors.append(f"{label}.{action}: unknown action (known: {sorted(PREF_ACTIONS)})")
            else:
                allowed = PREF_ACTION_VALUES.get(action, PREF_VALUES)
                if value not in allowed:
                    errors.append(f"{label}.{action} must be one of {sorted(allowed)}, got {value!r}")

    check_actions(data.get("actions", {}), "actions")
    products = data.get("products", {})
    if not isinstance(products, dict):
        errors.append("'products' must be an object")
    else:
        for name, block in products.items():
            if not name.startswith("<"):
                check_actions(block, f"products.{name}")
    results = data.get("results", {})
    if not isinstance(results, dict) or not isinstance(results.get("saveReportFiles", False), bool):
        errors.append("'results.saveReportFiles' must be true or false")
    mobile = data.get("mobile", {})
    conn = mobile.get("connection") if isinstance(mobile, dict) else None
    if not isinstance(mobile, dict):
        errors.append("'mobile' must be an object")
    elif conn is not None and (not isinstance(conn, list) or not conn
                               or any(c not in ("wifi", "usb") for c in conn) or len(set(conn)) != len(conn)):
        errors.append("'mobile.connection' must be [\"wifi\", \"usb\"], [\"usb\", \"wifi\"], [\"wifi\"] or [\"usb\"]")
    groups = data.get("claudePermissions", [])
    if not isinstance(groups, list) or any(g not in PERMISSION_GROUPS for g in groups):
        errors.append(f"'claudePermissions' must be a list of {sorted(PERMISSION_GROUPS)}")
    sharing = data.get("sharing", {})
    if not isinstance(sharing, dict):
        errors.append("'sharing' must be an object")
    else:
        if sharing.get("pull", "auto") not in VALID_PULL_MODES:
            errors.append(f"'sharing.pull' must be one of {sorted(VALID_PULL_MODES)}, got {sharing['pull']!r}")
        if sharing.get("publishWhen", "task-end") not in VALID_PUBLISH_WHEN:
            errors.append(f"'sharing.publishWhen' must be one of {sorted(VALID_PUBLISH_WHEN)}, "
                          f"got {sharing['publishWhen']!r}")
        if sharing.get("pullBeforeTask", "always") not in VALID_PULL_BEFORE_TASK:
            errors.append(f"'sharing.pullBeforeTask' must be one of {sorted(VALID_PULL_BEFORE_TASK)}, "
                          f"got {sharing['pullBeforeTask']!r}")
        if sharing.get("updateOpenRequest", "add") not in VALID_UPDATE_OPEN_REQUEST:
            errors.append(f"'sharing.updateOpenRequest' must be one of {sorted(VALID_UPDATE_OPEN_REQUEST)}, "
                          f"got {sharing['updateOpenRequest']!r}")
        remind_every = sharing.get("batchRemindEvery", 3)
        if isinstance(remind_every, bool) or not isinstance(remind_every, int) or not 0 <= remind_every <= 100:
            errors.append("'sharing.batchRemindEvery' must be a whole number from 0 to 100 "
                          f"(0: only the next-day reminder), got {remind_every!r}")
    return errors


def main():
    env_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else resolve_environments_dir()
    if not env_dir.is_dir():
        print(f"No environments directory found at {env_dir}")
        return 1

    files = sorted(env_dir.glob("*.json"))
    if not files:
        print(f"No *.json files found under {env_dir}")
        return 0

    connectors_path = env_dir / "atlassian-connectors.json"
    connectors = None
    if connectors_path.exists():
        try:
            connectors_data = load_json(connectors_path)
            conn_errors, connectors = check_connectors_file(connectors_data)
            if conn_errors:
                print(f"{connectors_path.name}:")
                for e in conn_errors:
                    print(f"  - {e}")
        except json.JSONDecodeError as e:
            print(f"{connectors_path.name}: invalid JSON — {e}")

    any_errors = False
    for name, check in (("evidence.json", check_evidence_file), ("qa-agent-updates.json", check_updates_file),
                        ("postman.json", check_postman_file),
                        ("qa-agent-preferences.json", check_preferences_file),
                        ("handoff.json", check_handoff_file)):
        shared_path = env_dir / name
        if not shared_path.exists():
            continue
        try:
            shared_errors = check(load_json(shared_path))
        except json.JSONDecodeError as e:
            shared_errors = [f"invalid JSON — {e}"]
        if shared_errors:
            any_errors = True
            print(f"{name}:")
            for e in shared_errors:
                print(f"  - {e}")
        else:
            print(f"{name}: ok")

    if (env_dir / "project-repo.json").exists():
        print("project-repo.json: from an older QA_Agent (the company-repo checkout); "
              "migration 024 links products to a team knowledge repo instead and removes it")

    loaded = []
    for path in files:
        if path.name in META_FILES:
            continue
        if path.is_symlink() and not path.exists():
            # The product's workDir (and its config/) was deleted or moved.
            print(f"{path.name}: dangling symlink to {os.readlink(path)} — remove it (./setup.sh does)")
            any_errors = True
            continue
        try:
            data = load_json(path)
        except json.JSONDecodeError as e:
            print(f"{path.name}: invalid JSON — {e}")
            any_errors = True
            continue
        loaded.append((path, data))

    products = [(path.name, data) for path, data in loaded if isinstance(data, dict)]
    cross_file = secrets_disagreements(products)
    cross_link = secrets_disagreements(products, "sharedRepo")
    for path, data in loaded:
        errors = check_product_config(data, connectors)
        if path.name in cross_file:
            errors.append(cross_file[path.name])
        if path.name in cross_link:
            errors.append(cross_link[path.name])
        if errors:
            any_errors = True
            print(f"{path.name}:")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"{path.name}: ok")

    return 1 if any_errors else 0


if __name__ == "__main__":
    sys.exit(main())
