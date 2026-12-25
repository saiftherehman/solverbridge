#!/usr/bin/env python3
"""The Qt window of SolverBridge (in progress: the Convert page is here, Install and Run follow).

Start:  python3 scripts/solverbridge_qt.py
Needs:  Python 3.10+ with PySide6-Essentials:
        python3 -m pip install --require-hashes -r requirements-qt.txt
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))      # scripts/
for folder in ("", "runner", "installer", "converter"):
    sys.path.insert(0, os.path.join(HERE, folder))

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    sys.exit("PySide6 is missing: python3 -m pip install --require-hashes -r requirements-qt.txt\n"
             "The current window works without it: solverbridge")

import platforms                                        # noqa: E402
from qtwindow.main_window import MainWindow             # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("SolverBridge")
    app.setDesktopFileName(platforms.APP_ID)            # GNOME matches the window to its menu entry
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
