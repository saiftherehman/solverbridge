"""The 'Convert a model' page of the Qt window.

Pick a model file, see the detected format, choose the free solver, convert, and read the report.
The work is done by converter/convert_model.py, the same command as 'solverbridge --convert'; it
runs as a QProcess, so the window stays responsive and nothing here depends on the system.
"""

import os
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from choices import finished_folder, read_targets, supported_text

from .theme import set_tone

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))      # scripts/
CONVERTER = os.path.join(HERE, "converter", "convert_model.py")
TARGETS_TIMEOUT_MS = 30000        # reading the format of a large deck


class ConvertPage(QWidget):

    def __init__(self, install_dir, show_run):
        super().__init__()
        self.install_dir = install_dir          # function: the install folder
        self.show_run = show_run                # callback(folder): run the converted model
        self.proc = None
        self.out_dir = None
        self.model_path = None
        self.partial = ""                       # output after the last full line

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Convert a model to a free solver")
        title.setProperty("role", "title")
        intro = QLabel("Run models made for LS-DYNA, Abaqus, Nastran, PAM-CRASH or Fluent in a free solver. The "
                       "converted model is written next to the original, with a report of what was converted, what "
                       "was changed and what still needs manual work.")
        intro.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        self.file_entry = QLineEdit()
        self.file_entry.setReadOnly(True)
        self.file_entry.setPlaceholderText("no model chosen")
        choose = QPushButton("Choose a model file ...")
        choose.clicked.connect(self.on_choose)
        file_row = QHBoxLayout()
        file_row.addWidget(self.file_entry, 1)
        file_row.addWidget(choose)
        self.format_label = QLabel("choose a file")
        set_tone(self.format_label, "dim")
        self.target_combo = QComboBox()
        self.check_box = QCheckBox("Check the converted model with the solver (recommended)")
        self.check_box.setChecked(True)
        model_label = QLabel("&Model file")
        model_label.setBuddy(choose)
        target_label = QLabel("Convert &to")
        target_label.setBuddy(self.target_combo)
        grid.addWidget(model_label, 0, 0)
        grid.addLayout(file_row, 0, 1)
        grid.addWidget(QLabel("Format"), 1, 0)
        grid.addWidget(self.format_label, 1, 1)
        grid.addWidget(target_label, 2, 0)
        grid.addWidget(self.target_combo, 2, 1)
        grid.addWidget(self.check_box, 3, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        bar = QHBoxLayout()
        self.convert_button = QPushButton("Convert")
        self.convert_button.setProperty("primary", True)
        self.convert_button.setEnabled(False)
        self.convert_button.clicked.connect(self.on_convert)
        self.folder_button = QPushButton("Open result folder")
        self.folder_button.setEnabled(False)
        self.folder_button.clicked.connect(self.on_open_folder)
        self.run_button = QPushButton("Run the converted model")
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(lambda: self.show_run(self.out_dir))
        self.status = QLabel()
        for widget in (self.convert_button, self.folder_button, self.run_button):
            bar.addWidget(widget)
        bar.addWidget(self.status, 1)
        layout.addLayout(bar)

        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setProperty("log", True)
        self.report_view.setPlainText(supported_text())
        layout.addWidget(self.report_view, 1)

    # ------------------------------------------------------------ actions
    def on_choose(self):
        start = os.path.dirname(self.model_path) if self.model_path else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Choose a model file", start)
        if path:
            self.set_model(path)

    def set_model(self, path):
        """Pre-select a model (the Run page sends models that need converting)."""
        self.model_path = path
        self.file_entry.setText(path)
        self.target_combo.clear()
        self.convert_button.setEnabled(False)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.start(sys.executable, [CONVERTER, path, "--targets"])
        if not proc.waitForFinished(TARGETS_TIMEOUT_MS):
            proc.kill()
            self.format_label.setText("Could not read the model's format (no answer from the converter).")
            return
        out = bytes(proc.readAll()).decode("utf-8", "replace")
        if proc.exitCode() != 0:
            lines = out.strip().splitlines()
            self.format_label.setText(lines[-1] if lines else "Could not read the model's format.")
            return
        format_name, targets = read_targets(out)
        self.format_label.setText(format_name)
        for key, name in targets:
            self.target_combo.addItem(name, key)
        self.convert_button.setEnabled(bool(targets))

    def on_convert(self):
        args = [CONVERTER, self.model_path, "--to", self.target_combo.currentData()]
        if self.check_box.isChecked():
            args.append("--check")
        env = QProcessEnvironment.systemEnvironment()
        env.insert("FS_PROGRESS", "1")
        env.insert("INSTALL_PREFIX", self.install_dir())
        self.report_view.clear()
        for widget in (self.convert_button, self.folder_button, self.run_button):
            widget.setEnabled(False)
        self.status.setText("Converting ...")
        set_tone(self.status, None)
        self.out_dir = None
        self.partial = ""
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.on_output)
        self.proc.finished.connect(self.on_end)
        self.proc.errorOccurred.connect(self.on_error)
        self.proc.start(sys.executable, args)

    def on_output(self):
        text = self.partial + bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self.partial = text.split("\n")
        for line in lines:
            folder = finished_folder(line)
            if folder:
                self.out_dir = folder
            else:
                self.report_view.appendPlainText(line)

    def on_end(self, returncode, _status):
        if self.partial:
            self.report_view.appendPlainText(self.partial)
        self.proc = None
        self.convert_button.setEnabled(True)
        if returncode == 0 and self.out_dir:
            self.status.setText("Done. The report is also saved as REPORT.txt in the result folder.")
            set_tone(self.status, "ok")
            self.folder_button.setEnabled(True)
            self.run_button.setEnabled(True)
        else:
            self.status.setText("The conversion stopped with an error, see the text below.")
            set_tone(self.status, "fail")

    def on_error(self, error):
        if error == QProcess.FailedToStart:
            self.proc = None
            self.convert_button.setEnabled(True)
            self.status.setText("The converter could not start.")
            set_tone(self.status, "fail")

    def on_open_folder(self):
        if self.out_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.out_dir))

    def shutdown(self):
        if self.proc is not None:
            self.proc.kill()
            self.proc.waitForFinished(2000)
