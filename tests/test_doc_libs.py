"""Tests for using the document libraries the computer already has."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))

import doc_libs                  # noqa: E402
import tool_status               # noqa: E402


class Libraries(unittest.TestCase):

    def test_what_each_document_needs(self):
        libs = doc_libs.Libraries("/usr/bin/python3", {"docx", "PIL"})
        self.assertEqual(libs.missing_for("pptx"), ["python-pptx"])
        self.assertEqual(libs.missing_for("pdf"), ["reportlab"])
        self.assertEqual(libs.missing_for("docx"), [])
        self.assertEqual(libs.missing_for("csv"), [])
        self.assertFalse(libs.plots)
        self.assertEqual(libs.missing(), ["python-pptx", "reportlab", "matplotlib"])

    def test_probe_finds_what_this_python_has(self):
        present = doc_libs.probe(sys.executable)
        self.assertTrue(present <= set(doc_libs.LIBRARIES))

    def test_probe_sees_an_environment_filling_up(self):
        """An environment being installed changes while the app runs; nothing may be remembered."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        listing = os.path.join(folder, "present.txt")
        fake = os.path.join(folder, "python")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\ncat '%s'\n" % listing)
        os.chmod(fake, 0o755)
        with open(listing, "w") as f:
            f.write("docx")
        self.assertEqual(doc_libs.probe(fake), {"docx"})
        with open(listing, "w") as f:
            f.write("docx pptx reportlab matplotlib PIL")
        self.assertEqual(doc_libs.probe(fake), set(doc_libs.LIBRARIES))

    def test_install_page_reports_partial_libraries(self):
        old = doc_libs.best_python
        doc_libs.best_python = lambda install_dir: doc_libs.Libraries("/usr/bin/python3", {"docx", "PIL"})
        try:
            status = tool_status.tool_status("reports", tempfile.gettempdir(), set())
        finally:
            doc_libs.best_python = old
        self.assertEqual((status.state, status.missing), ("partial", ["python-pptx", "reportlab", "matplotlib"]))


class MakeWhatIsPossible(unittest.TestCase):
    """make_documents.py with an interpreter that lacks libraries still makes the rest."""

    def test_missing_writer_is_skipped_with_a_note(self):
        here = doc_libs.probe(sys.executable)
        if "pptx" in here:
            self.skipTest("this Python has python-pptx; the skip path cannot be shown")
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        model = os.path.join(folder, "plate.bdf")
        with open(model, "w") as f:
            f.write("SOL 103\nCEND\nBEGIN BULK\nENDDATA\n")
        shutil.copy(os.path.join(FIXTURES, "modal.F06"), os.path.join(folder, "plate.F06"))
        sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))
        import imports
        _run, run_json = imports.summary_for(model, folder)
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "reports", "make_documents.py"), run_json,
                              "--formats", "pptx,csv", "--install-dir", folder],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                             env=dict(os.environ, PATH=folder))      # no ParaView: no pictures
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("pptx skipped: it needs python-pptx", out.stdout)
        self.assertIn("csv/frequencies.csv", out.stdout)


if __name__ == "__main__":
    unittest.main()
