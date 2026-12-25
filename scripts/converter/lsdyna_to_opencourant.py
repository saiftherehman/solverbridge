"""LS-DYNA keyword deck -> OpenCourant.

OpenCourant reads LS-DYNA keywords itself, so the deck is not translated.
The converter merges all include files into one deck, checks every keyword
against the list the installed OpenCourant can read (taken from its own
hm_cfg_files), points out LS-DYNA habits that work differently, and can run
the OpenCourant starter as a model check.
"""

import glob
import math
import os
import re
import subprocess
import sys
from collections import Counter

from decks import read_keyword_deck
from report import summarize_counts

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "runner"))
from solvers import available_memory     # noqa: E402  (shared with the Run page)

# keywords that are part of every deck and need no check
STRUCTURAL = {"KEYWORD", "END", "COMMENT", "TITLE"}
# cards OpenCourant converts only when the deck says its units (*CONTROL_UNITS)
NEED_UNITS = ("MAT_SPOTWELD", "MAT_100", "CONSTRAINED_SPOTWELD")
# steel density in each unit system LS-DYNA models use -> *CONTROL_UNITS words
UNIT_SYSTEMS = ((7.85e-9, ("mm", "sec", "mtrc_ton")), (7.85e-6, ("mm", "ms", "kg")),
                (7.85e-3, ("mm", "ms", "g")), (7.85, ("cm", "sec", "g")), (7850.0, ("m", "sec", "kg")))
# memory of the OpenCourant starter, measured: 11.6 GB peak for the 2.7 million node Dodge RAM model
BYTES_PER_NODE = 4300
LARGE_MODEL_BYTES = 2e9          # above this the report states the memory need
MEMORY_SHARE = 0.8               # the check runs only when it fits in this share of the free memory
# option suffixes LS-DYNA adds to many keywords
OPTION_SUFFIXES = {"TITLE", "ID", "MPP", "OFFSET", "SET", "LIST", "GENERATE", "SCALE", "SPOTWELD",
                   "THICKNESS", "BETA", "ORTHO", "COMPOSITE", "LONG", "INERTIA", "CONTACT"}


def find_opencourant(install_dir):
    """Folder of OpenCourant (or the older OpenRadioss): in the install folder, else next to the
    bin folder of a copy found elsewhere (.../bin/openradioss -> .../OpenRadioss)."""
    from solver_commands import find_command
    command = find_command(("opencourant", "openradioss", "oc_starter", "or_starter"), install_dir)
    places = [install_dir] + ([os.path.dirname(os.path.dirname(command))] if command else [])
    for place in places:
        for name in ("OpenCourant", "OpenRadioss"):
            folder = os.path.join(place, name)
            if os.path.isdir(os.path.join(folder, "hm_cfg_files")):
                return folder
    return None


def supported_keywords(oc_dir):
    """All LS-DYNA keyword names the OpenCourant reader knows."""
    names = set()
    for cfg in glob.glob(os.path.join(oc_dir, "hm_cfg_files", "config", "CFG", "Keyword971*", "data_hierarchy.cfg")):
        with open(cfg, errors="ignore") as f:
            for m in re.finditer(r"USER_NAMES\s*=\s*\(([^)]*)\)", f.read()):
                # names can hold hyphens: MAT_BLATZ-KO_RUBBER, MAT_MOONEY-RIVLIN_RUBBER
                names.update(n.strip() for n in m.group(1).split(",") if re.match(r"^[A-Z][A-Z0-9_-]+$", n.strip()))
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

    nodes = sum(1 for b in blocks if b.keyword == "NODE" for l in b.lines if l.strip())
    elements = sum(1 for b in blocks if b.keyword.startswith("ELEMENT_") for l in b.lines if l.strip())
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
        records = {kw: n for kw, n in missing.items() if kw.startswith("CONNECTION_")}
        if records:
            connection_records(blocks, records, report)
        for kw, n in sorted(missing.items()):
            if kw in records:
                continue
            report.manual("*%s (%d x): not read by OpenCourant, so it is commented out in the converted deck. "
                          "If it matters for the result, model it with a supported keyword." % (kw, n))
    else:
        report.info("OpenCourant is not installed, so the keywords could not be checked. Install the crash track first.")

    # one merged deck: easier to move, and OpenCourant does not need the include tree.
    # Unsupported keywords are kept as comments, so nothing is lost silently.
    deck = os.path.join(out_dir, name + ".k")
    units = control_units(blocks, counts, report)
    write_deck(blocks, deck, "converted from %s by SolverBridge (all include files merged)"
               % os.path.basename(path), unsupported, units)
    copy_transformed_includes(blocks, out_dir, report, unsupported)
    report.outputs.append(deck)

    _check_habits(blocks, counts, report)
    need = nodes * BYTES_PER_NODE
    if need > LARGE_MODEL_BYTES:
        report.info("Memory: a model of this size needs about %.0f GB to check and to run (measured on the "
                    "Dodge RAM model: 11.6 GB for 2.7 million nodes)." % (need / 1e9))
    if check and oc_dir:
        free = available_memory()
        if free is not None and need > MEMORY_SHARE * free:
            report.info("Model check skipped: it needs about %.0f GB of memory and %.0f GB are free. Close other "
                        "programs and run the check again, or run it on a bigger machine." % (need / 1e9, free / 1e9))
        else:
            _run_starter(deck, out_dir, report, install_dir)
    report.run_command = "cd %s && opencourant %s.k <threads>" % (out_dir, name)


def connection_records(blocks, records, report):
    """*CONNECTION_START_SPOTWELD ... *CONNECTION_END_SPOTWELD are a pre-processor's records of
    the spot welds. The welds themselves are the elements each record lists
    (beams or solids with *MAT_SPOTWELD); those stay in the deck. Check that they are there."""
    listed = {"BEAM": set(), "SOLID": set()}
    for b in blocks:
        if b.keyword == "CONNECTION_ENTITIES":
            for line in b.lines:
                parts = line.split()
                if parts and parts[0].upper() in listed:
                    listed[parts[0].upper()].update(int(p) for p in parts[1:] if p.isdigit())
    present = {"BEAM": set(), "SOLID": set()}
    for b in blocks:
        kind = "BEAM" if b.keyword.startswith("ELEMENT_BEAM") else "SOLID" if b.keyword.startswith("ELEMENT_SOLID") else None
        if kind:
            for line in b.lines:
                head = line[:8].strip() if "," not in line else line.split(",")[0].strip()
                if head.isdigit():
                    present[kind].add(int(head))
    welds = records.get("CONNECTION_START_SPOTWELD", 0)
    lost = sum(len(listed[k] - present[k]) for k in listed)
    found = sum(len(listed[k] & present[k]) for k in listed)
    if found and not lost:
        report.info("*CONNECTION_... blocks (%d spot weld records) are pre-processor records, left out as comments. "
                    "The welds themselves, the %d weld elements they list, are in the deck." % (welds, found))
    else:
        report.manual("*CONNECTION_... blocks (%d spot weld records): %d of the weld elements they list are not in "
                      "the deck, so those welds are missing. Create them as beams with *MAT_SPOTWELD or with "
                      "*CONSTRAINED_SPOTWELD." % (welds, lost if found or lost else welds))


def write_deck(blocks, path, note, unsupported, units=None):
    with open(path, "w") as f:
        f.write("*KEYWORD\n$ %s\n" % note)
        if units:
            f.write("*CONTROL_UNITS\n%-10s%-10s%-10s%-10s\n" % (units + ("K",)))
        for b in blocks:
            if b.keyword in ("KEYWORD", "END"):
                continue
            prefix = "$ [not read by OpenCourant] " if b.keyword in unsupported else ""
            f.write(prefix + b.header.rstrip() + "\n")
            for line in b.lines:
                f.write(prefix + line + "\n")
        f.write("*END\n")


def copy_transformed_includes(blocks, out_dir, report, unsupported):
    """*INCLUDE_TRANSFORM places a file with offsets and a transformation. OpenCourant
    reads that keyword itself, so the file (with its own includes merged) goes next
    to the converted deck under the same name."""
    for b in blocks:
        if not b.keyword.startswith("INCLUDE_TRANSFORM"):
            continue
        name = next((l.strip() for l in b.lines if l.strip()), "")
        source = os.path.join(os.path.dirname(b.path), name)
        target = os.path.normpath(os.path.join(out_dir, name))
        if not name or not os.path.isfile(source):
            report.manual("*INCLUDE_TRANSFORM file not found: %s" % (name or "(no file name)"))
            continue
        if not target.startswith(os.path.normpath(out_dir) + os.sep):
            report.manual("*INCLUDE_TRANSFORM file %s lies outside the model folder; copy it by hand." % name)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        write_deck(read_keyword_deck(source, "lsdyna", report), target,
                   "copied from %s by SolverBridge for *INCLUDE_TRANSFORM" % name, unsupported)
        report.converted("*INCLUDE_TRANSFORM %s: file copied next to the deck; OpenCourant applies the "
                         "offsets and the transformation itself." % name)


def densities(blocks):
    """Mass density (RO, second field of the first card) of every *MAT_ block."""
    found = []
    for b in blocks:
        if not b.keyword.startswith("MAT_") or not b.lines:
            continue
        card = b.lines[1] if b.keyword.endswith("_TITLE") and len(b.lines) > 1 else b.lines[0]
        field = card.split(",")[1] if "," in card else card[10:20]
        try:
            value = float(field.strip().replace("D", "E").replace("d", "e"))
        except ValueError:
            continue
        if value > 0:
            found.append(value)
    return found


def control_units(blocks, counts, report):
    """Units for a *CONTROL_UNITS card when the deck needs one and has none.

    The unit system is worked out from the material densities: in a vehicle or
    part model most materials are steel, so the median density shows it."""
    if "CONTROL_UNITS" in counts or not any(k.startswith(NEED_UNITS) for k in counts):
        return None
    values = sorted(densities(blocks))
    if not values:
        report.manual("Spot welds need *CONTROL_UNITS in OpenCourant, and no material density was found to "
                      "work the units out. Add *CONTROL_UNITS (length, time, mass) by hand.")
        return None
    median = values[len(values) // 2]
    steel, units = min(UNIT_SYSTEMS, key=lambda u: abs(math.log10(median / u[0])))
    if abs(math.log10(median / steel)) > 0.7:          # more than 5 times away from any system
        report.manual("Spot welds need *CONTROL_UNITS in OpenCourant, and the densities (median %.3g) fit no "
                      "usual unit system. Add *CONTROL_UNITS by hand." % median)
        return None
    report.approximated("Added *CONTROL_UNITS %s, %s, %s: OpenCourant needs it for spot welds. The units were "
                        "worked out from the material densities (median %.3g, steel would be %.3g); check them."
                        % (units + (median, steel)))
    return units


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
    report.info("Check that all units are consistent (for example mm, ms, kg, kN); the deck is not rescaled.")


def _run_starter(deck, out_dir, report, install_dir):
    from solver_commands import find_command
    starter = find_command(("oc_starter", "or_starter"), install_dir)
    if not starter:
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
