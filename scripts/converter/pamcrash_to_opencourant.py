"""PAM-CRASH deck -> OpenCourant (through an LS-DYNA keyword deck).

There is no free PAM-CRASH translator, so this one does the parts that map
one to one: the mesh (nodes, shells, solids, beams), the part structure,
groups, fixed boundary conditions (BOUNC), initial velocities (INVEL),
automatic contacts (CNTAC types 33, 34, 36) and node time history (THNOD)
become LS-DYNA keywords, which OpenCourant reads. Materials, shell
thicknesses and everything else get clearly marked placeholders and are
listed in the report for manual work. The generated deck is then checked
like any LS-DYNA deck. The card layout was checked against PAM-CRASH decks
written by a pre-processor.
"""

import os
import re
from collections import Counter

import lsdyna_to_opencourant

ELEMENT_CARDS = {"SHELL": 4, "TRIA": 3, "SOLID": 8, "TETRA": 4, "PENTA6": 6, "BEAM": 2, "BAR": 2}
NOT_CONVERTED = {"RIGWA": "rigid walls", "OTMCO": "rigid bodies / kinematic couplings", "MTOCO": "rigid bodies",
                 "LOAD": "loads", "FUNCT": "curves", "SECTION": "section forces",
                 "PLINK": "spot welds / links", "RBODY": "rigid bodies", "CDATA": "control data"}


BLOCK_CARDS = ("GROUP", "BOUNC", "INVEL", "CNTAC", "THNOD")
# MATER types read with their values: 1 elastic solid, 101 elastic shell (E and nu on the line after NAME),
# 103 elasto-plastic shell (E, yield, nu, Krupkowski As on that line; up to 7 strain/stress pairs on the
# next two lines; Krupkowski ksi and n at the end of the fifth line)
ELASTIC_TYPES = (1, 101)
PLASTIC_TYPES = (103,)
KRUPKOWSKI_STRAINS = (0.0, 0.02, 0.05, 0.1, 0.2, 0.4, 0.7, 1.0)    # where the Krupkowski law is sampled
# placeholder steel per unit system (density, E, nu), chosen by the deck's own densities
STEEL_BY_DENSITY = ((7.85e-9, "mm, t, s", (7.85e-9, 210000.0)), (7.85e-6, "mm, kg, ms", (7.85e-6, 210.0)),
                    (7850.0, "m, kg, s", (7850.0, 2.1e11)))
# CNTAC type -> LS-DYNA contact (first group: slave side, second: master side)
CONTACTS = {36: "CONTACT_AUTOMATIC_SINGLE_SURFACE", 33: "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE",
            34: "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE"}


def is_header(line):
    """A PAM-CRASH card starts with its name and a slash in the first 8 columns (NODE  /, GROUP / ...)."""
    return line[:1].isalpha() and line[:8].rstrip().endswith("/")


def id_list(text):
    """Ids of a NOD / PART line; 'a : b' is a range."""
    out, parts = [], text.replace(":", " : ").split()
    i = 0
    while i < len(parts):
        if i + 2 < len(parts) and parts[i + 1] == ":" and parts[i].isdigit() and parts[i + 2].isdigit():
            out += range(int(parts[i]), int(parts[i + 2]) + 1)
            i += 3
        else:
            out += [int(parts[i])] if parts[i].isdigit() else []
            i += 1
    return out


def block_refs(body):
    """Group names (GRP 'name') and inline node / part ids of a card's body."""
    groups, nodes, parts = [], [], []
    for line in body:
        word = line.strip().split(" ", 1)
        if word[0] == "GRP":
            groups.append(line.strip()[3:].strip().strip("'"))
        elif word[0] == "NOD" and len(word) > 1:
            nodes += id_list(word[1])
        elif word[0] == "PART" and len(word) > 1:
            parts += id_list(word[1])
    return groups, nodes, parts


def _int(text):
    try:
        return int(text.strip())
    except ValueError:
        return 0


def _real(text):
    try:
        return float(text.strip().replace("D", "E"))
    except ValueError:
        return None


def first_real(body):
    """Shell thickness of a PART: the first value on the first line that has numbers."""
    for line in body:
        if line.strip() and not line.strip()[0].isalpha():
            value = _real(line[0:10])
            if value is not None:
                return value
    return None


def plastic_103(lines):
    """Values of a MATER type 103 from the five lines after NAME: elasticity, yield and the hardening
    as (plastic strain, stress) points, from the table or sampled from the Krupkowski law."""
    first = lines[0]
    values = {"E": _real(first[0:10]), "sy": _real(first[10:20]), "nu": _real(first[20:30])}
    points = []
    for line in lines[1:3]:
        for c in range(0, 80, 20):
            eps, sig = _real(line[c:c + 10]), _real(line[c + 10:c + 20])
            if eps is not None and sig is not None:
                points.append((eps, sig))
    a, ksi, n = _real(first[70:80]), _real(lines[4][60:70]), _real(lines[4][70:80])
    if points:
        values["curve"], values["hardening"] = points, "table"
    elif a and n is not None:
        ksi = ksi or 0.0
        # never below the card's own yield stress (the law alone can start under it)
        floor = values["sy"] or 0.0
        values["curve"] = [(e, max(floor, a * (ksi + e) ** n)) for e in KRUPKOWSKI_STRAINS]
        values["hardening"] = "Krupkowski (As %g, ksi %g, n %g)" % (a, ksi, n)
    return values


def mat_024(mid, m):
    """*MAT_PIECEWISE_LINEAR_PLASTICITY with up to 8 (plastic strain, stress) points."""
    curve = (m.get("curve") or [(0.0, m["sy"])])[:8]
    sigy = curve[0][1]                  # the table starts at the yield point
    return ("*MAT_PIECEWISE_LINEAR_PLASTICITY\n$ from PAM-CRASH MATER %d (type %d)%s, hardening: %s\n"
            "%10d%10.4g%10.4g%10.4g%10.4g%10.4g\n\n" % (mid, m["type"], " " + m["name"] if m["name"] else "",
                                                       m.get("hardening") or "none (perfectly plastic)",
                                                       mid, m["rho"], m["E"], m["nu"] or 0.3, sigy, 0.0)
            + "".join("%10.4g" % e for e, _ in curve) + "\n" + "".join("%10.4g" % v for _, v in curve) + "\n")


def placeholder_steel(mats):
    """(rho, E, unit text) of steel in the unit system the deck's densities point to (mm, kg, ms if none)."""
    import math
    rhos = sorted(m["rho"] for m in mats.values() if m.get("rho"))
    if not rhos:
        return 7.85e-6, 210.0, "mm, kg, ms"
    median = rhos[len(rhos) // 2]
    rho, units, (r, e) = min(STEEL_BY_DENSITY, key=lambda u: abs(math.log10(median / u[0])))
    return r, e, units


def _fields(line, widths):
    """Fixed-width fields first, whitespace split if that fails (free-format decks)."""
    body = line[8:]
    pos, out = 0, []
    for w in widths:
        out.append(body[pos:pos + w].strip())
        pos += w
    try:
        [float(v) for v in out if v]
        if all(out[:2]):
            return out
    except ValueError:
        pass
    return body.split()


def convert(path, out_dir, report, install_dir, check=False):
    name = os.path.splitext(os.path.basename(path))[0]
    nodes, elements, parts, seen, mats = [], [], {}, Counter(), {}
    end_time = None
    blocks = []                  # (card, header line, body lines) of BLOCK_CARDS
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line.startswith("#") or line.startswith("$"):
            continue
        key = line[:6].strip().upper()
        if line[6:8].strip() == "/" or line[:8].rstrip().endswith("/"):
            key = line[:8].replace("/", "").strip().upper()
        seen[key] += 1
        if key == "NODE":
            v = _fields(line, [8, 16, 16, 16])
            nodes.append((int(v[0]), float(v[1]), float(v[2]), float(v[3])))
        elif key in ELEMENT_CARDS:
            n = ELEMENT_CARDS[key]
            v = _fields(line, [8] * (2 + n))
            ids = [x for x in v if re.match(r"^-?\d+$", x)]
            while len(ids) < 2 + n and i < len(lines) and not lines[i][:8].strip().endswith("/"):
                ids += [x for x in lines[i].split() if re.match(r"^-?\d+$", x)]     # continuation line
                i += 1
            elements.append((key, int(ids[0]), int(ids[1]), [int(x) for x in ids[2:2 + n]]))
        elif key == "PART":
            # id, type and material can run together: "       1SHELL          1"
            m = re.match(r"\s*(\d+)\s*([A-Za-z]+)\s*(\d*)", line[8:])
            if m:
                body = []
                while i < len(lines) and not is_header(lines[i]) and not lines[i].startswith("END_PART"):
                    body.append(lines[i])
                    i += 1
                pname = next((l.strip()[4:].strip() for l in body if l.strip().upper().startswith("NAME")), "")
                parts[int(m.group(1))] = {"type": m.group(2).upper(), "mat": int(m.group(3) or 0), "name": pname,
                                          "h": first_real(body)}
        elif key == "MATER":
            mid, mtype, rho = _int(line[8:16]), _int(line[16:24]), _real(line[24:40])
            body = []
            while i < len(lines) and not is_header(lines[i]):
                body.append(lines[i])
                i += 1
            mats[mid] = {"type": mtype, "rho": rho, "name": "", "E": None, "nu": None}
            for k, l in enumerate(body):
                if l.strip().upper().startswith("NAME"):
                    mats[mid]["name"] = l.strip()[4:].strip()
                    after = body[k + 1:k + 6] + [""] * 5
                    if mtype in ELASTIC_TYPES:
                        mats[mid]["E"], mats[mid]["nu"] = _real(after[0][0:10]), _real(after[0][20:30])
                    elif mtype in PLASTIC_TYPES:
                        mats[mid].update(plastic_103(after))
                    break
        elif key in BLOCK_CARDS:
            body = []
            while i < len(lines) and not is_header(lines[i]):
                body.append(lines[i])
                i += 1
            blocks.append((key, line, body))
        elif key == "RUNEND":
            nums = re.findall(r"[-+]?\d*\.\d+(?:[eE][-+]?\d+)?", line[8:])
            end_time = nums[0] if nums else None

    if not nodes:
        report.manual("No NODE / cards found: the file may use a PAM-CRASH layout this converter does not read.")
    report.converted("Mesh: %d nodes, %d elements (%s)" % (len(nodes), len(elements), ", ".join(
        "%s %d" % kv for kv in sorted(Counter(e[0] for e in elements).items()))))
    part_ids = sorted({e[2] for e in elements})
    report.converted("Parts: %d, written as LS-DYNA *PART with one section and material each" % len(part_ids))

    deck_dir = os.path.join(out_dir, "lsdyna")
    os.makedirs(deck_dir, exist_ok=True)
    deck = os.path.join(deck_dir, name + ".k")
    with open(deck, "w") as f:
        w = f.write
        w("*KEYWORD\n*TITLE\n%s (converted from PAM-CRASH by SolverBridge)\n" % name)
        w("$ PLACEHOLDERS: every value marked PLACEHOLDER must be replaced by the real data\n")
        w("*CONTROL_TERMINATION\n%10s\n" % (end_time or "1.0"))
        w("*DATABASE_BINARY_D3PLOT\n%10s\n" % "0.1")
        w("*NODE\n")
        for nid, x, y, z in nodes:
            w("%8d%16.8g%16.8g%16.8g\n" % (nid, x, y, z))
        kinds = {"SHELL": "ELEMENT_SHELL", "TRIA": "ELEMENT_SHELL", "SOLID": "ELEMENT_SOLID",
                 "TETRA": "ELEMENT_SOLID", "PENTA6": "ELEMENT_SOLID", "BEAM": "ELEMENT_BEAM", "BAR": "ELEMENT_BEAM"}
        for kw in ("ELEMENT_SHELL", "ELEMENT_SOLID", "ELEMENT_BEAM"):
            rows = [e for e in elements if kinds[e[0]] == kw]
            if not rows:
                continue
            w("*%s\n" % kw)
            for kind, eid, pid, conn in rows:
                if kind == "TRIA":
                    conn = conn + [conn[-1]]                      # LS-DYNA triangles repeat the last node
                if kind == "TETRA":
                    conn = conn[:3] + [conn[3]] * 5
                if kind == "PENTA6":
                    conn = conn[:3] + [conn[2]] + conn[3:6] + [conn[5]]
                w("%8d%8d%s\n" % (eid, pid, "".join("%8d" % n for n in conn)))
        steel_rho, steel_e, steel_units = placeholder_steel(mats)
        real_h = real_mat = plastic = 0
        for pid in part_ids:
            kind = next(e[0] for e in elements if e[2] == pid)
            info = parts.get(pid, {})
            mid = info.get("mat") or pid
            w("*PART\n%s\n%10d%10d%10d\n" % (info.get("name") or "part %d" % pid, pid, pid, mid))
            if kind in ("SHELL", "TRIA"):
                h = info.get("h")
                real_h += h is not None
                w("*SECTION_SHELL\n%s%10d%10d\n%10.4g%10.4g%10.4g%10.4g\n"
                  % ("" if h else "$ PLACEHOLDER thickness 1.0\n", pid, 2, h or 1.0, h or 1.0, h or 1.0, h or 1.0))
            elif kind in ("BEAM", "BAR"):
                w("*SECTION_BEAM\n$ PLACEHOLDER circular section, diameter 10\n%10d%10d\n%10.4f%10.4f\n" % (pid, 1, 10.0, 10.0))
            else:
                w("*SECTION_SOLID\n%10d%10d\n" % (pid, 1))
        for mid in sorted({parts.get(pid, {}).get("mat") or pid for pid in part_ids}):
            m = mats.get(mid, {})
            if m.get("type") in PLASTIC_TYPES and m.get("E") and m.get("rho") and m.get("sy"):
                real_mat += 1
                plastic += 1
                w(mat_024(mid, m))
            elif m.get("E") and m.get("rho"):
                real_mat += 1
                w("*MAT_ELASTIC\n$ from PAM-CRASH MATER %d (type %d)%s\n%10d%10.4g%10.4g%10.4g\n"
                  % (mid, m["type"], " " + m["name"] if m["name"] else "", mid, m["rho"], m["E"], m["nu"] or 0.3))
            else:
                w("*MAT_ELASTIC\n$ PLACEHOLDER steel in %s%s\n%10d%10.4g%10.4g%10.4g\n"
                  % (steel_units, " (MATER type %d not translated)" % m["type"] if m else "", mid, steel_rho, steel_e, 0.3))
        w(translate_blocks(blocks, elements, report))
        w("*END\n")
    report.outputs.append(deck)
    shells = [p for p in part_ids if next(e[0] for e in elements if e[2] == p) in ("SHELL", "TRIA")]
    used = sorted({parts.get(p, {}).get("mat") or p for p in part_ids})
    if real_h:
        report.converted("Shell thicknesses: %d of %d shell parts taken from their PART cards." % (real_h, len(shells)))
    if real_mat:
        report.converted("Materials: %d of %d MATER cards translated (%d elasto-plastic type 103 as "
                         "*MAT_PIECEWISE_LINEAR_PLASTICITY with their hardening, %d elastic as *MAT_ELASTIC)."
                         % (real_mat, len(used), plastic, real_mat - plastic))
    if real_h < len(shells) or real_mat < len(used):
        report.manual("PLACEHOLDERS in the deck: %d shell thickness(es) of 1.0 and %d elastic steel material(s) in %s. "
                      "Copy the real values from the PAM-CRASH PART and MATER cards (elasto-plastic and other "
                      "material types are not translated yet)." % (len(shells) - real_h, len(used) - real_mat,
                                                                   steel_units))
    for key, what in sorted(NOT_CONVERTED.items()):
        if seen.get(key):
            report.manual("%s / (%d x): %s are not converted, add them as LS-DYNA keywords." % (key, seen[key], what))
    if end_time:
        report.converted("End time %s taken from RUNEND." % end_time)
    else:
        report.manual("No end time found: *CONTROL_TERMINATION is set to 1.0 as a placeholder.")
    report.info("Check the units of the original model; PAM-CRASH decks are often in mm, ms, kg.")

    # the generated LS-DYNA deck goes through the normal LS-DYNA -> OpenCourant check
    lsdyna_to_opencourant.convert(deck, out_dir, report, install_dir, check=check)


# --------------------------------------------------------------------------- groups, BCs, contacts
def translate_blocks(blocks, elements, report):
    """LS-DYNA keywords for GROUP, BOUNC, INVEL, CNTAC and THNOD cards."""
    groups = {}
    for key, header, body in blocks:
        if key == "GROUP":
            name = header[8:].strip().strip("'")
            _g, nodes, parts = block_refs(body)
            groups[name] = (nodes, parts)
    part_nodes = {}
    for _kind, _eid, pid, conn in elements:
        part_nodes.setdefault(pid, set()).update(conn)
    sets = {"node": {}, "part": {}}
    out = []

    def node_set(names, inline):
        nodes = set(inline)
        for n in names:
            g_nodes, g_parts = groups.get(n, ([], []))
            nodes.update(g_nodes)
            for pid in g_parts:
                nodes.update(part_nodes.get(pid, ()))
        key = tuple(sorted(nodes))
        if key and key not in sets["node"]:
            sid = len(sets["node"]) + 1
            sets["node"][key] = sid
            out.append("*SET_NODE_LIST\n%10d\n" % sid + rows(key))
        return sets["node"].get(key)

    def part_set(names, inline):
        parts = set(inline)
        for n in names:
            parts.update(groups.get(n, ([], []))[1])
        key = tuple(sorted(parts))
        if key and key not in sets["part"]:
            sid = 1000 + len(sets["part"]) + 1
            sets["part"][key] = sid
            out.append("*SET_PART_LIST\n%10d\n" % sid + rows(key))
        return sets["part"].get(key)

    done = Counter()
    for key, header, body in blocks:
        names, nodes, parts = block_refs(body)
        missing = [n for n in names if n not in groups]
        if missing:
            report.manual("%s / refers to unknown group(s) %s: not converted." % (key, ", ".join(missing)))
            continue
        fields = header[8:].split()
        if key == "BOUNC":
            code = fields[1] if len(fields) > 1 else ""
            sid = node_set(names, nodes)
            if not sid or not re.match(r"^[01]{6}$", code):
                report.manual("BOUNC / with code %r: not converted (expected six 0/1 digits and nodes)." % code)
                continue
            out.append("*BOUNDARY_SPC_SET\n%10d%10d" % (sid, 0) + "".join("%10s" % c for c in code) + "\n")
            done["BOUNC"] += 1
        elif key == "INVEL":
            sid = node_set(names, nodes)
            try:
                v = [float(x) for x in fields[1:7]]
            except ValueError:
                v = []
            if not sid or len(v) < 3:
                report.manual("INVEL / %s: not converted (no velocity or no nodes found)." % header[8:].strip())
                continue
            v += [0.0] * (6 - len(v))
            out.append("*INITIAL_VELOCITY\n%10d\n" % sid + "".join("%10.6g" % x for x in v[:3]) + "\n"
                       + "".join("%10.6g" % x for x in v[3:6]) + "\n")
            done["INVEL"] += 1
        elif key == "CNTAC":
            ctype = int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0
            sides = [part_set([n], []) for n in names] or [part_set([], parts)]
            if ctype not in CONTACTS or not sides[0] or (ctype != 36 and len(sides) < 2):
                report.manual("CNTAC / type %d: not converted; add the contact as an LS-DYNA keyword." % ctype)
                continue
            master = sides[1] if ctype != 36 else 0
            out.append("*%s\n%10d%10d%10d%10d\n\n\n" % (CONTACTS[ctype], sides[0], master, 2, 2 if master else 0))
            done["CNTAC"] += 1
        elif key == "THNOD":
            ids = sorted(set(nodes))
            if ids:
                out.append("*DATABASE_HISTORY_NODE\n" + "".join(
                    "".join("%10d" % n for n in ids[k:k + 8]) + "\n" for k in range(0, len(ids), 8)))
                done["THNOD"] += 1
    what = {"BOUNC": "fixed degrees of freedom (*BOUNDARY_SPC_SET)", "INVEL": "initial velocities (*INITIAL_VELOCITY)",
            "CNTAC": "automatic contacts (*CONTACT_AUTOMATIC_...)", "THNOD": "node time history (*DATABASE_HISTORY_NODE)"}
    for key, n in sorted(done.items()):
        report.converted("%s / (%d x): %s, with the groups as node and part sets." % (key, n, what[key]))
    return "".join(out)


def rows(ids):
    return "".join("".join("%10d" % n for n in ids[k:k + 8]) + "\n" for k in range(0, len(ids), 8))
