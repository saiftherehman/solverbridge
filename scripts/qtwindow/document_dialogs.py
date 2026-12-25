"""The documents dialogs of the Run page: documents of one run, and a comparison of 2 to 4 variants.

Both share DocumentOptions: document types (with the libraries each still needs), an optional slide
template, optional author details and logo, the optional credit line, and whether to remember them.
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QToolButton, QVBoxLayout,
                               QWidget)

from doc_libs import best_python
from doc_settings import AUTHOR_FIELDS, DOC_FORMATS, MAX_VARIANTS, load_document_settings, save_document_settings
from imports import NoResults, summary_for
from solvers import detect_job, job_name

from .theme import set_tone

MODEL_FILTER = ("Models (*.k *.key *.dyn *_0000.rad *.inp *.bdf *.dat *.nas *.pc *.msh *.cas *.ccm controlDict);;"
                "All files (*)")
DIALOG_WIDTH = 700                # pixels
RESULTS_FILTER = "Models and run summaries (*.k *.key *.dyn *.rad *.inp *.bdf *.dat *.nas run.json);;All files (*)"


def heading(text):
    label = QLabel("<b>%s</b>" % text)
    label.setContentsMargins(0, 8, 0, 0)
    return label


def dim(text):
    label = QLabel(text)
    label.setWordWrap(True)
    set_tone(label, "dim")
    return label


def scrolling(dialog):
    """(content layout, outer layout) of a dialog whose content scrolls when the screen is too short."""
    outer = QVBoxLayout(dialog)
    dialog.content = QWidget()
    col = QVBoxLayout(dialog.content)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setWidget(dialog.content)
    outer.addWidget(scroll, 1)
    return col, outer


def fit(dialog):
    """Size the dialog to its content, no taller than the screen allows."""
    screen = dialog.screen().availableGeometry().height() - 80 if dialog.screen() else 800
    content = dialog.content.sizeHint()
    dialog.resize(max(DIALOG_WIDTH, content.width() + 40), min(content.height() + 70, screen))


def svg_to_png(svg, height, png):
    """Draw an SVG logo to a PNG of this height for the document libraries."""
    renderer = QSvgRenderer(svg)
    if not renderer.isValid():
        return False
    size = renderer.defaultSize()
    width = max(1, round(size.width() * height / max(1, size.height())))
    image = QImage(width, height, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return image.save(png, "PNG")


class FileRow(QWidget):
    """A path field with a Choose and a clear button (template, logo, output folder)."""

    def __init__(self, title, file_filter, clear_text, folder=False, path=""):
        super().__init__()
        self.title, self.file_filter, self.folder = title, file_filter, folder
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.entry = QLineEdit(path if path and os.path.exists(path) else "")
        self.entry.setReadOnly(True)
        self.entry.setPlaceholderText("none")
        choose = QPushButton("Choose ...")
        choose.clicked.connect(self.choose)
        clear = QPushButton(clear_text)
        clear.clicked.connect(self.entry.clear)
        row.addWidget(self.entry, 1)
        row.addWidget(choose)
        row.addWidget(clear)

    def choose(self):
        start = os.path.dirname(self.entry.text()) if self.entry.text() else os.path.expanduser("~")
        if self.folder:
            path = QFileDialog.getExistingDirectory(self, self.title, start)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self.title, start, self.file_filter)
        if path:
            self.entry.setText(path)

    def path(self):
        return self.entry.text() or None


class DocumentOptions(QWidget):

    def __init__(self, on_change, install_dir):
        super().__init__()
        self.settings = load_document_settings()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(heading("Documents to make"))
        self.checks = {}
        libs = best_python(install_dir)
        for key, label in DOC_FORMATS:
            missing = libs.missing_for(key)
            check = QCheckBox(label + ("   (needs %s, not on this computer)" % ", ".join(missing) if missing else ""))
            check.setChecked(key in self.settings.get("formats", [k for k, _ in DOC_FORMATS]))
            check.toggled.connect(on_change)
            col.addWidget(check)
            self.checks[key] = check
        if not libs.complete:
            col.addWidget(dim("Not on this computer: %s%s. Choose what you need anyway: when you press the button "
                              "below, SolverBridge offers to install them or to make what is possible now."
                              % (", ".join(libs.missing()), "" if libs.plots else "; matplotlib draws the plots")))

        col.addWidget(heading("Slide template (optional)"))
        self.template = FileRow("Choose a PowerPoint template", "PowerPoint (*.pptx *.potx)", "No template",
                                path=self.settings.get("template") or "")
        col.addWidget(self.template)
        col.addWidget(dim("Without a template the deck uses a plain white layout."))

        col.addWidget(heading("Your details (optional, shown on the title page)"))
        form = QFormLayout()
        self.entries = {}
        for key, label in AUTHOR_FIELDS:
            entry = QLineEdit(self.settings.get("author", {}).get(key, ""))
            form.addRow(label, entry)
            self.entries[key] = entry
        self.logo = FileRow("Choose a logo or picture", "Images (*.png *.jpg *.jpeg *.svg)", "No logo",
                            path=self.settings.get("logo") or "")
        form.addRow("Logo", self.logo)
        col.addLayout(form)
        col.addWidget(dim("Shown on the title page and small in the footer of every page; your details and the logo "
                          "are all optional."))
        self.credit = QCheckBox('Credit SolverBridge (a small "Made with SolverBridge" line on the title page)')
        self.credit.setChecked(self.settings.get("credit", False))
        self.remember = QCheckBox("Remember these choices on this computer")
        self.remember.setChecked(self.settings.get("remember", True))
        col.addWidget(self.credit)
        col.addWidget(self.remember)

    def any_format(self):
        return any(c.isChecked() for c in self.checks.values())

    def values(self):
        return {"formats": [k for k, c in self.checks.items() if c.isChecked()],
                "template": self.template.path(),
                "logo": self.logo.path(),
                "credit": self.credit.isChecked(),
                "author": {k: e.text().strip() for k, e in self.entries.items() if e.text().strip()},
                "remember": self.remember.isChecked()}

    def save(self, values):
        save_document_settings(values if values["remember"] else {"remember": False})


class DocumentsDialog(QDialog):
    """Documents of one run."""

    def __init__(self, parent, name, install_dir):
        super().__init__(parent)
        self.setWindowTitle("Make documents: %s" % name)
        col, outer = scrolling(self)
        self.options = DocumentOptions(self.update_ok, install_dir)
        col.addWidget(self.options)
        col.addWidget(dim("To compare this run with other variants, use Compare variants on the Run page."))
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = self.buttons.addButton("Make documents", QDialogButtonBox.AcceptRole)
        self.ok.setProperty("primary", True)
        self.ok.setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)
        self.update_ok()
        fit(self)

    def update_ok(self):
        self.ok.setEnabled(self.options.any_format())

    def ask(self):
        if self.exec() != QDialog.Accepted:
            return None
        values = self.options.values()
        self.options.save(values)
        return values


class CompareDialog(QDialog):
    """Set up a comparison in one go: 2 to 4 variants, each from existing results (no new run), a model
    to run first, or a run from this session; then the document options."""

    KINDS = {"results": "existing results", "run": "will be run first", "session": "run from this session"}

    def __init__(self, parent, session, install_dir):
        super().__init__(parent)
        self.setWindowTitle("Compare variants")
        self.install_dir = install_dir
        self.variants = []            # dicts: kind, path, plan, entry, row, letter
        col, outer = scrolling(self)
        col.addWidget(heading("Variants (2 to %d)" % MAX_VARIANTS))
        col.addWidget(dim('Add the variants one by one. Results you already have are used as they are, nothing is '
                          'run again: choose the model file (or OpenFOAM case) with its results next to it, or its '
                          '<name>_results folder. Models without results are run first. The first variant is the '
                          'reference; name each one, for example "t = 1.0 mm".'))
        self.variant_box = QVBoxLayout()
        col.addLayout(self.variant_box)

        add = QPushButton("Add a variant")
        menu = QMenu(add)
        for text, kind, folder in (("Existing results: model file or run.json ...", "results", False),
                                   ("Existing results: OpenFOAM case or _results folder ...", "results", True),
                                   ("Model to run: model file ...", "run", False),
                                   ("Model to run: OpenFOAM case folder ...", "run", True)):
            menu.addAction(text, lambda k=kind, f=folder: self.choose(k, f))
        for name, path in session:
            menu.addAction("Run from this session: %s" % name, lambda p=path, n=name: self.add("session", p, None, n))
        add.setMenu(menu)
        col.addWidget(add, 0, Qt.AlignLeft)
        self.note = QLabel()
        self.note.setWordWrap(True)
        set_tone(self.note, "fail")
        col.addWidget(self.note)

        col.addWidget(heading("Save the comparison in (optional)"))
        self.out = FileRow("Folder for the comparison documents", "", "Default folder", folder=True)
        col.addWidget(self.out)
        col.addWidget(dim("Without a folder: the folder that holds all variants (also when they are in its "
                          "subfolders), otherwise the latest variant's folder."))
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        col.addWidget(line)
        self.options = DocumentOptions(self.update_ok, install_dir)
        col.addWidget(self.options)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = buttons.addButton("Make comparison", QDialogButtonBox.AcceptRole)
        self.ok.setProperty("primary", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.update_ok()
        fit(self)

    def choose(self, kind, folder):
        title = {("results", False): "Choose a model file with results next to it, or a run.json",
                 ("results", True): "Choose an OpenFOAM case or a <name>_results folder",
                 ("run", False): "Choose a model to run", ("run", True): "Choose an OpenFOAM case folder to run"}
        if folder:
            path = QFileDialog.getExistingDirectory(self, title[(kind, folder)], os.path.expanduser("~"))
        else:
            path, _ = QFileDialog.getOpenFileName(self, title[(kind, folder)], os.path.expanduser("~"),
                                                  RESULTS_FILTER if kind == "results" else MODEL_FILTER)
        if not path:
            return
        if kind == "results":
            try:
                run, run_json = summary_for(path, self.install_dir)
            except NoResults as err:
                self.note.setText(str(err))
                return
            self.add("results", run_json, None, run["name"])
        else:
            plan = detect_job(path, self.install_dir)
            if not plan.ok:
                self.note.setText(plan.problem)
                return
            self.add("run", plan.model, plan, job_name(plan.model))

    def add(self, kind, path, plan, name):
        self.note.setText("")
        if any(v["path"] == path for v in self.variants):
            self.note.setText("%s is already in the list." % name)
            return
        if len(self.variants) >= MAX_VARIANTS:
            self.note.setText("A comparison takes at most %d variants." % MAX_VARIANTS)
            return
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        letter = QLabel(chr(65 + len(self.variants)))
        letter.setFixedWidth(18)
        entry = QLineEdit(name)
        entry.setAccessibleName("Name of variant %s" % letter.text())
        entry.setMinimumWidth(160)
        kind_label = dim(self.KINDS[kind])
        kind_label.setWordWrap(False)
        where = dim(path)
        where.setWordWrap(False)
        where.setToolTip(path)
        where.setMinimumWidth(80)
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        remove = QToolButton()
        remove.setText("Remove")
        remove.setToolTip("Take this variant out")
        for widget, stretch in ((letter, 0), (entry, 0), (kind_label, 0), (where, 1), (remove, 0)):
            line.addWidget(widget, stretch)
        variant = {"kind": "run" if kind == "run" else "results", "path": path, "plan": plan, "entry": entry,
                   "row": row, "letter": letter}
        remove.clicked.connect(lambda: self.remove(variant))
        self.variant_box.addWidget(row)
        self.variants.append(variant)
        self.update_ok()

    def remove(self, variant):
        variant["row"].deleteLater()
        self.variants.remove(variant)
        for i, v in enumerate(self.variants):
            v["letter"].setText(chr(65 + i))
        self.update_ok()

    def update_ok(self):
        self.ok.setEnabled(len(self.variants) >= 2 and self.options.any_format())

    def ask(self):
        if self.exec() != QDialog.Accepted:
            return None
        values = dict(self.options.values(), out=self.out.path())
        variants = [{"kind": v["kind"], "path": v["path"], "plan": v["plan"],
                     "label": v["entry"].text().strip() or chr(65 + i)} for i, v in enumerate(self.variants)]
        self.options.save({k: v for k, v in values.items() if k != "out"})    # the folder is per comparison
        return variants, values
