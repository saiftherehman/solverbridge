"""Tests for using existing results in comparisons, and where comparisons are saved."""

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "reports"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import imports                   # noqa: E402
from test_results import frd_text   # noqa: E402

NASTRAN = "SOL 103\nCEND\nBEGIN BULK\nGRID,1,,0.,0.,0.\nENDDATA\n"
ABAQUS = "*HEADING\nbeam\n*NODE\n1,0,0,0\n*STEP\n*STATIC\n0.5, 1.0\n*END STEP\n"


class ExistingResults(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_model_with_results_next_to_it(self):
        model = self.write("plate.bdf", NASTRAN)
        shutil.copy(os.path.join(FIXTURES, "modal.F06"), os.path.join(self.dir, "plate.F06"))
        run, path = imports.summary_for(model, self.dir)
        self.assertEqual(path, os.path.join(self.dir, "plate_results", "run.json"))
        self.assertTrue(run["imported"])
        self.assertEqual((run["solver_id"], run["status"], run["elapsed_s"]), ("mystran", "finished", None))
        with open(path) as f:
            self.assertEqual(json.load(f)["name"], "plate")

    def test_calculix_results_bring_their_convergence(self):
        model = self.write("beam.inp", ABAQUS)
        self.write("beam.frd", frd_text([(1.0, "", "DISP", ["D1", "D2", "D3"], {1: [0.0, 0.0, 1.0]})]))
        shutil.copy(os.path.join(FIXTURES, "beam.sta"), os.path.join(self.dir, "beam.sta"))
        shutil.copy(os.path.join(FIXTURES, "beam.cvg"), os.path.join(self.dir, "beam.cvg"))
        run, _ = imports.summary_for(model, self.dir)
        self.assertEqual(len(run["series"]["force residual"]), 5)
        self.assertIn("Increment", dict(run["fields"]))

    def test_results_folder_and_run_json_are_used_as_they_are(self):
        folder = os.path.join(self.dir, "tube_results")
        self.write("tube_results/run.json", json.dumps({"name": "tube", "solver": "OpenCourant"}))
        for path in (folder, os.path.join(folder, "run.json")):
            run, used = imports.summary_for(path, self.dir)
            self.assertEqual((run["name"], used), ("tube", os.path.join(folder, "run.json")))

    def test_model_without_results(self):
        model = self.write("plate.bdf", NASTRAN)
        with self.assertRaises(imports.NoResults) as ctx:
            imports.summary_for(model, self.dir)
        self.assertIn("no MYSTRAN results", str(ctx.exception))


class ComparisonFolder(unittest.TestCase):

    def runs(self, *models):
        return [{"model": m} for m in models]

    def test_user_folder_wins(self):
        out = collect.comparison_folder(self.runs("/p/a/m.k", "/q/b/m.k"), "/reports")
        self.assertTrue(out.startswith("/reports/comparison_"))

    def test_main_folder_of_subfolders(self):
        out = collect.comparison_folder(self.runs("/proj/v1/m.k", "/proj/v2/m.k", "/proj/v3/sub/m.k"))
        self.assertEqual(os.path.dirname(out), "/proj")

    def test_same_folder(self):
        out = collect.comparison_folder(self.runs("/proj/a.inp", "/proj/b.inp"))
        self.assertEqual(os.path.dirname(out), "/proj")

    def test_unrelated_folders_use_the_latest_variant(self):
        out = collect.comparison_folder(self.runs("/data/a/m.k", "/work/b/m.k"))
        self.assertEqual(os.path.dirname(out), "/work/b")


try:
    import collect               # noqa: E402  (needs matplotlib through plots)
except ImportError:
    ComparisonFolder = unittest.skip("needs the Result documents environment")(ComparisonFolder)


if __name__ == "__main__":
    unittest.main()
