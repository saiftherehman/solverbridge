"""The Qt main window: three sections (Install tools, Convert a model, Run a simulation) switched in
the top bar, with the Theme, Manual and About buttons on the right.
"""

import os

from PySide6.QtCore import QSettings, QSize, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

import platforms

from . import icons, theme
from .about_dialog import AboutDialog
from .convert_page import ConvertPage
from .install_page import InstallPage
from .run_page import RunPage

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))   # project folder
LOGO = os.path.join(ROOT, "assets", "logo.svg")
INTRO_GUIDE = os.path.join(ROOT, "docs", "SolverBridge_Introduction.html")
MANUAL = os.path.join(ROOT, "docs", "SolverBridge_Manual.html")      # built from docs/src
SETTINGS_FILE = os.path.join(platforms.CONFIG_DIR, "window.ini")
ICON_SIZE = 20                   # pixels, top bar buttons
THEME_ICONS = {"light": "sun", "dark": "moon", "system": "monitor"}
THEME_ORDER = ("light", "dark", "system")
THEME_TIPS = {"light": "Light", "dark": "Dark", "system": "Follow the system's light or dark setting"}
SECTIONS = (("install", "Install tools"), ("convert", "Convert a model"), ("run", "Run a simulation"))


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("SolverBridge")
        self.setWindowIcon(QIcon(LOGO))
        self.resize(1000, 780)
        self.settings = QSettings(SETTINGS_FILE, QSettings.IniFormat)

        self.pages = QStackedWidget()
        self.install_page = InstallPage(lambda: self.open_guide(INTRO_GUIDE))
        self.convert_page = ConvertPage(self.install_page.install_dir, self.show_run)
        self.run_page = RunPage(self.install_page.install_dir, self.show_install_tool, self.show_convert,
                                self.install_only)
        self.page_index = {}
        for key, widget in (("install", self.install_page), ("convert", self.convert_page),
                            ("run", self.run_page)):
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

        self.theme_button = QToolButton()
        self.theme_button.setPopupMode(QToolButton.InstantPopup)
        # the choice: a row of three icon buttons under the theme button
        self.theme_menu = QMenu(self.theme_button)
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 6, 6, 6)
        group = QButtonGroup(row_widget)
        self.theme_choices = {}
        for key in THEME_ORDER:
            choice = QToolButton()
            choice.setCheckable(True)
            choice.setProperty("icon_only", True)
            choice.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
            choice.setToolTip(THEME_TIPS[key])
            choice.setAccessibleName(THEME_TIPS[key])
            choice.clicked.connect(lambda _checked, k=key: self.on_theme_choice(k))
            group.addButton(choice)
            row_layout.addWidget(choice)
            self.theme_choices[key] = choice
        action = QWidgetAction(self.theme_menu)
        action.setDefaultWidget(row_widget)
        self.theme_menu.addAction(action)
        self.theme_button.setMenu(self.theme_menu)
        self.manual_button = QToolButton()
        self.manual_button.setToolTip("Manual (F1)")
        self.manual_button.setAccessibleName("Manual")
        self.manual_button.clicked.connect(self.open_manual)
        self.about_button = QToolButton()
        self.about_button.setToolTip("About SolverBridge: version, links and the licence of each tool")
        self.about_button.setAccessibleName("About SolverBridge")
        self.about_button.clicked.connect(lambda: AboutDialog(self, LOGO, self.open_manual).exec())
        for button in (self.theme_button, self.manual_button, self.about_button):
            button.setProperty("icon_only", True)
            button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
            button.setAutoRaise(True)
            row.addWidget(button)
        return bar

    # ------------------------------------------------------------ sections
    def show_section(self, key):
        self.pages.setCurrentIndex(self.page_index[key])
        getattr(self, "%s_button" % key).setChecked(True)

    def show_convert(self, path):
        self.convert_page.set_model(path)
        self.show_section("convert")

    def show_run(self, path):
        self.run_page.load(path)
        self.show_section("run")

    def show_install_tool(self, tool_id):
        """Install tools page with this tool ticked (the Run page found it missing)."""
        self.install_page.tick(tool_id)
        self.show_section("install")

    def install_only(self, tool_ids, when_done):
        """The Run page needs these tools (document libraries): install them on the Install page."""
        if not self.install_page.install_only(tool_ids, when_done):
            return False
        self.show_section("install")
        return True

    # ------------------------------------------------------------ theme and manual
    def on_theme_choice(self, mode):
        self.theme_menu.close()
        self.choose_theme(mode)

    def choose_theme(self, mode):
        self.settings.setValue("theme", mode)
        self.apply_theme(mode)

    def apply_theme(self, mode):
        self.mode = mode if mode in dict(theme.MODES) else "system"
        theme.apply(QApplication.instance(), self.mode)
        color = theme.COLORS[theme.resolve(self.mode)]["text"]
        for key, choice in self.theme_choices.items():
            choice.setChecked(key == self.mode)
            choice.setIcon(icons.icon(THEME_ICONS[key], color, ICON_SIZE))
        name = dict(theme.MODES)[self.mode]
        self.theme_button.setIcon(icons.icon(THEME_ICONS[self.mode], color, ICON_SIZE))
        self.theme_button.setToolTip("Theme: %s (light, dark or follow the system)" % name)
        self.theme_button.setAccessibleName("Theme: %s" % name)
        self.manual_button.setIcon(icons.icon("book-open", color, ICON_SIZE))
        self.about_button.setIcon(icons.icon("info", color, ICON_SIZE))
        self.run_page.set_icon_color(color)

    def guide_copy(self, path):
        """A copy of a guide that opens in the window's theme. Opened as a plain file, the desktop
        hands it to a sandboxed browser (snap, Flatpak) even from a hidden folder; an address with
        ?theme= added would be passed as a web address the browser cannot read there."""
        with open(path) as f:
            text = f.read().replace("<head>", '<head><script>window.SB_THEME = "%s";</script>' % self.mode, 1)
        folder = os.path.join(platforms.CONFIG_DIR, "guides")
        os.makedirs(folder, exist_ok=True)
        copy = os.path.join(folder, os.path.basename(path))
        with open(copy, "w") as f:
            f.write(text)
        return copy

    def open_guide(self, path):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.guide_copy(path)))
        except OSError:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))      # no copy: the guide as it is

    def open_manual(self):
        self.open_guide(MANUAL)

    def closeEvent(self, event):
        self.install_page.shutdown()
        self.convert_page.shutdown()
        self.run_page.shutdown()
        super().closeEvent(event)
