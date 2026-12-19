"""Nastran deck -> CalculiX input deck.

Translates the mesh (grids, shells, solids, rods, bars and beams, masses,
RBE2), properties, MAT1 materials, constraints (SPC, SPC1, SPCADD) and loads
(FORCE, MOMENT, GRAV, PLOAD2, shell PLOAD4, LOAD combinations). Every SUBCASE
becomes a CalculiX step; SOL 103 becomes a *FREQUENCY step and SOL 105 a
*BUCKLE step. Anything else is listed in the report.
"""

import math
import os
import re
from collections import Counter, OrderedDict, defaultdict

from decks import read_nastran
from nastran_fixes import missing_materials, placeholder_mat1, plan_solution
from nastran_to_mystran import solution

# Nastran element -> (CalculiX type by number of nodes)
SHELLS = {"CQUAD4": {4: "S4"}, "CTRIA3": {3: "S3"}, "CQUAD8": {8: "S8"}, "CTRIA6": {6: "S6"}, "CQUADR": {4: "S4"},
          "CTRIAR": {3: "S3"}}
SOLIDS = {"CHEXA": {8: "C3D8", 20: "C3D20"}, "CTETRA": {4: "C3D4", 10: "C3D10"}, "CPENTA": {6: "C3D6", 15: "C3D15"}}
# PBARL shapes -> CalculiX beam section and how its dimensions map
PBARL_SHAPES = {"ROD": "CIRC", "BAR": "RECT", "TUBE": "PIPE", "BOX": "BOX"}
SKIP = {"PARAM", "EIGRL", "EIGR", "EIGB", "ENDDATA", "SPCADD", "LOAD", "DEBUG", "PLOTEL", "GRDSET"}


def _reorder(etype, nodes):
    """Nastran and Abaqus number the mid-side nodes of 20-node hexas and 15-node wedges differently."""
    if etype == "C3D20":
        return nodes[0:8] + nodes[8:12] + nodes[16:20] + nodes[12:16]
    if etype == "C3D15":
        return nodes[0:6] + nodes[6:9] + nodes[12:15] + nodes[9:12]
    return nodes


def _comp_ranges(comp):
    """'1236' -> [(1, 3), (6, 6)]"""
    dofs = sorted(int(c) for c in str(comp) if c.isdigit() and c != "0")
    ranges = []
    for d in dofs:
        if ranges and d == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], d)
        else:
            ranges.append((d, d))
    return ranges


def _id_list(card, start):
    """Grid/element ids from field 'start' on, with 'THRU' ranges."""
    vals = [card.get(i) for i in range(start, len(card.fields)) if card.get(i)]
    out, i = [], 0
    while i < len(vals):
        if i + 2 < len(vals) and vals[i + 1].upper() == "THRU":
            out.extend(range(int(vals[i]), int(vals[i + 2]) + 1))
            i += 3
        else:
            if re.match(r"^\d+$", vals[i]):
                out.append(int(vals[i]))
            i += 1
    return out


class Model:
    def __init__(self, cards, report):
        self.report = report
        self.by_name = defaultdict(list)
        for c in cards:
            self.by_name[c.name].append(c)
        self.coords = self._coords()

    def _coords(self):
        systems = {0: (lambda p: p)}
        for c in self.by_name["CORD2R"]:
            cid = c.int(0)
            a = [c.float(2), c.float(3), c.float(4)]
            b = [c.float(5), c.float(6), c.float(7)]
            p = [c.float(8), c.float(9), c.float(10)]
            z = _unit([b[i] - a[i] for i in range(3)])
            x = _unit([p[i] - a[i] - _dot([p[k] - a[k] for k in range(3)], z) * z[i] for i in range(3)])
            y = _cross(z, x)
            systems[cid] = (lambda q, a=a, x=x, y=y, z=z: [a[i] + q[0] * x[i] + q[1] * y[i] + q[2] * z[i]
                                                         for i in range(3)])
        return systems


def _unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _case_control(case):
    """[(subcase id, {LOAD, SPC, METHOD, LABEL})], global settings apply to every subcase."""
    glob, subs, cur = {}, [], None
    for line in case:
        m = re.match(r"^SUBCASE\s+(\d+)", line, re.I)
        if m:
            cur = (int(m.group(1)), dict(glob))
            subs.append(cur)
            continue
        m = re.match(r"^\s*(LOAD|SPC|METHOD|LABEL|SUBTITLE)\s*=\s*(.+)$", line, re.I)
        if m:
            key, value = m.group(1).upper(), m.group(2).strip()
            (cur[1] if cur else glob)[key] = value
    return subs or [(1, glob)]


def convert(path, out_dir, report, install_dir, check=False):
    name = os.path.splitext(os.path.basename(path))[0]
    executive, case, cards = read_nastran(path)
    sol = solution(executive)
    if sol is None:
        sol, case, _extra, note = plan_solution(cards)
        report.approximated(note)
    for mid in missing_materials(cards):
        cards.append(placeholder_mat1(mid)[0])
        report.manual("Material %d is used by a property but not defined: a PLACEHOLDER (steel in mm, t, s) was "
                      "added so the deck runs. Replace it with the real material." % mid)
    analysis = {"1": "static", "101": "static", "STATICS": "static", "3": "modes", "103": "modes",
                "MODES": "modes", "5": "buckling", "105": "buckling", "BUCKLING": "buckling"}.get(sol)
    if analysis is None:
        report.manual("SOL %s is not translated (linear statics 101, modes 103 and buckling 105 are). "
                      "The mesh, materials and constraints are converted; set up the step by hand." % sol)
        analysis = "static"
    m = Model(cards, report)
    out = ["*HEADING", "converted from %s (Nastran SOL %s) by SolverBridge" % (os.path.basename(path), sol)]
    handled = Counter()

    # ---- grids
    out.append("*NODE, NSET=NALL")
    for c in m.by_name["GRID"]:
        cp = c.int(1)
        xyz = [c.float(2), c.float(3), c.float(4)]
        if cp in m.coords:
            xyz = m.coords[cp](xyz)
        else:
            report.manual("GRID %d uses coordinate system %d, which is not CORD2R: position not transformed." % (c.int(0), cp))
        if c.int(5):
            handled["GRID with CD (output system)"] += 1
        out.append("%d, %.10g, %.10g, %.10g" % (c.int(0), xyz[0], xyz[1], xyz[2]))
    if handled["GRID with CD (output system)"]:
        report.approximated("%d grid(s) have an output coordinate system (CD): CalculiX reports their results in the "
                            "global system; constraints and loads in that system need a *TRANSFORM."
                            % handled["GRID with CD (output system)"])
    handled["GRID"] = len(m.by_name["GRID"])

    # ---- elements, grouped by CalculiX type and property id
    groups = OrderedDict()
    for card_name, types in list(SHELLS.items()) + list(SOLIDS.items()):
        for c in m.by_name[card_name]:
            nodes = [int(v) for v in (c.get(i) for i in range(2, len(c.fields))) if v and re.match(r"^\d+$", v)]
            n = max((k for k in types if k <= len(nodes)), default=None)
            if n is None:
                report.manual("%s %d: unexpected number of grids" % (card_name, c.int(0)))
                continue
            etype = types[n]
            groups.setdefault((etype, c.int(1)), []).append((c.int(0), _reorder(etype, nodes[:n])))
            handled[card_name] += 1
    for c in m.by_name["CROD"]:
        groups.setdefault(("T3D2", c.int(1)), []).append((c.int(0), [c.int(2), c.int(3)]))
        handled["CROD"] += 1
    for card_name in ("CBAR", "CBEAM"):
        for c in m.by_name[card_name]:
            groups.setdefault(("B31", c.int(1)), []).append((c.int(0), [c.int(2), c.int(3)]))
            handled[card_name] += 1
    for (etype, pid), elems in groups.items():
        out.append("*ELEMENT, TYPE=%s, ELSET=P%d" % (etype, pid))
        out.extend("%d, %s" % (eid, ", ".join(map(str, nodes))) for eid, nodes in elems)
    pids_used = {pid for (_, pid) in groups}
    # results on the original shell grids (CalculiX expands shells to 3D internally)
    out2d = ", OUTPUT=2D" if any(etype.startswith("S") for (etype, _) in groups) else ""
    out.append("*ELSET, ELSET=EALL")
    out.extend("P%d" % pid for pid in sorted(pids_used))

    # ---- materials
    for c in m.by_name["MAT1"]:
        e, g, nu = c.float(1), c.float(2), c.float(3)
        if not c.get(3) and e and g:
            nu = e / (2 * g) - 1
        out += ["*MATERIAL, NAME=M%d" % c.int(0), "*ELASTIC", "%.10g, %.10g" % (e, nu)]
        if c.get(4):
            out += ["*DENSITY", "%.10g" % c.float(4)]
        if c.get(5):
            out += ["*EXPANSION", "%.10g" % c.float(5)]
        handled["MAT1"] += 1
    for c in m.by_name["MAT8"]:
        e1, e2, nu12, g12 = c.float(1), c.float(2), c.float(3), c.float(4)
        g1z, g2z = c.float(5, g12), c.float(6, g12)
        out += ["*MATERIAL, NAME=M%d" % c.int(0), "*ELASTIC, TYPE=ENGINEERING CONSTANTS",
                "%.10g, %.10g, %.10g, %.10g, %.10g, %.10g, %.10g, %.10g" % (e1, e2, e2, nu12, nu12, 0.3, g12, g1z),
                "%.10g" % g2z]
        if c.get(7):
            out += ["*DENSITY", "%.10g" % c.float(7)]
        report.approximated("MAT8 %d (orthotropic shell material): written as 3D engineering constants with E3 = E2 "
                            "and nu23 = 0.3; check the material orientation (*ORIENTATION)." % c.int(0))
        handled["MAT8"] += 1

    # ---- properties
    for c in m.by_name["PSHELL"]:
        pid = c.int(0)
        if pid in pids_used:
            out += ["*SHELL SECTION, ELSET=P%d, MATERIAL=M%d" % (pid, c.int(1)), "%.10g" % c.float(2)]
            if c.get(3) and c.int(3) != c.int(1):
                report.approximated("PSHELL %d: separate bending material MID2 = %d ignored, MID1 used." % (pid, c.int(3)))
            handled["PSHELL"] += 1
    for c in m.by_name["PSOLID"]:
        if c.int(0) in pids_used:
            out += ["*SOLID SECTION, ELSET=P%d, MATERIAL=M%d" % (c.int(0), c.int(1))]
            handled["PSOLID"] += 1
    for c in m.by_name["PROD"]:
        if c.int(0) in pids_used:
            out += ["*SOLID SECTION, ELSET=P%d, MATERIAL=M%d" % (c.int(0), c.int(1)), "%.10g" % c.float(2)]
            handled["PROD"] += 1
    orient = {}
    for card_name in ("CBAR", "CBEAM"):
        for c in m.by_name[card_name]:
            orient.setdefault(c.int(1), [c.float(4), c.float(5), c.float(6)] if c.get(4) and "." in c.get(4) else None)
    for c in m.by_name["PBARL"]:
        pid = c.int(0)
        shape = c.get(3).upper()
        dims = [c.float(i) for i in range(8, 16) if c.get(i)]
        sect = PBARL_SHAPES.get(shape)
        if pid in pids_used and sect:
            if sect == "CIRC":
                data = "%.10g" % dims[0]
            elif sect == "RECT":
                data = "%.10g, %.10g" % (dims[0], dims[1])
            elif sect == "PIPE":
                data = "%.10g, %.10g" % (dims[0], dims[0] - dims[1])
            else:
                data = ", ".join("%.10g" % d for d in dims[:4])
            out += ["*BEAM SECTION, ELSET=P%d, MATERIAL=M%d, SECTION=%s" % (pid, c.int(1), sect), data,
                    "%s" % ", ".join("%.6g" % v for v in (orient.get(pid) or [0.0, 0.0, 1.0]))]
            handled["PBARL"] += 1
        elif pid in pids_used:
            report.manual("PBARL %d shape %s has no CalculiX beam section (ROD, BAR, TUBE and BOX are translated)." % (pid, shape))
    for c in m.by_name["PBAR"] + m.by_name["PBEAM"]:
        pid = c.int(0)
        if pid not in pids_used:
            continue
        area, i1, i2 = c.float(2), c.float(3), c.float(4)
        if area > 0 and i1 > 0:
            h = math.sqrt(12 * i1 / area)
            b = area / h
            out += ["*BEAM SECTION, ELSET=P%d, MATERIAL=M%d, SECTION=RECT" % (pid, c.int(1)), "%.10g, %.10g" % (b, h),
                    ", ".join("%.6g" % v for v in (orient.get(pid) or [0.0, 0.0, 1.0]))]
            report.approximated("%s %d (A=%g, I1=%g, I2=%g): written as an equivalent rectangle %.4g x %.4g with "
                                "the same A and I1; I2 and J follow from the rectangle." % (c.name, pid, area, i1, i2, b, h))
            handled[c.name] += 1
    if any(o is None for o in orient.values()):
        report.approximated("Some bars/beams give their orientation by a grid (G0), not a vector: (0, 0, 1) is used, "
                            "check the beam orientation.")

    # ---- masses and rigid elements
    for c in m.by_name["CONM2"]:
        eid, gid, mass = c.int(0), c.int(1), c.float(3)
        out += ["*NSET, NSET=CONM2_%d" % eid, str(gid), "*ELEMENT, TYPE=MASS, ELSET=CONM2_%d" % eid, "%d, %d" % (eid, gid),
                "*MASS, ELSET=CONM2_%d" % eid, "%.10g" % mass]
        if any(c.get(i) for i in (4, 5, 6)):
            report.approximated("CONM2 %d: offset of the mass ignored (mass placed on grid %d)." % (eid, gid))
        if any(c.get(i) for i in range(8, 14)):
            report.approximated("CONM2 %d: rotary inertia not translated." % eid)
        handled["CONM2"] += 1
    for c in m.by_name["RBE2"]:
        eid, gn, cm = c.int(0), c.int(1), c.get(2)
        deps = _id_list(c, 3)
        out += ["*NSET, NSET=RBE2_%d" % eid] + [", ".join(map(str, deps[i:i + 12])) for i in range(0, len(deps), 12)]
        out += ["*RIGID BODY, NSET=RBE2_%d, REF NODE=%d" % (eid, gn)]
        if cm != "123456":
            report.approximated("RBE2 %d couples only DOF %s; written as a fully rigid body." % (eid, cm))
        handled["RBE2"] += 1
    for card_name in ("RBE3", "CELAS1", "CELAS2", "CBUSH", "PCOMP", "CORD2C", "CORD2S", "CORD1R", "MPC"):
        if m.by_name[card_name]:
            report.manual("%s (%d x) is not translated: %s" % (card_name, len(m.by_name[card_name]), {
                "RBE3": "use *DISTRIBUTING COUPLING or *COUPLING with *DISTRIBUTING in CalculiX",
                "PCOMP": "composite layups need *SHELL SECTION, COMPOSITE by hand",
                "MPC": "write them as *EQUATION",
            }.get(card_name, "model it by hand in CalculiX")))

    # ---- constraints and loads by set id
    spc = _constraints(m)
    loads = _loads(m, report)
    for card_name in ("SPC", "SPC1", "SPCADD", "FORCE", "MOMENT", "GRAV", "PLOAD2", "PLOAD4", "LOAD", "CORD2R"):
        if m.by_name[card_name]:
            handled[card_name] = len(m.by_name[card_name])
    subcases = _case_control(case)

    if analysis in ("modes", "buckling"):
        first = subcases[0][1]
        out += _boundary_lines(spc, first.get("SPC"))
        nmodes = 10
        for c in m.by_name["EIGRL"] + m.by_name["EIGR"]:
            nmodes = c.int(3, 0) or c.int(5, 0) or nmodes
        if analysis == "modes":
            out += ["*STEP", "*FREQUENCY", str(nmodes), "*NODE FILE" + out2d, "U", "*EL FILE" + out2d, "S, E",
                    "*END STEP"]
            report.converted("SOL %s: one *FREQUENCY step with %d modes." % (sol, nmodes))
        else:
            load_sid = next((s.get("LOAD") for _, s in subcases if s.get("LOAD")), None)
            out += ["*STEP", "*BUCKLE", str(nmodes)] + _load_lines(loads, load_sid) + \
                   ["*NODE FILE" + out2d, "U", "*END STEP"]
            report.converted("SOL %s: one *BUCKLE step (%d buckling factors) with load set %s." % (sol, nmodes, load_sid))
    else:
        for sid, settings in subcases:
            out += ["*STEP", "*STATIC"]
            out += [l.replace("*BOUNDARY", "*BOUNDARY, OP=NEW", 1) for l in _boundary_lines(spc, settings.get("SPC"))]
            out += [l.replace("*CLOAD", "*CLOAD, OP=NEW").replace("*DLOAD", "*DLOAD, OP=NEW")
                    for l in _load_lines(loads, settings.get("LOAD"))]
            out += ["*NODE FILE" + out2d, "U, RF", "*EL FILE" + out2d, "S, E", "*END STEP"]
        report.converted("%d subcase(s) written as *STATIC steps (constraints and loads of each subcase)." % len(subcases))

    known = set(handled) | SKIP | {"SPC", "SPC1", "FORCE", "MOMENT", "GRAV", "PLOAD2", "PLOAD4", "CORD2R", "PBAR",
                                   "PBEAM", "RBE3", "CELAS1", "CELAS2", "CBUSH", "PCOMP", "CORD2C", "CORD2S",
                                   "CORD1R", "MPC"}
    report.converted("Translated: " + ", ".join("%s (%d)" % kv for kv in sorted(handled.items()) if kv[1]))
    other = Counter(c.name for c in cards if c.name not in known)
    for card_name, n in sorted(other.items()):
        report.manual("%s (%d x): not translated to CalculiX." % (card_name, n))

    deck = os.path.join(out_dir, name + ".inp")
    with open(deck, "w") as f:
        f.write("\n".join(out) + "\n")
    report.outputs.append(deck)
    report.info("Results: %s.frd (cgx, FreeCAD, ParaView via ccx2paraview) and %s.dat." % (name, name))
    if check:
        from abaqus_to_calculix import _run_ccx
        _run_ccx(deck, out_dir, report, install_dir)
    report.run_command = "cd %s && ccx -i %s" % (out_dir, name)


def _constraints(m):
    """SPC set id -> [(grid, first dof, last dof, value)], SPCADD resolved."""
    sets = defaultdict(list)
    for c in m.by_name["SPC1"]:
        for g in _id_list(c, 2):
            for a, z in _comp_ranges(c.get(1)):
                sets[c.int(0)].append((g, a, z, 0.0))
    for c in m.by_name["SPC"]:
        for k in (1, 4):
            if c.get(k):
                for a, z in _comp_ranges(c.get(k + 1)):
                    sets[c.int(0)].append((c.int(k), a, z, c.float(k + 2)))
    for c in m.by_name["SPCADD"]:
        for s in _id_list(c, 1):
            sets[c.int(0)].extend(sets.get(s, []))
    return sets


def _boundary_lines(spc, sid):
    if not sid or not re.match(r"^\d+$", str(sid)):
        return []
    rows = spc.get(int(sid), [])
    lines = ["*BOUNDARY"] if rows else []
    for g, a, z, v in rows:
        lines.append("%d, %d, %d%s" % (g, a, z, (", %.10g" % v) if v else ""))
    return lines


def _loads(m, report):
    """Load set id -> {'cload': [(grid, dof, value)], 'dload': [text lines]}, LOAD combinations resolved."""
    sets = defaultdict(lambda: {"cload": [], "dload": []})
    for name, dofs in (("FORCE", (1, 2, 3)), ("MOMENT", (4, 5, 6))):
        for c in m.by_name[name]:
            if c.int(2):
                report.approximated("%s on grid %d is given in coordinate system %d; applied in the global system."
                                    % (name, c.int(1), c.int(2)))
            f = c.float(3)
            for k, dof in enumerate(dofs):
                value = f * c.float(4 + k)
                if value:
                    sets[c.int(0)]["cload"].append((c.int(1), dof, value))
    for c in m.by_name["GRAV"]:
        vec = [c.float(3), c.float(4), c.float(5)]
        n = math.sqrt(sum(v * v for v in vec)) or 1.0
        sets[c.int(0)]["dload"].append("EALL, GRAV, %.10g, %.10g, %.10g, %.10g"
                                       % (c.float(2) * n, vec[0] / n, vec[1] / n, vec[2] / n))
    # pressure on shells: Nastran pushes along the element normal, CalculiX P pushes against it
    for c in m.by_name["PLOAD2"]:
        for eid in _id_list(c, 2):
            sets[c.int(0)]["dload"].append("%d, P, %.10g" % (eid, -c.float(1)))
    for c in m.by_name["PLOAD4"]:
        if c.get(6) and c.get(6).upper() != "THRU" and c.get(7):
            report.manual("PLOAD4 on solid faces (set %d) is not translated: apply the pressure with *DLOAD on the "
                          "element faces (P1 ... P6) by hand." % c.int(0))
            continue
        eids = [c.int(1)]
        if c.get(6).upper() == "THRU":
            eids = list(range(c.int(1), c.int(7) + 1))
        if len({c.get(k) for k in (2, 3, 4, 5) if c.get(k)}) > 1:
            report.approximated("PLOAD4 set %d: varying corner pressures averaged to one value per element." % c.int(0))
        p = sum(c.float(k, c.float(2)) for k in (2, 3, 4, 5)) / 4.0
        for eid in eids:
            sets[c.int(0)]["dload"].append("%d, P, %.10g" % (eid, -p))
    for c in m.by_name["LOAD"]:
        total, sid = c.float(1), c.int(0)
        vals = [c.get(i) for i in range(2, len(c.fields))]
        for k in range(0, len(vals) - 1, 2):
            if vals[k] and vals[k + 1]:
                scale = total * float(vals[k].replace("D", "E"))
                src = sets.get(int(vals[k + 1]), {"cload": [], "dload": []})
                sets[sid]["cload"] += [(g, d, v * scale) for g, d, v in src["cload"]]
                for line in src["dload"]:
                    parts = [p.strip() for p in line.split(",")]
                    parts[2] = "%.10g" % (float(parts[2]) * scale)
                    sets[sid]["dload"].append(", ".join(parts))
    return sets


def _load_lines(loads, sid):
    if not sid or not re.match(r"^\d+$", str(sid)):
        return []
    s = loads.get(int(sid))
    if not s:
        return []
    lines = []
    if s["cload"]:
        lines.append("*CLOAD")
        lines += ["%d, %d, %.10g" % row for row in s["cload"]]
    if s["dload"]:
        lines.append("*DLOAD")
        lines += s["dload"]
    return lines
