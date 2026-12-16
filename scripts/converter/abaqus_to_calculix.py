"""Abaqus input deck -> CalculiX.

CalculiX uses the Abaqus keyword language, so most of a deck carries over.
The converter
- flattens *PART / *ASSEMBLY / *INSTANCE structures (CalculiX reads flat
  decks only): every instance gets its own nodes and elements, moved and
  rotated into place, renumbered, with its sets renamed instance_set,
- maps element types and output variables CalculiX does not have to the
  nearest ones it has,
- comments out keywords CalculiX does not read, and lists all of it in the
  report.
"""

import math
import os
import re
from collections import Counter, OrderedDict

from decks import read_keyword_deck
from report import summarize_counts

# keywords CalculiX reads (ccx 2.2x manual, chapter 7)
CCX_KEYWORDS = set("""
AMPLITUDE BEAM_GENERAL_SECTION BEAM_SECTION BOUNDARY BUCKLE CFLUX CHANGE_FRICTION CHANGE_MATERIAL
CHANGE_PLASTIC CHANGE_SOLID_SECTION CHANGE_SURFACE_BEHAVIOR CLEARANCE CLOAD COMPLEX_FREQUENCY CONDUCTIVITY
CONTACT_DAMPING CONTACT_FILE CONTACT_OUTPUT CONTACT_PAIR CONTACT_PRINT CONTROLS COUPLED_TEMPERATURE-DISPLACEMENT
COUPLING CREEP CYCLIC_HARDENING CYCLIC_SYMMETRY_MODEL DAMPING DASHPOT DEFORMATION_PLASTICITY DENSITY DEPVAR
DFLUX DISTRIBUTING DISTRIBUTING_COUPLING DLOAD DSLOAD DYNAMIC ELASTIC ELECTRICAL_CONDUCTIVITY ELEMENT
ELEMENT_OUTPUT EL_FILE EL_PRINT ELSET END_STEP EQUATION EXPANSION FILM FREQUENCY FRICTION GAP GAP_CONDUCTANCE
HEADING HEAT_TRANSFER HYPERELASTIC HYPERFOAM INCLUDE INITIAL_CONDITIONS KINEMATIC MASS MATERIAL MODAL_DAMPING
MODAL_DYNAMIC MODEL_CHANGE MPC NO_ANALYSIS NODAL_THICKNESS NODE NODE_FILE NODE_OUTPUT NODE_PRINT NORMAL NSET
ORIENTATION OUTPUT PHYSICAL_CONSTANTS PLASTIC PRE-TENSION_SECTION RADIATE RESTART RIGID_BODY SECTION_PRINT
SHELL_SECTION SOLID_SECTION SPECIFIC_HEAT SPRING STATIC STEADY_STATE_DYNAMICS STEP SUBMODEL SURFACE
SURFACE_BEHAVIOR SURFACE_INTERACTION TEMPERATURE TIE TIME_POINTS TRANSFORM UNCOUPLED_TEMPERATURE-DISPLACEMENT
USER_MATERIAL VALUES VISCO
""".split())

# Abaqus/CAE housekeeping that CalculiX does not need: dropped quietly
HARMLESS = {"PREPRINT", "RESTART", "FILE_FORMAT", "MONITOR", "DIAGNOSTICS", "PHYSICAL_CONSTANTS_ABSOLUTE_ZERO", "PRINT",
            "ENERGY_PRINT", "ENERGY_FILE", "SECTION_CONTROLS", "HOURGLASS_STIFFNESS"}

# element types without a CalculiX equivalent of the same name
ELEMENT_MAP = {
    "C3D10M": "C3D10", "C3D10H": "C3D10", "C3D10I": "C3D10", "C3D10HS": "C3D10", "C3D4H": "C3D4",
    "C3D8H": "C3D8", "C3D8RH": "C3D8R", "C3D20H": "C3D20", "C3D20RH": "C3D20R", "C3D6H": "C3D6",
    "C3D15H": "C3D15", "S3R": "S3", "S4RS": "S4R", "S8RT": "S8R", "B31H": "B31", "B32H": "B32",
    "CPS4R": "CPS4R", "CPE4R": "CPE4R", "T3D2H": "T3D2",
}
CCX_ELEMENTS = set("""C3D4 C3D6 C3D8 C3D8R C3D8I C3D10 C3D10T C3D15 C3D20 C3D20R S3 S4 S4R S6 S8 S8R
B31 B31R B32 B32R CPS3 CPS4 CPS4R CPS6 CPS8 CPS8R CPE3 CPE4 CPE4R CPE6 CPE8 CPE8R CAX3 CAX4 CAX4R CAX6
CAX8 CAX8R T3D2 T3D3 SPRINGA SPRING1 SPRING2 DASHPOTA MASS GAPUNI DCOUP3D U1""".split())

# output variables: Abaqus name -> CalculiX name (None = no equivalent)
OUTPUT_VARS = {"U": "U", "RF": "RF", "CF": "CF", "NT": "NT", "V": "V", "S": "S", "E": "E", "LE": "E",
               "PEEQ": "PEEQ", "PE": "ME", "EE": "ME", "SDV": "SDV", "ENER": "ENER", "ELSE": "ENER",
               "HFL": "HFL", "MISES": "S", "TEMP": "NT", "CSTRESS": "CSTR", "CDISP": "CDIS", "UT": "U",
               "UR": "U", "RM": "RF", "COORD": None, "STATUS": None, "EVOL": None, "IVOL": None, "ALLAE": None}


# named boundary types -> degrees of freedom (translations 1-3, rotations 4-6)
BOUNDARY_TYPES = {"ENCASTRE": [1, 2, 3, 4, 5, 6], "PINNED": [1, 2, 3], "XSYMM": [1, 5, 6], "YSYMM": [2, 4, 6],
                  "ZSYMM": [3, 4, 5], "XASYMM": [2, 3, 4], "YASYMM": [1, 3, 5], "ZASYMM": [1, 2, 6]}


def _output_name(var):
    """Abaqus output name -> CalculiX name; components (U3, S11, RF2) become their family."""
    var = var.upper()
    if var in OUTPUT_VARS:
        return OUTPUT_VARS[var]
    family = re.sub(r"\d+$", "", var)
    return OUTPUT_VARS.get(family, var)


def _dof_ranges(dofs):
    """[1, 2, 3, 5] -> [(1, 3), (5, 5)]"""
    ranges = []
    for d in sorted(dofs):
        if ranges and d == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], d)
        else:
            ranges.append((d, d))
    return ranges


def convert(path, out_dir, report, install_dir, check=False):
    name = os.path.splitext(os.path.basename(path))[0]
    blocks = read_keyword_deck(path, "abaqus", report)
    if any(b.keyword == "PART" for b in blocks):
        blocks = _flatten(blocks, report)
    lines = _translate(blocks, report)

    deck = os.path.join(out_dir, name + ".inp")
    with open(deck, "w") as f:
        f.write("** converted from %s by SolverBridge for CalculiX\n" % os.path.basename(path))
        f.write("\n".join(lines) + "\n")
    report.outputs.append(deck)

    nodes = sum(len(b.lines) for b in blocks if b.keyword == "NODE")
    elements = sum(len(b.lines) for b in blocks if b.keyword == "ELEMENT")
    report.info("Model size: about %d nodes and %d element lines" % (nodes, elements))
    report.info("Results: %s.frd (open with cgx, FreeCAD or ParaView via ccx2paraview) and %s.dat (printed values)."
                % (name, name))
    if check:
        _run_ccx(deck, out_dir, report, install_dir)
    report.run_command = "cd %s && ccx -i %s" % (out_dir, name)


# --------------------------------------------------------------------------- flattening

def _flatten(blocks, report):
    """Turn PART/ASSEMBLY/INSTANCE into a flat deck."""
    parts, model, i = OrderedDict(), [], 0
    while i < len(blocks):
        b = blocks[i]
        if b.keyword == "PART":
            pname = b.params.get("NAME", "PART-%d" % len(parts))
            body = []
            i += 1
            while i < len(blocks) and blocks[i].keyword != "END_PART":
                body.append(blocks[i])
                i += 1
            parts[pname.upper()] = body
        else:
            model.append(b)
        i += 1

    out, node_off, elem_off, inst_count = [], 0, 0, 0
    offsets = {}                       # instance name -> (node offset, element offset)
    for b in model:
        if b.keyword in ("ASSEMBLY", "END_ASSEMBLY", "END_INSTANCE"):
            continue
        if b.keyword == "INSTANCE":
            inst = b.params.get("NAME", "INST")
            part = parts.get(b.params.get("PART", "").upper())
            if part is None:
                report.manual("*INSTANCE %s refers to an unknown part %s" % (inst, b.params.get("PART")))
                continue
            move = _instance_transform(b.lines)
            max_node, max_elem = _copy_part(part, inst, node_off, elem_off, move, out)
            offsets[inst.upper()] = (node_off, elem_off)
            node_off += _round_up(max_node)
            elem_off += _round_up(max_elem)
            inst_count += 1
            continue
        out.append(_rescope(b, offsets))
    report.approximated("Part/Assembly structure flattened: %d instance(s) of %d part(s). Node and element "
                        "numbers are offset per instance, sets are named <instance>_<set>." % (inst_count, len(parts)))
    return out


def _round_up(n):
    """Offset for the next instance: the next power of ten above n, so numbers stay readable."""
    return 10 ** len(str(max(n, 1)))


def _instance_transform(lines):
    """Translation and rotation lines of an *INSTANCE -> function(x, y, z)."""
    rows = [[float(v) for v in re.split(r"[,\s]+", l.strip()) if v] for l in lines if l.strip()]
    shift = rows[0][:3] if rows else [0.0, 0.0, 0.0]
    rot = rows[1] if len(rows) > 1 and len(rows[1]) >= 7 else None

    def move(x, y, z):
        if rot:   # rotation about the axis a->b by angle (degrees), Abaqus applies it after the translation
            ax, ay, az, bx, by, bz, ang = rot[:7]
            ux, uy, uz = bx - ax, by - ay, bz - az
            n = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
            ux, uy, uz = ux / n, uy / n, uz / n
            px, py, pz = x + shift[0] - ax, y + shift[1] - ay, z + shift[2] - az
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            dot = ux * px + uy * py + uz * pz
            cx, cy, cz = uy * pz - uz * py, uz * px - ux * pz, ux * py - uy * px
            return (ax + px * c + cx * s + ux * dot * (1 - c),
                    ay + py * c + cy * s + uy * dot * (1 - c),
                    az + pz * c + cz * s + uz * dot * (1 - c))
        return x + shift[0], y + shift[1], z + shift[2]
    return move


def _ids(line):
    return [v.strip() for v in line.split(",") if v.strip()]


def _copy_part(part, inst, node_off, elem_off, move, out):
    from decks import Block
    max_node = max_elem = 0
    prefix = inst + "_"
    for b in part:
        nb = Block(b.keyword, b.header, dict(b.params), b.path, b.line_no)
        if b.keyword == "NODE":
            for l in b.lines:
                v = _ids(l)
                nid = int(v[0])
                max_node = max(max_node, nid)
                x, y, z = (float(c) for c in (v[1:4] + ["0", "0", "0"])[:3])
                x, y, z = move(x, y, z)
                nb.lines.append("%d, %.10g, %.10g, %.10g" % (nid + node_off, x, y, z))
            nb.header = "*NODE"
        elif b.keyword == "ELEMENT":
            for l in b.lines:
                v = _ids(l)
                if l.rstrip().endswith(","):          # element continued on the next line
                    nb.lines.append(", ".join([str(int(v[0]) + elem_off)] + [str(int(n) + node_off) for n in v[1:]]) + ",")
                    continue
                if nb.lines and nb.lines[-1].endswith(","):
                    nb.lines.append(", ".join(str(int(n) + node_off) for n in v))
                    continue
                max_elem = max(max_elem, int(v[0]))
                nb.lines.append(", ".join([str(int(v[0]) + elem_off)] + [str(int(n) + node_off) for n in v[1:]]))
            nb.header = _set_param(b.header, "ELSET", prefix) if "ELSET" in b.params else b.header
        elif b.keyword in ("NSET", "ELSET"):
            off = node_off if b.keyword == "NSET" else elem_off
            nb.header = _set_param(b.header, b.keyword, prefix)
            nb.header = _set_param(nb.header, "ELSET", prefix) if b.keyword == "NSET" else nb.header
            nb.lines = _offset_set_lines(b, off, prefix)
            nb.header = re.sub(r",\s*INTERNAL", "", nb.header, flags=re.I)
        elif b.keyword in ("SOLID_SECTION", "SHELL_SECTION", "BEAM_SECTION", "MEMBRANE_SECTION"):
            nb.header = _set_param(b.header, "ELSET", prefix)
            nb.lines = list(b.lines)
        elif b.keyword == "SURFACE":
            nb.header = _set_param(b.header, "NAME", prefix)
            nb.lines = [_prefix_first(l, prefix) for l in b.lines]
        else:
            nb.lines = list(b.lines)
        out.append(nb)
    return max_node, max_elem


def _offset_set_lines(b, off, prefix):
    if "GENERATE" in b.params:
        res = []
        for l in b.lines:
            v = _ids(l)
            if len(v) >= 2:
                step = v[2] if len(v) > 2 else "1"
                res.append("%d, %d, %s" % (int(v[0]) + off, int(v[1]) + off, step))
        return res
    res = []
    for l in b.lines:
        vals = []
        for v in _ids(l):
            vals.append(str(int(v) + off) if re.match(r"^-?\d+$", v) else prefix + v)
        res.append(", ".join(vals))
    return res


def _set_param(header, param, prefix):
    return re.sub(r"(%s\s*=\s*)([^,\s]+)" % param, lambda m: m.group(1) + prefix + m.group(2).strip('"'),
                  header, flags=re.I)


def _prefix_first(line, prefix):
    v = _ids(line)
    if v and not re.match(r"^-?\d+$", v[0]):
        v[0] = prefix + v[0]
    return ", ".join(v)


def _rescope(b, offsets):
    """Assembly and step blocks: 'inst.name' -> 'inst_name', 'inst.12' -> offset number,
    and *NSET/*ELSET with INSTANCE= get the instance offsets."""
    from decks import Block
    nb = Block(b.keyword, b.header, dict(b.params), b.path, b.line_no)
    inst = b.params.get("INSTANCE", "").upper()
    if inst and b.keyword in ("NSET", "ELSET", "SURFACE"):
        node_off, elem_off = offsets.get(inst, (0, 0))
        prefix = b.params["INSTANCE"] + "_"
        nb.header = re.sub(r",\s*INSTANCE\s*=\s*[^,]+", "", b.header, flags=re.I)
        nb.header = re.sub(r",\s*INTERNAL", "", nb.header, flags=re.I)
        if b.keyword == "SURFACE":
            nb.lines = [_prefix_first(l, prefix) for l in b.lines]
        else:
            nb.lines = _offset_set_lines(b, node_off if b.keyword == "NSET" else elem_off, prefix)
        return nb

    def fix(text):
        def repl(m):
            name, ref = m.group(1), m.group(2)
            if name.upper() in offsets and re.match(r"^\d+$", ref):
                node_off = offsets[name.upper()][0]
                return str(int(ref) + node_off)
            return "%s_%s" % (name, ref)
        return re.sub(r"\b([A-Za-z][\w-]*)\.([\w-]+)", repl, text)

    nb.header = re.sub(r",\s*INTERNAL", "", fix(b.header), flags=re.I)
    nb.lines = [fix(l) if not re.match(r"^\s*-?[\d.]", l) else l for l in b.lines]
    return nb


# --------------------------------------------------------------------------- keyword translation

def _translate(blocks, report):
    lines, ok, dropped, unknown, mapped_el, mapped_out = [], Counter(), Counter(), Counter(), Counter(), Counter()
    # rotational degrees of freedom exist only with shells or beams
    has_rotations = any(re.match(r"^(S\d|B\d)", b.params.get("TYPE", "").upper())
                        for b in blocks if b.keyword == "ELEMENT")
    named_bc = Counter()
    has_output = {"node": False, "elem": False}
    in_step = False
    for b in blocks:
        kw = b.keyword
        if kw in HARMLESS:
            dropped[kw] += 1
            continue
        if kw == "STEP":
            in_step = True
            has_output = {"node": False, "elem": False}
            if "PERTURBATION" in b.params:
                b.header = re.sub(r",\s*PERTURBATION", "", b.header, flags=re.I)
        if kw == "END_STEP" and in_step:
            # CalculiX writes nothing to the .frd file without an output request
            if not has_output["node"]:
                lines.append("*NODE FILE\nU, RF")
                report.approximated("A step had no node output: *NODE FILE (U, RF) added.")
            if not has_output["elem"]:
                lines.append("*EL FILE\nS, E")
                report.approximated("A step had no element output: *EL FILE (S, E) added.")
            in_step = False
        if kw not in CCX_KEYWORDS and kw not in ("END_STEP",):
            unknown[kw] += 1
            lines.append("** [not read by CalculiX] " + b.header)
            lines.extend("** " + l for l in b.lines)
            continue
        ok[kw] += 1
        header = b.header
        if kw == "ELEMENT":
            etype = b.params.get("TYPE", "").upper()
            if etype in ELEMENT_MAP:
                header = re.sub(r"(TYPE\s*=\s*)%s\b" % etype, r"\g<1>" + ELEMENT_MAP[etype], header, flags=re.I)
                mapped_el["%s -> %s" % (etype, ELEMENT_MAP[etype])] += len(b.lines)
            elif etype and etype not in CCX_ELEMENTS:
                report.manual("Element type %s (%d elements) has no CalculiX equivalent: replace it, for example "
                              "rigid elements by *RIGID BODY, connectors by *COUPLING or *MPC." % (etype, len(b.lines)))
        if kw in ("NODE_OUTPUT", "NODE_FILE", "NODE_PRINT"):
            has_output["node"] = True
        if kw in ("ELEMENT_OUTPUT", "EL_FILE", "EL_PRINT"):
            has_output["elem"] = True
        if kw in ("NODE_OUTPUT", "ELEMENT_OUTPUT", "CONTACT_OUTPUT", "NODE_FILE", "EL_FILE", "NODE_PRINT", "EL_PRINT"):
            header = re.sub(r",\s*(DIRECTIONS|POSITION|EXTERIOR|VARIABLE)\s*=\s*[^,]+", "", header, flags=re.I)
            data = []
            for l in b.lines:
                if l.strip().upper() == "PRESELECT":
                    continue
                new = []
                for v in _ids(l):
                    target = _output_name(v)
                    if target is None:
                        mapped_out["%s (dropped)" % v.upper()] += 1
                    else:
                        if target != v.upper():
                            mapped_out["%s -> %s" % (v.upper(), target)] += 1
                        if target not in new:
                            new.append(target)
                if new:
                    data.append(", ".join(new))
            lines.append(header)
            lines.extend(data or ["U" if kw.startswith("NODE") else "S"])
            continue
        if kw == "BOUNDARY":
            data = []
            for l in b.lines:
                v = _ids(l)
                if len(v) >= 2 and v[1].upper() in BOUNDARY_TYPES:
                    dofs = [d for d in BOUNDARY_TYPES[v[1].upper()] if has_rotations or d <= 3]
                    named_bc[v[1].upper()] += 1
                    data.extend("%s, %d, %d" % (v[0], a, z) for a, z in _dof_ranges(dofs))
                else:
                    data.append(l)
            lines.append(header)
            lines.extend(data)
            continue
        lines.append(header)
        lines.extend(b.lines)

    for name, n in sorted(named_bc.items()):
        report.approximated("Boundary type %s (%d x) written as degrees of freedom %s%s." % (
            name, n, ", ".join("%d-%d" % r if r[0] != r[1] else str(r[0]) for r in
                               _dof_ranges([d for d in BOUNDARY_TYPES[name] if has_rotations or d <= 3])),
            "" if has_rotations else " (solid model: rotations do not exist)"))
    if ok:
        report.converted("Read by CalculiX as written: " + summarize_counts(ok))
    for change, n in sorted(mapped_el.items()):
        report.approximated("Element type %s (%d elements): nearest CalculiX element." % (change, n))
    for change, n in sorted(mapped_out.items()):
        report.approximated("Output variable %s" % change)
    if dropped:
        report.info("Abaqus/CAE housekeeping left out (not needed by CalculiX): " + summarize_counts(dropped))
    for kw, n in sorted(unknown.items()):
        hint = {"CONTACT": "general contact: define *CONTACT PAIR for each pair of surfaces instead",
                "CONTACT_INCLUSIONS": "general contact: use *CONTACT PAIR instead",
                "DAMAGE_INITIATION": "damage models are not available; plasticity is kept",
                "DAMAGE_EVOLUTION": "damage models are not available",
                "CONNECTOR_SECTION": "connectors: use *COUPLING, *MPC or springs instead"}.get(kw, "remove or replace it")
        report.manual("*%s (%d x): not read by CalculiX, commented out. %s." % (kw.replace("_", " "), n, hint[0].upper() + hint[1:]))
    return lines


def _run_ccx(deck, out_dir, report, install_dir):
    import subprocess
    ccx = os.path.join(install_dir, "bin", "ccx")
    if not os.path.exists(ccx):
        report.info("Test run skipped: CalculiX (ccx) is not installed.")
        return
    name = os.path.splitext(os.path.basename(deck))[0]
    try:
        proc = subprocess.run([ccx, "-i", name], cwd=out_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True, timeout=1800)
    except subprocess.TimeoutExpired:
        report.info("Test run stopped after 30 minutes; run it yourself to finish.")
        return
    log = os.path.join(out_dir, name + "_ccx.log")
    with open(log, "w") as f:
        f.write(proc.stdout)
    report.outputs.append(log)
    errors = [l.strip() for l in proc.stdout.splitlines() if "*ERROR" in l]
    if errors:
        report.manual("Test run: CalculiX stopped with: %s (full output in %s)"
                      % ("; ".join(errors[:3]), os.path.basename(log)))
    elif "Job finished" in proc.stdout:
        report.converted("Test run: CalculiX solved the model to the end (%s.frd written)." % name)
    else:
        report.manual("Test run: CalculiX ended without 'Job finished'; see %s." % os.path.basename(log))
