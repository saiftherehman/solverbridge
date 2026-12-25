"""Regression tests for converter fixes found with real models.

Each test rebuilds, in a few lines, the pattern a real deck had: the CCSA
vehicle models (Toyota Yaris, LS-DYNA) and decks written by a pre-processor
(PAM-CRASH, Abaqus, Nastran) and by OpenFOAM's foamMeshToFluent.
"""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "converter"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "reports"))

import abaqus_to_calculix                  # noqa: E402
import decks                               # noqa: E402
import fluent_to_openfoam                  # noqa: E402
import lsdyna_to_opencourant               # noqa: E402
import nastran_fixes                       # noqa: E402
import nastran_to_mystran                  # noqa: E402
import pamcrash_to_opencourant             # noqa: E402
from report import Report                  # noqa: E402


class Folder(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.out = os.path.join(self.dir, "out")
        os.makedirs(self.out)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def read(self, *parts):
        with open(os.path.join(*parts)) as f:
            return f.read()

    def report(self, path, fmt, target):
        return Report(path, fmt, target)


SPOTWELD_DECK = """*KEYWORD
*MAT_PIECEWISE_LINEAR_PLASTICITY
         1   7.89E-9  210000.0       0.3     300.0
*MAT_SPOTWELD
       100   7.85E-9  210000.0       0.3
*CONSTRAINED_SPOTWELD_ID
         1
         1         2
*INCLUDE_TRANSFORM
wall.key
  10000000  10000000  10000000  10000000  10000000  10000000  10000000
  10000000

   1000001
*CONTROL_TERMINATION
       0.2
*END
"""


class LsDyna(Folder):

    def test_blank_lines_are_default_cards(self):
        path = self.write("m.k", SPOTWELD_DECK)
        block = next(b for b in decks.read_keyword_deck(path, "lsdyna") if b.keyword == "INCLUDE_TRANSFORM")
        self.assertEqual(block.lines[3], "")             # the empty card before the transformation id
        self.assertEqual(block.lines[4].strip(), "1000001")

    def test_hyphen_keywords_are_known(self):
        cfg = self.write("OC/hm_cfg_files/config/CFG/Keyword971/data_hierarchy.cfg",
                         "USER_NAMES = (MAT_BLATZ-KO_RUBBER, MAT_ELASTIC)\n")
        names = lsdyna_to_opencourant.supported_keywords(os.path.dirname(cfg).split("/hm_cfg_files")[0])
        self.assertIn("MAT_BLATZ-KO_RUBBER", names)

    def test_control_units_from_densities_and_transformed_include(self):
        self.write("wall.key", "*KEYWORD\n*NODE\n       1       0.0       0.0       0.0\n*END\n")
        path = self.write("m.k", SPOTWELD_DECK)
        report = self.report(path, "LS-DYNA", "OpenCourant")
        lsdyna_to_opencourant.convert(path, self.out, report, self.dir)
        deck = self.read(self.out, "m.k")
        self.assertIn("*CONTROL_UNITS\nmm        sec       mtrc_ton  K", deck)
        self.assertIn("*INCLUDE_TRANSFORM\nwall.key\n", deck)
        self.assertIn("  10000000\n\n   1000001", deck)
        self.assertIn("*NODE", self.read(self.out, "wall.key"))
        self.assertFalse(report.items["manual"])

    def test_no_units_card_without_spotwelds(self):
        path = self.write("m.k", "*KEYWORD\n*MAT_ELASTIC\n         1   7.85E-9  210000.0       0.3\n*END\n")
        lsdyna_to_opencourant.convert(path, self.out, self.report(path, "LS-DYNA", "OpenCourant"), self.dir)
        self.assertNotIn("CONTROL_UNITS", self.read(self.out, "m.k"))


PAM_DECK = """NODE  /        1              0.              0.              0.
NODE  /        2             10.              0.              0.
NODE  /        3             10.             10.              0.
NODE  /        4              0.             10.              0.
SHELL /        1       1       1       2       3       4
PART  /        1SHELL          1
NAMETUBE
                              
                              
       1.5    5               

END_PART
MATER /        1     101         7.85E-9       0       0       0
                                                              1.
NAMESTEEL
   210000.                 0.3

CNTAC /        1      36
NAME*CONTACT_AUTOMATIC_SINGLE_SURFACE
CONST

        GRP  'SET_PART_1'
        END
BOUNC /        0  111111       0
NAME
        GRP  'SET_NODE_1'
        END
INVEL /        0      0.      0. -10000.      0.      0.      0.               1
NAME

        GRP  'SET_PART_1'
        END
GROUP / 'SET_NODE_1'
        NOD                1        2
        END
GROUP / 'SET_PART_1'
        PART               1
        END
"""


class PamCrash(Folder):

    def test_groups_bcs_velocity_contact(self):
        path = self.write("tube.pc", PAM_DECK)
        report = self.report(path, "PAM-CRASH deck", "OpenCourant")
        pamcrash_to_opencourant.convert(path, self.out, report, self.dir)
        deck = self.read(self.out, "lsdyna", "tube.k")
        self.assertIn("*SET_NODE_LIST\n         1\n         1         2\n", deck)
        self.assertIn("*BOUNDARY_SPC_SET\n         1         0         1         1         1         1         1         1",
                      deck)
        self.assertIn("*INITIAL_VELOCITY\n         2\n         0         0    -10000", deck)   # nodes of part 1
        self.assertIn("*CONTACT_AUTOMATIC_SINGLE_SURFACE\n      1001         0         2         0", deck)
        self.assertIn("*SECTION_SHELL\n         1         2\n       1.5       1.5", deck)
        self.assertIn("*MAT_ELASTIC\n$ from PAM-CRASH MATER 1 (type 101) STEEL\n         1  7.85e-09   2.1e+05       0.3",
                      deck)
        self.assertNotIn("$ PLACEHOLDER ", deck)
        manual = " ".join(report.items["manual"])
        for card in ("BOUNC", "INVEL", "CNTAC"):
            self.assertNotIn(card, manual)

    def test_id_ranges(self):
        self.assertEqual(pamcrash_to_opencourant.id_list("1 : 4 9"), [1, 2, 3, 4, 9])


PREPROCESSOR_ABAQUS = """*HEADING
from a pre-processor
*NODE
1, 0., 0., 0.
2, 1., 0., 0.
3, 1., 1., 0.
4, 0., 1., 0.
*ELEMENT, TYPE=S4, ELSET=P1;TUBE
1, 1, 2, 3, 4
*SHELL SECTION, ELSET=P1;TUBE, MATERIAL=M1;
1.5,
*NSET, NSET=SET_NODE_1
1, 2
*INITIAL CONDITIONS, TYPE=ROTATING VELOCITY
P1;TUBE, 0., 0., 0., -10000.
*CONTACT
*CONTACT INCLUSIONS
S3;SET_PART_1,
*SURFACE, NAME=S3;SET_PART_1, TYPE=ELEMENT
P1;TUBE,
*BOUNDARY, FIXED
SET_NODE_1, 1, 6
"""


class Abaqus(Folder):

    def convert(self):
        path = self.write("tube.inp", PREPROCESSOR_ABAQUS)
        report = self.report(path, "Abaqus input deck", "CalculiX")
        abaqus_to_calculix.convert(path, self.out, report, self.dir)
        return self.read(self.out, "tube.inp"), report

    def test_preprocessor_deck_becomes_runnable(self):
        deck, report = self.convert()
        self.assertNotIn(";", deck.replace("** ", "").split("**")[0] if False else
                         "\n".join(l for l in deck.splitlines() if not l.startswith("**")))
        self.assertIn("*SHELL SECTION, ELSET=P1_TUBE, MATERIAL=M1", deck)
        self.assertIn("*MATERIAL, NAME=M1\n*ELASTIC\n210000., 0.3", deck)
        self.assertIn("*STEP\n*FREQUENCY\n10", deck)
        self.assertIn("** [not read by CalculiX] *INITIAL CONDITIONS, TYPE=ROTATING VELOCITY", deck)
        self.assertIn("** [not read by CalculiX] *SURFACE, NAME=S3_SET_PART_1", deck)
        self.assertNotIn("FIXED", "\n".join(l for l in deck.splitlines() if not l.startswith("**")))
        texts = " ".join(report.items["approximated"])
        self.assertIn("renamed", texts)
        self.assertIn("normal modes step", texts)


PREPROCESSOR_NASTRAN = """$ written by a pre-processor
SET 1= 1,2,3,
4
BEGIN BULK
GRID           1               0.      0.      0.
GRID           2              10.      0.      0.
GRID           3              10.     10.      0.
GRID           4               0.     10.      0.
CQUAD4         1       1       1       2       3       4
PSHELL         1       7     1.5       7
SPC1           1  123456       1       2
ENDDATA
"""


class Nastran(Folder):

    def test_case_control_before_begin_bulk_without_cend(self):
        executive, case, cards = decks.read_nastran(self.write("t.bdf", PREPROCESSOR_NASTRAN))
        self.assertEqual(executive, [])
        self.assertEqual(case[0], "SET 1= 1,2,3,")
        self.assertEqual(sorted({c.name for c in cards}), ["CQUAD4", "GRID", "PSHELL", "SPC1"])

    def test_missing_material_and_solution_are_added(self):
        path = self.write("t.bdf", PREPROCESSOR_NASTRAN)
        report = self.report(path, "Nastran bulk data deck", "MYSTRAN")
        nastran_to_mystran.convert(path, self.out, report, self.dir)
        deck = self.read(self.out, "t.bdf")
        self.assertIn("SOL 103\nCEND\n", deck)
        self.assertIn("SUBCASE 1\n  SPC = 1\n  METHOD = 900", deck)
        self.assertIn("EIGRL,900,,,10", deck)
        self.assertIn("MAT1,7,210000.,,0.3,7.85e-09", deck)
        self.assertTrue(deck.rstrip().endswith("ENDDATA"))

    def test_statics_when_loads_exist(self):
        cards = decks.read_nastran(self.write("t.bdf", PREPROCESSOR_NASTRAN.replace(
            "ENDDATA", "FORCE          5       3       0      1.      0.      0.     -1.\nENDDATA")))[2]
        sol, case, _extra, _note = nastran_fixes.plan_solution(cards)
        self.assertEqual(sol, "101")
        self.assertEqual(case[:3], ["SUBCASE 1", "  SPC = 1", "  LOAD = 5"])

    def test_reals_keep_a_decimal_point(self):
        self.assertEqual([nastran_fixes.real(x) for x in (210000.0, 0.3, 5.0)], ["210000.", "0.3", "5."])


class Fluent(Folder):

    def test_one_cell_thick_mesh_gets_empty_patches(self):
        mesh = os.path.join(self.dir, "constant", "polyMesh")
        os.makedirs(mesh)
        points = [(x, y, z) for z in (0.0, 0.1) for y in (0.0, 1.0) for x in (0.0, 1.0)]
        with open(os.path.join(mesh, "points"), "w") as f:
            f.write("FoamFile {}\n\n8\n(\n" + "".join("(%g %g %g)\n" % p for p in points) + ")\n")
        faces = ["(0 1 3 2)", "(4 5 7 6)", "(0 1 5 4)"]        # back, front, a side wall
        with open(os.path.join(mesh, "faces"), "w") as f:
            f.write("FoamFile {}\n\n3\n(\n" + "\n".join("4" + fc for fc in faces) + "\n)\n")
        with open(os.path.join(mesh, "boundary"), "w") as f:
            f.write("FoamFile {}\n2\n(\n    frontAndBack\n    {\n        type            wall;\n"
                    "        inGroups        List<word> 1(wall);\n        nFaces          2;\n"
                    "        startFace       0;\n    }\n    side\n    {\n        type            wall;\n"
                    "        nFaces          1;\n        startFace       2;\n    }\n)\n")
        axis, names = fluent_to_openfoam._flat_patches(self.dir)
        self.assertEqual((axis, names), ("z", ["frontAndBack"]))
        self.assertEqual(fluent_to_openfoam._mesh_size(self.dir), [1.0, 1.0, 0.1])
        fluent_to_openfoam._make_empty(self.dir, names)
        self.assertEqual(fluent_to_openfoam._patches(self.dir), [("frontAndBack", "empty"), ("side", "wall")])


class StarCd(Folder):

    def test_prostar_files_are_recognised(self):
        from detect import detect_format
        for ext in (".vrt", ".cel", ".bnd"):
            self.assertEqual(detect_format(self.write("mesh" + ext, "PROSTAR\n")), "starcd")


class RigidModes(unittest.TestCase):

    def test_warning_for_modes_at_zero(self):
        import extract
        run = {"warnings": []}
        extract.warn_rigid_modes(run, [1e-4, 2e-4, 51.5, 52.0], [-5e-5, 2e-6, 1e5, 1.1e5])
        self.assertIn("2 mode(s) at about 0 Hz", run["warnings"][0])
        run = {"warnings": []}
        extract.warn_rigid_modes(run, [8.3, 51.5])
        self.assertEqual(run["warnings"], [])


if __name__ == "__main__":
    unittest.main()


class Memory(Folder):

    def test_check_skipped_when_memory_is_short(self):
        path = self.write("m.k", "*KEYWORD\n*NODE\n       1       0.0       0.0       0.0\n*END\n")
        os.makedirs(os.path.join(self.dir, "OpenCourant", "hm_cfg_files"))
        old = (lsdyna_to_opencourant.BYTES_PER_NODE, lsdyna_to_opencourant.available_memory)
        lsdyna_to_opencourant.BYTES_PER_NODE = 10 ** 12
        lsdyna_to_opencourant.available_memory = lambda: 10 ** 9
        try:
            report = self.report(path, "LS-DYNA", "OpenCourant")
            lsdyna_to_opencourant.convert(path, self.out, report, self.dir, check=True)
        finally:
            lsdyna_to_opencourant.BYTES_PER_NODE, lsdyna_to_opencourant.available_memory = old
        self.assertTrue(any("Model check skipped" in n for n in report.items["info"]))

    def test_run_page_notice(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))
        import solvers
        path = self.write("big.k", "*KEYWORD\n" + "$" * 1000 + "\n*END\n")
        plan = solvers.Plan(path, solvers.SOLVERS["opencourant"])
        self.assertIn("GB of memory", solvers.memory_notice(plan, free=1000))
        self.assertIsNone(solvers.memory_notice(plan, free=10 ** 12))


class SolverElsewhere(Folder):
    """The model check uses a solver found outside the install folder, like the Run page does."""

    def test_opencourant_next_to_a_copy_elsewhere(self):
        import lsdyna_to_opencourant
        import solver_commands
        setup = os.path.join(self.dir, "free_solvers")
        os.makedirs(os.path.join(setup, "OpenRadioss", "hm_cfg_files"))
        os.makedirs(os.path.join(setup, "bin"))
        program = os.path.join(setup, "bin", "openradioss")
        with open(program, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(program, 0o755)
        old_path, old_home = os.environ.get("PATH", ""), os.environ.get("HOME")
        os.environ["PATH"], os.environ["HOME"] = os.path.join(setup, "bin"), os.path.join(self.dir, "home")
        self.addCleanup(os.environ.__setitem__, "PATH", old_path)
        self.addCleanup(os.environ.__setitem__, "HOME", old_home)
        solvers = sys.modules[solver_commands.find_command.__module__]
        solvers._setups = None
        self.addCleanup(setattr, solvers, "_setups", None)
        empty = os.path.join(self.dir, "solverbridge")
        self.assertEqual(lsdyna_to_opencourant.find_opencourant(empty), os.path.join(setup, "OpenRadioss"))
        self.assertEqual(solver_commands.find_command(("openradioss",), empty), program)


class SpotweldRecords(Folder):

    DECK = """*KEYWORD
*ELEMENT_BEAM
 2002001 2000001 2362482 2362483
*CONNECTION_START_SPOTWELD

-548.40613-515.92529 540.73132         0       5.0   2000001         1
*CONNECTION_LAYER_PART_ID
   2000067
*CONNECTION_ENTITIES
NODE                             2362482   2362483
BEAM                             %s
*CONNECTION_END_SPOTWELD
*END
"""

    def convert(self, beam):
        path = self.write("car.k", self.DECK % beam)
        os.makedirs(os.path.join(self.dir, "OpenCourant", "hm_cfg_files", "config", "CFG", "Keyword971"))
        self.write("OpenCourant/hm_cfg_files/config/CFG/Keyword971/data_hierarchy.cfg",
                   "USER_NAMES = (ELEMENT_BEAM)\n")
        report = self.report(path, "LS-DYNA", "OpenCourant")
        lsdyna_to_opencourant.convert(path, self.out, report, self.dir)
        return report

    def test_records_with_their_welds_are_not_manual_work(self):
        report = self.convert("2002001")
        self.assertFalse([m for m in report.items["manual"] if "CONNECTION" in m])
        self.assertTrue(any("1 weld elements they list, are in the deck" in n for n in report.items["info"]))

    def test_records_without_welds_are_reported(self):
        report = self.convert("2002999")
        self.assertTrue(any("not in the deck" in m for m in report.items["manual"]))


class PamPlastic(unittest.TestCase):
    """MATER type 103 as a pre-processor writes it: table and Krupkowski forms."""

    TABLE = ["   210000.      300.       0.3                                                  ",
             "        0.      300.      0.05      380.      0.15      450.       0.4      500.",
             "", "", ""]
    KRUP = ["   210000.      300.       0.3                                              550.",
            "", "", "",
            "                                                                  0.01      0.22"]

    def test_table(self):
        m = pamcrash_to_opencourant.plastic_103(self.TABLE)
        self.assertEqual((m["E"], m["sy"], m["nu"]), (210000.0, 300.0, 0.3))
        self.assertEqual(m["curve"], [(0.0, 300.0), (0.05, 380.0), (0.15, 450.0), (0.4, 500.0)])

    def test_krupkowski_stays_above_yield(self):
        m = pamcrash_to_opencourant.plastic_103(self.KRUP)
        self.assertEqual(len(m["curve"]), 8)
        self.assertEqual(m["curve"][0], (0.0, 300.0))
        self.assertAlmostEqual(m["curve"][-1][1], 550.0 * 1.01 ** 0.22)
        card = pamcrash_to_opencourant.mat_024(11, dict(m, type=103, rho=7.85e-9, name="STEEL"))
        self.assertTrue(card.startswith("*MAT_PIECEWISE_LINEAR_PLASTICITY\n$ from PAM-CRASH MATER 11 (type 103) STEEL"))
        self.assertIn("        11  7.85e-09   2.1e+05       0.3       300         0\n\n", card)
