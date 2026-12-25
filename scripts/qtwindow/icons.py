"""The window's icons: one-colour line icons from Lucide (assets/icons, ISC licence, see LICENSE
there), drawn in the theme's text colour."""

import atexit
import os
import shutil
import tempfile

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))   # project folder
ICON_DIR = os.path.join(ROOT, "assets", "icons")
_files = None                     # folder for coloured copies that style sheets point to


def svg(name, color):
    with open(os.path.join(ICON_DIR, name + ".svg")) as f:
        return f.read().replace("currentColor", color)


def icon(name, color, size=20):
    """A QIcon of the named icon in one colour, sharp on high-resolution screens."""
    scale = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    pixmap = QPixmap(round(size * scale), round(size * scale))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg(name, color).encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return QIcon(pixmap)


def file(name, color):
    """Path of a coloured copy of the icon, for style sheets (they take files only)."""
    global _files
    if _files is None:
        _files = tempfile.mkdtemp(prefix="solverbridge-icons-")
        atexit.register(shutil.rmtree, _files, True)
    path = os.path.join(_files, "%s-%s.svg" % (name, color.lstrip("#")))
    if not os.path.isfile(path):
        with open(path, "w") as f:
            f.write(svg(name, color))
    return path.replace(os.sep, "/")
