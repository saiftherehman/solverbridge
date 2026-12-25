"""One run in the Run page's queue: its plan, state, timing and the summary saved as run.json.

No window toolkit here; each window keeps its own copy of the output it shows (job.log is set by
the window). States come with a style key the windows map to their colours: dim, run, ok or fail.
"""

import datetime
import os
import queue
import time

from monitors import make_monitor
from solvers import build_command, job_name, results_dir, uses_threads

STATE_TEXT = {"waiting": ("waiting", "dim"), "running": ("running", "run"),
              "finished": ("finished", "ok"), "problems": ("finished, check warnings", "fail"),
              "failed": ("failed", "fail"), "stopped": ("stopped", "fail")}
# live plot lines, red green blue 0..1
PLOT_COLORS = ((0.12, 0.37, 0.66), (0.78, 0.16, 0.16), (0.18, 0.49, 0.20),
               (0.94, 0.42, 0.0), (0.42, 0.11, 0.60), (0.0, 0.51, 0.56))


def format_seconds(s):
    if s is None:
        return "-"
    s = int(round(s))
    return "%d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


class Job:
    """One run in the queue."""

    def __init__(self, plan, threads):
        self.plan = plan
        self.threads = threads if uses_threads(plan.solver.id) else 1
        self.name = job_name(plan.model)
        self.state = "waiting"
        self.monitor = make_monitor(plan.solver.id, plan.model, self.threads)
        self.proc = None
        self.lines = queue.Queue()
        self.started = self.ended = None
        self.returncode = None
        self.stop_requested = False
        self.ask_documents = False
        self.log = None               # the window's text buffer for this run's output
        self.results = results_dir(plan.model)
        self.log_path = os.path.join(self.results, "solver.log")

    @property
    def elapsed(self):
        if self.started is None:
            return None
        return (self.ended or time.time()) - self.started

    @property
    def remaining(self):
        m = self.monitor
        if self.state != "running":
            return None
        if m.remaining is not None:
            return m.remaining
        if m.fraction and m.fraction > 0.02:
            return self.elapsed * (1 - m.fraction) / m.fraction
        return None

    def summary(self):
        """Everything the document builder needs, saved as run.json in the results folder."""
        m = self.monitor
        return {
            "version": 1, "model": self.plan.model, "name": self.name, "format": self.plan.format_name,
            "solver_id": self.plan.solver.id, "solver": self.plan.solver.name,
            "command": build_command(self.plan, self.threads)[0], "threads": self.threads,
            "started": datetime.datetime.fromtimestamp(self.started).isoformat(timespec="seconds"),
            "finished": datetime.datetime.fromtimestamp(self.ended).isoformat(timespec="seconds"),
            "elapsed_s": round(self.elapsed, 1), "status": self.state, "exit_code": self.returncode,
            "normal_end": m.finished_ok, "warnings": m.warnings, "fields": m.fields,
            "series": m.series, "plot_title": m.plot_title, "plot_log": m.plot_log,
            "results_dir": self.results, "solver_log": self.log_path,
        }
