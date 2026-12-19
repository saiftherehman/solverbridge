"""The 'Run a simulation' page of the app window.

Choose a model, see which free solver runs it (or why none can), and start it.
Runs wait in a queue and start one after another. While a run goes the page
shows the solver's progress, a live plot, warnings and the raw output; when it
ends it offers to open the results in ParaView and to make documents of them
(slide deck, PDF, Word, CSV) with reports/make_documents.py.

The solver logic lives in runner/ (solvers.py, monitors.py, results.py).
"""

import datetime
import json
import math
import os
import queue
import signal
import subprocess
import threading
import time

from gi.repository import Gio, GLib, Gtk, Pango

HERE = os.path.dirname(os.path.realpath(__file__))
import sys                                          # noqa: E402
sys.path.insert(0, os.path.join(HERE, "runner"))
from monitors import make_monitor                   # noqa: E402
from results import prepare_view                    # noqa: E402
from solvers import (build_command, clean_up_after_run, detect_job, job_name,   # noqa: E402
                     model_in_folder, physical_cores, request_clean_stop, results_dir, uses_threads)

MAKE_DOCUMENTS = os.path.join(HERE, "reports", "make_documents.py")
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "solverbridge")
DOCUMENT_SETTINGS = os.path.join(CONFIG_DIR, "documents.json")
TICK_MS = 500                     # how often progress is refreshed
LOG_LINES = 5000                  # solver output kept on screen (the full log is saved)
DOC_FORMATS = (("pptx", "Slide deck (.pptx)"), ("pdf", "PDF report"),
               ("docx", "Word report (.docx)"), ("csv", "Data files (CSV)"))
MAX_VARIANTS = 4                  # runs in one comparison
AUTHOR_FIELDS = (("name", "Name"), ("email", "Email"), ("company", "Company or school"),
                 ("project", "Project"))
PLOT_COLORS = ((0.12, 0.37, 0.66), (0.78, 0.16, 0.16), (0.18, 0.49, 0.20),
               (0.94, 0.42, 0.0), (0.42, 0.11, 0.60), (0.0, 0.51, 0.56))
STATE_TEXT = {"waiting": ("waiting", "dim-label"), "running": ("running", "state-run"),
              "finished": ("finished", "state-ok"), "problems": ("finished, check warnings", "state-fail"),
              "failed": ("failed", "state-fail"), "stopped": ("stopped", "state-fail")}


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
        self.log = Gtk.TextBuffer()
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


class RunPage(Gtk.Box):

    def __init__(self, install_dir_getter, show_install, show_convert):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=20)
        self.install_dir = install_dir_getter
        self.show_install = show_install        # callback(tool id): go to the Install tools page
        self.show_convert = show_convert        # callback(path): go to the Convert page with this model
        self.plan = None
        self.jobs = []
        self.shown = None                       # job whose details are on screen
        self.timer = None

        title = Gtk.Label(label="Run a simulation", xalign=0)
        title.get_style_context().add_class("big")
        intro = Gtk.Label(xalign=0, wrap=True, label=(
            "Choose a model and SolverBridge picks the free solver that reads it, runs it and shows the progress. "
            "Results stay next to the model; the run log, ParaView files and documents go to a <name>_results "
            "folder beside it."))
        self.pack_start(title, False, False, 0)
        self.pack_start(intro, False, False, 0)
        self.pack_start(self.build_chooser(), False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True)
        paned.pack1(self.build_queue(), False, False)
        paned.pack2(self.build_details(), True, False)
        self.pack_start(paned, True, True, 0)
        self.show_job(None)

    # ------------------------------------------------------------ choosing a model
    def build_chooser(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.file_button = Gtk.FileChooserButton(title="Choose a model file", action=Gtk.FileChooserAction.OPEN)
        self.file_button.set_hexpand(True)
        models = Gtk.FileFilter()
        models.set_name("Models (.k .key .rad .inp .bdf .dat .nas .pc .msh)")
        for pattern in ("*.k", "*.key", "*.dyn", "*_0000.rad", "*.inp", "*.bdf", "*.dat", "*.nas",
                        "*.pc", "*.msh", "*.cas", "*.ccm", "controlDict"):
            models.add_pattern(pattern)
        everything = Gtk.FileFilter()
        everything.set_name("All files")
        everything.add_pattern("*")
        self.file_button.add_filter(models)
        self.file_button.add_filter(everything)
        self.file_button.connect("file-set", lambda b: self.load(b.get_filename()))
        case_button = Gtk.Button(label="Choose a folder")
        case_button.set_tooltip_text("OpenFOAM models are case folders (with system/controlDict), not single files")
        case_button.connect("clicked", self.on_choose_case)
        kinds = Gtk.Label(xalign=0, wrap=True, label=(
            "A model file: LS-DYNA .k/.key or Radioss _0000.rad (OpenCourant), .inp (CalculiX), Nastran "
            ".bdf/.dat (MYSTRAN). An OpenFOAM model is a case folder: pick it with Choose a folder."))
        kinds.get_style_context().add_class("dim-label")
        self.solver_label = Gtk.Label(label="choose a model", xalign=0, wrap=True)
        self.solver_label.get_style_context().add_class("dim-label")
        self.threads_spin = Gtk.SpinButton.new_with_range(1, os.cpu_count() or 1, 1)
        self.threads_spin.set_value(physical_cores())
        self.threads_spin.set_halign(Gtk.Align.START)
        threads_note = Gtk.Label(label="cores, used by OpenCourant and CalculiX (default: the real cores; "
                                       "hyperthreads usually make explicit runs slower)", xalign=0)
        threads_note.get_style_context().add_class("dim-label")
        threads = Gtk.Box(spacing=8)
        threads.pack_start(self.threads_spin, False, False, 0)
        threads.pack_start(threads_note, False, False, 0)
        for row, (text, widget) in enumerate((("Model", self.file_button), ("Solver", self.solver_label),
                                              ("Threads", threads))):
            grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
        grid.attach(case_button, 2, 0, 1, 1)
        grid.insert_row(1)
        grid.attach(kinds, 1, 1, 2, 1)
        box.pack_start(grid, False, False, 0)

        # the reason a model cannot run, with the way out (install the solver / convert first)
        self.problem_bar = Gtk.InfoBar(message_type=Gtk.MessageType.ERROR, no_show_all=True)
        self.problem_label = Gtk.Label(xalign=0, wrap=True)
        self.problem_label.show()
        self.problem_bar.get_content_area().pack_start(self.problem_label, True, True, 0)
        self.problem_button = self.problem_bar.add_button("", Gtk.ResponseType.ACCEPT)
        self.problem_bar.connect("response", self.on_problem_action)
        box.pack_start(self.problem_bar, False, False, 0)

        bar = Gtk.Box(spacing=8)
        self.run_button = Gtk.Button(label="Run")
        self.run_button.get_style_context().add_class("suggested-action")
        self.run_button.connect("clicked", self.on_run)
        self.run_button.set_sensitive(False)
        self.run_hint = Gtk.Label(xalign=0)
        self.run_hint.get_style_context().add_class("dim-label")
        bar.pack_start(self.run_button, False, False, 0)
        bar.pack_start(self.run_hint, True, True, 8)
        box.pack_start(bar, False, False, 0)
        return box

    def on_choose_case(self, _button):
        dialog = Gtk.FileChooserDialog(title="Choose an OpenFOAM case folder", transient_for=self.get_toplevel(),
                                       action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            self.load(dialog.get_filename())
        dialog.destroy()

    def load(self, path):
        """Show what would run for this model (also called by the Convert page)."""
        if os.path.isdir(path) and not os.path.isfile(os.path.join(path, "system", "controlDict")):
            path = model_in_folder(path) or path
        if os.path.isfile(path):
            self.file_button.set_filename(path)
        self.plan = detect_job(path, self.install_dir())
        p = self.plan
        if p.solver:
            where = ": " + os.path.basename(p.model.rstrip(os.sep)) if os.path.isdir(p.model) else ""
            self.solver_label.set_text("%s  (%s%s)" % (p.solver.name, p.format_name, where))
        else:
            self.solver_label.set_text(p.format_name or "no solver for this file")
        if p.ok and p.notice:
            self.problem_label.set_text(p.notice)
            self.problem_bar.set_message_type(Gtk.MessageType.WARNING)
            self.problem_button.set_visible(False)
            self.problem_bar.show()
        elif p.ok:
            self.problem_bar.hide()
        else:
            self.problem_label.set_text(p.problem)
            self.problem_bar.set_message_type(Gtk.MessageType.ERROR if p.action != "convert"
                                              else Gtk.MessageType.WARNING)
            self.problem_button.set_label({"install": "Install %s" % (p.solver.name if p.solver else ""),
                                           "convert": "Convert this model"}.get(p.action, ""))
            self.problem_button.set_visible(p.action is not None)
            self.problem_bar.show()
        self.run_button.set_sensitive(p.ok)
        busy = any(j.state == "running" for j in self.jobs)
        self.run_button.set_label("Add to queue" if busy else "Run")
        self.run_hint.set_text("Runs after the jobs in the queue." if busy and p.ok else "")

    def on_problem_action(self, _bar, _response):
        if self.plan.action == "install":
            self.show_install(self.plan.solver.tool)
        elif self.plan.action == "convert":
            self.show_convert(self.plan.model)

    # ------------------------------------------------------------ queue
    def build_queue(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_end=12)
        box.set_size_request(260, -1)
        label = Gtk.Label(label="Queue", xalign=0)
        label.get_style_context().add_class("track-title")
        self.queue_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.queue_list.set_placeholder(Gtk.Label(label="No runs yet", margin=12))
        self.queue_list.connect("row-selected", lambda _l, row: self.show_job(row.job if row else None))
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(self.queue_list)
        frame = Gtk.Frame()
        frame.add(scroll)
        box.pack_start(label, False, False, 0)
        box.pack_start(frame, True, True, 0)
        return box

    def on_run(self, _button):
        job = Job(self.plan, int(self.threads_spin.get_value()))
        self.jobs.append(job)
        row = Gtk.ListBoxRow()
        row.job = job
        grid = Gtk.Grid(column_spacing=8, margin=8)
        name = Gtk.Label(label=job.name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE)
        name.get_style_context().add_class("track-title")
        solver = Gtk.Label(label=job.plan.solver.name, xalign=0)
        solver.get_style_context().add_class("dim-label")
        job.state_label = Gtk.Label(xalign=1)
        job.remove_button = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
        job.remove_button.set_relief(Gtk.ReliefStyle.NONE)
        job.remove_button.set_tooltip_text("Take this run out of the queue")
        job.remove_button.connect("clicked", self.on_remove_job, row)
        grid.attach(name, 0, 0, 1, 1)
        grid.attach(job.remove_button, 1, 0, 1, 2)
        grid.attach(solver, 0, 1, 1, 1)
        grid.attach(job.state_label, 0, 2, 1, 1)
        row.add(grid)
        row.show_all()
        job.row = row
        self.queue_list.add(row)
        self.update_row(job)
        self.queue_list.select_row(row)
        self.start_next()
        self.load(self.plan.model)              # button text: Run / Add to queue

    def on_remove_job(self, _button, row):
        if row.job.state == "running":
            return
        self.jobs.remove(row.job)
        self.queue_list.remove(row)
        if self.shown is row.job:
            self.show_job(None)

    def update_row(self, job):
        text, css = STATE_TEXT[job.state]
        if job.state == "running" and job.monitor.fraction is not None:
            text = "running, %d %%" % round(job.monitor.fraction * 100)
        job.state_label.set_text(text)
        ctx = job.state_label.get_style_context()
        for c in ("dim-label", "state-run", "state-ok", "state-fail"):
            ctx.remove_class(c)
        ctx.add_class(css)
        job.remove_button.set_visible(job.state != "running")

    # ------------------------------------------------------------ running
    def start_next(self):
        if any(j.state == "running" for j in self.jobs):
            return
        job = next((j for j in self.jobs if j.state == "waiting"), None)
        if job is None:
            return
        argv, cwd, extra_env = build_command(job.plan, job.threads)
        try:
            os.makedirs(job.results, exist_ok=True)
            log_file = open(job.log_path, "w", buffering=1)      # line by line: the log is readable during the run
            job.proc = subprocess.Popen(argv, cwd=cwd, env=dict(os.environ, **extra_env),
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        universal_newlines=True, errors="replace", bufsize=1,
                                        start_new_session=True)
        except OSError as err:
            job.state, job.started, job.ended = "failed", time.time(), time.time()
            job.monitor.warn("Could not start %s: %s" % (argv[0], err))
            self.update_row(job)
            self.start_next()
            return
        job.state, job.started = "running", time.time()
        self.append(job, "$ %s\n" % " ".join(argv))
        threading.Thread(target=self.read_output, args=(job, log_file), daemon=True).start()
        self.update_row(job)
        if self.timer is None:
            self.timer = GLib.timeout_add(TICK_MS, self.tick)
        if self.shown is job:
            self.show_job(job)

    @staticmethod
    def read_output(job, log_file):
        """Worker thread: save every line and hand it to the page."""
        with log_file:
            for line in job.proc.stdout:
                log_file.write(line)
                job.lines.put(line)
        job.lines.put(job.proc.wait())

    def tick(self):
        running = [j for j in self.jobs if j.state == "running"]
        for job in running:
            text = []
            while True:
                try:
                    item = job.lines.get_nowait()
                except queue.Empty:
                    break
                if isinstance(item, int):
                    self.append(job, "".join(text))
                    text = []
                    self.finish(job, item)
                    break
                job.monitor.feed(item)
                text.append(item)
            if text:
                self.append(job, "".join(text))
            if job.state == "running":
                job.monitor.poll()
                self.update_row(job)
        if self.shown is not None:
            self.refresh_details()
        if not any(j.state == "running" for j in self.jobs):
            self.timer = None
            return False
        return True

    def finish(self, job, returncode):
        job.ended, job.returncode = time.time(), returncode
        job.monitor.poll()
        clean_up_after_run(job.plan)
        if job.stop_requested:
            job.state = "stopped"
        elif returncode != 0:
            job.state = "failed"
        elif not job.monitor.finished_ok or job.monitor.warnings:
            job.state = "problems"
        else:
            job.state = "finished"
        job.ask_documents = job.state in ("finished", "problems", "stopped")
        try:
            with open(os.path.join(job.results, "run.json"), "w") as f:
                json.dump(job.summary(), f, indent=1)
        except OSError as err:
            job.monitor.warn("Could not save the run summary: %s" % err)
        self.update_row(job)
        if self.shown is job:
            self.show_job(job)
        self.start_next()
        if self.plan:
            self.load(self.plan.model)

    def on_stop(self, _button):
        job = self.shown
        if job is None or job.proc is None or job.state != "running":
            return
        if not job.stop_requested and request_clean_stop(job.plan):
            job.stop_requested = True
            self.stop_button.set_label("Force stop")
            self.status.set_text("Asked %s to stop and write its results. Force stop ends it at once."
                                 % job.plan.solver.name)
            return
        job.stop_requested = True
        try:
            os.killpg(job.proc.pid, signal.SIGTERM)
        except OSError:
            pass

    def shutdown(self):
        """Window closes: end running solvers and undo stop requests."""
        for job in self.jobs:
            if job.state == "running" and job.proc and job.proc.poll() is None:
                try:
                    os.killpg(job.proc.pid, signal.SIGTERM)
                except OSError:
                    pass
                clean_up_after_run(job.plan)

    # ------------------------------------------------------------ details of one job
    def build_details(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12)
        self.phase_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.phase_label.get_style_context().add_class("big")
        self.progress = Gtk.ProgressBar(show_text=True)
        self.fields_grid = Gtk.Grid(column_spacing=24, row_spacing=2)
        self.plot = Gtk.DrawingArea()
        self.plot.set_size_request(-1, 200)
        self.plot.connect("draw", self.on_draw_plot)
        self.warnings_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.warnings_label.get_style_context().add_class("state-fail")

        self.docs_bar = Gtk.InfoBar(message_type=Gtk.MessageType.QUESTION, no_show_all=True)
        docs_text = Gtk.Label(label="Make documents of the results (slide deck, PDF, Word, CSV)?",
                              xalign=0, wrap=True)
        docs_text.show()
        self.docs_bar.get_content_area().pack_start(docs_text, True, True, 0)
        self.docs_bar.add_button("Not now", Gtk.ResponseType.REJECT)
        self.docs_bar.add_button("Yes, choose documents", Gtk.ResponseType.ACCEPT)
        self.docs_bar.connect("response", self.on_docs_answer)

        expander = Gtk.Expander(label="Solver output")
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.get_style_context().add_class("log")
        log_scroll = Gtk.ScrolledWindow(min_content_height=160)
        log_scroll.add(self.log_view)
        expander.add(log_scroll)

        bar = Gtk.Box(spacing=8)
        self.stop_button = Gtk.Button(label="Stop")
        self.stop_button.get_style_context().add_class("destructive-action")
        self.stop_button.connect("clicked", self.on_stop)
        self.view_button = Gtk.Button(label="Open results")
        self.view_button.connect("clicked", self.on_view_results)
        self.folder_button = Gtk.Button(label="Open folder")
        self.folder_button.connect("clicked", lambda *_: self.open_uri(os.path.dirname(self.shown.plan.model.rstrip(os.sep))))
        self.docs_button = Gtk.Button(label="Make documents")
        self.docs_button.connect("clicked", lambda *_: self.on_make_documents())
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.get_style_context().add_class("dim-label")
        for widget in (self.view_button, self.folder_button, self.docs_button):
            bar.pack_start(widget, False, False, 0)
        bar.pack_end(self.stop_button, False, False, 0)

        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for widget in (self.phase_label, self.progress, self.fields_grid, self.plot, self.warnings_label,
                       self.docs_bar, expander):
            inner.pack_start(widget, False, False, 0)
        scroll.add(inner)
        box.pack_start(scroll, True, True, 0)
        box.pack_start(self.status, False, False, 0)
        box.pack_start(bar, False, False, 0)
        self.details = box
        return box

    def show_job(self, job):
        self.shown = job
        for widget in self.details.get_children():
            widget.set_sensitive(job is not None)
        if job is None:
            self.phase_label.set_text("No run selected")
            self.progress.set_fraction(0)
            self.progress.set_text("")
            for child in self.fields_grid.get_children():
                self.fields_grid.remove(child)
            self.warnings_label.set_text("")
            self.docs_bar.hide()
            self.status.set_text("")
            self.plot.queue_draw()
            return
        self.log_view.set_buffer(job.log)
        self.stop_button.set_label("Force stop" if job.stop_requested else "Stop")
        self.stop_button.set_visible(job.state == "running")
        done = job.state in ("finished", "problems", "stopped", "failed")
        for widget in (self.view_button, self.docs_button):
            widget.set_sensitive(done and job.state != "failed")
        self.docs_bar.set_visible(job.ask_documents)
        self.status.set_text("")
        self.refresh_details()

    def refresh_details(self):
        job = self.shown
        m = job.monitor
        title = {"waiting": "Waiting in the queue", "running": m.phase}.get(job.state)
        self.phase_label.set_text("%s: %s" % (job.name, title or STATE_TEXT[job.state][0]))
        if job.state == "running" and m.fraction is None:
            self.progress.pulse()
            self.progress.set_text("running")
        else:
            fraction = 1.0 if job.state == "finished" else (m.fraction or 0.0)
            self.progress.set_fraction(fraction)
            self.progress.set_text("%d %%" % round(fraction * 100))
        rows = [("Solver", job.plan.solver.name), ("Elapsed", format_seconds(job.elapsed)),
                ("Time left", format_seconds(job.remaining) if job.state == "running" else "-")] + m.fields
        children = self.fields_grid.get_children()
        if len(children) != 2 * len(rows):
            for child in children:
                self.fields_grid.remove(child)
            for i in range(len(rows)):
                key = Gtk.Label(xalign=0)
                key.get_style_context().add_class("dim-label")
                self.fields_grid.attach(key, (i % 2) * 2, i // 2, 1, 1)
                self.fields_grid.attach(Gtk.Label(xalign=0, selectable=True), (i % 2) * 2 + 1, i // 2, 1, 1)
            self.fields_grid.show_all()
        for i, (key, value) in enumerate(rows):
            self.fields_grid.get_child_at((i % 2) * 2, i // 2).set_text(key)
            self.fields_grid.get_child_at((i % 2) * 2 + 1, i // 2).set_text(str(value))
        self.warnings_label.set_text("\n".join("Warning: " + w for w in m.warnings))
        self.warnings_label.set_visible(bool(m.warnings))
        self.plot.set_visible(bool(m.series))
        self.plot.queue_draw()

    def append(self, job, text):
        if not text:
            return
        buf = job.log
        buf.insert(buf.get_end_iter(), text)
        extra = buf.get_line_count() - LOG_LINES
        if extra > LOG_LINES // 5:
            buf.delete(buf.get_start_iter(), buf.get_iter_at_line(extra))
        if self.shown is job:
            self.log_view.scroll_to_iter(buf.get_end_iter(), 0.0, False, 0.0, 1.0)

    # ------------------------------------------------------------ live plot
    def on_draw_plot(self, widget, cr):
        job = self.shown
        if job is None or not job.monitor.series:
            return
        m = job.monitor
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        fg = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        left, right, top, bottom = 64, 12, 22, 24
        log = m.plot_log

        def ty(v):
            return math.log10(v) if log else v

        points = [(x, ty(y)) for s in m.series.values() for x, y in s if not log or y > 0]
        if not points:
            return
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        x0, x1 = min(xs), max(xs) or 1.0
        y0, y1 = min(ys), max(ys)
        if x1 == x0:
            x1 = x0 + 1.0
        if y1 == y0:
            y0, y1 = y0 - 1.0, y1 + 1.0
        pad = (y1 - y0) * 0.08
        y0, y1 = y0 - pad, y1 + pad

        def px(x):
            return left + (x - x0) / (x1 - x0) * (w - left - right)

        def py(y):
            return top + (y1 - y) / (y1 - y0) * (h - top - bottom)

        cr.set_font_size(11)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.35)
        cr.set_line_width(1)
        cr.rectangle(left, top, w - left - right, h - top - bottom)
        cr.stroke()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.8)
        cr.move_to(left, 14)
        cr.show_text(m.plot_title)
        for y in (y0, (y0 + y1) / 2, y1):
            cr.move_to(4, py(y) + 4)
            cr.show_text(("%.0e" % 10 ** y) if log else ("%.3g" % y))
        for x in (x0, x1):
            text = "%.4g" % x
            cr.move_to(min(px(x), w - right - 7 * len(text)), h - 6)
            cr.show_text(text)
        legend_x = left + 8
        for i, (name, series) in enumerate(sorted(m.series.items())):
            r, g, b = PLOT_COLORS[i % len(PLOT_COLORS)]
            cr.set_source_rgb(r, g, b)
            cr.set_line_width(1.5)
            first = True
            for x, y in series:
                if log and y <= 0:
                    continue
                (cr.move_to if first else cr.line_to)(px(x), py(ty(y)))
                first = False
            cr.stroke()
            cr.move_to(legend_x, top + 14)
            cr.show_text(name)
            legend_x += 14 + cr.text_extents(name).x_advance

    # ------------------------------------------------------------ results and documents
    def on_view_results(self, _button):
        job = self.shown
        self.status.set_text("Preparing the results for viewing ...")
        self.view_button.set_sensitive(False)

        def work():
            try:
                program, args, note = prepare_view(job.plan.solver.id, job.plan.model, self.install_dir())
            except (OSError, subprocess.SubprocessError, ValueError) as err:
                program, args, note = None, [], "Could not prepare the results: %s" % err
            GLib.idle_add(self.view_ready, job, program, args, note)

        threading.Thread(target=work, daemon=True).start()

    def view_ready(self, job, program, args, note):
        self.view_button.set_sensitive(True)
        if program == "xdg-open":
            self.open_uri(args[0])
        elif program:
            subprocess.Popen([program] + args, cwd=job.results, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            note += "; ParaView is starting."
        elif args:                              # results converted, but no ParaView to show them
            note += ". ParaView is not installed: install it on the Install tools page to see them."
            self.show_install("paraview")
        self.status.set_text(note)
        return False

    def on_docs_answer(self, _bar, response):
        self.shown.ask_documents = False
        self.docs_bar.hide()
        if response == Gtk.ResponseType.ACCEPT:
            self.on_make_documents()

    def on_make_documents(self):
        job = self.shown
        python = os.path.join(self.install_dir(), "envs", "reports", "bin", "python")
        if not os.access(python, os.X_OK):
            self.status.set_text("Making documents needs the \"Result documents\" tool. Install it on the "
                                 "Install tools page (about 550 MB), then press Make documents again.")
            self.show_install("reports")
            return
        others = [(j.name, os.path.join(j.results, "run.json")) for j in self.jobs
                  if j is not job and os.path.isfile(os.path.join(j.results, "run.json"))]
        options = DocumentsDialog(self.get_toplevel(), (job.name, os.path.join(job.results, "run.json")),
                                  others).ask()
        if options is None:
            return
        argv = [python, MAKE_DOCUMENTS] + [path for path, _ in options["variants"]]
        for _path, label in options["variants"] if len(options["variants"]) > 1 else ():
            argv += ["--label", label]
        argv += ["--formats", ",".join(options["formats"]), "--install-dir", self.install_dir()]
        if options["template"]:
            argv += ["--template", options["template"]]
        for key, _label in AUTHOR_FIELDS:
            if options["author"].get(key):
                argv += ["--" + key, options["author"][key]]
        self.status.set_text("Making documents ...")
        self.docs_button.set_sensitive(False)

        def work():
            try:
                done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      universal_newlines=True, timeout=1800)
                output, code = done.stdout, done.returncode
            except (OSError, subprocess.TimeoutExpired) as err:
                output, code = str(err), 1
            GLib.idle_add(self.documents_ready, job, output, code)

        threading.Thread(target=work, daemon=True).start()

    def documents_ready(self, job, output, code):
        self.docs_button.set_sensitive(True)
        self.append(job, "\n" + output)
        folder = next((l[len("Folder: "):] for l in output.splitlines() if l.startswith("Folder: ")), None)
        if code == 0 and folder:
            self.status.set_text("Documents written to %s" % folder)
            self.open_uri(folder)
        else:
            self.status.set_text("Making the documents failed; the reason is at the end of the solver output.")
        return False

    @staticmethod
    def open_uri(path):
        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)


class DocumentsDialog(Gtk.Dialog):
    """Which documents, optional comparison with other runs, an optional slide
    template and optional author details."""

    def __init__(self, parent, current, others):
        Gtk.Dialog.__init__(self, title="Make documents", transient_for=parent, modal=True)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Make documents", Gtk.ResponseType.OK)
        self.get_widget_for_response(Gtk.ResponseType.OK).get_style_context().add_class("suggested-action")
        self.settings = load_document_settings()
        box = self.get_content_area()
        box.set_spacing(8)
        box.set_border_width(16)

        box.pack_start(self.heading("Documents"), False, False, 0)
        self.checks = {}
        for key, label in DOC_FORMATS:
            check = Gtk.CheckButton(label=label)
            check.set_active(key in self.settings.get("formats", [k for k, _ in DOC_FORMATS]))
            check.connect("toggled", lambda *_: self.update_ok())
            box.pack_start(check, False, False, 0)
            self.checks[key] = check

        box.pack_start(self.heading("Comparison (optional)"), False, False, 0)
        self.compare = Gtk.CheckButton(label="Compare this run with other runs (2 to %d variants in one set of "
                                             "documents)" % MAX_VARIANTS)
        self.compare.connect("toggled", self.on_compare_toggled)
        box.pack_start(self.compare, False, False, 0)
        box.pack_start(self.build_variants(current, others), False, False, 0)

        box.pack_start(self.heading("Slide template (optional)"), False, False, 0)
        row = Gtk.Box(spacing=8)
        self.template = Gtk.FileChooserButton(title="Choose a PowerPoint template",
                                              action=Gtk.FileChooserAction.OPEN)
        pptx = Gtk.FileFilter()
        pptx.set_name("PowerPoint (.pptx, .potx)")
        pptx.add_pattern("*.pptx")
        pptx.add_pattern("*.potx")
        self.template.add_filter(pptx)
        if os.path.isfile(self.settings.get("template") or ""):
            self.template.set_filename(self.settings["template"])
        clear = Gtk.Button(label="No template")
        clear.connect("clicked", lambda *_: self.template.unselect_all())
        row.pack_start(self.template, True, True, 0)
        row.pack_start(clear, False, False, 0)
        box.pack_start(row, False, False, 0)
        hint = Gtk.Label(label="Without a template the deck uses a plain white layout.", xalign=0)
        hint.get_style_context().add_class("dim-label")
        box.pack_start(hint, False, False, 0)

        box.pack_start(self.heading("Your details (optional, shown on the title page)"), False, False, 0)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.entries = {}
        for i, (key, label) in enumerate(AUTHOR_FIELDS):
            entry = Gtk.Entry(text=self.settings.get("author", {}).get(key, ""), hexpand=True,
                              width_chars=36, activates_default=True)
            grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            grid.attach(entry, 1, i, 1, 1)
            self.entries[key] = entry
        box.pack_start(grid, False, False, 0)
        self.remember = Gtk.CheckButton(label="Remember these choices on this computer")
        self.remember.set_active(self.settings.get("remember", True))
        box.pack_start(self.remember, False, False, 4)
        self.set_default_response(Gtk.ResponseType.OK)
        self.update_ok()

    @staticmethod
    def heading(text):
        label = Gtk.Label(label=text, xalign=0)
        label.get_style_context().add_class("track-title")
        return label

    # ------------------------------------------------------------ variants
    def build_variants(self, current, others):
        self.variants = []                      # [(run.json, label entry, row)]
        self.variants_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=24)
        hint = Gtk.Label(xalign=0, wrap=True, max_width_chars=60, label=(
            "Give each variant a short name (for example \"t = 1.0 mm\"). The first one is the reference: "
            "the others are shown as a change against it, and all pictures use the same colour scale."))
        hint.get_style_context().add_class("dim-label")
        self.variant_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add = Gtk.Box(spacing=8)
        self.session_combo = Gtk.ComboBoxText()
        for name, path in others:
            self.session_combo.append(path, name)
        self.session_combo.set_active(0)
        add_session = Gtk.Button(label="Add")
        add_session.connect("clicked", lambda *_: self.add_variant(self.session_combo.get_active_id(),
                                                                   self.session_combo.get_active_text()))
        earlier = Gtk.Button(label="Earlier run ...")
        earlier.connect("clicked", self.on_add_earlier)
        if others:
            add.pack_start(Gtk.Label(label="Run from this session"), False, False, 0)
            add.pack_start(self.session_combo, True, True, 0)
            add.pack_start(add_session, False, False, 0)
        add.pack_start(earlier, False, False, 0)
        self.variants_note = Gtk.Label(xalign=0)
        self.variants_note.get_style_context().add_class("state-fail")
        for widget in (hint, self.variant_list, add, self.variants_note):
            self.variants_box.pack_start(widget, False, False, 0)
        self.add_variant(current[1], current[0], removable=False)
        return self.variants_box

    def add_variant(self, path, name, removable=True):
        if not path or any(v[0] == path for v in self.variants) or len(self.variants) >= MAX_VARIANTS:
            return
        row = Gtk.Box(spacing=8)
        letter = Gtk.Label(label=chr(65 + len(self.variants)), width_chars=2)
        entry = Gtk.Entry(text=name, width_chars=22)
        where = Gtk.Label(label=os.path.dirname(os.path.dirname(path)), xalign=0, max_width_chars=40,
                          ellipsize=Pango.EllipsizeMode.START, tooltip_text=path)
        where.get_style_context().add_class("dim-label")
        row.pack_start(letter, False, False, 0)
        row.pack_start(entry, False, False, 0)
        row.pack_start(where, True, True, 0)
        if removable:
            remove = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
            remove.set_relief(Gtk.ReliefStyle.NONE)
            remove.connect("clicked", self.on_remove_variant, path)
            row.pack_start(remove, False, False, 0)
        row.show_all()
        self.variant_list.pack_start(row, False, False, 0)
        self.variants.append((path, entry, row))
        self.update_ok()

    def on_remove_variant(self, _button, path):
        for variant in self.variants:
            if variant[0] == path:
                self.variant_list.remove(variant[2])
                self.variants.remove(variant)
        for i, (_p, _e, row) in enumerate(self.variants):
            row.get_children()[0].set_text(chr(65 + i))
        self.update_ok()

    def on_add_earlier(self, _button):
        dialog = Gtk.FileChooserDialog(title="Choose the run.json of an earlier run (in its <name>_results folder)",
                                       transient_for=self, action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add", Gtk.ResponseType.OK)
        runs = Gtk.FileFilter()
        runs.set_name("Run summaries (run.json)")
        runs.add_pattern("run.json")
        dialog.add_filter(runs)
        if dialog.run() == Gtk.ResponseType.OK:
            path = dialog.get_filename()
            self.add_variant(path, os.path.basename(os.path.dirname(path))[:-len("_results")] or "run")
        dialog.destroy()

    def on_compare_toggled(self, check):
        self.variants_box.set_visible(check.get_active())
        self.update_ok()

    def update_ok(self):
        formats = any(c.get_active() for c in self.checks.values())
        enough = not self.compare.get_active() or len(self.variants) >= 2
        self.variants_note.set_text("" if enough else "Add at least one more run to compare.")
        self.set_response_sensitive(Gtk.ResponseType.OK, formats and enough)

    def ask(self):
        self.show_all()
        self.variants_box.set_visible(self.compare.get_active())
        answer = self.run()
        options = {
            "formats": [k for k, c in self.checks.items() if c.get_active()],
            "template": self.template.get_filename(),
            "author": {k: e.get_text().strip() for k, e in self.entries.items() if e.get_text().strip()},
            "remember": self.remember.get_active(),
        }
        chosen = self.variants if self.compare.get_active() else self.variants[:1]
        variants = [(path, entry.get_text().strip() or chr(65 + i)) for i, (path, entry, _r) in enumerate(chosen)]
        self.destroy()
        if answer != Gtk.ResponseType.OK:
            return None
        save_document_settings(options if options["remember"] else {"remember": False})
        return dict(options, variants=variants)


def load_document_settings():
    try:
        with open(DOCUMENT_SETTINGS) as f:
            settings = json.load(f)
        return settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        return {}


def save_document_settings(settings):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    path = DOCUMENT_SETTINGS + ".new"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(settings, f, indent=1)
    os.replace(path, DOCUMENT_SETTINGS)
