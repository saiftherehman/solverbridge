"""Readers for solver input decks.

- read_keyword_deck(): LS-DYNA and Abaqus style decks (lines starting with
  '*' open a keyword block), following *INCLUDE files.
- read_nastran(): Nastran decks (executive control, case control, bulk data)
  in free, small and large field format, with continuation lines.
"""

import os
import re


class Block:
    """One keyword with its data lines."""

    def __init__(self, keyword, header, params, path, line_no):
        self.keyword = keyword          # e.g. ELEMENT_SHELL, NODE, STATIC
        self.header = header            # the keyword line as written
        self.params = params            # Abaqus parameters {name: value} (upper-case names)
        self.lines = []                 # data lines (comments removed)
        self.path = path
        self.line_no = line_no


def _abaqus_params(header):
    params = {}
    for part in header.split(",")[1:]:
        if "=" in part:
            name, value = part.split("=", 1)
            params[name.strip().upper()] = value.strip()
        elif part.strip():
            params[part.strip().upper()] = ""
    return params


def read_keyword_deck(path, style, report=None, _seen=None):
    """Return all blocks of a deck, with *INCLUDE files read in place.

    style: "lsdyna" or "abaqus". Missing include files are reported, not fatal.
    """
    seen = _seen if _seen is not None else set()
    real = os.path.realpath(path)
    if real in seen:
        return []
    seen.add(real)
    comment = "$" if style == "lsdyna" else "**"
    blocks, current = [], None
    folder = os.path.dirname(path)
    with open(path, errors="replace") as f:
        raw = f.read().splitlines()
    i = 0
    while i < len(raw):
        line = raw[i].rstrip()
        i += 1
        if line.startswith(comment):
            continue
        if not line.strip():
            # LS-DYNA: a blank line inside a block is a card with default values
            if style == "lsdyna" and current is not None:
                current.lines.append("")
            continue
        if line.startswith("*"):
            head = line[1:].split(",")[0].strip()
            keyword = re.sub(r"\s+", "_" if style == "abaqus" else "", head.upper())
            params = _abaqus_params(line) if style == "abaqus" else {}
            current = Block(keyword, line, params, path, i)
            # include files are read in place
            if style == "abaqus" and keyword == "INCLUDE" and "INPUT" in params:
                inc = os.path.join(folder, params["INPUT"].strip('"'))
                blocks.extend(_include(inc, style, report, seen, path, i))
                current = None
                continue
            if style == "lsdyna" and keyword in ("INCLUDE", "INCLUDE_PATH_RELATIVE"):
                name = ""
                while i < len(raw):
                    nxt = raw[i].rstrip()
                    i += 1
                    if not nxt.strip() or nxt.startswith("$"):
                        continue
                    if nxt.endswith(" +"):               # long names continue with " +"
                        name += nxt[:-2].strip()
                        continue
                    name += nxt.strip()
                    break
                blocks.extend(_include(os.path.join(folder, name), style, report, seen, path, i))
                current = None
                continue
            blocks.append(current)
        elif current is not None:
            current.lines.append(line)
    return blocks


def _include(path, style, report, seen, parent, line_no):
    if os.path.isfile(path):
        if report:
            report.info("Include file read: %s" % os.path.basename(path))
        return read_keyword_deck(path, style, report, seen)
    if report:
        report.manual("Include file not found: %s (named in %s, line %d)" % (path, os.path.basename(parent), line_no))
    return []


# --------------------------------------------------------------------------- Nastran

class Card:
    """One bulk data card: name and its fields (continuations joined)."""

    def __init__(self, name, fields, line_no):
        self.name = name
        self.fields = fields            # list of strings, fields[0] = first field after the name
        self.line_no = line_no

    def get(self, index, default=""):
        return self.fields[index].strip() if index < len(self.fields) and self.fields[index].strip() else default

    def int(self, index, default=0):
        value = self.get(index)
        return int(value) if value else default

    def float(self, index, default=0.0):
        value = self.get(index)
        return nastran_float(value) if value else default


def nastran_float(text):
    """Nastran numbers may drop the E: 1.5-3 means 1.5E-3."""
    text = text.strip().upper().replace("D", "E")
    try:
        return float(text)
    except ValueError:
        m = re.match(r"^([+-]?[0-9.]+)([+-][0-9]+)$", text)
        if m:
            return float(m.group(1) + "E" + m.group(2))
        raise


def _split_line(line, after_large=False):
    """Fields of one line (without continuation logic): name + data fields.

    after_large: the previous card is in large field format, so a
    continuation line starting with '*' also has 16-character fields.
    """
    if "," in line[:80]:
        parts = [p.strip() for p in line.split(",")]
        return parts[0], parts[1:], parts[0].endswith("*")
    name = line[:8].strip()
    large = name.endswith("*") or (after_large and name.startswith("*"))
    width = 16 if large else 8
    body = line[8:72]
    fields = [body[k:k + width] for k in range(0, len(body), width)]
    return name, fields, large


# executive control statements (everything else before BEGIN BULK is case control)
EXECUTIVE = re.compile(r"^(SOL|TIME|ID|DIAG|APP|CEND|NASTRAN|INIT|ASSIGN|RESTART|GEOMCHECK|ECHOON|ECHOOFF)\b")


def read_nastran(path):
    """Return (executive_lines, case_lines, cards). Follows INCLUDE statements."""
    executive, case, bulk_lines = [], [], []
    section = "exec"

    def lines_of(p):
        with open(p, errors="replace") as f:
            for n, line in enumerate(f, 1):
                yield p, n, line.rstrip("\n").expandtabs(8)

    stack = [lines_of(path)]
    while stack:
        try:
            p, n, line = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("$"):
            continue
        upper = stripped.upper()
        if upper.startswith("INCLUDE"):
            name = stripped[7:].strip().strip("'\"")
            inc = os.path.join(os.path.dirname(p), name)
            if os.path.isfile(inc):
                stack.append(lines_of(inc))
            continue
        if section == "exec":
            if upper.startswith("BEGIN BULK") or upper.startswith("BEGIN  BULK"):
                # BEGIN BULK without CEND (pre-processors write case control such as SET
                # this way): split what came before into executive and case control
                case = [l for l in executive if not EXECUTIVE.match(l.upper())]
                executive = [l for l in executive if EXECUTIVE.match(l.upper())]
                bulk_lines, section = [], "bulk"
                continue
            executive.append(stripped)
            bulk_lines.append((n, line))          # used if the file turns out to be bulk data only
            if upper.startswith("CEND"):
                section = "case"
                bulk_lines = []
        elif section == "case":
            if upper.startswith("BEGIN BULK") or upper.startswith("BEGIN  BULK"):
                section = "bulk"
            else:
                case.append(stripped)
        else:
            if upper.startswith("ENDDATA"):
                break
            bulk_lines.append((n, line))
    if section == "exec":
        # no CEND and no BEGIN BULK: a pure bulk data file (no executive / case control)
        executive = []

    cards, last_large = [], False
    for n, line in bulk_lines:
        if line.strip().upper().startswith("BEGIN BULK"):
            continue
        name, fields, large = _split_line(line, last_large)
        is_continuation = name.startswith("+") or name.startswith("*") or (not name and cards)
        if is_continuation and cards:
            cards[-1].fields.extend(fields)
        elif name:
            cards.append(Card(name.rstrip("*").upper(), fields, n))
            last_large = large
    return executive, case, cards
