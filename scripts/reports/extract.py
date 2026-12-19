"""Take the results of one run apart into pieces the documents can use.

extract(run) returns an Extract with, for every solver in the same shape:

  key       [(label, number)]  the few values that matter, compared across variants
  tables    [Table]            result tables for the single-run documents
  curves    {id: Curves}       line plots; each curve can be overlaid with other variants
  bars      {id: Bars}         bar charts (frequencies per mode)
  pictures  [Picture]          ParaView views of the model (rendered later by pictures.py)
  csv       [(file name, header, rows)]
  notes     what is missing and why

Nothing is drawn or written here except the VTK and CSV conversions the
solver needs (OpenCourant time history, CalculiX .frd to VTK).
"""

import csv
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "runner"))
from results import anim_to_vtk, frd_summary, frd_to_vtk, read_f06, read_frd   # noqa: E402
from solvers import find_command, job_name                                     # noqa: E402

TH2CSV_TIMEOUT = 300
OC_ENERGIES = ("INTERNAL ENERGY", "KINETIC ENERGY", "CONTACT ENERGY", "HOURGLASS ENERGY", "EXTERNAL WORK")
HOURGLASS_LIMIT = 0.10           # hourglass energy above 10 % of internal energy is a common warning sign
MODE_PICTURES = 4
RIGID_SHARE = 1e-3               # modes below this share of the highest frequency count as rigid-body modes
KEY_MODES = 10


class Table:
    def __init__(self, heading, header, rows, text=None):
        self.heading, self.header, self.rows, self.text = heading, header, rows, text


class Curves:
    def __init__(self, title, xlabel, ylabel, series, log=False, caption=""):
        self.title, self.xlabel, self.ylabel = title, xlabel, ylabel
        self.series = series          # {name: [(x, y)]}
        self.log, self.caption = log, caption


class Bars:
    def __init__(self, title, ylabel, items, caption=""):
        self.title, self.ylabel, self.items, self.caption = title, ylabel, items, caption


class Picture:
    """One ParaView view. slot names the view, so variants of a comparison line up."""

    def __init__(self, slot, heading, spec, caption):
        self.slot, self.heading, self.spec = slot, heading, spec
        self.caption = caption        # may contain {shape}: filled in with the deformation scale


class Extract:
    def __init__(self, run):
        self.run = run
        self.key, self.tables, self.pictures, self.csv, self.notes = [], [], [], [], []
        self.curves, self.bars = {}, {}


def warn_rigid_modes(run, frequencies, eigenvalues=()):
    """Modes at about 0 Hz mean part of the model can move freely (a missing support or an
    unconnected part). Their shapes are meaningless and the real modes are shifted up the list."""
    top = max(frequencies or [0])
    rigid = sum(1 for i, f in enumerate(frequencies)
                if f <= RIGID_SHARE * top or (i < len(eigenvalues) and eigenvalues[i] < 0))
    if rigid:
        warning = ("%d mode(s) at about 0 Hz: part of the model is free to move as a rigid body (a missing "
                   "support, or a part not connected to the rest). Check the constraints and connections." % rigid)
        if warning not in run["warnings"]:
            run["warnings"].append(warning)


def extract(run, install_dir):
    data = Extract(run)
    {"opencourant": opencourant, "ccx": calculix, "mystran": mystran,
     "openfoam": openfoam}[run["solver_id"]](data, run, install_dir)
    monitor = {name: points for name, points in run["series"].items() if points}
    for name, points in monitor.items():
        data.csv.append(("monitor_%s.csv" % name.replace(" ", "_"), ["x", name], points))
    return data


# --------------------------------------------------------------------------- OpenCourant
def opencourant(data, run, install_dir):
    model = run["model"]
    th = os.path.join(os.path.dirname(model), job_name(model)) + "T01"
    th2csv = find_command(("oc_th2csv", "or_th_to_csv", "or_th2csv"), install_dir)
    rows = []
    if os.path.isfile(th) and th2csv:
        try:
            subprocess.run([th2csv, os.path.basename(th)], cwd=os.path.dirname(th), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=TH2CSV_TIMEOUT, check=True)
            with open(th + ".csv", newline="") as f:
                rows = list(csv.reader(f))
        except (OSError, subprocess.SubprocessError, csv.Error) as err:
            data.notes.append("Time history not converted: %s" % err)
    else:
        data.notes.append("No time history (T01) or no oc_th2csv: the energy plot is left out.")

    if len(rows) > 1:
        header = [h.strip() for h in rows[0]]
        values = [[float(v) for v in r] for r in rows[1:] if r]
        data.csv.append(("time_history.csv", header, values))
        col = {name: header.index(name) for name in ("time",) + OC_ENERGIES if name in header}
        names = [n for n in OC_ENERGIES if n in col]
        data.curves["energies"] = Curves(
            "Energy balance", "Time (s)", "Energy (model units)",
            {n.title(): [(r[col["time"]], r[col[n]]) for r in values] for n in names},
            caption="Global energies from the time history file %s." % os.path.basename(th))
        last = values[-1]
        data.tables.append(Table("Energies", ["Energy", "At the end", "Largest"],
                                 [[n.title(), last[col[n]], max(r[col[n]] for r in values)] for n in names]))
        for n in ("INTERNAL ENERGY", "KINETIC ENERGY", "HOURGLASS ENERGY"):
            if n in col:
                data.key.append((n.capitalize() + " at the end", last[col[n]]))
        if "HOURGLASS ENERGY" in col and "INTERNAL ENERGY" in col and last[col["INTERNAL ENERGY"]] > 0:
            ratio = last[col["HOURGLASS ENERGY"]] / last[col["INTERNAL ENERGY"]]
            data.key.append(("Hourglass / internal energy (%)", ratio * 100))
            if ratio > HOURGLASS_LIMIT:
                warning = ("Hourglass energy is %.0f %% of the internal energy (more than %.0f %%): use fully "
                           "integrated elements or more hourglass control." % (ratio * 100, HOURGLASS_LIMIT * 100))
                if warning not in run["warnings"]:
                    run["warnings"].append(warning)

    error = run["series"].get("energy error")
    if error:
        data.curves["energy_error"] = Curves(
            "Energy error and added mass", "Time (s)", "%",
            {k.capitalize() + " (%)": v for k, v in run["series"].items()},
            caption="ERR and DM/M from the engine output, as watched during the run.")
        data.key.append(("Energy error at the end (%)", error[-1][1]))
        data.key.append(("Largest added mass (%)", max(p[1] for p in run["series"].get("mass added", [(0, 0)]))))

    vtk = anim_to_vtk(model, install_dir, os.path.join(run["results_dir"], "vtk"))
    color = [["CELLS", "2DELEM_Plastic_Strain"], ["CELLS", "3DELEM_Plastic_Strain"],
             ["CELLS", "1DELEM_Plastic_Strain"], ["POINTS", "Displacement"]]
    for when in ("first", "middle", "last") if vtk else ():
        label = {"first": "start", "middle": "middle", "last": "end"}[when]
        data.pictures.append(Picture(
            "frame_" + when, "Deformation: %s of the run" % label,
            {"files": vtk, "reader": "vtk", "time": when, "color": color, "warp": None, "label": "Plastic strain"},
            "Plastic strain (displacement where there is none), animation frame at the %s of the run, real scale."
            % label))


# --------------------------------------------------------------------------- CalculiX
def calculix(data, run, install_dir):
    frd = os.path.splitext(run["model"])[0] + ".frd"
    if not os.path.isfile(frd):
        data.notes.append("No .frd results file: add *NODE FILE / *EL FILE output to the deck.")
        return
    nodes, elements, sets = read_frd(frd)
    rows = frd_summary(sets)
    data.tables.append(Table("Model size", ["Item", "Count"], [["Nodes", len(nodes)], ["Elements", len(elements)]]))
    modal = any(r["modal"] for r in rows)
    if modal:
        table = [[r["index"], r["value"]] for r in rows]
        data.tables.append(Table("Natural frequencies", ["Mode", "Frequency (Hz)"], table,
                                 "Frequencies in cycles per time unit of the model (Hz when the model is in seconds)."))
        data.csv.append(("frequencies.csv", ["Mode", "Frequency (Hz)"], table))
        data.bars["frequencies"] = Bars("Frequencies by mode", "Frequency (Hz)",
                                        [("Mode %d" % r["index"], r["value"]) for r in rows],
                                        "Natural frequency of each mode.")
        data.key += [("Mode %d frequency (Hz)" % r["index"], r["value"]) for r in rows[:KEY_MODES]]
        warn_rigid_modes(run, [r["value"] for r in rows])
    else:
        header = ["Output", "Step time", "Max displacement", "at node", "Max von Mises", "at node"]
        table = [[r["index"], r["value"], r.get("max_disp", ""), r.get("max_disp_node", ""),
                  r.get("max_mises", ""), r.get("max_mises_node", "")] for r in rows]
        data.tables.append(Table("Largest values", header, table))
        data.csv.append(("results_summary.csv", header, table))
        if rows and "max_disp" in rows[-1]:
            data.key.append(("Max displacement", rows[-1]["max_disp"]))
        if rows and "max_mises" in rows[-1]:
            data.key.append(("Max von Mises stress", rows[-1]["max_mises"]))
        if len(rows) > 1 and all("max_disp" in r for r in rows):
            data.curves["max_displacement"] = Curves(
                "Displacement over the step", "Step time", "Displacement (model units)",
                {"Max displacement": [(r["value"], r["max_disp"]) for r in rows]},
                caption="Largest displacement at each output time.")
    disp = [rs for rs in sets if rs.name == "DISP"]
    if disp:
        last = disp[-1]
        data.csv.append(("displacements_last_output.csv", ["node"] + last.components,
                         [[n] + v[:len(last.components)] for n, v in sorted(last.data.items())]))
    if run["series"].get("force residual"):
        data.curves["residuals"] = Curves("Convergence", "Iteration", "%",
                                          {"Force residual (%)": run["series"]["force residual"]}, log=True,
                                          caption="Residual force per Newton iteration (from the .cvg file).")

    vtk = frd_to_vtk(frd, os.path.join(run["results_dir"], "vtk"))
    if modal:
        for i, r in enumerate(rows[:MODE_PICTURES]):
            data.pictures.append(Picture(
                "mode_%d" % (i + 1), "Mode %d: %.4g Hz" % (i + 1, r["value"]),
                {"files": vtk, "reader": "vtk", "time": i, "color": [["POINTS", "DISP"]], "warp": "DISP",
                 "warp_scale": "fit", "label": "Mode %d displacement" % (i + 1)},
                "Mode shape ({shape}; mode shapes have no absolute size)."))
    else:
        for slot, label, color in (("von_mises", "von Mises stress", [["POINTS", "MISES"], ["POINTS", "DISP"]]),
                                   ("displacement", "Displacement", [["POINTS", "DISP"]])):
            data.pictures.append(Picture(
                slot, label, {"files": vtk, "reader": "vtk", "time": "last", "color": color, "warp": "DISP",
                              "warp_scale": "auto", "label": label},
                label + " at the last output, {shape}."))


# --------------------------------------------------------------------------- MYSTRAN
def mystran(data, run, install_dir):
    f06 = os.path.join(os.path.dirname(run["model"]), job_name(run["model"]) + ".F06")
    if not os.path.isfile(f06):
        data.notes.append("No .F06 file found next to the model.")
        return
    f = read_f06(f06)
    if f["eigen"]:
        header = ["Mode", "Eigenvalue", "Frequency (Hz)"]
        data.tables.append(Table("Natural frequencies", header, f["eigen"],
                                 "From the real eigenvalue table of %s." % os.path.basename(f06)))
        data.csv.append(("frequencies.csv", header, f["eigen"]))
        data.bars["frequencies"] = Bars("Frequencies by mode", "Frequency (Hz)",
                                        [("Mode %d" % m, c) for m, _, c in f["eigen"]],
                                        "Natural frequency of each extracted mode.")
        data.key += [("Mode %d frequency (Hz)" % m, c) for m, _, c in f["eigen"][:KEY_MODES]]
        warn_rigid_modes(run, [c for _, _, c in f["eigen"]], [e for _, e, _ in f["eigen"]])
    if f["displacements"]:
        header = ["Grid", "T1", "T2", "T3", "R1", "R2", "R3"]
        rows = sorted(([g] + v for g, v in f["displacements"]),
                      key=lambda r: -math.sqrt(sum(x * x for x in r[1:4])))
        data.tables.append(Table("Largest displacements", header, rows,
                                 "Grids sorted by translation magnitude (all subcases)."))
        data.csv.append(("displacements.csv", header, rows))
        if not f["eigen"]:
            data.key.append(("Max translation", math.sqrt(sum(x * x for x in rows[0][1:4]))))
    data.notes.append("MYSTRAN writes no files ParaView can open, so there are no pictures of the model. "
                      "The full results are in %s." % os.path.basename(f06))


# --------------------------------------------------------------------------- OpenFOAM
def openfoam(data, run, install_dir):
    series = {k: v for k, v in run["series"].items() if v}
    if series:
        data.curves["residuals"] = Curves("Convergence", "Time / iteration", "Initial residual", series, log=True,
                                          caption="Initial residual of each solved field, as watched during the run.")
        data.tables.append(Table("Residuals", ["Field", "Last residual", "Lowest"],
                                 [[n, p[-1][1], min(x[1] for x in p)] for n, p in sorted(series.items())]))
        data.key += [("Last residual of %s" % n, p[-1][1]) for n, p in sorted(series.items())]
    times = sorted((d for d in os.listdir(run["model"]) if _is_number(d) and float(d) > 0), key=float)
    if not times:
        data.notes.append("No time folders were written, so there are no flow pictures.")
        return
    foam = os.path.join(run["model"], "case.foam")
    open(foam, "a").close()
    for field, label in (("U", "Velocity"), ("p", "Pressure")):
        data.pictures.append(Picture(
            "field_" + field, label, {"files": [foam], "reader": "foam", "time": "last",
                                      "color": [["CELLS", field], ["POINTS", field]], "warp": None, "label": label},
            "%s at the last written time." % label))


def _is_number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False
