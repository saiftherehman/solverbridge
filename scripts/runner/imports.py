"""Use results that already exist, without running the model again.

A comparison needs a run summary (run.json) for every variant. Runs made on
the Run page write one. For results made earlier, by SolverBridge or by
running the solver by hand, summary_for() builds the summary from the files
next to the model: the solver's results and, where there is one, its log,
which the same readers as during a run turn into fields, warnings and plots.

What a variant may be given as:
  a run.json, or a <name>_results folder holding one
  a model file or OpenFOAM case folder whose results lie next to it
"""

import datetime
import glob
import json
import os

from monitors import make_monitor
from solvers import detect_job, job_name, results_dir


class NoResults(Exception):
    """The path holds no results SolverBridge can use; the message says why."""


def summary_for(path, install_dir):
    """(run summary dict, path of its run.json) for a results folder, run.json or model."""
    path = os.path.abspath(path.rstrip(os.sep))
    if os.path.basename(path) == "run.json":
        return _load(path), path
    if os.path.isdir(path) and os.path.isfile(os.path.join(path, "run.json")):
        return _load(os.path.join(path, "run.json")), os.path.join(path, "run.json")
    plan = detect_job(path, install_dir)
    if plan.solver is None:
        raise NoResults(plan.problem or "No solver model found in %s." % path)
    existing = os.path.join(results_dir(plan.model), "run.json")
    if os.path.isfile(existing):
        return _load(existing), existing
    run = _from_results(plan)
    os.makedirs(run["results_dir"], exist_ok=True)
    with open(existing, "w") as f:
        json.dump(run, f, indent=1)
    return run, existing


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError) as err:
        raise NoResults("Cannot read %s: %s" % (path, err))


def result_files(plan):
    """The solver's result files for this model (empty when it has not been run)."""
    model, sid = plan.model, plan.solver.id
    folder = os.path.dirname(model.rstrip(os.sep))
    root = os.path.join(folder, job_name(model))
    if sid == "ccx":
        return [p for p in (root + ".frd",) if os.path.isfile(p)]
    if sid == "mystran":
        return [p for p in (root + ".F06", root + ".f06") if os.path.isfile(p)][:1]
    if sid == "opencourant":
        return sorted(glob.glob(glob.escape(root) + "A[0-9][0-9][0-9]")) + \
            [p for p in (root + "T01",) if os.path.isfile(p)]
    times = [d for d in os.listdir(model) if _number(d) and float(d) > 0 and os.path.isdir(os.path.join(model, d))]
    return [os.path.join(model, d) for d in sorted(times, key=float)]


def solver_log(plan):
    """The solver's own output saved next to the model, if any: what a run would have shown."""
    model, sid = plan.model, plan.solver.id
    root = os.path.join(os.path.dirname(model.rstrip(os.sep)), job_name(model))
    if sid == "openfoam":
        logs = sorted(glob.glob(os.path.join(model, "log.*Foam")), key=os.path.getmtime)
        return logs[-1] if logs else None
    if sid == "opencourant":
        return next((p for p in (root + "_0001.out",) if os.path.isfile(p)), None)
    return None


def _from_results(plan):
    files = result_files(plan)
    if not files:
        raise NoResults("%s has no %s results next to it. Run it first, or choose the folder where its "
                        "results are." % (os.path.basename(plan.model.rstrip(os.sep)), plan.solver.name))
    # the same readers as during a run, fed with what the solver left behind
    monitor = make_monitor(plan.solver.id, plan.model, 0)
    log = solver_log(plan)
    if log and plan.solver.id == "openfoam":
        with open(log, errors="replace") as f:
            for line in f:
                monitor.feed(line)
    monitor.poll()
    stamp = max(os.path.getmtime(p) for p in files)
    when = datetime.datetime.fromtimestamp(stamp).isoformat(timespec="seconds")
    return {
        "version": 1, "model": plan.model, "name": job_name(plan.model), "format": plan.format_name,
        "solver_id": plan.solver.id, "solver": plan.solver.name, "command": [], "threads": None,
        "started": when, "finished": when, "elapsed_s": None, "status": "finished", "exit_code": None,
        "normal_end": True, "warnings": monitor.warnings,
        "fields": [f for f in monitor.fields if f[0] != "Threads"],
        "series": monitor.series, "plot_title": monitor.plot_title, "plot_log": monitor.plot_log,
        "results_dir": results_dir(plan.model), "solver_log": log or "",
        "imported": True,               # built from existing results, not from a run on the Run page
    }


def _number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False
