"""PAM-CRASH deck -> OpenCourant (through an LS-DYNA keyword deck).

There is no free PAM-CRASH translator, so this one is deliberately limited:
the mesh (nodes, shells, solids, beams) and the part structure are converted
into an LS-DYNA deck, which OpenCourant reads. Materials, shell thicknesses,
contacts, loads and controls get clearly marked placeholders and are listed
in the report for manual work. The generated deck is then checked like any
LS-DYNA deck.
"""

import os
import re
from collections import Counter

import lsdyna_to_opencourant

ELEMENT_CARDS = {"SHELL": 4, "TRIA": 3, "SOLID": 8, "TETRA": 4, "PENTA6": 6, "BEAM": 2, "BAR": 2}
NOT_CONVERTED = {"MATER": "materials", "CNTAC": "contacts", "BOUNC": "boundary conditions", "INVEL": "initial velocities",
                 "RIGWA": "rigid walls", "OTMCO": "rigid bodies / kinematic couplings", "MTOCO": "rigid bodies",
                 "LOAD": "loads", "FUNCT": "curves", "THLOC": "time history output", "SECTION": "section forces",
                 "PLINK": "spot welds / links", "RBODY": "rigid bodies", "CDATA": "control data"}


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
    nodes, elements, parts, seen = [], [], {}, Counter()
    end_time = None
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
            v = line[8:].split()
            if v and re.match(r"^\d+$", v[0]):
                ptype = v[1].upper() if len(v) > 1 else ""
                parts[int(v[0])] = {"type": ptype, "mat": v[2] if len(v) > 2 else "", "name": ""}
                if i < len(lines) and lines[i].strip().upper().startswith("NAME"):
                    parts[int(v[0])]["name"] = lines[i].strip()[4:].strip()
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
        for pid in part_ids:
            kind = next(e[0] for e in elements if e[2] == pid)
            info = parts.get(pid, {})
            w("*PART\n%s\n%10d%10d%10d\n" % (info.get("name") or "part %d" % pid, pid, pid, pid))
            if kind in ("SHELL", "TRIA"):
                w("*SECTION_SHELL\n$ PLACEHOLDER thickness 1.0\n%10d%10d\n%10.4f%10.4f%10.4f%10.4f\n"
                  % (pid, 2, 1.0, 1.0, 1.0, 1.0))
            elif kind in ("BEAM", "BAR"):
                w("*SECTION_BEAM\n$ PLACEHOLDER circular section, diameter 10\n%10d%10d\n%10.4f%10.4f\n" % (pid, 1, 10.0, 10.0))
            else:
                w("*SECTION_SOLID\n%10d%10d\n" % (pid, 1))
            w("*MAT_ELASTIC\n$ PLACEHOLDER steel in mm, ms, kg, kN\n%10d%10s%10s%10s\n" % (pid, "7.85E-6", "210.0", "0.3"))
        w("*END\n")
    report.outputs.append(deck)
    report.manual("Shell thicknesses, beam sections and materials are PLACEHOLDERS (thickness 1.0, elastic steel): "
                  "copy the real values from the PAM-CRASH PART and MATER cards.")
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
