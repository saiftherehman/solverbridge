"""Tests for the result readers: CalculiX .frd, VTK output, MYSTRAN .F06."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))

import results                   # noqa: E402

CUBE = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]


def frd_text(blocks):
    """A small ASCII .frd in CalculiX's fixed column layout: one hex8 and result blocks.

    blocks: [(value, analysis, name, components, {node: values})]
    """
    lines = ["    1C", "    2C                             8                                     1"]
    lines += [" -1%10d%12.5E%12.5E%12.5E" % ((i + 1,) + xyz) for i, xyz in enumerate(CUBE)]
    lines += [" -3", "    3C                             1                                     1",
              " -1%10d%5d%5d%5d" % (1, 1, 0, 1), " -2" + "".join("%10d" % n for n in range(1, 9)), " -3"]
    for value, analysis, name, comps, data in blocks:
        lines.append("  100CL  101%12.5E%12d%20s%2d%5d%-10s%2d" % (value, 8, "", 2, 1, analysis, 1))
        lines.append(" -4  %-8s%5d%5d" % (name, len(comps), 1))
        lines += [" -5  %-8s%5d%5d%5d%5d" % (c, 1, 2, i + 1, 0) for i, c in enumerate(comps)]
        for node, vals in sorted(data.items()):
            lines.append(" -1%10d" % node + "".join("%12.5E" % v for v in vals[:6]))
        lines.append(" -3")
    lines.append(" 9999")
    return "\n".join(lines) + "\n"


class Frd(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, blocks):
        path = os.path.join(self.dir, "cube.frd")
        with open(path, "w") as f:
            f.write(frd_text(blocks))
        return path

    def test_static_results(self):
        disp = {n: [0.0, 0.0, -0.1 * n] for n in range(1, 9)}
        stress = {n: [100.0, 0, 0, 0, 0, 0] for n in range(1, 9)}
        path = self.write([(1.0, "", "DISP", ["D1", "D2", "D3"], disp),
                           (1.0, "", "STRESS", ["SXX", "SYY", "SZZ", "SXY", "SYZ", "SZX"], stress)])
        nodes, elements, sets = results.read_frd(path)
        self.assertEqual(len(nodes), 8)
        self.assertEqual(elements, [(1, list(range(1, 9)))])
        self.assertEqual([s.index for s in sets], [1, 1])
        row = results.frd_summary(sets)[0]
        self.assertAlmostEqual(row["max_disp"], 0.8, places=6)
        self.assertEqual(row["max_disp_node"], 8)
        self.assertAlmostEqual(row["max_mises"], 100.0, places=6)    # uniaxial: von Mises = SXX

        files = results.frd_to_vtk(path, os.path.join(self.dir, "vtk"))
        self.assertEqual([os.path.basename(f) for f in files], ["cube_001.vtk"])
        with open(files[0]) as f:
            text = f.read()
        self.assertIn("CELLS 1 9", text)
        self.assertIn("CELL_TYPES 1\n12\n", text)
        self.assertIn("MISES 1 8 float", text)

    def test_modes_with_equal_frequencies_stay_apart(self):
        disp = {n: [0.0, 0.0, 1.0] for n in range(1, 9)}
        path = self.write([(8.3, "MODAL", "DISP", ["D1", "D2", "D3"], disp),
                           (8.3, "MODAL", "DISP", ["D1", "D2", "D3"], disp)])
        rows = results.frd_summary(results.read_frd(path)[2])
        self.assertEqual([r["index"] for r in rows], [1, 2])
        self.assertTrue(all(r["modal"] for r in rows))

    def test_von_mises(self):
        self.assertAlmostEqual(results.von_mises([0, 0, 0, 10, 0, 0]), 10 * 3 ** 0.5)

    def test_series_argument(self):
        self.assertEqual(results.series_arg(["/r/a_001.vtk"]), "/r/a_001.vtk")
        self.assertEqual(results.series_arg(["/r/a_001.vtk", "/r/a_002.vtk"]), "--data=/r/a_..vtk")


class F06(unittest.TestCase):

    def test_displacements(self):
        data = results.read_f06(os.path.join(FIXTURES, "static.F06"))
        self.assertEqual(len(data["displacements"]), 2)
        self.assertAlmostEqual(data["displacements"][1][1][2], -1.69207e-03)
        self.assertEqual(data["eigen"], [])

    def test_eigenvalues(self):
        data = results.read_f06(os.path.join(FIXTURES, "modal.F06"))
        self.assertEqual([m for m, _, _ in data["eigen"]], [1, 2, 3, 4])
        self.assertAlmostEqual(data["eigen"][2][2], 51.54075)


if __name__ == "__main__":
    unittest.main()
