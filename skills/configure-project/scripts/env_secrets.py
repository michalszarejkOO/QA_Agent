#!/usr/bin/env python3
"""Reads secrets from the two local env files, without ever printing a value
unless asked for one by name.

Two levels, both on this machine only, never in a repo:
  project  <workDir>/.env.local                          what belongs to one product
                                                         (test account passwords, peppers,
                                                         environment API keys, DB access)
  user     ~/.claude/environments/.env.local             what belongs to the person and works
           (or under $CLAUDE_CONFIG_DIR)                 in every project (Bitbucket, GitLab,
                                                         Figma, Postman tokens)

A name is looked up in the project file first, then in the user file, so a
product can override a personal value (another account for one product).
Each product's testing-knowledge/setup.md lists the names it needs, what each
is for, where to get it and which level it goes into.

File format: one NAME=value per line; blank lines and lines starting with #
are skipped; an `export ` prefix and one pair of surrounding quotes are
removed.

Usage:
  env_secrets.py get NAME [--workdir DIR]       prints the value (for $(...) in a shell);
                                            exit 1 and a message on stderr if it's missing
  env_secrets.py where NAME... [--workdir DIR]  prints NAME: project | user | missing (never a value)
  env_secrets.py names [--workdir DIR]          every name in both files with its level (never a value)
  env_secrets.py init [--workdir DIR]           creates the missing files, empty, readable only by you

Without --workdir the project file is the nearest .env.local in the current
folder or above it.

From Python (a project skill's script):
  sys.path.insert(0, str(Path.home() / ".claude/skills/configure-project/scripts"))
  import env_secrets
  value = env_secrets.get("PASSWORD_PEPPER", workdir=WORK_DIR)

Stdlib only, works on macOS system Python 3.9.
"""
import os
import sys
from pathlib import Path

FILE_NAME = ".env.local"


def user_file():
    """The person's own secrets file in the QA_Agent environments folder."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(config_dir).expanduser() / "environments" / FILE_NAME


def project_file(workdir=None):
    """The product's secrets file: <workdir>/.env.local, or the nearest one above the current folder."""
    if workdir:
        return Path(str(workdir)).expanduser() / FILE_NAME
    folder = Path.cwd()
    for candidate in [folder] + list(folder.parents):
        path = candidate / FILE_NAME
        if path.is_file() and path != user_file():
            return path
    return None


def parse(path):
    """NAME -> value from one env file; an absent file gives an empty dict."""
    values = {}
    if path is None or not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name] = value
    return values


def levels(workdir=None):
    """The two files in lookup order, as (level, path, values)."""
    project = project_file(workdir)
    user = user_file()
    return [("project", project, parse(project)), ("user", user, parse(user))]


def where(name, workdir=None):
    """Which level holds the name: project, user, or missing."""
    for level, _path, values in levels(workdir):
        if values.get(name):
            return level
    return "missing"


def get(name, workdir=None):
    """The value of a name, project first, then user; None when neither has it."""
    for _level, _path, values in levels(workdir):
        if values.get(name):
            return values[name]
    return None


def create_private(path):
    """An empty file only its owner can read, with a header saying what it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = ("# Secrets for QA_Agent, NAME=value per line. Local only, never commit or share.\n"
              "# Which names go here: testing-knowledge/setup.md of each product.\n")
    path.write_text(header, encoding="utf-8")
    os.chmod(path, 0o600)


def read_workdir(args):
    """The value after --workdir, or None."""
    if "--workdir" not in args:
        return None
    position = args.index("--workdir")
    if position + 1 >= len(args):
        sys.exit("--workdir needs a folder")
    return args[position + 1]


def without_workdir(args):
    """The arguments with --workdir and its value removed."""
    if "--workdir" not in args:
        return args
    position = args.index("--workdir")
    return args[:position] + args[position + 2:]


def main(argv):
    workdir = read_workdir(argv)
    args = without_workdir(argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command = args[0]
    names = args[1:]

    if command == "get":
        if len(names) != 1:
            sys.exit("usage: env_secrets.py get NAME [--workdir DIR]")
        value = get(names[0], workdir)
        if value is None:
            project = project_file(workdir)
            print(f"{names[0]} is in neither {project or 'a project .env.local'} nor {user_file()}; "
                  f"see the product's testing-knowledge/setup.md for where to get it", file=sys.stderr)
            return 1
        print(value)
        return 0

    if command == "where":
        if not names:
            sys.exit("usage: env_secrets.py where NAME... [--workdir DIR]")
        for name in names:
            print(f"{name}: {where(name, workdir)}")
        return 0

    if command == "names":
        for level, path, values in levels(workdir):
            shown = path if path else "(no project .env.local found)"
            print(f"{level}: {shown}")
            for name in sorted(values):
                print(f"  {name}")
        return 0

    if command == "init":
        targets = [user_file()]
        if workdir:
            targets.append(project_file(workdir))
        for path in targets:
            if path.exists():
                print(f"exists: {path}")
            else:
                create_private(path)
                print(f"created: {path}")
        return 0

    sys.exit(f"unknown command: {command} (get, where, names, init)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
