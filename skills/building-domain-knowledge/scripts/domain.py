#!/usr/bin/env python3
"""Works with a product's domain knowledge: a folder of concept notes linked to each other.

The folder is <workDir>/domain-knowledge/ (see ../references/note-format.md):

    README.md          index of concepts, the table between the index markers is written by `index`
    open-questions.md  contradictions and gaps between spec, code and observed behaviour
    log.md             what was added, from where and why, and every decision the user made, oldest first
    concepts/<slug>.md one note per concept, linked with [[slug]]

Usage (DIR is the domain folder):

    domain.py new DIR <slug> --title "Purchase order" --kind entity
        create a concept note from the template (refuses to overwrite)
    domain.py index DIR
        rewrite the concept table in README.md (creates README.md, open-questions.md and log.md if missing)
    domain.py log DIR <kind> "<what happened>" [--by NAME]
        append a dated line to log.md; kind is one of build, finding, decision, question, refresh, fix;
        a decision line ends with "(by NAME)", the tester who answered (default: `tester`)
    domain.py lint DIR [--stale-days 180]
        check links, front matter and sources; exit 1 on errors, warnings are printed only
    domain.py related DIR <term> [<term> ...] [--depth 1] [--no-facts]
        the concepts a ticket is about with their facts and statuses, the concepts linked to them,
        their open questions; enough to use the notes without opening them
    domain.py find DIR <text>
        every fact line that mentions the text, with its concept and section
    domain.py graph DIR [--mermaid]
        every relation between concepts, as lines or as a Mermaid diagram
    domain.py stats DIR
        how many concepts, facts per status (agreed, intended-only, actual-only, ...), open questions
    domain.py questions DIR [--for user|po|team|all] [--count] [--tester NAME]
        the open questions (default: all), each in full, so they can be asked without opening the
        file; --count prints only how many. Every tester sees every question, in three groups:
        1. yours: "- Ask: user (YOU)" and plain "- Ask: user" (any tester)
        2. asked of another tester ("- Ask: user (anna)"): answer if you know
        3. asked of the PO or the team: answer if you know or already heard it
        --for narrows the list to one "- Ask:" kind (user = groups 1 and 2); --tester says who
        "you" is (default: `tester`). --all-testers is still accepted and changes nothing.
        A question with a "- Waits for:" line is parked until its ticket moves and is left out
        (one line says how many).
    domain.py questions DIR --waiting [--for user|po|team|all] [--count] [--tester NAME]
        the open questions that wait for a ticket ("- Waits for: ABC-123 (passes QA)"), in the same
        three groups, with the ticket keys first, so their status can be checked
    domain.py tester
        the short name this machine's tester signs answers with: the first word of
        `git config user.name`, in lower case (else $USER); used in {user: NAME YYYY-MM-DD}

Only the Python standard library is used.
"""

import os
import re
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

KINDS = ("entity", "role", "process", "integration", "term")
REQUIRED_FRONT_MATTER = ("name", "title", "kind", "updated")

INDEX_START = "<!-- index:start -->"
INDEX_END = "<!-- index:end -->"

LINK = re.compile(r"\[\[([a-z0-9][a-z0-9-]*)\]\]")
SOURCE_TAG = re.compile(r"\{([^{}]+)\}\s*$")
KNOWN_ISSUE_FILE = re.compile(r"known-issues/([A-Za-z0-9._-]+\.md)")
RELATION_LINE = re.compile(r"^-\s+(?P<verb>[^\[\]]+?)\s+\[\[(?P<target>[a-z0-9][a-z0-9-]*)\]\](?P<rest>.*)$")
OPEN_QUESTION_HEADING = re.compile(r"^###\s+(?P<id>Q-\d+)\b(?P<title>.*)$")
OPEN_QUESTION_STATUS = re.compile(r"^-\s+Status:\s*(?P<status>\w+)", re.IGNORECASE)
OPEN_QUESTION_ASK = re.compile(r"^-\s+Ask:\s*(?P<ask>.*)$", re.IGNORECASE)
# "- Waits for: ABC-123, ABC-124 (what must happen, e.g. passes QA)": keys first, the reason in brackets.
OPEN_QUESTION_WAITS = re.compile(r"^-\s+Waits for:\s*(?P<keys>[^(]*?)\s*(?:\((?P<why>.*)\))?\s*$", re.IGNORECASE)
TICKET_KEY = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")
# A `user:` source: the tester who confirmed it and the date ("user: anna 2026-12-03"); the older
# form without a name ("user: 2026-12-03") is still valid.
USER_SOURCE = re.compile(r"^user:\s*(?:(?P<name>[^\W\d][\w.-]*)\s+)?\d{4}-\d{2}-\d{2}\b", re.IGNORECASE)
# "- Ask: user (anna)": the tester who most likely knows; plain "user" is for any tester. Everyone
# sees the question either way (questions DIR, question_section).
ASK_USER_NAME = re.compile(r"^(?:the\s+)?user\s*\(\s*(?P<name>[^\W\d][\w.-]*)\s*\)", re.IGNORECASE)
LOG_QUESTION_LINE = re.compile(r"^-\s+(?P<date>\d{4}-\d{2}-\d{2})\s+question:\s*(?P<id>Q-\d+)\b")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
HOW_TO_USE_FACTS = """How to use these facts (building-domain-knowledge, note-format.md):
  [agreed] [intended-only]   may be an expected result; name the note as the source
  [actual-only]              the app does it, nothing says it should: NOT an expected result, ask about it
  [known-bug]                a known defect, the intended line next to it is the expected result;
                             its known-issues/ file (in ../testing-knowledge/) says how to recognise it
  [inferred] [none]          a guess: NOT an expected result
  Report anything that disagrees with these as a domain finding, never settle it yourself.
"""

# Who an open question waits for: the first word of its "- Ask:" line ("the" left out).
ASKEES = ("user", "po", "team")

LOG_KINDS = ("build", "finding", "decision", "question", "refresh", "fix")

# Sections whose bullets are facts and must carry a {source} tag.
SECTIONS_WITHOUT_SOURCES = ("tested in", "open questions")
# Where a concept lives (endpoints, screens, tables) is only ever shown by code or
# the app: those lines need a source but are not rules waiting for a decision.
SECTIONS_OF_LOCATIONS = ("where in the app",)

# Intended sources say how the product should work, actual ones how it does work (bugs included).
# Only an intended source makes a fact usable as an expected result; see note-format.md.
INTENDED_KINDS = ("spec", "ticket", "user")
ACTUAL_KINDS = ("code", "observed", "bug")
# `issue` points to a known-issues file for a gap that is not a defect (work planned for later,
# agreed with the team); it is neither side, so the fact's status comes from its other sources.
SOURCE_KINDS = INTENDED_KINDS + ACTUAL_KINDS + ("inferred", "issue")
# Source kinds that must name their file in ../testing-knowledge/known-issues/.
KNOWN_ISSUE_KINDS = ("bug", "issue")
STATUSES = ("agreed", "intended-only", "actual-only", "known-bug", "inferred", "none")

NOTE_TEMPLATE = """---
name: {slug}
title: {title}
kind: {kind}
aliases:
updated: {today}
---

# {title}

What it is, who uses it and why it exists, in two or three sentences. {{inferred: not written yet}}

## Lifecycle

## Rules

## Relations

## Where in the app

## Tested in

## Open questions
"""

README_TEMPLATE = """# Domain knowledge

How the product works as a business: its concepts, their states, rules and how
they connect. Written and kept current with the `building-domain-knowledge`
skill. Testing logistics (environments, logins, test data) are in
../testing-knowledge/, not here.

- One note per concept in `concepts/`, linked with `[[slug]]`.
- Every fact ends with its source in braces, see the skill's note-format.md.
- Contradictions and gaps: [open-questions.md](open-questions.md).
- Known defects: a fact with a `bug:` source names its file in
  [../testing-knowledge/known-issues/](../testing-knowledge/known-issues/README.md),
  where the testing knowledge says how to recognise it.
- What was added, from where and why, and the user's decisions: [log.md](log.md).

{start}
{end}
"""

LOG_TEMPLATE = """# Log

What happened to the domain notes, oldest first, one line each: the date, the
kind (build, finding, decision, question, refresh, fix), what changed, the
notes it touched and where it came from (ticket, commit, page, the user).
Append only; never edit or remove a line. Written with `domain.py log`.

"""

OPEN_QUESTIONS_TEMPLATE = """# Open questions

Places where the spec, the code and the observed behaviour disagree, or where
nothing says how the product should behave. One entry per question; resolved
entries stay with the answer.

"""


@dataclass
class Relation:
    source: str
    verb: str
    target: str
    note: str


@dataclass
class Fact:
    concept: str
    section: str
    text: str
    sources: list


@dataclass
class Concept:
    slug: str
    path: Path
    front_matter: dict
    body: str
    relations: list = field(default_factory=list)
    mentions: set = field(default_factory=set)
    facts: list = field(default_factory=list)

    @property
    def title(self):
        return self.front_matter.get("title", self.slug)

    @property
    def kind(self):
        return self.front_matter.get("kind", "")

    @property
    def aliases(self):
        raw = self.front_matter.get("aliases", "")
        raw = raw.strip().strip("[]")
        if not raw:
            return []
        return [alias.strip() for alias in raw.split(",") if alias.strip()]


@dataclass
class OpenQuestion:
    question_id: str
    title: str
    status: str
    concepts: set
    ask: str = ""
    lines: list = field(default_factory=list)
    waits_for: list = field(default_factory=list)
    waits_why: str = ""
    # tokens of the "- Waits for:" line that are not ticket keys (lint reports them)
    waits_bad: list = field(default_factory=list)
    has_waits_line: bool = False

    @property
    def waiting(self):
        """True when the question is parked until a ticket moves ("- Waits for:" with a key)."""
        return bool(self.waits_for)

    @property
    def askee(self):
        """user / po / team from the "- Ask:" line, "" when it has none or names someone else."""
        words = re.findall(r"[a-z]+", self.ask.lower())
        if words and words[0] == "the":
            words = words[1:]
        if words and words[0] in ASKEES:
            return words[0]
        return ""

    @property
    def ask_hint(self):
        """The name in brackets after `user` ("- Ask: user (anna)", "user (BA)") as written; "" without one.

        It says who most likely knows the answer, it never hides the question from anyone.
        """
        match = ASK_USER_NAME.match(self.ask.strip())
        if match and self.askee == "user":
            return match.group("name")
        return ""

    @property
    def ask_name(self):
        """ask_hint in lower case, to compare with a tester's name."""
        return self.ask_hint.lower()

    def for_tester(self, tester):
        """True when the question is `tester`'s own: a user question with no name on it, or theirs."""
        return not self.ask_name or (bool(tester) and self.ask_name == tester.lower())


@dataclass
class Domain:
    root: Path
    concepts: dict
    open_questions: list


def split_front_matter(text):
    """Returns (front matter as a dict, body). Front matter is simple `key: value` lines between --- lines."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    header = text[4:end]
    body = text[end + 4:].lstrip("\n")
    values = {}
    for line in header.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip()
    return values, body


def parse_sources(tag_text):
    """'{spec: Statuses page; code: api@stage:Foo.java}' content -> ['spec: Statuses page', 'code: ...']."""
    return [part.strip() for part in tag_text.split(";") if part.strip()]


def source_kind(source):
    return source.split(":", 1)[0].strip().lower()


def read_concept(path):
    text = path.read_text(encoding="utf-8")
    front_matter, body = split_front_matter(text)
    concept = Concept(slug=path.stem, path=path, front_matter=front_matter, body=body)

    section = ""
    for line in body.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        for linked in LINK.findall(line):
            if linked != concept.slug:
                concept.mentions.add(linked)
        if not line.startswith("- "):
            continue
        if section.lower() == "relations":
            match = RELATION_LINE.match(line)
            if match:
                note = SOURCE_TAG.sub("", match.group("rest")).strip().lstrip(":").strip()
                concept.relations.append(Relation(concept.slug, match.group("verb").strip(), match.group("target"), note))
        tag = SOURCE_TAG.search(line)
        sources = parse_sources(tag.group(1)) if tag else []
        concept.facts.append(Fact(concept.slug, section, line[2:].strip(), sources))
    return concept


def read_open_questions(path):
    if not path.exists():
        return []
    questions = []
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        heading = OPEN_QUESTION_HEADING.match(line)
        if heading:
            current = OpenQuestion(heading.group("id"), heading.group("title").strip(" -:"), "open", set())
            current.lines.append(line)
            questions.append(current)
            continue
        if current is None:
            continue
        if line.startswith("#"):
            current = None
            continue
        if line.strip():
            current.lines.append(line)
        ask = OPEN_QUESTION_ASK.match(line)
        if ask:
            current.ask = ask.group("ask").strip()
        waits = OPEN_QUESTION_WAITS.match(line)
        if waits:
            current.has_waits_line = True
            current.waits_why = (waits.group("why") or "").strip()
            for token in re.split(r"[,\s]+|\band\b", waits.group("keys")):
                token = token.strip()
                if not token:
                    continue
                if TICKET_KEY.match(token):
                    current.waits_for.append(token)
                else:
                    current.waits_bad.append(token)
        status = OPEN_QUESTION_STATUS.match(line)
        if status:
            current.status = status.group("status").lower()
        current.concepts.update(LINK.findall(line))
    return questions


def load(root):
    root = Path(root).expanduser()
    concepts_dir = root / "concepts"
    concepts = {}
    if concepts_dir.is_dir():
        for path in sorted(concepts_dir.glob("*.md")):
            concept = read_concept(path)
            concepts[concept.slug] = concept
    open_questions = read_open_questions(root / "open-questions.md")
    return Domain(root=root, concepts=concepts, open_questions=open_questions)


def fact_status(fact):
    """agreed / intended-only / actual-only / known-bug / inferred / none, from the fact's source tag.

    Code and observed behaviour show what the product does, not what it should do,
    so they never make a fact agreed without an intended source next to them.
    """
    kinds = {source_kind(source) for source in fact.sources}
    if not kinds:
        return "none"
    if "bug" in kinds:
        return "known-bug"
    has_intended = bool(kinds & set(INTENDED_KINDS))
    has_actual = bool(kinds & set(ACTUAL_KINDS))
    if has_intended and has_actual:
        return "agreed"
    if has_intended:
        return "intended-only"
    if has_actual:
        return "actual-only"
    return "inferred"


def status_counts(concept):
    counts = {}
    for fact in concept.facts:
        if fact.section.lower() in SECTIONS_WITHOUT_SOURCES:
            continue
        status = fact_status(fact)
        counts[status] = counts.get(status, 0) + 1
    return counts


def open_question_count(domain, slug):
    return sum(1 for question in domain.open_questions if question.status == "open" and slug in question.concepts)


def neighbours(domain, slug):
    """Concepts linked to `slug` in either direction: list of (other slug, how they're linked)."""
    found = []
    concept = domain.concepts.get(slug)
    if concept:
        related_by_relation = set()
        for relation in concept.relations:
            found.append((relation.target, f"{relation.verb} [[{relation.target}]]" + (f": {relation.note}" if relation.note else "")))
            related_by_relation.add(relation.target)
        for mentioned in sorted(concept.mentions - related_by_relation):
            found.append((mentioned, f"mentions [[{mentioned}]]"))
    for other in domain.concepts.values():
        if other.slug == slug:
            continue
        for relation in other.relations:
            if relation.target == slug:
                found.append((other.slug, f"[[{other.slug}]] {relation.verb} this" + (f": {relation.note}" if relation.note else "")))
        if slug in other.mentions and all(relation.target != slug for relation in other.relations):
            found.append((other.slug, f"[[{other.slug}]] mentions this"))
    return found


def match_terms(domain, terms):
    """Concepts whose slug, title or alias contains a term; if none, concepts whose text contains it."""
    matched = {}
    for term in terms:
        needle = term.lower()
        by_name = []
        for concept in domain.concepts.values():
            names = [concept.slug, concept.title.lower()] + [alias.lower() for alias in concept.aliases]
            if any(needle in name for name in names):
                by_name.append(concept.slug)
        if by_name:
            for slug in by_name:
                matched.setdefault(slug, f"name matches '{term}'")
            continue
        for concept in domain.concepts.values():
            if needle in concept.body.lower():
                matched.setdefault(concept.slug, f"text mentions '{term}'")
    return matched


def cmd_new(args):
    if len(args) < 2:
        sys.exit("usage: new DIR <slug> --title \"Title\" --kind entity|role|process|integration|term")
    root, slug = Path(args[0]).expanduser(), args[1]
    if not SLUG.match(slug):
        sys.exit(f"slug must be lowercase words joined by '-', got {slug!r}")
    title = option(args, "--title") or slug.replace("-", " ").capitalize()
    kind = option(args, "--kind") or "entity"
    if kind not in KINDS:
        sys.exit(f"kind must be one of {', '.join(KINDS)}")
    path = root / "concepts" / f"{slug}.md"
    if path.exists():
        sys.exit(f"{path} already exists; edit it instead")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NOTE_TEMPLATE.format(slug=slug, title=title, kind=kind, today=date.today().isoformat()), encoding="utf-8")
    ensure_skeleton(root)
    print(path)


def ensure_skeleton(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "concepts").mkdir(exist_ok=True)
    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(README_TEMPLATE.format(start=INDEX_START, end=INDEX_END), encoding="utf-8")
    questions = root / "open-questions.md"
    if not questions.exists():
        questions.write_text(OPEN_QUESTIONS_TEMPLATE, encoding="utf-8")
    log = root / "log.md"
    if not log.exists():
        log.write_text(LOG_TEMPLATE, encoding="utf-8")


def index_table(domain):
    lines = [
        "| Concept | Kind | Also called | Linked to | Open questions | Updated |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for concept in sorted(domain.concepts.values(), key=lambda item: (item.kind, item.title.lower())):
        linked = sorted({relation.target for relation in concept.relations})
        linked_text = ", ".join(linked) if linked else "-"
        aliases = ", ".join(concept.aliases) if concept.aliases else "-"
        questions = open_question_count(domain, concept.slug)
        lines.append(
            f"| [{concept.title}](concepts/{concept.slug}.md) | {concept.kind} | {aliases} | {linked_text} "
            f"| {questions if questions else '-'} | {concept.front_matter.get('updated', '-')} |"
        )
    return "\n".join(lines)


def cmd_index(args):
    if not args:
        sys.exit("usage: index DIR")
    root = Path(args[0]).expanduser()
    ensure_skeleton(root)
    domain = load(root)
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    if INDEX_START not in text or INDEX_END not in text:
        text = text.rstrip("\n") + f"\n\n{INDEX_START}\n{INDEX_END}\n"
    before = text.split(INDEX_START)[0]
    after = text.split(INDEX_END, 1)[1]
    readme.write_text(f"{before}{INDEX_START}\n{index_table(domain)}\n{INDEX_END}{after}", encoding="utf-8")
    print(f"{readme}: {len(domain.concepts)} concepts")


def definition_text(concept):
    """The definition paragraph: the text between the `# Title` line and the first `## ` section."""
    lines = []
    for line in concept.body.splitlines():
        if line.startswith("## "):
            break
        if line.startswith("# ") or not line.strip():
            continue
        lines.append(line.strip())
    return " ".join(lines)


def known_issue_warnings(root, concept, fact):
    """Warnings for a `bug:` or `issue:` source that names no known-issues file, or one that is gone.

    The file lives in the testing knowledge next to this folder. A file that is gone usually
    means the issue was fixed and removed, so the fact should become the agreed one.
    """
    warnings = []
    known_issues_dir = root.parent / "testing-knowledge" / "known-issues"
    for source in fact.sources:
        kind = source_kind(source)
        if kind not in KNOWN_ISSUE_KINDS:
            continue
        match = KNOWN_ISSUE_FILE.search(source)
        if match is None:
            warnings.append(f"{concept.path.name}: '{source}' names no known-issues/<file>.md; "
                            "add the file in ../testing-knowledge/known-issues/ and name it here")
            continue
        if not known_issues_dir.is_dir():
            continue
        if not (known_issues_dir / match.group(1)).is_file():
            warnings.append(f"{concept.path.name}: known-issues/{match.group(1)} is gone (fixed?) but "
                            f"'{shorten(fact.text)}' still cites it; ask the user before rewriting the fact")
    return warnings


def cmd_lint(args):
    if not args:
        sys.exit("usage: lint DIR [--stale-days 180]")
    root = Path(args[0]).expanduser()
    stale_days = int(option(args, "--stale-days") or 180)
    domain = load(root)
    errors = []
    warnings = []

    if not domain.concepts:
        errors.append(f"no concept notes in {root / 'concepts'}")

    for concept in domain.concepts.values():
        name = concept.path.name
        for key in REQUIRED_FRONT_MATTER:
            if not concept.front_matter.get(key):
                errors.append(f"{name}: front matter has no '{key}'")
        if concept.front_matter.get("name") and concept.front_matter["name"] != concept.slug:
            errors.append(f"{name}: 'name' is {concept.front_matter['name']!r}, the file name says {concept.slug!r}")
        if concept.kind and concept.kind not in KINDS:
            errors.append(f"{name}: kind {concept.kind!r} is not one of {', '.join(KINDS)}")
        for linked in sorted(concept.mentions | {relation.target for relation in concept.relations}):
            if linked not in domain.concepts:
                errors.append(f"{name}: [[{linked}]] has no note (concepts/{linked}.md)")
        definition = definition_text(concept)
        if definition and not SOURCE_TAG.search(definition):
            warnings.append(f"{name}: the definition has no {{source}}; end it with one, like every fact")
        for fact in concept.facts:
            if fact.section.lower() in SECTIONS_WITHOUT_SOURCES:
                continue
            kinds = {source_kind(source) for source in fact.sources}
            if "issue" in kinds and not kinds & set(INTENDED_KINDS):
                warnings.append(f"{name} / {fact.section}: 'issue:' needs an intended source next to it "
                                f"(who agreed the gap is planned) on '{shorten(fact.text)}'")
            if not fact.sources:
                warnings.append(f"{name} / {fact.section}: no {{source}} on '{shorten(fact.text)}'")
            for source in fact.sources:
                if source_kind(source) not in SOURCE_KINDS:
                    warnings.append(f"{name}: unknown source kind in '{source}' (use {', '.join(SOURCE_KINDS)})")
                elif source_kind(source) == "user" and not USER_SOURCE.match(source):
                    warnings.append(f"{name}: '{source}' should be 'user: NAME YYYY-MM-DD' (the tester who "
                                    "confirmed it and the date; the older 'user: YYYY-MM-DD' is fine too)")
            warnings.extend(known_issue_warnings(root, concept, fact))
        unconfirmed = sum(1 for fact in concept.facts
                          if fact.section.lower() not in SECTIONS_WITHOUT_SOURCES + SECTIONS_OF_LOCATIONS
                          and fact_status(fact) == "actual-only")
        if unconfirmed:
            warnings.append(f"{name}: {unconfirmed} actual-only facts (code or behaviour, nothing says it should be so); "
                            "ask the user before using them as rules")
        if not neighbours(domain, concept.slug):
            warnings.append(f"{name}: not linked to or from any other concept")
        updated = concept.front_matter.get("updated", "")
        try:
            age = (date.today() - datetime.strptime(updated, "%Y-%m-%d").date()).days
            if age > stale_days:
                warnings.append(f"{name}: updated {age} days ago, check it against the current code")
        except ValueError:
            if updated:
                errors.append(f"{name}: 'updated' must be YYYY-MM-DD, got {updated!r}")

    for question in domain.open_questions:
        for linked in sorted(question.concepts):
            if linked not in domain.concepts:
                errors.append(f"open-questions.md {question.question_id}: [[{linked}]] has no note")
        if question.status == "open" and not question.askee:
            warnings.append(f"open-questions.md {question.question_id}: '- Ask:' must start with "
                            f"{', '.join(ASKEES)}, so `questions` and the session-start reminder find it")
        if question.has_waits_line and (question.waits_bad or not question.waits_for):
            bad = ", ".join(question.waits_bad) or "no key"
            errors.append(f"open-questions.md {question.question_id}: '- Waits for:' must start with ticket keys "
                          f"such as ABC-123, then the reason in brackets; got {bad}")

    log = root / "log.md"
    if domain.concepts and not log.exists():
        warnings.append("no log.md: run `domain.py index` to create it, and log what was built")
    elif log.exists():
        for linked in sorted(set(LINK.findall(log.read_text(encoding="utf-8")))):
            if linked not in domain.concepts:
                warnings.append(f"log.md: [[{linked}]] has no note (renamed or removed?)")

    readme = root / "README.md"
    if readme.exists() and domain.concepts:
        text = readme.read_text(encoding="utf-8")
        if index_table(domain) not in text:
            warnings.append("README.md index is out of date: run `domain.py index`")

    for line in errors:
        print(f"ERROR {line}")
    for line in warnings:
        print(f"WARN  {line}")
    if not errors and not warnings:
        print("ok")
    elif not errors:
        print(f"ok with {len(warnings)} warnings")
    sys.exit(1 if errors else 0)


def cmd_related(args):
    positional = without_option(args, "--depth")
    if len(positional) < 2:
        sys.exit("usage: related DIR <term> [<term> ...] [--depth 1]")
    depth = int(option(args, "--depth") or 1)
    show_facts = "--no-facts" not in positional
    positional = [arg for arg in positional if arg != "--no-facts"]
    domain = load(positional[0])
    matched = match_terms(domain, positional[1:])
    if not matched:
        print("no concept matches; the domain notes don't cover this yet")
        return

    distance = {slug: 0 for slug in matched}
    reached_by = {}
    queue = deque(matched)
    while queue:
        slug = queue.popleft()
        if distance[slug] >= depth:
            continue
        for other, how in neighbours(domain, slug):
            if other not in domain.concepts or other in distance:
                continue
            distance[other] = distance[slug] + 1
            reached_by[other] = f"from [[{slug}]]: {how}"
            queue.append(other)

    print(HOW_TO_USE_FACTS)
    print("About the ticket:")
    for slug, why in matched.items():
        concept = domain.concepts[slug]
        print(f"  {slug} ({why}, {open_question_count(domain, slug)} open questions)")
        print(f"    {concept.path}")
        if show_facts:
            for fact in concept.facts:
                if fact.section.lower() in SECTIONS_WITHOUT_SOURCES:
                    continue
                print(f"    [{fact_status(fact)}] {fact.section}: {fact.text}")
    linked = [slug for slug in distance if slug not in matched]
    if linked:
        print("Linked to them (candidates for impact, not scope by themselves):")
        for slug in sorted(linked, key=lambda item: (distance[item], item)):
            print(f"  {slug} (depth {distance[slug]}; {reached_by[slug]})")
            print(f"    {domain.concepts[slug].path}")
    questions = [q for q in domain.open_questions if q.status == "open" and q.concepts & set(distance)]
    if questions:
        print("Open questions on these concepts:")
        for question in questions:
            waits = f" (waits for {', '.join(question.waits_for)})" if question.waiting else ""
            print(f"  {question.question_id} {question.title}{waits}")


def tester_name():
    """The short name answers are signed with: the first word of `git config user.name`, lower case.

    Falls back to $USER (or $USERNAME); "" when neither is known. Letters, digits, '.', '-' and '_' only,
    so it fits {user: NAME YYYY-MM-DD} and "- Ask: user (NAME)".
    """
    raw = ""
    try:
        result = subprocess.run(["git", "config", "--get", "user.name"], capture_output=True, text=True, timeout=5)
        raw = result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        raw = ""
    if not raw:
        raw = os.environ.get("USER") or os.environ.get("USERNAME") or ""
    words = raw.split()
    if not words:
        return ""
    name = re.sub(r"[^\w.-]", "", words[0].lower())
    if not name or not re.match(r"^[^\W\d]", name):
        return ""
    return name


def cmd_tester(args):
    name = tester_name()
    if not name:
        sys.exit("no tester name: set `git config --global user.name`")
    print(name)


def cmd_log(args):
    by = option(args, "--by")
    args = without_option(args, "--by")
    if len(args) < 3:
        sys.exit(f"usage: log DIR <kind> \"<what happened>\" [--by NAME]; kind is one of {', '.join(LOG_KINDS)}")
    root, kind = Path(args[0]).expanduser(), args[1]
    if kind not in LOG_KINDS:
        sys.exit(f"kind must be one of {', '.join(LOG_KINDS)}")
    message = " ".join(args[2:]).strip()
    if not message:
        sys.exit("say what happened")
    if kind == "decision":
        name = by or tester_name()
        if name and not re.search(r"\(by [^()]+\)\s*$", message):
            message = f"{message} (by {name})"
    ensure_skeleton(root)
    line = f"- {date.today().isoformat()} {kind}: {message}\n"
    with (root / "log.md").open("a", encoding="utf-8") as log:
        log.write(line)
    print(line.strip())


def cmd_find(args):
    if len(args) < 2:
        sys.exit("usage: find DIR <text>")
    domain = load(args[0])
    needle = " ".join(args[1:]).lower()
    hits = 0
    for concept in domain.concepts.values():
        for fact in concept.facts:
            if needle in fact.text.lower():
                hits += 1
                print(f"{concept.slug} / {fact.section} [{fact_status(fact)}]: {fact.text}")
    if not hits:
        print("no fact mentions it")


def cmd_graph(args):
    if not args:
        sys.exit("usage: graph DIR [--mermaid]")
    domain = load(args[0])
    relations = [relation for concept in domain.concepts.values() for relation in concept.relations]
    if "--mermaid" in args:
        print("flowchart LR")
        for concept in domain.concepts.values():
            print(f'  {mermaid_id(concept.slug)}["{concept.title}"]')
        for relation in relations:
            print(f"  {mermaid_id(relation.source)} -- \"{relation.verb}\" --> {mermaid_id(relation.target)}")
        return
    for relation in relations:
        print(f"{relation.source} --{relation.verb}--> {relation.target}")


def cmd_stats(args):
    if not args:
        sys.exit("usage: stats DIR")
    domain = load(args[0])
    counts = {}
    for concept in domain.concepts.values():
        for status, count in status_counts(concept).items():
            counts[status] = counts.get(status, 0) + count
    relations = sum(len(concept.relations) for concept in domain.concepts.values())
    open_count = sum(1 for question in domain.open_questions if question.status == "open")
    print(f"concepts: {len(domain.concepts)}")
    print(f"relations: {relations}")
    for status in STATUSES:
        if counts.get(status):
            print(f"facts {status}: {counts[status]}")
    print(f"open questions: {open_count} open, {len(domain.open_questions) - open_count} resolved")


def open_for(domain, who):
    """Open questions waiting for `who` (user, po, team), or all open ones for "all".

    A question parked until a ticket moves ("- Waits for:") is left out: it can't be
    answered yet. open_waiting lists those.
    """
    return [question for question in domain.open_questions
            if question.status == "open" and not question.waiting
            and (who == "all" or question.askee == who)]


def open_waiting(domain, who="all"):
    """Open questions with a "- Waits for:" ticket, for `who` or for everyone."""
    return [question for question in domain.open_questions
            if question.status == "open" and question.waiting
            and (who == "all" or question.askee == who)]


def question_dates(root):
    """{Q-id: date the question was logged} from log.md's `question` lines (first line wins)."""
    log = Path(root) / "log.md"
    dates = {}
    if not log.exists():
        return dates
    for line in log.read_text(encoding="utf-8").splitlines():
        match = LOG_QUESTION_LINE.match(line)
        if match:
            dates.setdefault(match.group("id"), match.group("date"))
    return dates


def oldest_date(domain, questions):
    """The earliest log.md date among `questions`, or "" when none of them was logged."""
    dates = question_dates(domain.root)
    found = [dates[question.question_id] for question in questions if question.question_id in dates]
    return min(found) if found else ""


# The groups every tester sees the open questions in, own first (SKILL.md, "Asking the open
# questions"). Nothing is hidden: a name in "- Ask: user (anna)" only says who most likely knows.
SECTION_YOURS = 1
SECTION_OTHER_TESTERS = 2
SECTION_PO_TEAM = 3
SECTION_TITLES = {
    SECTION_YOURS: "Yours (- Ask: user with your name, or with none: any tester)",
    SECTION_OTHER_TESTERS: "Asked of another tester: answer if you know",
    SECTION_PO_TEAM: "Asked of the PO or the team: answer if you know or already heard it",
}


def question_section(question, tester):
    """SECTION_YOURS, SECTION_OTHER_TESTERS or SECTION_PO_TEAM for `tester`.

    A question without a known "- Ask:" word (lint warns about it) is anyone's, so it counts as yours.
    """
    if question.askee in ("po", "team"):
        return SECTION_PO_TEAM
    if question.for_tester(tester):
        return SECTION_YOURS
    return SECTION_OTHER_TESTERS


def by_section(questions, tester):
    """{section: [questions]} for all three sections, each list in the file's order."""
    groups = {section: [] for section in SECTION_TITLES}
    for question in questions:
        groups[question_section(question, tester)].append(question)
    return groups


def section_note(question, tester):
    """The line shown above a question that isn't the tester's own; "" for their own."""
    section = question_section(question, tester)
    if section == SECTION_OTHER_TESTERS:
        return f"(asked of {question.ask_hint}: answer if you know)"
    if section == SECTION_PO_TEAM:
        whom = "the PO" if question.askee == "po" else "the team"
        return f"(asked of {whom}: answer if you know or already heard it)"
    return ""


def section_counts(groups):
    """'2 yours, 1 asked of other testers, 2 for the PO and the team', leaving out empty groups."""
    names = {
        SECTION_YOURS: "yours",
        SECTION_OTHER_TESTERS: "asked of other testers",
        SECTION_PO_TEAM: "for the PO and the team",
    }
    parts = [f"{len(groups[section])} {names[section]}" for section in SECTION_TITLES if groups[section]]
    return ", ".join(parts)


def print_question_groups(groups, tester, waiting):
    for section, title in SECTION_TITLES.items():
        if not groups[section]:
            continue
        print(f"== {title} ==\n")
        for question in groups[section]:
            note = section_note(question, tester)
            if note:
                print(note)
            if waiting:
                why = f" ({question.waits_why})" if question.waits_why else ""
                print(f"waits for: {', '.join(question.waits_for)}{why}; ask: {question.askee or '?'}")
            print("\n".join(question.lines))
            print()


def cmd_questions(args):
    positional = without_option(without_option(args, "--for"), "--tester")
    if not positional:
        sys.exit("usage: questions DIR [--for user|po|team|all] [--waiting] [--count] [--tester NAME]")
    waiting = "--waiting" in positional
    who = option(args, "--for") or "all"
    if who not in ASKEES + ("all",):
        sys.exit(f"--for must be one of {', '.join(ASKEES)}, all")
    tester = option(args, "--tester") or tester_name()
    domain = load(positional[0])
    if waiting:
        questions = open_waiting(domain, who)
    else:
        questions = open_for(domain, who)
    if "--count" in positional:
        print(len(questions))
        return
    groups = by_section(questions, tester)
    you = f" (you: {tester})" if tester else ""
    if waiting:
        if not questions:
            print("no open question waits for a ticket")
            return
        print(f"{len(questions)} open questions wait for a ticket{you}: {section_counts(groups)}\n")
        print_question_groups(groups, tester, waiting=True)
        return
    parked = len(open_waiting(domain, who))
    if not questions:
        print("no open questions" if who == "all" else f"no open questions for {who}")
    else:
        print(f"{len(questions)} open questions{you}: {section_counts(groups)}\n")
        print_question_groups(groups, tester, waiting=False)
    if parked:
        print(f"{parked} more parked until a ticket moves: domain.py questions DIR --waiting")


def mermaid_id(slug):
    return slug.replace("-", "_")


def shorten(text, limit=70):
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def option(args, name):
    if name in args:
        position = args.index(name)
        if position + 1 < len(args):
            return args[position + 1]
    return None


def without_option(args, name):
    """The arguments with `name` and the value after it left out."""
    remaining = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg == name:
            skip_next = True
            continue
        remaining.append(arg)
    return remaining


COMMANDS = {
    "new": cmd_new,
    "index": cmd_index,
    "lint": cmd_lint,
    "related": cmd_related,
    "log": cmd_log,
    "find": cmd_find,
    "graph": cmd_graph,
    "stats": cmd_stats,
    "questions": cmd_questions,
    "tester": cmd_tester,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
