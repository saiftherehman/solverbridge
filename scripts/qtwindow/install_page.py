"""The 'Install tools' page of the Qt window.

Choose: pick a learning track (or single tools) and the folders. Progress: download.py and then
install.py run, with a bar per tool from their "@@" lines (installer/tracking.py). Remove and
Uninstall run the bash scripts, so they are offered on Linux and macOS only.
"""

import os

from PySide6.QtCore import QProcess, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import catalog
import platforms
from tool_status import describe, installed_tools, outside_note, skip_question, tool_status
from tracking import INSTALL_TEXT, STOPPED, InstallProgress, end_message

from . import processes
from .theme import set_tone

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))      # scripts/
DOWNLOAD_SCRIPT = os.path.join(HERE, "installer", "download.py")
INSTALL_SCRIPT = os.path.join(HERE, "installer", "install.py")
REMOVE_SCRIPT = os.path.join(HERE, "remove_tools.sh")
UNINSTALL_SCRIPT = os.path.join(HERE, "uninstall.sh")
TRACK_LIST_WIDTH = 300            # pixels
POLL_MS = 500                     # how often download sizes are refreshed
# Miniforge is not in tracks.conf: the scripts add it when a tool needs it
HELPER_TOOLS = {"miniforge": ("Miniforge", "conda package manager, needed by the chosen tools")}
MAINTENANCE = not platforms.WINDOWS      # remove_tools.sh and uninstall.sh are bash


def heading(text):
    label = QLabel("<b>%s</b>" % text)
    label.setContentsMargins(0, 12, 0, 0)
    return label


def dim(text):
    label = QLabel(text)
    label.setWordWrap(True)
    set_tone(label, "dim")
    return label


class InstallPage(QWidget):

    def __init__(self, open_intro):
        super().__init__()
        self.tools, self.tracks = catalog.read()
        self.open_intro = open_intro          # opens the introduction to the tools
        self.proc = None
        self.phase = "choose"     # choose, download, install, remove, uninstall, done
        self.stopped = False
        self.partial = ""
        self.after_install = None     # callback of an installation another page asked for
        self.progress = InstallProgress([], platforms.download_dir())
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.refresh)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_choose_page())
        self.stack.addWidget(self.build_progress_page())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        self.track_list.setCurrentRow(0)
        self.update_installed()

    # ------------------------------------------------------------ choose page
    def build_choose_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QHBoxLayout()
        outer.addLayout(body, 1)

        left = QVBoxLayout()
        left.setContentsMargins(16, 16, 16, 16)
        left.addWidget(QLabel("<b>What do you want to learn?</b>"))
        self.track_list = QListWidget()
        self.track_list.setFixedWidth(TRACK_LIST_WIDTH)
        self.track_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for track in self.tracks:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, track)
            item.setData(Qt.AccessibleTextRole, "%s. %s" % (track["title"], track["summary"]))
            row = QWidget()
            box = QVBoxLayout(row)
            box.setContentsMargins(10, 8, 10, 8)
            box.setSpacing(2)
            title, summary = QLabel("<b>%s</b>" % track["title"]), dim(track["summary"])
            box.addWidget(title)
            box.addWidget(summary)
            # height of the wrapped summary at the list's width
            text_width = TRACK_LIST_WIDTH - 2 * 10 - 24
            item.setSizeHint(QSize(text_width, title.sizeHint().height() + summary.heightForWidth(text_width) + 18))
            self.track_list.addItem(item)
            self.track_list.setItemWidget(item, row)
        self.track_list.currentItemChanged.connect(self.on_track_selected)
        left.addWidget(self.track_list, 1)
        guide = QLabel('<a href="introduction">Read the introduction to all tools</a>')
        guide.setTextInteractionFlags(Qt.TextBrowserInteraction)
        guide.linkActivated.connect(lambda _link: self.open_intro())
        left.addWidget(guide)
        body.addLayout(left)
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        body.addWidget(line)

        right = QWidget()
        col = QVBoxLayout(right)
        col.setContentsMargins(20, 16, 20, 16)
        self.track_title = QLabel()
        self.track_title.setProperty("role", "title")
        self.track_summary = QLabel()
        self.track_summary.setWordWrap(True)
        col.addWidget(self.track_title)
        col.addWidget(self.track_summary)
        col.addWidget(heading("Learning path"))
        self.steps = QLabel()
        self.steps.setWordWrap(True)
        col.addWidget(self.steps)

        col.addWidget(heading("Tools to download and install"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        self.tool_checks, self.status_labels, self.remove_buttons = {}, {}, {}
        for row, (tool_id, (name, desc)) in enumerate(self.tools.items()):
            check = QCheckBox(name)
            check.toggled.connect(self.update_selection_note)
            status = QLabel()
            status.setMinimumWidth(90)
            remove = QPushButton("Remove")
            remove.setFlat(True)
            remove.setAccessibleName("Remove %s" % name)
            remove.clicked.connect(lambda _checked, t=tool_id: self.on_remove_tool(t))
            remove.hide()
            grid.addWidget(check, row, 0)
            grid.addWidget(dim(desc), row, 1)
            grid.addWidget(status, row, 2)
            grid.addWidget(remove, row, 3)
            self.tool_checks[tool_id], self.status_labels[tool_id], self.remove_buttons[tool_id] = check, status, remove
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)
        col.addWidget(dim("Miniforge (conda) is added automatically when a chosen tool needs it."))
        self.outside_label = dim("")
        self.outside_label.hide()
        col.addWidget(self.outside_label)

        col.addWidget(heading("Folders"))
        folders = QGridLayout()
        self.download_entry = self.folder_row(folders, 0, "&Downloads", platforms.download_dir())
        self.install_entry = self.folder_row(folders, 1, "&Install into", platforms.install_dir())
        self.install_entry.editingFinished.connect(self.update_installed)
        col.addLayout(folders)
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(right)
        body.addWidget(scroll, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(12, 8, 12, 12)
        uninstall = QPushButton("Uninstall")
        uninstall.clicked.connect(self.on_uninstall)
        uninstall.setVisible(MAINTENANCE)
        self.selection_note = QLabel()
        self.start_button = QPushButton("Download and install")
        self.start_button.setProperty("primary", True)
        self.start_button.clicked.connect(self.on_start)
        bar.addWidget(uninstall)
        bar.addWidget(self.selection_note, 1)
        bar.addWidget(self.start_button)
        outer.addLayout(bar)
        return page

    def folder_row(self, grid, row, text, default):
        entry = QLineEdit(default)
        label = QLabel(text)
        label.setBuddy(entry)
        button = QPushButton("Choose ...")
        button.clicked.connect(lambda: self.on_choose_folder(entry))
        grid.addWidget(label, row, 0)
        grid.addWidget(entry, row, 1)
        grid.addWidget(button, row, 2)
        return entry

    def on_choose_folder(self, entry):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder", entry.text())
        if folder:
            entry.setText(folder)
            self.update_installed()

    def on_track_selected(self, item, _previous):
        if item is None:
            return
        track = item.data(Qt.UserRole)
        self.track_title.setText(track["title"])
        self.track_summary.setText(track["summary"])
        self.steps.setText("\n".join("%d.  %s" % (n, step) for n, step in enumerate(track["steps"], 1)))
        for tool_id, check in self.tool_checks.items():
            check.setChecked(tool_id in track["tools"])

    def tick(self, tool_id):
        """Tick this tool (the Run page found it missing), unless an installation is running."""
        if not self.busy() and tool_id in self.tool_checks:
            self.stack.setCurrentIndex(0)
            self.tool_checks[tool_id].setChecked(True)

    def download_dir(self):
        return self.download_entry.text().strip() or platforms.download_dir()

    def install_dir(self):
        return self.install_entry.text().strip() or platforms.install_dir()

    def statuses(self):
        install_dir = self.install_dir()
        done = installed_tools(install_dir)
        return {t: tool_status(t, install_dir, done) for t in self.tools}

    def update_installed(self):
        """Mark each tool: installed here, found elsewhere on this computer, or found but not starting."""
        statuses = self.statuses()
        for tool_id, status in statuses.items():
            text, tone, tip = describe(status, self.install_dir())
            label = self.status_labels[tool_id]
            label.setText(text)
            label.setToolTip(tip or "")
            set_tone(label, tone)
            self.remove_buttons[tool_id].setVisible(MAINTENANCE and status.state == "installed")
        note = outside_note(statuses)
        self.outside_label.setText(note or "")
        self.outside_label.setVisible(bool(note))

    def selected_tools(self):
        return [t for t, check in self.tool_checks.items() if check.isChecked()]

    def update_selection_note(self):
        n = len(self.selected_tools())
        self.selection_note.setText("%d tool%s selected" % (n, "" if n == 1 else "s"))
        self.start_button.setEnabled(n > 0)

    # ------------------------------------------------------------ progress page
    def build_progress_page(self):
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(20, 20, 20, 20)
        self.phase_label = QLabel()
        self.phase_label.setProperty("role", "title")
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.overall_bar = QProgressBar()
        self.overall_bar.setAccessibleName("Overall progress")
        col.addWidget(self.phase_label)
        col.addWidget(self.overall_bar)
        col.addWidget(self.message)
        self.rows = QGridLayout()
        self.rows.setHorizontalSpacing(16)
        self.rows_box = QWidget()
        self.rows_box.setLayout(self.rows)
        col.addWidget(self.rows_box)

        self.details_button = QPushButton("Show details (full output of the scripts)")
        self.details_button.setCheckable(True)
        self.details_button.toggled.connect(self.on_details)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setProperty("log", True)
        self.log_view.hide()
        col.addWidget(self.details_button, 0, Qt.AlignLeft)
        col.addWidget(self.log_view, 1)
        col.addStretch(0)

        bar = QHBoxLayout()
        self.back_button = QPushButton("Back")
        self.back_button.clicked.connect(self.on_back)
        self.report_button = QPushButton("Show installed commands")
        self.report_button.clicked.connect(self.on_open_report)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.on_stop)
        bar.addWidget(self.back_button)
        bar.addStretch(1)
        bar.addWidget(self.report_button)
        bar.addWidget(self.stop_button)
        col.addLayout(bar)
        return page

    def on_details(self, shown):
        self.log_view.setVisible(shown)
        self.details_button.setText("%s details (full output of the scripts)" % ("Hide" if shown else "Show"))

    def build_rows(self, tool_ids):
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.hide()                        # deleteLater waits for the event loop; hide it now
            old.deleteLater()
        names = [(t, (self.tools.get(t) or HELPER_TOOLS.get(t, (t, "")))[0]) for t in tool_ids]
        self.progress = InstallProgress(names, self.download_dir())
        self.widgets = {}
        self.rows_box.setVisible(bool(tool_ids))
        for c, text in enumerate(("Tool", "Download", "Install")):
            self.rows.addWidget(QLabel("<b>%s</b>" % text), 0, c)
        for r, (tool_id, name) in enumerate(names, 1):
            bar = QProgressBar()
            bar.setAccessibleName("Download of %s" % name)
            status = QLabel()
            status.setMinimumWidth(150)
            self.rows.addWidget(QLabel(name), r, 0)
            self.rows.addWidget(bar, r, 1)
            self.rows.addWidget(status, r, 2)
            self.widgets[tool_id] = (bar, status)
        self.rows.setColumnStretch(1, 1)

    def show_progress_page(self, phase, title):
        self.stack.setCurrentIndex(1)
        self.phase = phase
        self.phase_label.setText(title)
        self.message.setText("")
        self.stopped = False
        self.log_view.clear()
        self.back_button.hide()
        self.report_button.hide()

    # ------------------------------------------------------------ running
    def install_only(self, tool_ids, when_done):
        """Install just these tools for another page; when_done() is called when the install ends.
        False when another installation is running."""
        if self.busy():
            return False
        for tool_id, check in self.tool_checks.items():
            check.setChecked(tool_id in tool_ids)
        self.after_install = when_done
        self.on_start()
        return True

    def on_start(self):
        selection = self.selected_tools()
        statuses = self.statuses()
        question = skip_question(selection, statuses, {t: self.tools[t][0] for t in selection})
        if question is not None and self.after_install is None:     # asked for by the user, not a page
            selection = self.ask_skip(selection, *question)
            if not selection:
                return
        try:
            tool_ids = catalog.resolve(selection)
        except (OSError, catalog.UnknownChoice) as err:
            QMessageBox.warning(self, "SolverBridge", "Could not read the tool list: %s" % err)
            self.after_install = None
            return
        self.selection = selection
        self.show_progress_page("download", "Downloading")
        self.build_rows(tool_ids)
        self.stop_button.show()
        self.stop_button.setEnabled(True)
        self.run_script(DOWNLOAD_SCRIPT, selection)
        self.timer.start()
        self.refresh()

    def ask_skip(self, selection, _here, rest, text):
        """Ask once about tools already here; returns the tools to install ([] to stop)."""
        box = QMessageBox(QMessageBox.Question, "Some tools are already on this computer",
                          "Some tools are already on this computer", parent=self)
        box.setInformativeText(text)
        again = QCheckBox("Install the ones already here again anyway (SolverBridge's own copy)")
        box.setCheckBox(again)
        install = box.addButton("Install" if rest else "Nothing to install", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        install.setEnabled(bool(rest))
        again.toggled.connect(lambda on: install.setEnabled(bool(rest) or on))
        box.exec()
        if box.clickedButton() is not install:
            return []
        return selection if again.isChecked() else rest

    def run_script(self, script, args):
        self.append_log("$ %s %s\n" % (os.path.basename(script), " ".join(args)))
        self.partial = ""
        self.proc = processes.start(self, processes.script_command(script, args),
                                    {"FS_PROGRESS": "1", "DOWNLOAD_DIR": self.download_dir(),
                                     "INSTALL_PREFIX": self.install_dir()})
        self.proc.readyReadStandardOutput.connect(self.on_output)
        self.proc.finished.connect(self.on_script_end)
        self.proc.errorOccurred.connect(self.on_error)

    def on_output(self):
        text = self.partial + bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self.partial = text.split("\n")
        changed = False
        for line in lines:
            if self.progress.handle(line + "\n"):
                changed = True
            else:
                self.append_log(line + "\n")
        if changed:
            self.refresh()

    def on_error(self, error):
        if error == QProcess.FailedToStart:
            self.append_log("Could not start the script: %s\n" % self.proc.errorString())
            self.on_script_end(1, None)

    def on_script_end(self, returncode, _status=None):
        if self.partial:
            self.append_log(self.partial + "\n")
            self.partial = ""
        self.proc = None
        if self.phase == "remove":
            self.finish("Removed" if returncode == 0 else "Removing stopped with an error",
                        "Open a new terminal for the updated command list." if returncode == 0
                        else "Show details for the reason.")
        elif self.phase == "uninstall":
            if returncode == 0:
                self.finish("Uninstalled", "SolverBridge is removed. You can close this window.")
                self.back_button.hide()
            else:
                self.finish("Uninstall stopped with an error", "Show details for the reason.")
        elif self.phase == "download" and not self.stopped:
            self.progress.download_ended()
            self.phase = "install"
            self.phase_label.setText("Installing")
            self.run_script(INSTALL_SCRIPT, self.selection)
        else:
            self.finish(*(STOPPED if self.stopped else end_message(self.progress.install_ended(), returncode)))
            callback, self.after_install = self.after_install, None
            if callback:
                callback()

    def finish(self, title, message):
        self.phase = "done"
        self.timer.stop()
        self.refresh()
        self.phase_label.setText(title)
        self.message.setText(message)
        self.stop_button.hide()
        self.back_button.show()
        report = self.progress.report_path
        self.report_button.setVisible(bool(report and os.path.isfile(report)))
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(100)

    def on_stop(self):
        self.stopped = True
        self.stop_button.setEnabled(False)
        processes.stop(self.proc)

    def on_back(self):
        self.update_installed()
        self.stack.setCurrentIndex(0)
        self.phase = "choose"

    def on_open_report(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.progress.report_path))

    # ------------------------------------------------------------ remove and uninstall
    def on_remove_tool(self, tool_id):
        name = self.tools[tool_id][0]
        answer = QMessageBox.question(self, "Remove %s?" % name,
                                      "%s is deleted from %s. The other tools and the app stay. You can install it "
                                      "again at any time." % (name, self.install_dir()),
                                      QMessageBox.Cancel | QMessageBox.Yes, QMessageBox.Cancel)
        if answer == QMessageBox.Yes:
            self.start_maintenance("remove", "Removing %s" % name, REMOVE_SCRIPT, [tool_id])

    def on_uninstall(self):
        box = QMessageBox(QMessageBox.Question, "Uninstall SolverBridge?", "Uninstall SolverBridge?", parent=self)
        box.setInformativeText("The app, its menu entry and the solverbridge command are removed. "
                               "Folders that existed before this setup are always kept.")
        options = QWidget()
        rows = QVBoxLayout(options)
        tools = QCheckBox("Also remove the installed tools (%s)" % self.install_dir())
        downloads = QCheckBox("Also remove the downloads (%s)" % self.download_dir())
        for check in (tools, downloads):
            check.setChecked(True)
            rows.addWidget(check)
        box.layout().addWidget(options, box.layout().rowCount(), 0, 1, box.layout().columnCount())
        uninstall = box.addButton("Uninstall", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is uninstall:
            args = ["--yes"] + ([] if tools.isChecked() else ["--keep-tools"]) \
                + ([] if downloads.isChecked() else ["--keep-downloads"])
            self.start_maintenance("uninstall", "Uninstalling", UNINSTALL_SCRIPT, args)

    def start_maintenance(self, phase, title, script, args):
        """Run remove_tools.sh or uninstall.sh on the progress page (no tool table, no Stop)."""
        self.show_progress_page(phase, title)
        self.build_rows([])
        self.stop_button.hide()
        self.overall_bar.setRange(0, 0)               # busy until the script ends
        self.message.setText("Removing files ...")
        self.run_script(script, args)

    # ------------------------------------------------------------ display
    def refresh(self):
        if not self.progress.states:
            return
        for tool_id, state in self.progress.states.items():
            bar, status = self.widgets[tool_id]
            fraction, text = self.progress.download_view(state)
            if fraction is None:
                bar.setRange(0, 0)                    # size unknown: busy bar
            else:
                bar.setRange(0, 1000)
                bar.setValue(round(fraction * 1000))
            bar.setFormat(text)
            bar.setTextVisible(True)
            text, tone = INSTALL_TEXT[state.inst]
            status.setText(text)
            set_tone(status, tone)
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(round(self.progress.overall() * 100))

    def append_log(self, text):
        self.log_view.moveCursor(QTextCursor.End)
        self.log_view.insertPlainText(text)
        self.log_view.ensureCursorVisible()

    def busy(self):
        return self.proc is not None

    def shutdown(self):
        self.timer.stop()
        processes.stop_and_wait(self.proc)
