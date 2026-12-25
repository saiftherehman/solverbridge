"""Tests for the window logic shared by the GTK and Qt windows: installer progress, run timing,
document settings and the Install page's tool texts."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "installer"))

import doc_settings              # noqa: E402
import jobs                      # noqa: E402
import tool_status               # noqa: E402
from tracking import InstallProgress, end_message   # noqa: E402

STYLES = {"dim", "run", "ok", "fail"}


class Temp(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)


class Progress(Temp):

    def progress(self):
        return InstallProgress([("gmsh", "Gmsh"), ("ccx", "CalculiX")], self.dir)

    def test_plain_lines_go_to_the_log(self):
        p = self.progress()
        self.assertFalse(p.handle("Downloading gmsh\n"))
        self.assertTrue(p.handle("@@ dl-start gmsh gmsh.zip 100\n"))
        self.assertTrue(p.handle("@@ dl-start unknown x.zip 5\n"))      # event, but no row for it

    def test_download_fraction_from_file_size(self):
        p = self.progress()
        p.handle("@@ dl-start gmsh gmsh.zip 2097152\n")
        with open(os.path.join(self.dir, "gmsh.zip"), "wb") as f:
            f.write(b"x" * 1048576)
        self.assertEqual(p.download_view(p.states["gmsh"]), (0.5, "1.0 MB of 2.0 MB"))
        p.handle("@@ dl-done gmsh gmsh.zip\n")
        self.assertEqual(p.download_view(p.states["gmsh"]), (1.0, "downloaded"))

    def test_unknown_size_pulses(self):
        p = self.progress()
        p.handle("@@ dl-start gmsh gmsh.zip ?\n")
        self.assertEqual(p.download_view(p.states["gmsh"]), (None, "downloading"))

    def test_install_results_and_ending(self):
        p = self.progress()
        for line in ("@@ dl-none gmsh", "@@ dl-start ccx ccx.zip 10", "@@ inst-start gmsh",
                     "@@ inst-ok gmsh", "@@ inst-start ccx", "@@ inst-fail ccx",
                     '@@ inst-finished all "/x/SOLVERBRIDGE_COMMANDS.txt"'):
            p.handle(line + "\n")
        self.assertEqual(p.states["gmsh"].inst, "ok")       # settled when the next tool started
        p.download_ended()
        self.assertEqual(p.states["ccx"].dl, "failed")      # never reported as done
        self.assertEqual(p.install_ended(), ["CalculiX"])
        self.assertEqual(p.report_path, "/x/SOLVERBRIDGE_COMMANDS.txt")

    def test_tools_never_started_are_missing(self):
        p = self.progress()
        self.assertEqual(p.install_ended(), ["Gmsh", "CalculiX"])
        self.assertEqual(p.states["gmsh"].inst, "missing")

    def test_end_message(self):
        self.assertEqual(end_message([], 0)[0], "Finished")
        self.assertIn("Gmsh", end_message(["Gmsh"], 0)[1])
        self.assertEqual(end_message([], 1)[0], "Finished with problems")

    def test_overall(self):
        p = self.progress()
        self.assertEqual(p.overall(), 0.0)
        for line in ("@@ dl-none gmsh", "@@ dl-none ccx", "@@ inst-start gmsh", "@@ inst-ok gmsh",
                     "@@ inst-start ccx"):
            p.handle(line + "\n")
        self.assertAlmostEqual(p.overall(), (1 + 1 + 1 + 0.5) / 4)
        self.assertEqual(InstallProgress([], self.dir).overall(), 0.0)


class Jobs(unittest.TestCase):

    def test_format_seconds(self):
        self.assertEqual(jobs.format_seconds(None), "-")
        self.assertEqual(jobs.format_seconds(65.4), "1:05")
        self.assertEqual(jobs.format_seconds(3725), "1:02:05")

    def test_state_styles_are_shared_keys(self):
        self.assertTrue({style for _, style in jobs.STATE_TEXT.values()} <= STYLES)


class Plots(unittest.TestCase):

    def test_plot_ranges(self):
        self.assertIsNone(jobs.plot_ranges({"a": []}, False))
        self.assertIsNone(jobs.plot_ranges({"a": [(0, -1.0)]}, True))      # nothing positive for a log axis
        x0, x1, y0, y1 = jobs.plot_ranges({"a": [(0, 1.0), (2, 3.0)]}, False)
        self.assertEqual((x0, x1), (0, 2))
        self.assertAlmostEqual(y0, 1.0 - 0.16)
        self.assertAlmostEqual(y1, 3.0 + 0.16)
        x0, x1, y0, y1 = jobs.plot_ranges({"a": [(1, 100.0)]}, True)       # one point, log10(100) = 2
        self.assertEqual((x0, x1), (1, 2))
        self.assertTrue(y0 < 2 < y1)

    def test_ready_comparisons(self):
        class J:
            def __init__(self, name, state):
                self.name, self.state = name, state
        a, b, c = J("a", "finished"), J("b", "running"), J("c", "failed")
        waiting, broken, done = {"jobs": [a, b]}, {"jobs": [a, c]}, {"jobs": [a]}
        comparisons = [waiting, broken, done]
        ready, failed = jobs.ready_comparisons(comparisons, a)
        self.assertEqual(ready, [done])
        self.assertEqual(failed, [(broken, ["c"])])
        self.assertEqual(comparisons, [waiting])


class Documents(Temp):

    def setUp(self):
        super().setUp()
        for name, value in (("CONFIG_DIR", self.dir),
                            ("DOCUMENT_SETTINGS", os.path.join(self.dir, "documents.json"))):
            self.addCleanup(setattr, doc_settings, name, getattr(doc_settings, name))
            setattr(doc_settings, name, value)

    def test_settings_round_trip_private(self):
        self.assertEqual(doc_settings.load_document_settings(), {})
        doc_settings.save_document_settings({"name": "A. Tester", "formats": ["pdf"]})
        self.assertEqual(doc_settings.load_document_settings(), {"name": "A. Tester", "formats": ["pdf"]})
        self.assertEqual(os.stat(doc_settings.DOCUMENT_SETTINGS).st_mode & 0o777, 0o600)

    def test_broken_settings_file_is_empty(self):
        with open(doc_settings.DOCUMENT_SETTINGS, "w") as f:
            f.write("[1, 2")
        self.assertEqual(doc_settings.load_document_settings(), {})

    def test_documents_command(self):
        options = {"formats": ["pdf", "csv"], "template": None, "credit": True, "out": "/out",
                   "author": {"name": "A. Tester", "email": ""}}
        one = doc_settings.documents_command("py", "make.py", [("/r/run.json", "A")], options, "/i", None)
        self.assertEqual(one, ["py", "make.py", "/r/run.json", "--formats", "pdf,csv", "--install-dir", "/i",
                               "--credit", "--name", "A. Tester"])
        two = doc_settings.documents_command("py", "make.py", [("/a.json", "A"), ("/b.json", "B")], options,
                                             "/i", "/logo.png")
        self.assertIn("--label", two)
        self.assertEqual(two[two.index("--out") + 1], "/out")
        self.assertEqual(two[two.index("--logo") + 1], "/logo.png")
        self.assertEqual(doc_settings.documents_folder("x\nFolder: /r/documents\n"), "/r/documents")
        self.assertIsNone(doc_settings.documents_folder("error"))

    def test_missing_libraries(self):
        class Libs:
            plots = False
            def missing_for(self, fmt):
                return ["python-pptx"] if fmt == "pptx" else []
        possible, text = doc_settings.missing_libraries(Libs(), ["pptx", "pdf"])
        self.assertEqual(possible, ["pdf"])
        self.assertIn("python-pptx", text)
        self.assertIn("(without plots)", text)
        Libs.plots = True
        self.assertIsNone(doc_settings.missing_libraries(Libs(), ["pdf"]))

    def test_logo(self):
        png, svg = os.path.join(self.dir, "logo.png"), os.path.join(self.dir, "logo.svg")
        for path in (png, svg):
            open(path, "w").close()
        drawn = []
        draw = lambda src, height, out: drawn.append((src, height)) or True      # noqa: E731
        self.assertIsNone(doc_settings.logo_for_documents(None, draw))
        self.assertIsNone(doc_settings.logo_for_documents(os.path.join(self.dir, "gone.png"), draw))
        self.assertEqual(doc_settings.logo_for_documents(png, draw), png)
        self.assertEqual(doc_settings.logo_for_documents(svg, draw), os.path.join(self.dir, "logo-from-svg.png"))
        self.assertEqual(drawn, [(svg, doc_settings.LOGO_HEIGHT_PX)])
        self.assertIsNone(doc_settings.logo_for_documents(svg, lambda *_: False))


class ToolTexts(unittest.TestCase):

    def test_every_state_has_a_text(self):
        for state in ("installed", "elsewhere", "older", "broken", "partial", "missing"):
            _text, style, _tip = tool_status.describe(tool_status.Status(state, "/opt/x/bin/ccx", ["libgfortran.so.5"]),
                                                    "/home/u/solverbridge")
            self.assertIn(style, STYLES)
        self.assertIn("libgfortran.so.5", tool_status.describe(
            tool_status.Status("broken", "/opt/x/bin/ccx", ["libgfortran.so.5"]), "/i")[2])
        self.assertTrue(set(tool_status.NOT_HERE) | {"installed", "elsewhere"} >=
                        {"installed", "elsewhere", "older", "broken", "partial", "missing"})


    def test_outside_note(self):
        home = os.path.expanduser("~")
        statuses = {"ccx": tool_status.Status("elsewhere", os.path.join(home, "free_solvers", "bin", "ccx")),
                    "gmsh": tool_status.Status("installed"),
                    "reports": tool_status.Status("elsewhere", "/usr/bin/python3")}
        note = tool_status.outside_note(statuses)
        self.assertIn(os.path.join("~", "free_solvers"), note)
        self.assertNotIn("/usr", note)                  # the documents' Python is not a tool folder
        self.assertIsNone(tool_status.outside_note({"gmsh": tool_status.Status("installed")}))

    def test_skip_question(self):
        statuses = {"ccx": tool_status.Status("elsewhere", "/x/bin/ccx"), "gmsh": tool_status.Status("missing")}
        names = {"ccx": "CalculiX", "gmsh": "Gmsh"}
        here, rest, text = tool_status.skip_question(["ccx", "gmsh"], statuses, names)
        self.assertEqual((here, rest), (["ccx"], ["gmsh"]))
        self.assertIn("Gmsh (not on this computer)", text)
        self.assertIsNone(tool_status.skip_question(["gmsh"], statuses, names))


if __name__ == "__main__":
    unittest.main()
