"""LS-DYNA keyword deck -> OpenCourant.

OpenCourant reads LS-DYNA keywords itself, so the deck is not translated.
The converter merges all include files into one deck, checks every keyword
against the list the installed OpenCourant can read (taken from its own
hm_cfg_files), points out LS-DYNA habits that work differently, and can run
the OpenCourant starter as a model check.
"""

import glob
import os
import re
import subprocess
from collections import Counter

from decks import read_keyword_deck
from report import summarize_counts

# keywords that are part of every deck and need no check
STRUCTURAL = {"KEYWORD", "END", "COMMENT", "TITLE"}
# option suffixes LS-DYNA adds to many keywords
OPTION_SUFFIXES = {"TITLE", "ID", "MPP", "OFFSET", "SET", "LIST", "GENERATE", "SCALE", "SPOTWELD",
                   "THICKNESS", "BETA", "ORTHO", "COMPOSITE", "LONG", "INERTIA", "CONTACT"}


def find_opencourant(install_dir):
    """Folder of the installed OpenCourant (or an older OpenRadioss install)."""
    for name in ("OpenCourant", "OpenRadioss"):
        folder = os.path.join(install_dir, name)
        if os.path.isdir(os.path.join(folder, "hm_cfg_files")):
            return folder
    return None


def supported_keywords(oc_dir):
    """All LS-DYNA keyword names the OpenCourant reader knows."""
    names = set()
    for cfg in glob.glob(os.path.join(oc_dir, "hm_cfg_files", "config", "CFG", "Keyword971*", "data_hierarchy.cfg")):
        with open(cfg, errors="ignore") as f:
            for m in re.finditer(r"USER_NAMES\s*=\s*\(([^)]*)\)", f.read()):
                names.update(n.strip() for n in m.group(1).split(",") if re.match(r"^[A-Z][A-Z0-9_]+$", n.strip()))
    return names


def classify(keyword, names):
    """'yes' if OpenCourant reads it, 'option' if only after dropping options, else 'no'."""
    if keyword in names or keyword in STRUCTURAL:
        return "yes"
    parts = keyword.split("_")
    for cut in range(len(parts) - 1, 0, -1):
        base = "_".join(parts[:cut])
        if base in names:
            dropped = set(parts[cut:])
            return "yes" if dropped <= OPTION_SUFFIXES else "option"
    return "no"


def convert(path, out_dir, report, install_dir, check=False):
    name = os.path.splitext(os.path.basename(path))[0]
    blocks = read_keyword_deck(path, "lsdyna", report)
    counts = Counter(b.keyword for b in blocks if b.keyword not in STRUCTURAL)

    nodes = sum(len(b.lines) for b in blocks if b.keyword == "NODE")
    elements = sum(len(b.lines) for b in blocks if b.keyword.startswith("ELEMENT_"))
    report.info("Model size: about %d nodes and %d element lines in %d keyword blocks" % (nodes, elements, len(blocks)))

    oc_dir = find_opencourant(install_dir)
    unsupported = set()
    if oc_dir:
        names = supported_keywords(oc_dir)
        ok, option, missing = Counter(), Counter(), Counter()
        for kw, n in counts.items():
            {"yes": ok, "option": option, "no": missing}[classify(kw, names)][kw] = n
        unsupported = set(missing)
        if ok:
            report.converted("Read by OpenCourant as written: " + summarize_counts(ok))
        for kw, n in sorted(option.items()):
            report.approximated("*%s (%d x): OpenCourant knows the base keyword, but not all options in the name. "
                                "Check the starter output for this keyword." % (kw, n))
        for kw, n in sorted(missing.items()):
            report.manual("*%s (%d x): not read by OpenCourant, so it is commented out in the converted deck. "
                          "If it matters for the result, model it with a supported keyword." % (kw, n))
    else:
        report.info("OpenCourant is not installed, so the keywords could not be checked. Install the crash track first.")

    # one merged deck: easier to move, and OpenCourant does not need the include tree.
    # Unsupported keywords are kept as comments, so nothing is lost silently.
    deck = os.path.join(out_dir, name + ".k")
    with open(deck, "w") as f:
        f.write("*KEYWORD\n$ converted from %s by SolverBridge (all include files merged)\n"
                % os.path.basename(path))
        for b in blocks:
            if b.keyword in ("KEYWORD", "END"):
                continue
            prefix = "$ [not read by OpenCourant] " if b.keyword in unsupported else ""
            f.write(prefix + b.header.rstrip() + "\n")
            for line in b.lines:
                f.write(prefix + line + "\n")
        f.write("*END\n")
    report.outputs.append(deck)

    _check_habits(blocks, counts, report)
    if check and oc_dir:
        _run_starter(deck, out_dir, report, install_dir)
    report.run_command = "cd %s && opencourant %s.k <threads>" % (out_dir, name)


def _check_habits(blocks, counts, report):
    """LS-DYNA settings that behave differently or are missing."""
    if "CONTROL_TERMINATION" not in counts:
        report.manual("No *CONTROL_TERMINATION: the end time is missing, add it before running.")
    if not any(k.startswith("DATABASE_BINARY") for k in counts):
        report.approximated("No *DATABASE_BINARY_D3PLOT: OpenCourant will write few or no animation files.")
    else:
        report.info("Results are written as OpenCourant animation files (modelA001, A002 ...), not d3plot. "
                    "Convert them for ParaView with oc_anim2vtk.")
    if any(k.startswith("DATABASE_") and not k.startswith("DATABASE_BINARY") for k in counts):
        report.info("*DATABASE_ASCII / history requests become the OpenCourant time history file (modelT01). "
                    "Export curves with oc_th2csv.")
    for b in blocks:
        if b.keyword.startswith("SECTION_SOLID") and b.lines:
            fields = re.split(r"[\s,]+", b.lines[0].strip())
            if len(fields) > 1 and fields[1] == "13":
                report.approximated("*SECTION_SOLID with ELFORM 13 (section %s): can become energy unstable in "
                                    "OpenCourant; ELFORM 10 is the safer choice for linear tetras." % fields[0])
    if any(k.startswith("INCLUDE_TRANSFORM") for k in counts):
        report.manual("*INCLUDE_TRANSFORM is not merged by the converter: include those files by hand "
                      "with their offsets and transformation.")
    report.info("Check that all units are consistent (for example mm, ms, kg, kN); the deck is not rescaled.")


def _run_starter(deck, out_dir, report, install_dir):
    starter = os.path.join(install_dir, "bin", "oc_starter")
    if not os.path.exists(starter):
        starter = os.path.join(install_dir, "bin", "or_starter")
    if not os.path.exists(starter):
        report.info("Model check skipped: oc_starter not found.")
        return
    try:
        subprocess.run([starter, "-i", os.path.basename(deck), "-np", "1", "-nt", "1"], cwd=out_dir,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
    except subprocess.TimeoutExpired:
        report.manual("Model check: the starter did not finish within 15 minutes.")
        return
    outs = sorted(glob.glob(os.path.join(out_dir, "*_0000.out")), key=os.path.getmtime)
    if not outs:
        report.manual("Model check: the starter wrote no listing; see the terminal output.")
        return
    with open(outs[-1], errors="replace") as f:
        text = f.read()
    errors = re.search(r"(\d+)\s+ERROR\(S\)", text)
    warnings = re.search(r"(\d+)\s+WARNING\(S\)", text)
    n_err = int(errors.group(1)) if errors else 0
    n_warn = int(warnings.group(1)) if warnings else 0
    report.outputs.append(outs[-1])
    if n_err:
        report.manual("Model check: the OpenCourant starter found %d error(s): %s. Details in %s"
                      % (n_err, "; ".join(starter_messages(text)[:5]) or "see listing", os.path.basename(outs[-1])))
    else:
        report.converted("Model check: the OpenCourant starter read the model with 0 errors and %d warning(s)." % n_warn)


def starter_messages(listing):
    """Readable text of each starter error, e.g. 'Unrecognized option: *EM_CONTROL'."""
    messages, lines = [], listing.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("ERROR ID"):
            block = []
            for nxt in lines[i + 1:i + 12]:
                if not nxt.strip():
                    break
                block.append(nxt.strip())
            detail = [l for l in block if not l.startswith("**") and not l.startswith("DESCRIPTION")]
            text = " ".join(detail) or " ".join(block)
            if "ERRORS FOUND" not in text.upper():
                messages.append(text)
    return messages
