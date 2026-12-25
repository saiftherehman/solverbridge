"""The 'Run a simulation' page of the Qt window.

Choose a model, see which free solver runs it (or why none can), and start it. Runs wait in a queue
and start one after another, each as a QProcess in its own session. While a run goes the page shows
the solver's progress, a live plot, warnings and the raw output; when it ends it offers to open the
results in ParaView and to make documents of them (reports/make_documents.py).

The solver logic lives in runner/ (solvers.py, monitors.py, results.py, jobs.py).
"""

import collections
import html
import os
import subprocess
import threading
import time

from PySide6.QtCore import QProcess, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetrics, QTextCursor
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget)

from doc_libs import best_python
from doc_settings import DOCUMENTS_TIMEOUT, documents_command, documents_folder, logo_for_documents, missing_libraries
from jobs import STATE_TEXT, Job, format_seconds, ready_comparisons, solver_text
from results import prepare_view
from solvers import build_command, clean_up_after_run, detect_job, model_in_folder, physical_cores, request_clean_stop

from . import icons, processes
from .document_dialogs import MODEL_FILTER, CompareDialog, DocumentsDialog, svg_to_png
from .plot import Plot
from .theme import set_tone

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))      # scripts/
MAKE_DOCUMENTS = os.path.join(HERE, "reports", "make_documents.py")
TICK_MS = 500                     # how often progress is refreshed
LOG_LINES = 5000                  # solver output kept on screen (the full log is saved)
QUEUE_WIDTH = 260                 # pixels


def dim(text=""):
    label = QLabel(text)
    label.setWordWrap(True)
    set_tone(label, "dim")
    return label


class Notice(QFrame):
    """A bar with a message and up to two buttons: why a model cannot run, or the documents question."""

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 6, 6)
        self.label = QLabel()
        self.label.setWordWrap(True)
        row.addWidget(self.label, 1)
        self.buttons, self.callbacks = [], [None, None]
        for i in range(2):
            button = QPushButton()
            button.hide()
            button.clicked.connect(lambda _checked=False, n=i: self.on_button(n))
            row.addWidget(button)
            self.buttons.append(button)
        self.hide()

    def on_button(self, n):
        if self.callbacks[n]:
            self.callbacks[n]()

    def show_message(self, kind, text, actions=()):
        """kind: error, warning or question; actions: [(button text, callback)]."""
        self.setProperty("notice", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.label.setText(text)
        for i, action in enumerate((list(actions) + [None, None])[:2]):
            self.buttons[i].setVisible(action is not None)
            self.callbacks[i] = action[1] if action else None
            if action:
                self.buttons[i].setText(action[0])
        self.show()


class RunPage(QWidget):

    call_in_ui = Signal(object)       # worker threads hand results to the window through this

    def __init__(self, install_dir, show_install, show_convert, install_tools):
        super().__init__()
        self.install_dir = install_dir          # function: the install folder
        self.show_install = show_install        # callback(tool id): go to the Install tools page
        self.show_convert = show_convert        # callback(path): go to the Convert page with this model
        self.install_tools = install_tools      # callback(tool ids, when done) -> False if busy
        self.plan = None
        self.jobs = []
        self.comparisons = []                   # set up, waiting for their runs to end
        self.pending_documents = None           # waiting for the Result documents tool
        self.shown = None                       # job whose details are on screen
        self.icon_color = "#000000"
        self.call_in_ui.connect(lambda work: work())
        self.timer = QTimer(self)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self.tick)

        col = QVBoxLayout(self)
        col.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Run a simulation")
        title.setProperty("role", "title")
        col.addWidget(title)
        col.addWidget(QLabel("Choose a model and SolverBridge picks the free solver that reads it, runs it and shows "
                             "the progress. Results stay next to the model; the run log, ParaView files and documents "
                             "go to a <name>_results folder beside it.", wordWrap=True))
        col.addLayout(self.build_chooser())
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.build_queue())
        splitter.addWidget(self.build_details())
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        col.addWidget(splitter, 1)
        self.show_job(None)

    # ------------------------------------------------------------ choosing a model
    def build_chooser(self):
        col = QVBoxLayout()
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        self.model_entry = QLineEdit()
        self.model_entry.setReadOnly(True)
        self.model_entry.setPlaceholderText("no model chosen")
        choose = QPushButton("Choose a model file ...")
        choose.clicked.connect(self.on_choose_file)
        case = QPushButton("Choose a folder ...")
        case.setToolTip("OpenFOAM models are case folders (with system/controlDict), not single files")
        case.clicked.connect(self.on_choose_case)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_entry, 1)
        model_row.addWidget(choose)
        model_row.addWidget(case)
        self.solver_label = dim("choose a model")
        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(1, os.cpu_count() or 1)
        self.threads_spin.setValue(physical_cores())
        self.threads_spin.setAccessibleName("Threads")
        threads_row = QHBoxLayout()
        threads_row.addWidget(self.threads_spin)
        threads_row.addWidget(dim("cores, used by OpenCourant and CalculiX (default: the real cores; hyperthreads "
                                  "usually make explicit runs slower)"), 1)
        model_label = QLabel("&Model")
        model_label.setBuddy(choose)
        threads_label = QLabel("&Threads")
        threads_label.setBuddy(self.threads_spin)
        grid.addWidget(model_label, 0, 0)
        grid.addLayout(model_row, 0, 1)
        grid.addWidget(dim("A model file: LS-DYNA .k/.key or Radioss _0000.rad (OpenCourant), .inp (CalculiX), "
                           "Nastran .bdf/.dat (MYSTRAN). An OpenFOAM model is a case folder: pick it with Choose a "
                           "folder."), 1, 1)
        grid.addWidget(QLabel("Solver"), 2, 0)
        grid.addWidget(self.solver_label, 2, 1)
        grid.addWidget(threads_label, 3, 0)
        grid.addLayout(threads_row, 3, 1)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)
        self.problem = Notice()                 # why a model cannot run, with the way out
        col.addWidget(self.problem)

        bar = QHBoxLayout()
        self.run_button = QPushButton("Run")
        self.run_button.setProperty("primary", True)
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(self.on_run)
        compare = QPushButton("Compare variants ...")
        compare.setToolTip("Set up a comparison of 2 to 4 variants: existing results, models to run, or runs from "
                           "this session, and make the documents in one go")
        compare.clicked.connect(self.on_compare)
        self.run_hint = dim()
        bar.addWidget(self.run_button)
        bar.addWidget(compare)
        bar.addWidget(self.run_hint, 1)
        col.addLayout(bar)
        return col

    def on_choose_file(self):
        start = os.path.dirname(self.plan.model.rstrip(os.sep)) if self.plan else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Choose a model file", start, MODEL_FILTER)
        if path:
            self.load(path)

    def on_choose_case(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose an OpenFOAM case folder", os.path.expanduser("~"))
        if folder:
            self.load(folder)

    def load(self, path):
        """Show what would run for this model (also called by the Convert page)."""
        if os.path.isdir(path) and not os.path.isfile(os.path.join(path, "system", "controlDict")):
            path = model_in_folder(path) or path
        self.model_entry.setText(path)
        self.plan = p = detect_job(path, self.install_dir())
        self.solver_label.setText(solver_text(p))
        self.solver_label.setToolTip(p.command if p.solver else "")
        if p.ok and p.notice:
            self.problem.show_message("warning", p.notice)
        elif p.ok:
            self.problem.hide()
        else:
            actions = {"install": [("Install %s" % (p.solver.name if p.solver else ""),
                                    lambda: self.show_install(self.plan.solver.tool))],
                       "convert": [("Convert this model", lambda: self.show_convert(self.plan.model))]}
            self.problem.show_message("warning" if p.action == "convert" else "error", p.problem,
                                      actions.get(p.action, []))
        busy = any(j.state == "running" for j in self.jobs)
        self.run_button.setEnabled(p.ok)
        self.run_button.setText("Add to queue" if busy else "Run")
        self.run_hint.setText("Runs after the jobs in the queue." if busy and p.ok else "")

    # ------------------------------------------------------------ queue
    def build_queue(self):
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 8, 8, 0)
        col.addWidget(QLabel("<b>Queue</b>"))
        self.queue_list = QListWidget()
        self.queue_list.setMinimumWidth(QUEUE_WIDTH)
        self.queue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.queue_list.currentItemChanged.connect(
            lambda item, _old: self.show_job(item.data(Qt.UserRole) if item else None))
        self.empty_queue = dim("No runs yet")
        col.addWidget(self.queue_list, 1)
        col.addWidget(self.empty_queue)
        return box

    def on_run(self):
        self.add_job(self.plan)
        self.load(self.plan.model)              # button text: Run / Add to queue

    def add_job(self, plan):
        """Put a run in the queue (and start it if nothing runs); returns the Job."""
        job = Job(plan, self.threads_spin.value())
        job.log = collections.deque(maxlen=LOG_LINES)
        job.partial = ""
        job.log_file = None
        self.jobs.append(job)
        row = QWidget()
        grid = QGridLayout(row)
        grid.setContentsMargins(8, 6, 4, 6)
        grid.setVerticalSpacing(1)
        name = QLabel("<b>%s</b>" % html.escape(QFontMetrics(self.font()).elidedText(
            job.name, Qt.ElideMiddle, QUEUE_WIDTH - 70)))       # bold text is wider: room for the remove button
        name.setToolTip(plan.model)
        job.state_label = QLabel()
        job.remove_button = QToolButton()
        job.remove_button.setProperty("icon_only", True)
        job.remove_button.setAutoRaise(True)
        job.remove_button.setIcon(icons.icon("x", self.icon_color, 16))
        job.remove_button.setToolTip("Take this run out of the queue")
        job.remove_button.setAccessibleName("Take %s out of the queue" % job.name)
        job.remove_button.clicked.connect(lambda: self.on_remove_job(job))
        grid.addWidget(name, 0, 0)
        grid.addWidget(job.remove_button, 0, 1, 2, 1, Qt.AlignTop)
        grid.addWidget(dim(plan.solver.name), 1, 0)
        grid.addWidget(job.state_label, 2, 0)
        grid.setColumnStretch(0, 1)
        job.item = QListWidgetItem()
        job.item.setData(Qt.UserRole, job)
        job.item.setData(Qt.AccessibleTextRole, "%s, %s" % (job.name, plan.solver.name))
        job.item.setSizeHint(QSize(QUEUE_WIDTH - 24, row.sizeHint().height()))
        self.queue_list.addItem(job.item)
        self.queue_list.setItemWidget(job.item, row)
        self.empty_queue.hide()
        self.update_row(job)
        self.queue_list.setCurrentItem(job.item)
        self.start_next()
        return job

    def on_remove_job(self, job):
        if job.state == "running":
            return
        self.jobs.remove(job)
        self.queue_list.takeItem(self.queue_list.row(job.item))
        self.empty_queue.setVisible(not self.jobs)
        if self.shown is job:
            self.show_job(None)

    def update_row(self, job):
        text, tone = STATE_TEXT[job.state]
        if job.state == "running" and job.monitor.fraction is not None:
            text = "running, %d %%" % round(job.monitor.fraction * 100)
        job.state_label.setText(text)
        set_tone(job.state_label, tone)
        job.remove_button.setVisible(job.state != "running")

    def set_icon_color(self, color):
        """The theme changed: redraw the queue's icons in its text colour."""
        self.icon_color = color
        for job in self.jobs:
            job.remove_button.setIcon(icons.icon("x", color, 16))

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
            job.log_file = open(job.log_path, "w", buffering=1)     # line by line: readable during the run
        except OSError as err:
            self.start_failed(job, argv, str(err))
            return
        job.proc = processes.start(self, argv, extra_env, cwd)
        job.proc.readyReadStandardOutput.connect(lambda: self.on_output(job))
        job.proc.finished.connect(lambda code, _status: self.finish(job, code))
        job.proc.errorOccurred.connect(lambda error: self.on_process_error(job, argv, error))
        job.state, job.started = "running", time.time()
        self.append(job, "$ %s\n" % " ".join(argv))
        self.update_row(job)
        self.timer.start()
        if self.shown is job:
            self.show_job(job)

    def on_process_error(self, job, argv, error):
        if error == QProcess.FailedToStart and job.state == "running":
            self.start_failed(job, argv, job.proc.errorString())

    def start_failed(self, job, argv, reason):
        if job.log_file:
            job.log_file.close()
            job.log_file = None
        job.proc = None
        job.state = "failed"
        job.started = job.started or time.time()
        job.ended = job.started
        job.monitor.warn("Could not start %s: %s" % (argv[0], reason))
        self.update_row(job)
        if self.shown is job:
            self.show_job(job)
        self.start_next()

    def on_output(self, job):
        text = job.partial + bytes(job.proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, job.partial = text.split("\n")
        if not lines:
            return
        chunk = "".join(line + "\n" for line in lines)
        job.log_file.write(chunk)
        for line in lines:
            job.monitor.feed(line + "\n")
        self.append(job, chunk)

    def tick(self):
        for job in self.jobs:
            if job.state == "running":
                job.monitor.poll()
                self.update_row(job)
        if self.shown is not None:
            self.refresh_details()
        if not any(j.state == "running" for j in self.jobs):
            self.timer.stop()

    def finish(self, job, returncode):
        if job.state != "running":
            return
        if job.partial:
            job.log_file.write(job.partial + "\n")
            job.monitor.feed(job.partial + "\n")
            self.append(job, job.partial + "\n")
            job.partial = ""
        job.log_file.close()
        job.log_file = None
        job.proc = None
        job.finish(returncode)
        self.update_row(job)
        if self.shown is job:
            self.show_job(job)
        self.start_next()
        ready, failed = ready_comparisons(self.comparisons, job)
        for _comparison, names in failed:
            self.status.setText("Comparison not made: %s failed. Fix the model and set it up again." % ", ".join(names))
        for comparison in ready:
            self.start_comparison(comparison)
        if self.plan:
            self.load(self.plan.model)

    def on_stop(self):
        job = self.shown
        if job is None or job.proc is None or job.state != "running":
            return
        if not job.stop_requested and request_clean_stop(job.plan):
            job.stop_requested = True
            self.stop_button.setText("Force stop")
            self.status.setText("Asked %s to stop and write its results. Force stop ends it at once."
                                % job.plan.solver.name)
            return
        job.stop_requested = True
        processes.stop(job.proc)

    def shutdown(self):
        """Window closes: end running solvers and undo stop requests."""
        self.timer.stop()
        for job in self.jobs:
            if job.state == "running" and job.proc is not None:
                processes.stop_and_wait(job.proc)
                clean_up_after_run(job.plan)
                if job.log_file:
                    job.log_file.close()

    # ------------------------------------------------------------ details of one job
    def build_details(self):
        self.details = QWidget()
        col = QVBoxLayout(self.details)
        col.setContentsMargins(12, 8, 0, 0)
        inner = QWidget()
        inner_col = QVBoxLayout(inner)
        inner_col.setContentsMargins(0, 0, 8, 0)
        self.phase_label = QLabel()
        self.phase_label.setProperty("role", "subtitle")
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Progress of the run")
        self.fields = QGridLayout()
        self.fields.setHorizontalSpacing(16)
        self.field_labels = []
        self.view_combo = QComboBox()
        self.view_combo.setAccessibleName("Graph")
        self.view_combo.currentTextChanged.connect(self.on_view_chosen)
        self.plot = Plot()
        self.warnings_label = QLabel()
        self.warnings_label.setWordWrap(True)
        self.warnings_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        set_tone(self.warnings_label, "fail")
        self.docs_question = Notice()
        self.output_button = QPushButton("Show solver output")
        self.output_button.setCheckable(True)
        self.output_button.toggled.connect(self.on_output_toggled)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setProperty("log", True)
        self.log_view.setMaximumBlockCount(LOG_LINES)
        self.log_view.setMinimumHeight(160)
        self.log_view.hide()
        for widget in (self.phase_label, self.progress):
            inner_col.addWidget(widget)
        inner_col.addLayout(self.fields)
        inner_col.addWidget(self.view_combo, 0, Qt.AlignLeft)
        for widget in (self.plot, self.warnings_label, self.docs_question):
            inner_col.addWidget(widget)
        inner_col.addWidget(self.output_button, 0, Qt.AlignLeft)
        inner_col.addWidget(self.log_view, 1)
        inner_col.addStretch(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(inner)
        col.addWidget(scroll, 1)

        self.status = dim()
        col.addWidget(self.status)
        bar = QHBoxLayout()
        self.view_button = QPushButton("Open results")
        self.view_button.clicked.connect(self.on_view_results)
        self.folder_button = QPushButton("Open folder")
        self.folder_button.clicked.connect(lambda: self.open_path(os.path.dirname(self.shown.plan.model.rstrip(os.sep))))
        self.docs_button = QPushButton("Make documents")
        self.docs_button.clicked.connect(self.on_make_documents)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.on_stop)
        for widget in (self.view_button, self.folder_button, self.docs_button):
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(self.stop_button)
        col.addLayout(bar)
        return self.details

    def on_view_chosen(self, _title):
        if self.shown is not None:
            self.refresh_details()

    def on_output_toggled(self, shown):
        self.log_view.setVisible(shown)
        self.output_button.setText("%s solver output" % ("Hide" if shown else "Show"))

    def show_job(self, job):
        self.shown = job
        self.details.setEnabled(job is not None)
        self.status.setText("")
        if job is None:
            self.phase_label.setText("No run selected")
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.set_fields([])
            self.warnings_label.hide()
            self.docs_question.hide()
            self.view_combo.hide()
            self.plot.hide()
            self.log_view.clear()
            self.stop_button.hide()
            return
        self.log_view.setPlainText("".join(job.log))
        self.log_view.moveCursor(QTextCursor.End)
        self.stop_button.setText("Force stop" if job.stop_requested else "Stop")
        self.stop_button.setVisible(job.state == "running")
        done = job.state in ("finished", "problems", "stopped", "failed")
        for widget in (self.view_button, self.docs_button):
            widget.setEnabled(done and job.state != "failed")
        if job.ask_documents:
            self.docs_question.show_message("question", "Make documents of the results (slide deck, PDF, Word, CSV)?",
                                            [("Not now", self.on_docs_later),
                                             ("Yes, choose documents", self.on_docs_yes)])
        else:
            self.docs_question.hide()
        self.refresh_details()

    def set_fields(self, rows):
        if len(self.field_labels) != len(rows):
            while self.fields.count():
                old = self.fields.takeAt(0).widget()
                old.hide()                    # deleteLater waits for the event loop; hide it now
                old.deleteLater()
            self.field_labels = []
            for i in range(len(rows)):
                key, value = dim(), QLabel()
                key.setWordWrap(False)
                value.setTextInteractionFlags(Qt.TextSelectableByMouse)
                self.fields.addWidget(key, i // 2, (i % 2) * 2)
                self.fields.addWidget(value, i // 2, (i % 2) * 2 + 1)
                self.field_labels.append((key, value))
            self.fields.setColumnStretch(3, 1)
        for (key, value), (k, v) in zip(self.field_labels, rows):
            key.setText(k)
            value.setText(str(v))

    def refresh_details(self):
        job = self.shown
        m = job.monitor
        title = {"waiting": "Waiting in the queue", "running": m.phase}.get(job.state)
        self.phase_label.setText("%s: %s" % (job.name, title or STATE_TEXT[job.state][0]))
        if job.state == "running" and m.fraction is None:
            self.progress.setRange(0, 0)                  # busy bar
        else:
            fraction = 1.0 if job.state == "finished" else (m.fraction or 0.0)
            self.progress.setRange(0, 100)
            self.progress.setValue(round(fraction * 100))
        self.set_fields([("Solver", job.plan.solver.name), ("Elapsed", format_seconds(job.elapsed)),
                         ("Time left", format_seconds(job.remaining) if job.state == "running" else "-")] + m.fields)
        self.warnings_label.setText("\n".join("Warning: " + w for w in m.warnings))
        self.warnings_label.setVisible(bool(m.warnings))
        views = list(m.views)
        shown = [self.view_combo.itemText(i) for i in range(self.view_combo.count())]
        if views != shown:
            choice = self.view_combo.currentText()
            self.view_combo.blockSignals(True)
            self.view_combo.clear()
            self.view_combo.addItems(views)
            self.view_combo.setCurrentIndex(views.index(choice) if choice in views else 0)
            self.view_combo.blockSignals(False)
        self.view_combo.setVisible(len(views) > 1)
        self.plot.setVisible(bool(m.series))
        if m.series and views:
            title = self.view_combo.currentText() if self.view_combo.currentText() in m.views else views[0]
            data, log = m.views[title]
            self.plot.show_view(title, data, log)

    def append(self, job, text):
        if not text:
            return
        job.log.extend(text.splitlines(keepends=True))
        if self.shown is job:
            self.log_view.moveCursor(QTextCursor.End)
            self.log_view.insertPlainText(text)
            self.log_view.ensureCursorVisible()

    # ------------------------------------------------------------ results and documents
    def on_view_results(self):
        job = self.shown
        self.status.setText("Preparing the results for viewing ...")
        self.view_button.setEnabled(False)

        def work():
            try:
                program, args, note = prepare_view(job.plan.solver.id, job.plan.model, self.install_dir())
            except (OSError, subprocess.SubprocessError, ValueError) as err:
                program, args, note = None, [], "Could not prepare the results: %s" % err
            self.call_in_ui.emit(lambda: self.view_ready(job, program, args, note))

        threading.Thread(target=work, daemon=True).start()

    def view_ready(self, job, program, args, note):
        self.view_button.setEnabled(True)
        if program == "xdg-open":
            self.open_path(args[0])
        elif program:
            QProcess.startDetached(program, args, job.results)
            note += "; ParaView is starting."
        elif args:                              # results converted, but no ParaView to show them
            note += ". ParaView is not installed: install it on the Install tools page to see them."
            self.show_install("paraview")
        self.status.setText(note)

    def on_docs_later(self):
        self.shown.ask_documents = False
        self.docs_question.hide()

    def on_docs_yes(self):
        self.on_docs_later()
        self.on_make_documents()

    def on_make_documents(self):
        """Documents of the selected run: choose the types first, install the tool only if needed."""
        job = self.shown
        options = DocumentsDialog(self, job.name, self.install_dir()).ask()
        if options:
            self.request_documents([(os.path.join(job.results, "run.json"), job.name)], options, job)

    def on_compare(self):
        session = [(j.name, os.path.join(j.results, "run.json")) for j in self.jobs
                   if os.path.isfile(os.path.join(j.results, "run.json"))]
        answer = CompareDialog(self, session, self.install_dir()).ask()
        if answer is None:
            return
        variants, options = answer
        jobs = [self.add_job(v["plan"]) for v in variants if v["kind"] == "run"]
        for v, job in zip([v for v in variants if v["kind"] == "run"], jobs):
            v["job"] = job
        comparison = {"variants": variants, "options": options, "jobs": jobs}
        if jobs:
            self.comparisons.append(comparison)
            self.queue_list.setCurrentItem(jobs[0].item)
            self.status.setText("Comparison set up: %d model(s) run first, then the documents are made." % len(jobs))
        else:
            self.start_comparison(comparison)

    def start_comparison(self, comparison):
        variants = [(os.path.join(v["job"].results, "run.json") if v["kind"] == "run" else v["path"], v["label"])
                    for v in comparison["variants"]]
        self.request_documents(variants, comparison["options"], None)

    def request_documents(self, variants, options, job):
        """Make the documents with the libraries this computer has; offer to install what is missing."""
        libs = best_python(self.install_dir())
        question = missing_libraries(libs, options["formats"])
        if question is None:
            self.make_documents(variants, options, job, libs.python)
            return
        possible, text = question
        box = QMessageBox(QMessageBox.Question, "Document libraries", "Some document libraries are not on this "
                          "computer", parent=self)
        box.setInformativeText(text)
        now = box.addButton("Make what is possible now", QMessageBox.ActionRole) if possible else None
        install = box.addButton("Install and make all", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if now is not None and box.clickedButton() is now:
            self.make_documents(variants, dict(options, formats=possible), job, libs.python)
        elif box.clickedButton() is install:
            self.pending_documents = (variants, options, job)
            if not self.install_tools(["reports"], self.tool_installed):
                self.pending_documents = None
                self.status.setText("Another installation is running; make the documents when it has finished.")

    def tool_installed(self):
        """The Install page has finished: documents waiting for their libraries are made."""
        if not self.pending_documents:
            return
        pending, self.pending_documents = self.pending_documents, None
        libs = best_python(self.install_dir())
        if libs.complete:
            self.status.setText("Result documents installed; making your documents ...")
            self.make_documents(*pending, python=libs.python)
        else:
            self.status.setText("The document libraries are still incomplete (missing: %s); see the Install tools "
                                "page, Show details." % ", ".join(libs.missing()))

    def make_documents(self, variants, options, job, python):
        argv = documents_command(python, MAKE_DOCUMENTS, variants, options, self.install_dir(),
                                 logo_for_documents(options.get("logo"), svg_to_png))
        what = "comparison documents" if len(variants) > 1 else "documents"
        self.status.setText("Making %s ..." % what)
        self.docs_button.setEnabled(False)

        def work():
            try:
                done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      universal_newlines=True, timeout=DOCUMENTS_TIMEOUT)
                output, code = done.stdout, done.returncode
            except (OSError, subprocess.TimeoutExpired) as err:
                output, code = str(err), 1
            self.call_in_ui.emit(lambda: self.documents_ready(job, output, code, what))

        threading.Thread(target=work, daemon=True).start()

    def documents_ready(self, job, output, code, what):
        self.docs_button.setEnabled(self.shown is not None and self.shown.state not in ("waiting", "running"))
        if job is not None:
            self.append(job, "\n" + output)
        folder = documents_folder(output)
        if code == 0 and folder:
            self.status.setText("%s written to %s" % (what.capitalize(), folder))
            self.open_path(folder)
        else:
            reason = (output.strip().splitlines() or ["no output"])[-1]
            self.status.setText("Making the %s failed: %s" % (what, reason))

    @staticmethod
    def open_path(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
