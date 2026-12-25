"""Tests for the Qt window's shared pieces: Convert page parsing, and colours with enough contrast.
The colour tests need PySide6 (requirements-qt.txt) and are skipped without it."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "converter"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
for folder in ("runner", "installer"):                  # what the window imports
    sys.path.insert(0, os.path.join(ROOT, "scripts", folder))

import choices                   # noqa: E402

try:
    from qtwindow import theme
except ImportError:
    theme = None


def contrast(a, b):
    def lum(hex_color):
        rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Choices(unittest.TestCase):

    def test_read_targets(self):
        out = "format|nastran|Nastran bulk data\ntarget|mystran|MYSTRAN\ntarget|calculix|CalculiX\n"
        self.assertEqual(choices.read_targets(out),
                         ("Nastran bulk data", [("mystran", "MYSTRAN"), ("calculix", "CalculiX")]))

    def test_finished_folder(self):
        self.assertEqual(choices.finished_folder("@@ convert-finished calculix /m/my model_calculix/REPORT.txt\n"),
                         "/m/my model_calculix")
        self.assertIsNone(choices.finished_folder("Converted (1)\n"))

    def test_supported_table(self):
        text = choices.supported_text()
        for source, target, _ in choices.SUPPORTED:
            self.assertIn(source, text)


@unittest.skipIf(theme is None, "PySide6 not installed")
class Colours(unittest.TestCase):

    def test_text_meets_wcag_aa(self):
        for mode, c in theme.COLORS.items():
            for fg, bg in (("text", "window"), ("text", "base"), ("dim", "window"), ("dim", "base"),
                           ("text", "button"), ("on_accent", "accent"), ("link", "base"),
                           ("ok", "window"), ("fail", "window"), ("run", "window"),
                           ("text", "button"), ("dim", "button")):      # a selected track
                self.assertGreaterEqual(contrast(c[fg], c[bg]), 4.5, "%s: %s on %s" % (mode, fg, bg))

    def test_control_borders_meet_wcag(self):
        for mode, c in theme.COLORS.items():
            for bg in ("window", "base"):
                self.assertGreaterEqual(contrast(c["control"], c[bg]), 3.0, "%s: control on %s" % (mode, bg))
            for edge in ("fail", "warn", "accent"):            # notice bars
                self.assertGreaterEqual(contrast(c[edge], c["alt"]), 3.0, "%s: %s on alt" % (mode, edge))

    def test_modes(self):
        self.assertEqual(theme.resolve("dark"), "dark")
        self.assertEqual(theme.resolve("light"), "light")
        self.assertEqual([k for k, _ in theme.MODES], ["system", "light", "dark"])



@unittest.skipIf(theme is None, "PySide6 not installed")
class Guides(unittest.TestCase):

    def test_guides_open_in_the_window_theme(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import tempfile
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QApplication
        from qtwindow import main_window
        app = QApplication.instance() or QApplication([])
        folder = tempfile.mkdtemp()
        for module, name, value in ((main_window, "SETTINGS_FILE", os.path.join(folder, "window.ini")),
                                    (main_window.platforms, "CONFIG_DIR", folder)):
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)
        opened = []
        self.addCleanup(setattr, QDesktopServices, "openUrl", QDesktopServices.openUrl)
        QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url) or True)
        window = main_window.MainWindow()
        window.choose_theme("dark")
        window.open_manual()
        url = opened[-1]
        self.assertEqual(url.query(), "")                   # a plain file: sandboxed browsers get it
        with open(url.toLocalFile()) as f:
            self.assertIn('window.SB_THEME = "dark";', f.read())
        self.assertTrue(url.toLocalFile().startswith(folder))
        window.close()
        del app


@unittest.skipIf(theme is None, "PySide6 not installed")
class Processes(unittest.TestCase):

    def test_script_command(self):
        from qtwindow import processes
        self.assertEqual(processes.script_command("/s/download.py", ["gmsh"])[1:], ["/s/download.py", "gmsh"])
        self.assertEqual(processes.script_command("/s/remove_tools.sh", ["gmsh"])[0], "bash")

    @unittest.skipIf(os.name == "nt", "process groups are Linux and macOS")
    def test_stop_ends_children(self):
        import subprocess
        from PySide6.QtCore import QCoreApplication
        from qtwindow import processes
        app = QCoreApplication.instance() or QCoreApplication([])
        proc = processes.start(None, ["bash", "-c", "sleep 300 & sleep 300; wait"], {})
        self.assertTrue(proc.waitForStarted(5000))
        group = proc.processId()
        processes.stop_and_wait(proc)
        left = subprocess.run(["pgrep", "-g", str(group)], stdout=subprocess.PIPE, universal_newlines=True).stdout
        self.assertEqual(left.split(), [])
        del app


if __name__ == "__main__":
    unittest.main()
