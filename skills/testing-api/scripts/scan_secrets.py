#!/usr/bin/env python3
"""Looks for live secrets in an exported collection before it leaves the machine.

Usage: python3 -I scan_secrets.py <zip or folder> [<zip or folder> ...]

Reports each finding as `<file>:<line>: <kind> (<key>)` and never prints the
value itself. Exit 0: nothing found. Exit 1: findings (don't publish to a place
others can read without the user's yes). Exit 2: a path couldn't be read.

What counts as a secret:
- a JWT, a literal `Bearer <token>`, a private key block, an AWS access key id;
- a value under a secret-like name (password, secret, token, apiKey, clientSecret,
  authorization, cookie, ...), in Postman's {"key": ..., "value": ...} entries,
  in `name: ...` / `value: ...` pairs (Bruno environments), or in `key: value` /
  `KEY=value` lines (.env, YAML).
- in any text file (scripts, SQL, CSV, notes, not only the kinds above):
  `name = "value"` and `NAME=value` anywhere in a line (keyword arguments,
  `PGPASSWORD=... psql`), `name: value` in a comment (`# `, `-- `, `// `),
  a password in a URL (`postgres://user:pass@host`), `curl -u user:pass`,
  and a value in a CSV column with a secret-like header.
Placeholders are not secrets: empty values, {{variables}}, <...>, REPLACE_ME,
$VAR / ${VAR} / $(...), null, values read from the environment (os.environ,
getenv, process.env, env_secrets.py), and prose (a value with spaces). In
code files (.py, .js, .ts, .rb) only a quoted literal counts.

A line that holds the marker `qa-agent: not-a-secret` (in a comment) is
skipped, that line only: for a value that is certainly not a real secret (a
doc example, a placeholder, a deliberately public test value). The agent
never adds the marker by itself; the user decides line by line. JSON has no
comments, so a value in a .json file can't be marked: it moves to a secrets
file instead. A JSON finding names its line and, for a plain pair outside a
request, its dotted path (api.headers.Authorization).

Binary files are skipped.
"""
import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path

SECRET_NAME = re.compile(
    r"(password|passwd|pwd|secret|token|apikey|api[_-]key|accesskey|access[_-]key|"
    r"privatekey|private[_-]key|authorization|cookie|session[_-]?id)$",
    re.IGNORECASE,
)
PATTERNS = [
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("bearer token", re.compile(r"Bearer\s+(?!\{\{)[A-Za-z0-9._~+/=-]{20,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]
# Checked in any text file, the value is the last group; never printed.
TEXT_PATTERNS = [
    ("password in URL", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:([^\s@/'\"]+)@", re.IGNORECASE)),
    ("curl user:password", re.compile(r"(?:\s-u|--user)[\s=]+['\"]?[^\s:'\"]+:([^\s'\"]+)")),
]
SECRET_WORDS = r"[A-Za-z0-9_]*(?:password|passwd|pwd|secret|token|api_?key|access_?key|private_?key)"
# name="value" or name='value' anywhere in a line (keyword arguments, assignments after other code)
INLINE_QUOTED = re.compile(r"\b(" + SECRET_WORDS + r")\s*[:=]\s*[rbfuRBFU]{0,2}([\"'])(.*?)\2", re.IGNORECASE)
# NAME=value with no quotes and no spaces around =, as in a shell line: PGPASSWORD=x psql ...
INLINE_SHELL = re.compile(r"(?:^|[\s;(])(" + SECRET_WORDS + r")=([^\s'\"]+)", re.IGNORECASE)
COMMENT_PREFIX = re.compile(r"^\s*(?:#+|--|//|;|/?\*+)\s*")
KEY_VALUE_LINE = re.compile(r"""^\s*-?\s*["']?([A-Za-z0-9_.\-]+)["']?\s*[:=]\s*(.*?)\s*,?\s*$""")
TEXT_SUFFIXES = {".json", ".yml", ".yaml", ".bru", ".env", ".txt", ".md", ".js", ".ts", ""}
CODE_SUFFIXES = {".py", ".js", ".ts", ".rb"}
CSV_SUFFIXES = {".csv", ".tsv"}
NOT_A_SECRET = "qa-agent: not-a-secret"
READ_FROM_ENVIRONMENT = re.compile(r"os\.environ|getenv|process\.env|env_secrets|ENV\[", re.IGNORECASE)


def is_placeholder(value):
    v = str(value).strip().strip("\"'")
    v = re.sub(r"^[A-Za-z][A-Za-z0-9_-]*\s+(?=\{\{)", "", v)  # "apikey {{key}}", "Bearer {{token}}"
    return (
        not v
        or v.startswith("$")
        or bool(READ_FROM_ENVIRONMENT.search(v))
        or v.lower() in {"null", "none", "~", "replace_me", "changeme", "true", "false",
                         "0", "1", "yes", "no", "on", "off"}  # a flag such as NEW_TOKEN=1, not a value
        or bool(re.fullmatch(r"\{\{.*\}\}|\{[^{}]*\}|<.*>|\$\{.*\}|\*+|%s|\?", v))
    )


def secret_name(name):
    return bool(SECRET_NAME.search(re.sub(r"[^A-Za-z0-9_-]", "", str(name))))


def json_line(lines, key, value):
    """The number of the first line that holds this value (and the key, when given), or None.

    JSON findings come from the parsed structure; the line lets the report say
    file:line like for any other file.
    """
    if lines is None:
        return None
    text = json.dumps(value) if isinstance(value, str) else str(value)
    if isinstance(value, str):
        text = text[1:-1]
    quoted_key = json.dumps(str(key)) if key is not None else None
    for n, line in enumerate(lines, 1):
        if text and text in line and (quoted_key is None or quoted_key in line):
            return n
    for n, line in enumerate(lines, 1):
        if text and text in line:
            return n
    return None


def scan_json(obj, findings, label, where="", lines=None, path=""):
    """Postman-style {"key": name, "value": v} entries, and plain {name: v} pairs.
    `where` is the nearest enclosing "name" (the request or folder), for the report;
    `path` the dotted path of a plain pair (api.headers.Authorization), named when
    there is no request around it; `lines` the file's lines, to find each finding's line."""
    if isinstance(obj, dict):
        if isinstance(obj.get("name"), str) and ("request" in obj or "item" in obj):
            where = obj["name"]
        suffix = f" in \"{where}\"" if where else ""
        if "key" in obj and "value" in obj and isinstance(obj["value"], (str, int)):
            if secret_name(obj["key"]) and not is_placeholder(obj["value"]):
                findings.append((label, json_line(lines, None, obj["value"]), "secret value",
                                 f"{obj['key']}{suffix}"))
        for k, v in obj.items():
            here = f"{path}.{k}" if path else str(k)
            if isinstance(v, str) and k not in ("key", "value") and secret_name(k) and not is_placeholder(v):
                name = f"{k}{suffix}" if where else here
                findings.append((label, json_line(lines, k, v), "secret value", name))
            scan_json(v, findings, label, where, lines, here)
    elif isinstance(obj, list):
        for item in obj:
            scan_json(item, findings, label, where, lines, f"{path}[]")


def is_prose(value):
    """A value with spaces inside is a sentence ("ask the PO"), not a secret."""
    return bool(re.search(r"\s", str(value).strip().strip("\"'")))


def scan_anywhere(line, label, n, findings, is_code):
    """Secrets inside a line of any text file: URLs, curl -u, name="value", NAME=value (not in code)."""
    for kind, pattern in TEXT_PATTERNS:
        for m in pattern.finditer(line):
            if not is_placeholder(m.group(1)):
                findings.append((label, n, kind, ""))
    for m in INLINE_QUOTED.finditer(line):
        prefix = line[m.start(2) - 2:m.start(2)].lower()
        interpolated = "f" in prefix and "{" in m.group(3)
        if not interpolated and not is_placeholder(m.group(3)) and not is_prose(m.group(3)):
            findings.append((label, n, "secret value", m.group(1)))
    if is_code:
        return  # password=password in code is a variable, not a value
    for m in INLINE_SHELL.finditer(line):
        if not is_placeholder(m.group(2)):
            findings.append((label, n, "secret value", m.group(1)))


def scan_csv(text, label, findings):
    """A secret-like column header (password, token, ...) with values in the rows."""
    dialect = "excel-tab" if label.lower().endswith(".tsv") else "excel"
    try:
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        return
    if not rows:
        return
    secret_columns = [(i, name) for i, name in enumerate(rows[0]) if secret_name(name)]
    for n, row in enumerate(rows[1:], 2):
        if any(NOT_A_SECRET in cell for cell in row):
            continue
        for i, name in secret_columns:
            if i < len(row) and not is_placeholder(row[i]):
                findings.append((label, n, "secret value", name.strip()))


def scan_text(text, label, findings):
    lines = text.splitlines()
    suffix = Path(label.rsplit(":", 1)[-1]).suffix.lower()
    is_json = suffix == ".json"
    is_code = suffix in CODE_SUFFIXES
    if suffix in CSV_SUFFIXES:
        scan_csv(text, label, findings)
    pending_name = None
    for n, line in enumerate(lines, 1):
        if NOT_A_SECRET in line:
            continue
        for kind, pattern in PATTERNS:
            if pattern.search(line):
                findings.append((label, n, kind, ""))
        if is_json:
            continue  # JSON is checked by its structure below
        scan_anywhere(line, label, n, findings, is_code)
        if is_code:
            continue  # in code only quoted literals count, and scan_anywhere found those
        m = KEY_VALUE_LINE.match(COMMENT_PREFIX.sub("", line))
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        if key == "name":
            pending_name = value.strip("\"'")
            continue
        if key == "value" and pending_name:
            if secret_name(pending_name) and not is_placeholder(value):
                findings.append((label, n, "secret value", pending_name))
            pending_name = None
            continue
        pending_name = None
        if key not in ("key", "value") and secret_name(key) and not is_placeholder(value) \
                and not is_prose(value) and not value.startswith(("{", "[")):
            findings.append((label, n, "secret value", key))
    if is_json:
        try:
            scan_json(json.loads(text), findings, label, lines=lines)
        except ValueError:
            pass


def scan_file(name, data, findings):
    """Any file that reads as UTF-8 text without NUL bytes; binary files are skipped."""
    if b"\x00" in data:
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return
    scan_text(text, name, findings)


def scan(path, findings):
    p = Path(path)
    if p.is_dir():
        for f in sorted(p.rglob("*")):
            if f.is_file() and ".git" not in f.parts:
                scan_file(str(f.relative_to(p)), f.read_bytes(), findings)
    elif zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            for info in z.infolist():
                if not info.is_dir():
                    scan_file(f"{p.name}:{info.filename}", z.read(info), findings)
    elif p.is_file():
        scan_file(p.name, p.read_bytes(), findings)
    else:
        raise FileNotFoundError(path)


def main():
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    findings = []
    for path in sys.argv[1:]:
        try:
            scan(path, findings)
        except (OSError, zipfile.BadZipFile) as e:
            print(f"cannot read {path}: {e}", file=sys.stderr)
            return 2
    seen = set()
    for label, line, kind, key in findings:
        entry = f"{label}:{line}" if line else label
        msg = f"{entry}: {kind}" + (f" ({key})" if key else "")
        if msg not in seen:
            seen.add(msg)
            print(msg)
    if seen:
        print(f"{len(seen)} possible secret(s); values not shown. A line that is certainly not a real secret "
              f"(doc example, placeholder, public test value) can be skipped with a comment holding "
              f"`{NOT_A_SECRET}` on it, only after the user says so for that line (a .json file has no comments: "
              "move the value out instead)", file=sys.stderr)
        return 1
    print("no secrets found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
