"""The Qt main window: three sections (Install tools, Convert a model, Run a simulation) switched in
the top bar, with the Theme, Manual and About buttons on the right.

The Install and Run sections are still in the GTK window; they move here next.
"""

import os

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QActionGroup, QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

import platforms

from . import theme
from .about_dialog import AboutDialog
from .convert_page import ConvertPage

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))   # project folder
LOGO = os.path.join(ROOT, "assets", "logo.svg")
MANUAL = os.path.join(ROOT, "docs", "SolverBridge_Introduction.html")    # until the manual exists
SETTINGS_FILE = os.path.join(platforms.CONFIG_DIR, "window.ini")
SECTIONS = (("install", "Install tools"), ("convert", "Convert a model"), ("run", "Run a simulation"))


def not_here_yet(what):
    label = QLabel("%s is not in this window yet. Until it is, use the current window: "
                   "start solverbridge from the applications menu or a terminal." % what)
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignCenter)
    theme.set_tone(label, "dim")
    return label


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("SolverBridge")
        self.setWindowIcon(QIcon(LOGO))
        self.resize(1000, 780)
        self.settings = QSettings(SETTINGS_FILE, QSettings.IniFormat)

        self.pages = QStackedWidget()
        self.convert_page = ConvertPage(platforms.install_dir, self.show_run)
        self.page_index = {}
        for key, widget in (("install", not_here_yet("Installing tools")), ("convert", self.convert_page),
                            ("run", not_here_yet("Running a simulation"))):
            self.page_index[key] = self.pages.addWidget(widget)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.build_top_bar())
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)

        QShortcut(QKeySequence.HelpContents, self, self.open_manual)      # F1
        self.apply_theme(self.settings.value("theme", "system"))
        QApplication.styleHints().colorSchemeChanged.connect(lambda _scheme: self.apply_theme(self.mode))
        self.show_section("install")

    def build_top_bar(self):
        bar = QWidget()
        bar.setObjectName("topbar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 12, 8)
        logo = QLabel()
        logo.setPixmap(QIcon(LOGO).pixmap(28, 28))
        logo.setAccessibleName("SolverBridge logo")
        row.addWidget(logo)
        row.addStretch(1)

        self.section_buttons = QButtonGroup(self)
        self.section_buttons.setExclusive(True)
        for key, text in SECTIONS:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setProperty("section", True)
            button.clicked.connect(lambda _checked, k=key: self.show_section(k))
            self.section_buttons.addButton(button)
            row.addWidget(button)
            setattr(self, "%s_button" % key, button)
        row.addStretch(1)

        self.theme_button = QPushButton()
        self.theme_button.setToolTip("Light or dark window, or follow the system")
        menu = QMenu(self.theme_button)
        group = QActionGroup(menu)
        self.theme_actions = {}
        for key, text in theme.MODES:
            action = menu.addAction(text)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked, k=key: self.choose_theme(k))
            group.addAction(action)
            self.theme_actions[key] = action
        self.theme_button.setMenu(menu)
        manual = QPushButton("Manual")
        manual.setToolTip("Open the manual (F1)")
        manual.clicked.connect(self.open_manual)
        about_button = QPushButton("About")
        about_button.setToolTip("Version, links and the licence of each tool")
        about_button.clicked.connect(lambda: AboutDialog(self, LOGO).exec())
        for widget in (self.theme_button, manual, about_button):
            row.addWidget(widget)
        return bar

    # ------------------------------------------------------------ sections
    def show_section(self, key):
        self.pages.setCurrentIndex(self.page_index[key])
        getattr(self, "%s_button" % key).setChecked(True)

    def show_convert(self, path):
        self.convert_page.set_model(path)
        self.show_section("convert")

    def show_run(self, _path):
        self.show_section("run")

    # ------------------------------------------------------------ theme and manual
    def choose_theme(self, mode):
        self.settings.setValue("theme", mode)
        self.apply_theme(mode)

    def apply_theme(self, mode):
        self.mode = mode if mode in dict(theme.MODES) else "system"
        theme.apply(QApplication.instance(), self.mode)
        self.theme_actions[self.mode].setChecked(True)
        self.theme_button.setText("Theme: %s" % dict(theme.MODES)[self.mode])

    def open_manual(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(MANUAL))

    def closeEvent(self, event):
        self.convert_page.shutdown()
        super().closeEvent(event)
