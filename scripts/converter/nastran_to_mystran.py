"""Nastran deck -> MYSTRAN.

MYSTRAN reads Nastran decks itself for linear statics, normal modes and
buckling. The converter checks the solution type and every bulk data card
against what MYSTRAN supports, comments out the cards it does not read, and
can run MYSTRAN as a check.
"""

import glob
import os
import re
import subprocess
from collections import Counter

from decks import read_nastran
from nastran_fixes import missing_materials, placeholder_mat1, plan_solution
from report import summarize_counts

# solution sequences MYSTRAN runs
MYSTRAN_SOLS = {"1": "linear statics", "101": "linear statics", "STATICS": "linear statics",
                "3": "normal modes", "103": "normal modes", "MODES": "normal modes",
                "5": "buckling", "105": "buckling", "BUCKLING": "buckling",
                "31": "Craig-Bampton model", "GEN CB MODEL": "Craig-Bampton model"}
OTHER_SOLS = {"106": "nonlinear statics", "400": "nonlinear (implicit)", "108": "direct frequency response",
              "111": "modal frequency response", "109": "direct transient", "112": "modal transient",
              "129": "nonlinear transient", "153": "nonlinear heat transfer", "200": "optimization", "700": "explicit"}

# bulk data cards MYSTRAN reads (MYSTRAN user's reference manual)
MYSTRAN_CARDS = set("""
ASET ASET1 BAROR BEAMOR CBAR CBEAM CBUSH CELAS1 CELAS2 CELAS3 CELAS4 CHEXA CMASS1 CMASS2 CMASS3 CMASS4 CONM2
CONROD CORD1C CORD1R CORD1S CORD2C CORD2R CORD2S CPENTA CQUAD4 CQUAD4K CQUAD8 CROD CSHEAR CTETRA CTRIA3 CTRIA3K
CUSER1 CUSERIN DEBUG EIGR EIGRL FORCE FORCE1 FORCE2 GRAV GRDSET GRID LOAD MAT1 MAT2 MAT8 MAT9 MOMENT MOMENT1
MOMENT2 MPC MPCADD OMIT OMIT1 PARAM PBAR PBARL PBEAM PBUSH PCOMP PCOMP1 PELAS PLOAD2 PLOAD4 PLOTEL PMASS PROD
PSHEAR PSHELL PSOLID PUSER1 RBAR RBE1 RBE2 RBE3 RFORCE RROD RSPLINE SEQGP SLOAD SPC SPC1 SPCADD SPOINT SUPORT
TEMP TEMPD TEMPP1 TEMPRB USET USET1
""".split())


def solution(executive):
    for line in executive:
        m = re.match(r"^SOL\s+(.+)$", line.strip(), re.I)
        if m:
            return m.group(1).strip().upper().split(",")[0].strip()
    return None


def convert(path, out_dir, report, install_dir, check=False):
    name = os.path.splitext(os.path.basename(path))[0]
    executive, case, cards = read_nastran(path)
    sol = solution(executive)
    header, extra = None, ""
    if sol is None:
        sol, case_lines, extra, note = plan_solution(cards)
        header = ["$ added by SolverBridge: the deck had no executive and case control", "SOL %s" % sol, "CEND"]
        header += case_lines
        report.approximated(note)
    for mid in missing_materials(cards):
        _card, text = placeholder_mat1(mid)
        extra += text
        report.manual("Material %d is used by a property but not defined: a PLACEHOLDER MAT1 (steel in mm, t, s) "
                      "was added so the deck runs. Replace it with the real material." % mid)
    if sol in MYSTRAN_SOLS and header is None:
        report.converted("Solution SOL %s (%s) is run by MYSTRAN." % (sol, MYSTRAN_SOLS[sol]))
    elif sol not in MYSTRAN_SOLS:
        report.manual("SOL %s (%s) is not available in MYSTRAN, which solves linear statics, normal modes and "
                      "buckling only. Convert to CalculiX instead." % (sol, OTHER_SOLS.get(sol, "this solution type")))

    counts = Counter(c.name for c in cards)
    ok = Counter({k: v for k, v in counts.items() if k in MYSTRAN_CARDS})
    missing = Counter({k: v for k, v in counts.items() if k not in MYSTRAN_CARDS})
    if ok:
        report.converted("Bulk data read by MYSTRAN: " + summarize_counts(ok))
    for card, n in sorted(missing.items()):
        report.manual("%s (%d x): not read by MYSTRAN, commented out in the converted deck." % (card, n))
    grids = counts.get("GRID", 0)
    elems = sum(v for k, v in counts.items() if k.startswith("C") and k not in ("CORD1C", "CORD1R", "CORD1S",
                                                                                  "CORD2C", "CORD2R", "CORD2S"))
    report.info("Model size: %d grids and %d elements" % (grids, elems))

    # the deck itself is copied line by line; unsupported cards become comments
    deck = os.path.join(out_dir, name + ".bdf")
    _write_copy(path, deck, missing, header, extra)
    report.outputs.append(deck)
    report.info("Results: %s.F06 (text: displacements, stresses, frequencies); add PARAM, POST, -1 for an OP2 file "
                "(pyNastran, ParaView)." % name)
    if check:
        _run(deck, out_dir, report, install_dir)
    report.run_command = "cd %s && mystran %s.bdf" % (out_dir, name)


def _write_copy(src, dst, drop, header=None, extra=""):
    """Copy the deck; cards in drop (and their continuation lines) are commented out.
    header: executive and case control to put in front (the deck had none);
    extra: bulk data text to add before ENDDATA."""
    with open(src, errors="replace") as f:
        lines = f.readlines()
    has_bulk = any(l.strip().upper().startswith("BEGIN BULK") for l in lines)
    with open(dst, "w") as out:
        out.write("$ converted for MYSTRAN by SolverBridge\n")
        if header:
            out.write("\n".join(header[:3]) + "\n")           # comment, SOL, CEND
            if not has_bulk:
                out.write("\n".join(header[3:]) + "\nBEGIN BULK\n")
        dropping, in_bulk, ended = False, not has_bulk, False
        for line in lines:
            stripped = line.strip().upper()
            if stripped.startswith("BEGIN BULK"):
                in_bulk = True
                if header:
                    out.write("\n".join(header[3:]) + "\n")
            if stripped.startswith("ENDDATA"):
                out.write(extra)
                ended = True
            if in_bulk and stripped and not stripped.startswith("$"):
                name = re.split(r"[ ,*]", stripped, maxsplit=1)[0]
                if name and not name.startswith("+") and line[:1] not in (" ", ",", "*", "+"):
                    dropping = name in drop
                if dropping:
                    out.write("$ [not read by MYSTRAN] " + line)
                    continue
            out.write(line)
        if not ended:
            out.write(extra + "ENDDATA\n")


def _run(deck, out_dir, report, install_dir):
    from solver_commands import find_command
    exe = find_command(("mystran",), install_dir)
    if not exe:
        report.info("Test run skipped: MYSTRAN is not installed (nvh track).")
        return
    try:
        subprocess.run([exe, os.path.basename(deck)], cwd=out_dir, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=1800)
    except subprocess.TimeoutExpired:
        report.info("Test run stopped after 30 minutes; run it yourself to finish.")
        return
    f06 = sorted(glob.glob(os.path.join(out_dir, "*.F06")) + glob.glob(os.path.join(out_dir, "*.f06")),
                 key=os.path.getmtime)
    if not f06:
        report.manual("Test run: MYSTRAN wrote no F06 file; check the deck.")
        return
    with open(f06[-1], errors="replace") as f:
        text = f.read()
    report.outputs.append(f06[-1])
    fatal = [l.strip() for l in text.splitlines() if "FATAL" in l.upper()]
    if fatal:
        report.manual("Test run: MYSTRAN stopped with: %s" % "; ".join(fatal[:3]))
    elif "MYSTRAN END" in text.upper() or "END MYSTRAN" in text.upper() or "PROCESSING COMPLETE" in text.upper():
        report.converted("Test run: MYSTRAN solved the model to the end (%s)." % os.path.basename(f06[-1]))
    else:
        report.info("Test run: MYSTRAN finished; check %s for results." % os.path.basename(f06[-1]))
