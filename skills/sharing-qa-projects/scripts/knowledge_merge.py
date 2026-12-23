#!/usr/bin/env python3
"""Merges the two knowledge files that every tester appends to, so a pull
doesn't stop on them when both sides added something (knowledge_sync.py pull
and hook use it; nothing here touches files or git).

  log.md (domain-knowledge/ and testing-knowledge/)
      union_log: every line of both sides, identical lines once, entries sorted
      by their date (stable: a line without a date stays after the line it
      followed). Never a question for the user.
  domain-knowledge/open-questions.md
      merge_open_questions: question by question against the base (what both
      sides last agreed on). A question only one side changed takes that side;
      a question both sides changed differently can't be merged (None, the
      user decides the file). A number both sides used for different new
      questions keeps this machine's question; the team's one is renumbered to
      the next free number, and renumber() rewrites its "Q-NNN" references in
      the files that came with it.
      moved_questions: on the other machines, which questions of the base the
      team now has under another number (a colleague's merge moved them), so
      a pull can say so and fix this machine's unpublished references.

Stdlib only, works on macOS system Python 3.9.
"""
import re
from typing import Dict, List, Optional, Tuple

LOG_ENTRY = re.compile(r"^-\s+(?P<date>\d{4}-\d{2}-\d{2})\b")
QUESTION_HEADING = re.compile(r"^###\s+(?P<id>Q-(?P<number>\d+))\b")
QUESTION_ID = re.compile(r"\bQ-(\d+)\b")


# ---------------------------------------------------------------- log.md

def split_log(text):
    """(header lines, entry lines): the header is everything before the first "- " line."""
    lines = text.splitlines()
    for position, line in enumerate(lines):
        if line.startswith("- "):
            return lines[:position], lines[position:]
    return lines, []


def union_log(local_text, team_text, base_text=None):
    """Both sides' log lines, identical lines once, sorted by date; this machine's header.

    A line without a date (a continuation, a note) takes the date of the line
    before it, so it stays where it was. Blank lines between entries are dropped.
    With the base (what both sides last agreed on), a base line one side no
    longer has was rewritten there (a renumbered question) and is left out.
    """
    local_header, local_entries = split_log(local_text)
    team_header, team_entries = split_log(team_text)
    header = local_header if any(line.strip() for line in local_header) else team_header
    seen = set()
    if base_text is not None:
        _base_header, base_entries = split_log(base_text)
        local_keys = {line.rstrip() for line in local_entries}
        team_keys = {line.rstrip() for line in team_entries}
        for line in base_entries:
            key = line.rstrip()
            if key not in local_keys or key not in team_keys:
                seen.add(key)
    entries = []
    for line in local_entries + team_entries:
        key = line.rstrip()
        if not key.strip() or key in seen:
            continue
        seen.add(key)
        entries.append(key)
    dated = []
    current = ""
    for order, line in enumerate(entries):
        match = LOG_ENTRY.match(line)
        if match:
            current = match.group("date")
        dated.append((current, order, line))
    dated.sort(key=lambda item: (item[0], item[1]))
    header_text = "\n".join(header).rstrip("\n")
    body = "\n".join(line for _date, _order, line in dated)
    if header_text and body:
        return f"{header_text}\n\n{body}\n"
    return f"{header_text}{body}\n"


def renumber_new_lines(local_text, team_text, mapping):
    """The team's text with Q-NNN in `mapping` replaced only on lines this machine doesn't have.

    Lines both sides have were written before the clash and mean this machine's
    question; the team's new lines mean the team's one, which got a new number.
    """
    if not mapping:
        return team_text
    local_lines = {line.rstrip() for line in local_text.splitlines()}
    out = []
    for line in team_text.splitlines(keepends=True):
        if line.rstrip("\n").rstrip() in local_lines:
            out.append(line)
        else:
            out.append(renumber(line, mapping))
    return "".join(out)


# ---------------------------------------------------------------- open-questions.md

def split_questions(text):
    """(header text, [(id, block text)]) or None when the file has other headings than Q-NNN ones.

    The header is everything before the first "### Q-NNN" heading; the title line
    ("# ...") is the only other heading allowed, so a block is never cut short.
    """
    header = []
    blocks = []
    current_id = None
    current = []
    for line in text.splitlines():
        heading = QUESTION_HEADING.match(line)
        if heading:
            if current_id is not None:
                blocks.append((current_id, current))
            current_id = heading.group("id")
            current = [line]
            continue
        if line.startswith("#") and (current_id is not None or not line.startswith("# ")):
            return None
        if current_id is None:
            header.append(line)
        else:
            current.append(line)
    if current_id is not None:
        blocks.append((current_id, current))
    ids = [question_id for question_id, _lines in blocks]
    if len(ids) != len(set(ids)):
        return None
    return "\n".join(header).strip("\n"), [(qid, "\n".join(lines).strip("\n")) for qid, lines in blocks]


def number_of(question_id):
    return int(question_id.split("-", 1)[1])


def format_id(number, width):
    return f"Q-{number:0{width}d}"


def renumber(text, mapping):
    """`text` with every Q-NNN in `mapping` replaced (whole numbers only)."""
    if not mapping:
        return text

    def replace(match):
        return mapping.get(match.group(0), match.group(0))

    return QUESTION_ID.sub(replace, text)


def merge_open_questions(base_text, local_text, team_text) -> Optional[Tuple[str, Dict[str, str]]]:
    """(merged text, {team id: new id}) or None when the file needs the user's decision.

    Needs the base: without it a question changed on one side can't be told
    from two different questions with the same number.
    """
    if base_text is None:
        return None
    parsed = [split_questions(text) for text in (base_text, local_text, team_text)]
    if any(part is None for part in parsed):
        return None
    (base_header, base_blocks), (local_header, local_blocks), (team_header, team_blocks) = parsed
    base = dict(base_blocks)
    local = dict(local_blocks)
    team = dict(team_blocks)

    if local_header == team_header or team_header == base_header:
        header = local_header
    elif local_header == base_header:
        header = team_header
    else:
        return None

    all_ids = list(base) + list(local) + list(team)
    width = max([3] + [len(qid.split("-", 1)[1]) for qid in all_ids])
    next_number = max([0] + [number_of(qid) for qid in all_ids]) + 1

    merged: List[str] = []
    mapping: Dict[str, str] = {}
    renumbered: List[Tuple[str, str]] = []
    for qid, local_block in local_blocks:
        if qid not in team:
            if qid in base and local_block == base[qid]:
                continue  # the team removed it and nothing changed here
            merged.append(local_block)
            continue
        team_block = team[qid]
        if team_block == local_block:
            merged.append(local_block)
        elif qid in base:
            if local_block == base[qid]:
                merged.append(team_block)
            elif team_block == base[qid]:
                merged.append(local_block)
            else:
                return None  # the same question changed differently on both sides
        else:
            # Both sides added a different question with this number: the team's moves.
            merged.append(local_block)
            new_id = format_id(next_number, width)
            next_number += 1
            mapping[qid] = new_id
            renumbered.append((qid, team_block))
    for qid, team_block in team_blocks:
        if qid in local:
            continue
        if qid in base and team_block == base[qid]:
            continue  # removed here, unchanged in the team
        merged.append(team_block)
    for _qid, team_block in renumbered:
        merged.append(renumber(team_block, mapping))

    text = header + "\n\n" + "\n\n".join(merged) + "\n" if merged else header + "\n"
    return text, mapping


def without_own_number(question_id, block):
    """A question's block with its own number masked, to recognise it under another number."""
    return renumber(block, {question_id: "Q-#"})


def same_question(question_id, block, other_id, other_block):
    """True when two blocks are one question: the same text, or the same heading, numbers masked.

    The heading alone is enough so a question answered on one side since is
    still recognised under its other number.
    """
    masked = without_own_number(question_id, block)
    other = without_own_number(other_id, other_block)
    if masked == other:
        return True
    return masked.split("\n", 1)[0] == other.split("\n", 1)[0]


def moved_questions(base_text, team_text, local_text=None) -> Dict[str, str]:
    """{base id: team id} for questions of the base that the team now has under another, new number.

    A colleague's pull moved them (merge_open_questions renumbers the team's
    question when both sides used one number), and their old number now holds
    a different question. Empty when either text can't be parsed.

    With `local_text` (this machine's open-questions.md), a move this machine
    already has is left out: when its file holds the question under the new
    number, the renumbering was made here (this tester's pull merged the two
    questions and published the result), so its own references to the old
    number mean its own question and must not change.
    """
    if base_text is None or team_text is None or base_text == team_text:
        return {}
    base = split_questions(base_text)
    team = split_questions(team_text)
    if base is None or team is None:
        return {}
    base_blocks = dict(base[1])
    team_blocks = dict(team[1])
    local_blocks = {}
    if local_text is not None:
        local = split_questions(local_text)
        if local is not None:
            local_blocks = dict(local[1])
    moved = {}
    for qid, block in base[1]:
        if team_blocks.get(qid) == block:
            continue
        masked = without_own_number(qid, block)
        for team_id, team_block in team[1]:
            if team_id == qid or team_id in base_blocks or team_id in moved.values():
                continue
            if without_own_number(team_id, team_block) == masked:
                moved[qid] = team_id
                break
    for qid in list(moved):
        new_id = moved[qid]
        local_block = local_blocks.get(new_id)
        if local_block is not None and same_question(qid, base_blocks[qid], new_id, local_block):
            del moved[qid]
    return moved
