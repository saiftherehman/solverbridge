"""Light and dark colours of the Qt window and the System / Light / Dark choice.

The window uses Qt's Fusion style with its own palette, so it looks the same on Linux and Windows.
"System" follows the operating system's setting, also when it changes while the window is open.
Labels get a tone (dim, run, ok, fail: the shared style keys) through set_tone().
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from . import icons

MODES = (("system", "System"), ("light", "Light"), ("dark", "Dark"))

# text colours meet WCAG AA (4.5:1) on their window and base colours, control borders 3:1
COLORS = {
    "light": {"window": "#f4f3f1", "base": "#ffffff", "alt": "#f8f8f7", "text": "#1d2733", "dim": "#56606c",
              "line": "#cdd3da", "control": "#76808c", "button": "#e9e8e5", "accent": "#1f5fa8", "on_accent": "#ffffff",
              "ok": "#2e7d32", "fail": "#c62828", "run": "#1f5fa8", "link": "#1f5fa8", "warn": "#a15c00"},
    "dark": {"window": "#25282c", "base": "#1c1f22", "alt": "#212428", "text": "#e6e8eb", "dim": "#a7afb9",
             "line": "#40464d", "control": "#8d96a0", "button": "#33373c", "accent": "#6aa5e6", "on_accent": "#0e1620",
             "ok": "#81c784", "fail": "#ef9a9a", "run": "#90caf9", "link": "#90caf9", "warn": "#f2b45a"},
}

STYLE_SHEET = """
QLabel[tone="dim"] { color: %(dim)s; }
QLabel[tone="ok"] { color: %(ok)s; }
QLabel[tone="fail"] { color: %(fail)s; }
QLabel[tone="run"] { color: %(run)s; }
QLabel[role="title"] { font-size: 16pt; font-weight: 600; }
QLabel[role="subtitle"] { font-size: 13pt; font-weight: 600; }
QWidget#topbar { background: %(window)s; border-bottom: 1px solid %(line)s; }
QPushButton[section="true"] { border: 1px solid %(line)s; padding: 5px 14px; background: %(button)s; }
QPushButton[section="true"]:checked { background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; }
QPushButton[primary="true"] { background: %(accent)s; color: %(on_accent)s; border: 1px solid %(accent)s;
                              padding: 5px 14px; border-radius: 3px; }
QPushButton[primary="true"]:disabled { background: %(button)s; color: %(dim)s; border-color: %(line)s; }
QListWidget::item:selected { background: %(button)s; border-left: 3px solid %(accent)s; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid %(control)s; border-radius: 3px;
                       background: %(base)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url(%(check)s); }
QCheckBox::indicator:disabled { border-color: %(line)s; }
QToolButton[icon_only="true"] { border: 1px solid transparent; border-radius: 4px; padding: 4px; }
QToolButton[icon_only="true"]:hover { border-color: %(line)s; background: %(button)s; }
QToolButton[icon_only="true"]:checked { border-color: %(accent)s; background: %(button)s; }
QToolButton[icon_only="true"]::menu-indicator { image: none; width: 0; }
QFrame[notice="error"] { background: %(alt)s; border: 1px solid %(line)s; border-left: 4px solid %(fail)s; }
QFrame[notice="warning"] { background: %(alt)s; border: 1px solid %(line)s; border-left: 4px solid %(warn)s; }
QFrame[notice="question"] { background: %(alt)s; border: 1px solid %(line)s; border-left: 4px solid %(accent)s; }
QPlainTextEdit[log="true"] { font-family: "DejaVu Sans Mono", Consolas, monospace; font-size: 10pt; }
"""


def resolve(mode):
    """"light" or "dark" for a mode; "system" asks the operating system (light when it does not say)."""
    if mode in ("light", "dark"):
        return mode
    return "dark" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"


def apply(app, mode):
    """Colour the whole application for a mode (system, light or dark)."""
    c = COLORS[resolve(mode)]
    pal = QPalette()
    for role, key in ((QPalette.Window, "window"), (QPalette.WindowText, "text"), (QPalette.Base, "base"),
                      (QPalette.AlternateBase, "alt"), (QPalette.Text, "text"), (QPalette.Button, "button"),
                      (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "base"), (QPalette.ToolTipText, "text"),
                      (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "on_accent"),
                      (QPalette.Link, "link"), (QPalette.PlaceholderText, "dim"), (QPalette.Mid, "line")):
        pal.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["dim"]))
    app.setPalette(pal)
    app.setStyleSheet(STYLE_SHEET % dict(c, check=icons.file("check", c["on_accent"])))


def set_tone(label, tone):
    """Give a label one of the shared style keys (dim, run, ok, fail), or None for normal text."""
    label.setProperty("tone", tone or "")
    label.style().unpolish(label)
    label.style().polish(label)
