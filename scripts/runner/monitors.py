"""Read a solver's output while it runs and turn it into progress and warnings.

One Monitor per solver. The Run page feeds every output line to feed() and
calls poll() twice a second (CalculiX writes its progress to files, not to the
screen). A monitor then offers:

  fraction   0..1, or None when the solver gives no way to tell
  remaining  seconds left as the solver estimates it, or None
  phase      one short line: what the solver is doing now
  fields     [(label, value)] shown as a small table
  warnings   texts shown in the warning list (each one once)
  series     {name: [(x, y)]} for the live plot; plot_title, plot_log say how
  views      the graphs this solver offers, {title: (series, log scale)}, the main one first

The formats were taken from real runs of OpenCourant 2026, CalculiX 2.23,
MYSTRAN 19 and the OpenFOAM solver log layout (tests/test_runner.py).
"""

import os
import re

from solvers import job_name, read_foam_entry

NUM = r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?"
REAL = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"      # also "7186." as the engine listing writes it
MAX_POINTS = 4000                 # per series; older points are thinned out

# warning limits
OC_ENERGY_ERROR = 5.0             # |ERR| in percent
OC_ENERGY_JUMP = 2.0              # change of ERR (percent points) within OC_JUMP_CYCLES samples
OC_JUMP_CYCLES = 10
OC_MASS_ADDED = 0.05              # DM/M: 5 % added mass
CCX_CUTBACKS = 5                  # increments with more than one attempt
FOAM_DIVERGE_FACTOR = 10.0        # initial residual this many times above its lowest value
FOAM_SETTLE_STEPS = 20            # residuals are ignored this long after the start


class Monitor:
    plot_title = ""
    plot_log = False

    def __init__(self, model, threads):
        self.model = model
        self.threads = threads
        self.fraction = None
        self.remaining = None
        self.phase = "starting"
        self.values = {}              # label -> value text
        self.order = []               # labels in display order
        self.warnings = []
        self.series = {}
        self.finished_ok = False      # the solver reported a normal end

    @property
    def fields(self):
        return [(label, self.values[label]) for label in self.order if label in self.values]

    def set(self, label, value):
        if label not in self.order:
            self.order.append(label)
        self.values[label] = value

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)

    @property
    def views(self):
        return {self.plot_title: (self.series, self.plot_log)}

    def add_point(self, name, x, y, series=None):
        points = (self.series if series is None else series).setdefault(name, [])
        points.append((x, y))
        if len(points) > MAX_POINTS:
            del points[1::2]          # keep the shape, halve the count

    def feed(self, line):
        pass

    def poll(self):
        pass


# --------------------------------------------------------------------------- OpenCourant
class OpenCourantMonitor(Monitor):
    plot_title = "Energy error and added mass (%) over simulated time"
    CYCLE = re.compile(r"NC=\s*(\d+)\s+T=\s*(%s)\s+DT=\s*(%s)\s+ERR=\s*(%s)%%\s+DM/M=\s*(%s)" % ((NUM,) * 4))
    ELAPSED = re.compile(r"ELAPSED TIME=\s*(%s)\s*s\s+REMAINING TIME=\s*(%s)\s*s" % (NUM, NUM))

    ENERGY_TITLE = "Energies over simulated time (model units)"
    # a row of the engine listing <name>_0001.out: cycle, time, time step, element type and id, error %,
    # internal, kinetic (translation), kinetic (rotation), external work, ...
    ENERGY_ROW = re.compile(r"^\s*(\d+)\s+(%s)\s+%s\s+[A-Z][A-Z0-9_]*\s+\d+\s+%s%%\s+(%s)\s+(%s)\s+(%s)\s+(%s)"
                            % ((REAL,) * 7), re.M)

    def __init__(self, model, threads):
        Monitor.__init__(self, model, threads)
        self.end_time = None
        self.errors = []
        self.energies = {}
        self.listing_at = 0           # bytes of the engine listing read so far
        self.set("Threads", str(threads))

    @property
    def views(self):
        views = {self.plot_title: (self.series, False)}
        if self.energies:
            views[self.ENERGY_TITLE] = (self.energies, False)
        return views

    def poll(self):
        """Energies from the engine listing, which the engine extends while it runs."""
        path = os.path.join(os.path.dirname(self.model), job_name(self.model) + "_0001.out")
        try:
            with open(path, errors="replace") as f:
                f.seek(self.listing_at)
                text = f.read()
        except OSError:
            return
        end = text.rfind("\n") + 1               # a half-written last line is read next time
        self.listing_at += len(text[:end].encode("utf-8", "replace"))
        for row in self.ENERGY_ROW.finditer(text[:end]):
            _cycle, t, internal, kinetic, rotation, external = row.groups()
            t = float(t)
            self.add_point("internal", t, float(internal), self.energies)
            self.add_point("kinetic", t, float(kinetic) + float(rotation), self.energies)
            self.add_point("total", t, float(internal) + float(kinetic) + float(rotation), self.energies)
            if float(external):
                self.add_point("external work", t, float(external), self.energies)

    def feed(self, line):
        if "OpenRadioss Starter" in line or "OpenCourant Starter" in line:
            self.phase = "starter: reading and checking the model"
        elif "OpenRadioss Engine" in line or "OpenCourant Engine" in line:
            self.phase = "engine: time integration"
        match = self.CYCLE.search(line)
        if match:
            nc, t, dt, err, dm = match.groups()
            t, err, dm = float(t), float(err), float(dm)
            if self.end_time is None:
                self.end_time = self.read_end_time()
            if self.end_time:
                self.fraction = min(t / self.end_time, 1.0)
                self.set("Simulated time", "%.4g of %.4g s" % (t, self.end_time))
            else:
                self.set("Simulated time", "%.4g s" % t)
            self.set("Time step", "%.3e s" % float(dt))
            self.set("Energy error", "%.1f %%" % err)
            self.set("Mass added", "%.3f %%" % (dm * 100))
            self.set("Cycle", nc)
            self.add_point("energy error", t, err)
            self.add_point("mass added", t, dm * 100)
            self.check(t, err, dm)
            return
        match = self.ELAPSED.search(line)
        if match:
            self.remaining = float(match.group(2))
        elif re.search(r"^\s*([1-9]\d*) ERROR\(S\)", line):
            self.warn("The starter found errors in the model; see the listing file %s_0000.out."
                      % job_name(self.model))
        elif "NORMAL TERMINATION" in line:
            self.finished_ok = True
            self.fraction = 1.0
        elif "USER BREAK" in line:
            self.phase = "stopped on request, restart file written"
        elif "ANIMATION FILE:" in line:
            self.set("Animation files", line.split(":")[1].split()[0][-3:].lstrip("0") or "0")

    def check(self, t, err, dm):
        if abs(err) >= OC_ENERGY_ERROR:
            self.warn("Energy error reached %.1f %% (limit %.0f %%): check contacts, "
                      "hourglass control and the time step." % (err, OC_ENERGY_ERROR))
        points = self.series["energy error"]
        if len(points) > OC_JUMP_CYCLES:
            jump = abs(err - points[-1 - OC_JUMP_CYCLES][1])
            if jump >= OC_ENERGY_JUMP:
                self.warn("Energy error is growing fast (%.1f points in the last %d outputs, at t = %.4g s)."
                          % (jump, OC_JUMP_CYCLES, t))
        if dm >= OC_MASS_ADDED:
            self.warn("Mass scaling has added %.1f %% mass: results of fast events get less reliable."
                      % (dm * 100))

    def read_end_time(self):
        """End time from the engine deck: the line after /RUN/<root>/1/."""
        path = os.path.join(os.path.dirname(self.model), job_name(self.model) + "_0001.rad")
        try:
            with open(path, errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return None
        for i, line in enumerate(lines[:-1]):
            if line.upper().startswith("/RUN/"):
                try:
                    return float(lines[i + 1].split()[0])
                except (ValueError, IndexError):
                    return None
        return None


# --------------------------------------------------------------------------- CalculiX
class CalculixMonitor(Monitor):
    plot_title = "Residual force (%) per iteration"
    plot_log = True
    PROCEDURES = ("STATIC", "DYNAMIC", "HEAT TRANSFER", "COUPLED TEMPERATURE-DISPLACEMENT",
                  "VISCO", "FREQUENCY", "BUCKLE", "STEADY STATE DYNAMICS", "MODAL DYNAMIC", "GREEN")

    def __init__(self, model, threads):
        Monitor.__init__(self, model, threads)
        self.steps = read_ccx_steps(model)
        self.step = 0
        self.sta_rows = []
        self.cvg_count = 0
        self.cutbacks = set()
        self.base = os.path.splitext(model)[0]
        self.set("Step", "- of %d" % len(self.steps))
        self.set("Threads", str(threads))

    def feed(self, line):
        match = re.match(r"\s*STEP\s+(\d+)\s*$", line)
        if match:
            self.step = int(match.group(1))
            kind = self.steps[self.step - 1][0] if self.step <= len(self.steps) else ""
            self.phase = "step %d: %s" % (self.step, kind.lower() or "running")
            self.set("Step", "%d of %d" % (self.step, len(self.steps)))
            self.update_fraction(0.0)
        elif "*ERROR" in line:
            self.warn("CalculiX error: " + line.strip().replace("*ERROR", "").strip(" :"))
        elif "Job finished" in line:
            self.finished_ok = True
            self.fraction = 1.0
            self.phase = "finished"
        elif "divergence" in line.lower():
            self.warn("CalculiX reports divergence; it will cut the increment back and try again.")
        elif "Factoring the system" in line:
            self.phase = "step %d: solving the equations" % max(self.step, 1)

    def poll(self):
        rows = read_table(self.base + ".sta", 7)
        if rows and len(rows) != len(self.sta_rows):
            self.sta_rows = rows
            step, inc, att, itrs, tot, step_time, inc_time = rows[-1]
            self.step = max(self.step, int(step))
            period = self.steps[int(step) - 1][1] if int(step) <= len(self.steps) else 1.0
            self.set("Step", "%d of %d" % (int(step), len(self.steps)))
            self.set("Increment", "%d (attempt %d, %d iterations)" % (inc, att, itrs))
            self.set("Step time", "%.4g of %.4g" % (step_time, period))
            self.set("Increment size", "%.3g" % inc_time)
            self.update_fraction(step_time / period if period else 0.0)
            for row in rows:
                if row[2] > 1:
                    self.cutbacks.add((row[0], row[1]))
            if len(self.cutbacks) >= CCX_CUTBACKS:
                self.warn("%d increments needed more than one attempt: the model converges badly "
                          "(contact, plasticity or a too large initial increment)." % len(self.cutbacks))
        cvg = read_table(self.base + ".cvg", 9)
        for row in cvg[self.cvg_count:]:
            self.cvg_count += 1
            if row[5] > 0:
                self.add_point("force residual", self.cvg_count, row[5])

    def update_fraction(self, in_step):
        if self.steps:
            done = max(self.step - 1, 0)
            self.fraction = min((done + min(in_step, 1.0)) / len(self.steps), 1.0)


def read_ccx_steps(path):
    """[(procedure, step period)] for each *STEP in a CalculiX deck (period 1.0 if not given)."""
    steps = []
    try:
        with open(path, errors="replace") as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith("**")]
    except OSError:
        return steps
    for i, line in enumerate(lines):
        upper = line.upper()
        if upper.startswith("*STEP"):
            steps.append(["", 1.0])
        elif steps and not steps[-1][0] and upper.startswith("*"):
            name = upper[1:].split(",")[0].strip()
            if name in CalculixMonitor.PROCEDURES:
                steps[-1][0] = name
                data = lines[i + 1] if i + 1 < len(lines) else ""
                parts = [p.strip() for p in data.split(",")]
                if not data.startswith("*") and len(parts) > 1 and name not in ("FREQUENCY", "BUCKLE"):
                    try:
                        steps[-1][1] = float(parts[1]) or 1.0
                    except ValueError:
                        pass
    return [tuple(s) for s in steps]


def read_table(path, columns):
    """Number rows of a CalculiX .sta or .cvg file (header lines skipped)."""
    rows = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) == columns:
                    try:
                        rows.append([int(p) if p.lstrip("-").isdigit() else float(p) for p in parts])
                    except ValueError:
                        pass
    except OSError:
        pass
    return rows


# --------------------------------------------------------------------------- MYSTRAN
class MystranMonitor(Monitor):
    LINKS = {0: "reading the model", 1: "building matrices", 2: "reducing the matrices",
             3: "solving (statics)", 4: "eigenvalues (modes)", 5: "recovering displacements",
             6: "buckling", 9: "writing results"}

    def __init__(self, model, threads):
        Monitor.__init__(self, model, threads)
        self.set("Threads", "1 (MYSTRAN runs on one core)")

    def feed(self, line):
        match = re.search(r">> LINK\s+(\d+) BEGIN", line)
        if match:
            link = int(match.group(1))
            self.phase = "link %d: %s" % (link, self.LINKS.get(link, "running"))
            self.set("Link", "%d (%s)" % (link, self.LINKS.get(link, "")))
            return
        match = re.match(r"\s*\d+/(\S.*?)\s{2,}", line)
        if match:
            self.set("Current task", match.group(1).strip().lower())
        if "FATAL" in line:
            self.warn("MYSTRAN fatal error: %s (details in %s.F06 and .ERR)"
                      % (line.strip(), job_name(self.model)))
        match = re.search(r"Check ERR output file for\s+(\d+) warning", line)
        if match:
            self.warn("MYSTRAN wrote %s warning(s) to %s.ERR." % (match.group(1), job_name(self.model)))
        if "terminated normally" in line:
            self.finished_ok = True
            self.fraction = 1.0
            self.phase = "finished"


# --------------------------------------------------------------------------- OpenFOAM
class OpenFoamMonitor(Monitor):
    plot_title = "Initial residuals"
    plot_log = True
    TIME = re.compile(r"^Time = (%s)s?\s*$" % NUM)
    RESIDUAL = re.compile(r"Solving for (\w+), Initial residual = (%s)" % NUM)
    EXEC = re.compile(r"ExecutionTime = (%s) s" % NUM)

    def __init__(self, model, threads):
        Monitor.__init__(self, model, threads)
        control = os.path.join(model, "system", "controlDict")
        self.start = to_float(read_foam_entry(control, "startTime"), 0.0)
        self.end = to_float(read_foam_entry(control, "endTime"), None)
        self.time = None
        self.steps = 0
        self.lowest = {}
        self.set("Threads", "1 (serial run)")
        try:
            with open(os.path.join(model, "system", "fvSolution"), errors="replace") as f:
                if "residualControl" in f.read():
                    self.set("Stops early", "when the residuals reach the targets in fvSolution")
        except OSError:
            pass

    def feed(self, line):
        match = self.TIME.match(line.strip())
        if match:
            self.time = float(match.group(1))
            self.steps += 1
            self.phase = "iterating"
            if self.end and self.end > self.start:
                self.fraction = min((self.time - self.start) / (self.end - self.start), 1.0)
                self.set("Time", "%.6g of %.6g" % (self.time, self.end))
            else:
                self.set("Time", "%.6g" % self.time)
            return
        match = self.RESIDUAL.search(line)
        if match and self.time is not None:
            field, value = match.group(1), float(match.group(2))
            field = "U" if field in ("Ux", "Uy", "Uz") else field
            points = self.series.get(field)
            if points and points[-1][0] == self.time:
                if value > points[-1][1]:         # U: keep the largest component
                    points[-1] = (self.time, value)
            else:
                self.add_point(field, self.time, value)
            self.set("Residual " + field, "%.2e" % value)
            self.check(field, value)
            return
        match = self.EXEC.search(line)
        if match:
            self.set("Wall time", "%s s" % match.group(1))
        elif "FOAM FATAL" in line:
            self.warn("OpenFOAM fatal error: see the details at the end of the solver output.")
        elif "End" == line.strip():
            self.finished_ok = True
            self.fraction = 1.0
            self.phase = "finished"
        elif re.search(r"\bnan\b", line, re.I):
            self.warn("NaN in the solution: the run has diverged.")

    def check(self, field, value):
        low = min(self.lowest.get(field, value), value)
        self.lowest[field] = low
        if self.steps <= FOAM_SETTLE_STEPS:
            return
        if value > 1.0 or (low > 0 and value > FOAM_DIVERGE_FACTOR * low):
            self.warn("Residual of %s is rising (%.2e, lowest so far %.2e): the run may be diverging. "
                      "Lower the relaxation factors or check the mesh and boundary conditions."
                      % (field, value, low))


def to_float(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


MONITORS = {"opencourant": OpenCourantMonitor, "ccx": CalculixMonitor,
            "mystran": MystranMonitor, "openfoam": OpenFoamMonitor}


def make_monitor(solver_id, model, threads):
    return MONITORS[solver_id](model, threads)
