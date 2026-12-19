"""Read solver results and get them ready for ParaView and the documents.

  read_frd()      CalculiX .frd (ASCII): nodes, elements, result blocks
  frd_to_vtk()    one legacy .vtk file per result set, for ParaView
  read_f06()      MYSTRAN .F06: displacements and eigenvalues
  prepare_view()  what to open in ParaView (or another viewer) after a run

Pure Python, so both the app (system Python) and the document builder (the
reports environment) can use it.
"""

import glob
import math
import os
import re
import subprocess

from solvers import find_command, job_name, results_dir

# frd element type -> (VTK cell type, node order in VTK terms)
FRD_CELLS = {
    1: (12, None),                                                  # hex8
    2: (13, None),                                                  # penta6
    3: (10, None),                                                  # tet4
    4: (25, list(range(12)) + [16, 17, 18, 19, 12, 13, 14, 15]),   # hex20
    5: (26, list(range(9)) + [12, 13, 14, 9, 10, 11]),             # penta15
    6: (24, None),                                                  # tet10
    7: (5, None), 8: (22, None),                                    # tri3, tri6
    9: (9, None), 10: (23, None),                                   # quad4, quad8
    11: (3, None), 12: (21, None),                                  # beam2, beam3
}
FRD_NODE_COUNT = {1: 8, 2: 6, 3: 4, 4: 20, 5: 15, 6: 10, 7: 3, 8: 6, 9: 4, 10: 8, 11: 2, 12: 3}
CONVERT_TIMEOUT = 600             # seconds for one anim2vtk conversion


class ResultSet:
    """One block of results (DISP, STRESS ...) at one time, load factor or frequency."""

    def __init__(self, name, value, index, analysis=""):
        self.name = name
        self.value = value            # step time, or the frequency of a mode
        self.index = index            # number of the output time (1, 2, ...)
        self.analysis = analysis      # "MODAL" for mode shapes, "" otherwise
        self.components = []
        self.data = {}                # node id -> [values]


def read_frd(path):
    """(nodes {id: (x, y, z)}, elements [(type, [node ids])], [ResultSet]) of an ASCII .frd file."""
    nodes, elements, sets = {}, [], []
    block, current, values = None, None, None
    index, names = 0, set()
    with open(path, errors="replace") as f:
        for line in f:
            key = line[:6]
            if key == "    2C":
                block = "nodes"
            elif key == "    3C":
                block = "elements"
            elif key == "  100C":
                # a new output time starts when a result name comes again (DISP, STRESS ...)
                pending = (float(line[12:24]), line[63:73].strip())
                current, block = None, "result-head"
            elif line.startswith(" -4") and block == "result-head":
                name = line[5:13].strip()
                if name in names or not sets:
                    index, names = index + 1, set()
                names.add(name)
                current = ResultSet(name, pending[0], index, pending[1])
                sets.append(current)
                block = "result"
            elif line.startswith(" -5") and block == "result":
                # component lines; "ALL" (the vector length) is not stored by ccx
                if line[5:13].strip() != "ALL":
                    current.components.append(line[5:13].strip())
            elif line.startswith(" -3"):
                block = None
            elif line.startswith(" -1"):
                if block == "nodes":
                    nodes[int(line[3:13])] = tuple(float(line[c:c + 12]) for c in (13, 25, 37))
                elif block == "elements":
                    elem_type = int(line[13:18])
                    values = []
                    elements.append((elem_type, values))
                elif block == "result":
                    values = [float(line[c:c + 12]) for c in range(13, len(line.rstrip()), 12)]
                    current.data[int(line[3:13])] = values
            elif line.startswith(" -2"):
                if block == "elements":
                    values.extend(int(line[c:c + 10]) for c in range(3, len(line.rstrip()), 10))
                elif block == "result":
                    values.extend(float(line[c:c + 12]) for c in range(13, len(line.rstrip()), 12))
    return nodes, elements, sets


def von_mises(s):
    sxx, syy, szz, sxy, syz, szx = s[:6]
    return math.sqrt(0.5 * ((sxx - syy) ** 2 + (syy - szz) ** 2 + (szz - sxx) ** 2)
                     + 3.0 * (sxy ** 2 + syz ** 2 + szx ** 2))


def frd_summary(sets):
    """Per output time: max displacement and max von Mises stress (with node ids)."""
    rows = {}
    for rs in sets:
        row = rows.setdefault(rs.index, {"index": rs.index, "value": rs.value, "modal": rs.analysis == "MODAL"})
        if rs.name == "DISP" and rs.data:
            node, mag = max(((n, math.sqrt(sum(v * v for v in vals[:3]))) for n, vals in rs.data.items()),
                            key=lambda x: x[1])
            row["max_disp"], row["max_disp_node"] = mag, node
        elif rs.name == "STRESS" and rs.data:
            node, mag = max(((n, von_mises(vals)) for n, vals in rs.data.items()), key=lambda x: x[1])
            row["max_mises"], row["max_mises_node"] = mag, node
    return [rows[k] for k in sorted(rows)]


def frd_to_vtk(frd_path, out_dir):
    """Write <job>_001.vtk, <job>_002.vtk ... (one per output time). Returns the file list."""
    nodes, elements, sets = read_frd(frd_path)
    ids = sorted(nodes)
    where = {n: i for i, n in enumerate(ids)}
    cells = []
    for elem_type, conn in elements:
        if elem_type not in FRD_CELLS:
            continue
        vtk_type, order = FRD_CELLS[elem_type]
        conn = conn[:FRD_NODE_COUNT[elem_type]]
        if order:
            conn = [conn[i] for i in order]
        if all(n in where for n in conn):
            cells.append((vtk_type, [where[n] for n in conn]))
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(frd_path))[0]
    by_index = {}
    for rs in sets:
        by_index.setdefault(rs.index, []).append(rs)
    written = []
    for index in sorted(by_index) or [1]:
        path = os.path.join(out_dir, "%s_%03d.vtk" % (base, index))
        with open(path, "w") as f:
            f.write("# vtk DataFile Version 3.0\n%s\nASCII\nDATASET UNSTRUCTURED_GRID\n" % base)
            f.write("POINTS %d float\n" % len(ids))
            f.writelines("%g %g %g\n" % nodes[n] for n in ids)
            f.write("CELLS %d %d\n" % (len(cells), sum(len(c) + 1 for _, c in cells)))
            f.writelines("%d %s\n" % (len(c), " ".join(map(str, c))) for _, c in cells)
            f.write("CELL_TYPES %d\n" % len(cells))
            f.writelines("%d\n" % t for t, _ in cells)
            arrays = []
            for rs in by_index.get(index, []):
                width = len(rs.components) or len(next(iter(rs.data.values()), []))
                if width:
                    arrays.append((rs.name, width, [(rs.data.get(n) or [0.0] * width)[:width] for n in ids]))
                if rs.name == "STRESS" and width >= 6:
                    arrays.append(("MISES", 1, [[von_mises(rs.data[n])] if n in rs.data else [0.0] for n in ids]))
            if arrays:
                f.write("POINT_DATA %d\nFIELD FieldData %d\n" % (len(ids), len(arrays)))
                for name, width, rows in arrays:
                    f.write("%s %d %d float\n" % (re.sub(r"\W", "_", name), width, len(ids)))
                    f.writelines(" ".join("%g" % v for v in row) + "\n" for row in rows)
        written.append(path)
    return written


def read_f06(path):
    """{"displacements": [(grid, [T1..R3])], "eigen": [(mode, eigenvalue, cycles)]} from a MYSTRAN .F06."""
    out = {"displacements": [], "eigen": []}
    mode = None
    with open(path, errors="replace") as f:
        for line in f:
            if "D I S P L A C E M E N T S" in line:
                mode = "disp"
                continue
            if "R E A L   E I G E N V A L U E S" in line:
                mode = "eigen"
                continue
            if re.search(r"[A-Z] [A-Z] [A-Z] [A-Z]", line):     # any other table title
                mode = None
            parts = line.split()
            if mode == "disp" and len(parts) == 8 and parts[0].isdigit():
                out["displacements"].append((int(parts[0]), [float(p) for p in parts[2:]]))
            elif mode == "eigen" and len(parts) == 7 and parts[0].isdigit():
                out["eigen"].append((int(parts[0]), float(parts[2]), float(parts[4])))
    return out


# --------------------------------------------------------------------------- viewing
def prepare_view(solver_id, model, install_dir):
    """(program path or None, [arguments], note) to show the results of a finished run.

    Converts results to VTK where ParaView cannot read them directly. Called in
    a worker thread by the Run page, so it may take a while.
    """
    paraview = find_command(("paraview",), install_dir)
    folder = os.path.dirname(model.rstrip(os.sep))
    out = os.path.join(results_dir(model), "vtk")
    if solver_id == "openfoam":
        foam = os.path.join(model, "case.foam")
        open(foam, "a").close()
        return paraview, [foam], "OpenFOAM case opened through case.foam"
    if solver_id == "ccx":
        frd = os.path.splitext(model)[0] + ".frd"
        if not os.path.isfile(frd):
            return None, [], "No .frd file: the run wrote no results (check *NODE FILE / *EL FILE)."
        files = frd_to_vtk(frd, out)
        return paraview, [series_arg(files)], "%d result set(s) converted from %s" % (len(files), os.path.basename(frd))
    if solver_id == "opencourant":
        files = anim_to_vtk(model, install_dir, out)
        if not files:
            return None, [], "No animation files found (A001 ...): add /ANIM output to the engine deck."
        return paraview, [series_arg(files)], "%d animation file(s) converted" % len(files)
    f06 = os.path.join(folder, job_name(model) + ".F06")
    return "xdg-open", [f06], "MYSTRAN results are in the .F06 listing"


def series_arg(files):
    """ParaView opens name_001.vtk, name_002.vtk ... as one time series with --data=name_..vtk"""
    if len(files) == 1:
        return files[0]
    return "--data=" + re.sub(r"\d+\.vtk$", "..vtk", files[0])


def anim_to_vtk(model, install_dir, out_dir):
    """Convert OpenCourant animation files A001, A002 ... with oc_anim2vtk."""
    tool = find_command(("oc_anim2vtk", "or_anim_to_vtk", "or_anim2vtk"), install_dir)
    root = os.path.join(os.path.dirname(model), job_name(model))
    anims = sorted(glob.glob(glob.escape(root) + "A[0-9][0-9][0-9]"))
    if not tool or not anims:
        return []
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for anim in anims:
        path = os.path.join(out_dir, "%s_%s.vtk" % (job_name(model), anim[-3:]))
        if not (os.path.isfile(path) and os.path.getmtime(path) >= os.path.getmtime(anim)):
            with open(path, "w") as f:
                subprocess.run([tool, os.path.basename(anim)], cwd=os.path.dirname(anim), stdout=f,
                               stderr=subprocess.DEVNULL, timeout=CONVERT_TIMEOUT, check=True)
        written.append(path)
    return written
