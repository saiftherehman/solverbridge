"""Tests for the Run page logic: solver choice, commands, stop handling, progress readers.

Run from the project folder:  python3 -m unittest discover tests
The fixtures are excerpts of real solver output (OpenCourant 2026, CalculiX 2.23, MYSTRAN 19).
"""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))

import monitors                  # noqa: E402
import solvers                   # noqa: E402

LSDYNA = "*KEYWORD\n*NODE\n1,0,0,0\n*ELEMENT_SHELL\n1,1,1,2,3,4\n*END\n"
ABAQUS = "*HEADING\nbeam\n*NODE\n1,0,0,0\n*ELEMENT, TYPE=C3D8\n1,1,2,3,4,5,6,7,8\n*STEP\n*STATIC\n0.1, 2.0\n*END STEP\n"
ABAQUS_PARTS = "*HEADING\n*PART, NAME=P\n*NODE\n1,0,0,0\n*END PART\n*ASSEMBLY, NAME=A\n*END ASSEMBLY\n"
NASTRAN = "SOL 101\nCEND\nBEGIN BULK\nGRID,1,,0.,0.,0.\nENDDATA\n"
PAMCRASH = "INPUTVERSION 2019\nNODE  /        1      0.0      0.0      0.0\n"


class Folder(unittest.TestCase):
    """A temporary folder with fake solver commands in <folder>/bin."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.bin            # no solver from the real PATH
        self.addCleanup(os.environ.__setitem__, "PATH", old_path)
        # nor from older setups in the real home folder
        for key, value in (("HOME", os.path.join(self.dir, "home")), ("XDG_CONFIG_HOME", None)):
            old = os.environ.get(key)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
            self.addCleanup(lambda k=key, o=old: os.environ.__setitem__(k, o) if o is not None
                            else os.environ.pop(k, None))
        solvers._setups = None
        self.addCleanup(setattr, solvers, "_setups", None)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def install(self, *names):
        for name in names:
            self.write(os.path.join("bin", name), "#!/bin/sh\n")
            os.chmod(os.path.join(self.bin, name), 0o755)


class DetectJob(Folder):

    def test_formats_go_to_their_solver(self):
        self.install("opencourant", "ccx", "mystran")
        cases = {"crash.k": (LSDYNA, "opencourant"), "beam.inp": (ABAQUS, "ccx"), "plate.bdf": (NASTRAN, "mystran")}
        for name, (text, solver) in cases.items():
            plan = solvers.detect_job(self.write(name, text), self.dir)
            self.assertTrue(plan.ok, plan.problem)
            self.assertEqual(plan.solver.id, solver)
            self.assertEqual(plan.command, os.path.join(self.bin, solver))

    def test_old_openradioss_command_is_accepted(self):
        self.install("openradioss")
        plan = solvers.detect_job(self.write("crash.key", LSDYNA), self.dir)
        self.assertTrue(plan.command.endswith("openradioss"))

    def test_missing_solver_is_reported_with_install_hint(self):
        plan = solvers.detect_job(self.write("crash.k", LSDYNA), self.dir)
        self.assertFalse(plan.ok)
        self.assertEqual(plan.action, "install")
        self.assertIn("OpenCourant", plan.problem)

    def test_formats_that_need_converting(self):
        self.install("ccx", "opencourant")
        for name, text in (("parts.inp", ABAQUS_PARTS), ("car.pc", PAMCRASH)):
            plan = solvers.detect_job(self.write(name, text), self.dir)
            self.assertEqual(plan.action, "convert", name)

    def test_unknown_file(self):
        plan = solvers.detect_job(self.write("notes.txt", "hello\n"), self.dir)
        self.assertFalse(plan.ok)
        self.assertIsNone(plan.action)

    def test_openfoam_case_from_folder_or_controldict(self):
        self.install("openfoam")
        control = self.write("case/system/controlDict", "application pimpleFoam;\nendTime 2;\n")
        for path in (os.path.join(self.dir, "case"), control):
            plan = solvers.detect_job(path, self.dir)
            self.assertEqual(plan.solver.id, "openfoam")
            self.assertEqual(plan.model, os.path.join(self.dir, "case"))
        argv, cwd, _env = solvers.build_command(plan, 4)
        self.assertEqual(argv[1], "pimpleFoam")
        self.assertEqual(cwd, plan.model)

    def test_model_in_converter_folder(self):
        self.write("out/REPORT.txt", "")
        deck = self.write("out/beam.inp", ABAQUS)
        self.assertEqual(solvers.model_in_folder(os.path.join(self.dir, "out")), deck)


class Commands(Folder):

    def test_commands_and_threads(self):
        self.install("opencourant", "ccx", "mystran")
        crash = solvers.detect_job(self.write("crash.k", LSDYNA), self.dir)
        argv, cwd, env = solvers.build_command(crash, 6)
        self.assertEqual(argv[1:], ["crash.k", "6"])
        self.assertEqual(cwd, self.dir)
        beam = solvers.detect_job(self.write("beam.inp", ABAQUS), self.dir)
        argv, _cwd, env = solvers.build_command(beam, 3)
        self.assertEqual(argv[1:], ["-i", "beam"])
        self.assertEqual(env["OMP_NUM_THREADS"], "3")
        self.assertTrue(solvers.uses_threads("ccx"))
        self.assertFalse(solvers.uses_threads("mystran"))

    def test_results_folder_next_to_model(self):
        self.assertEqual(solvers.results_dir("/m/drop_0000.rad"), "/m/drop_results")
        self.assertEqual(solvers.results_dir("/m/case/"), "/m/case_results")

    def test_clean_stop_opencourant(self):
        self.install("opencourant")
        plan = solvers.detect_job(self.write("drop.k", LSDYNA), self.dir)
        self.assertTrue(solvers.request_clean_stop(plan))
        control = os.path.join(self.dir, "drop_0001.ctl")
        with open(control) as f:
            self.assertEqual(f.read(), "/STOP\n")
        solvers.clean_up_after_run(plan)
        self.assertFalse(os.path.exists(control))

    def test_clean_stop_openfoam_restores_controldict(self):
        self.install("openfoam")
        original = "application simpleFoam;\nstopAt endTime;\nendTime 500;\n"
        control = self.write("case/system/controlDict", original)
        plan = solvers.detect_job(os.path.join(self.dir, "case"), self.dir)
        self.assertTrue(solvers.request_clean_stop(plan))
        with open(control) as f:
            self.assertIn("stopAt writeNow;", f.read())
        solvers.clean_up_after_run(plan)
        with open(control) as f:
            self.assertEqual(f.read(), original)

    def test_no_clean_stop_for_calculix(self):
        self.install("ccx")
        plan = solvers.detect_job(self.write("beam.inp", ABAQUS), self.dir)
        self.assertFalse(solvers.request_clean_stop(plan))

    def test_physical_cores(self):
        self.assertGreaterEqual(solvers.physical_cores(), 1)
        self.assertLessEqual(solvers.physical_cores(), os.cpu_count() or 1)


class Monitors(Folder):

    def feed(self, monitor, fixture):
        with open(os.path.join(FIXTURES, fixture)) as f:
            for line in f:
                monitor.feed(line)

    def test_opencourant(self):
        shutil.copy(os.path.join(FIXTURES, "drop_0001.rad"), self.dir)
        m = monitors.make_monitor("opencourant", os.path.join(self.dir, "drop.k"), 4)
        self.feed(m, "opencourant_engine.txt")
        self.assertTrue(m.finished_ok)
        self.assertEqual(m.fraction, 1.0)
        self.assertEqual(dict(m.fields)["Energy error"], "-0.1 %")
        self.assertEqual(dict(m.fields)["Simulated time"], "0.015 of 0.015 s")
        self.assertEqual(m.warnings, [])
        self.assertIsNotNone(m.remaining)

    def test_opencourant_warnings(self):
        m = monitors.make_monitor("opencourant", os.path.join(self.dir, "drop.k"), 1)
        for i in range(15):
            m.feed(" NC= %d T= %.4E DT= 1.0E-06 ERR= %.1f%% DM/M= %.4E\n" % (i * 100, i * 1e-4, -0.5 * i, 0.01 * i))
        text = " ".join(m.warnings)
        self.assertIn("Energy error reached", text)
        self.assertIn("growing fast", text)
        self.assertIn("added", text)

    def test_calculix_reads_sta_and_cvg(self):
        deck = self.write("beam.inp", ABAQUS)
        shutil.copy(os.path.join(FIXTURES, "beam.sta"), os.path.join(self.dir, "beam.sta"))
        shutil.copy(os.path.join(FIXTURES, "beam.cvg"), os.path.join(self.dir, "beam.cvg"))
        m = monitors.make_monitor("ccx", deck, 2)
        self.assertEqual(m.steps, [("STATIC", 2.0)])
        m.feed(" STEP            1\n")
        m.poll()
        self.assertEqual(dict(m.fields)["Increment"], "4 (attempt 1, 2 iterations)")
        self.assertAlmostEqual(m.fraction, 0.5)            # step time 1.0 of a 2.0 step
        # 8 iterations; the 3 with a residual of exactly 0 are left out of the log plot
        self.assertEqual([x for x, _ in m.series["force residual"]], [1, 2, 3, 5, 7])
        m.feed(" Job finished\n")
        self.assertTrue(m.finished_ok)

    def test_mystran(self):
        m = monitors.make_monitor("mystran", os.path.join(self.dir, "bar.bdf"), 8)
        self.feed(m, "mystran_output.txt")
        self.assertTrue(m.finished_ok)
        self.assertIn("2 warning", m.warnings[0])
        self.assertEqual(m.threads, 8)
        self.assertEqual(dict(m.fields)["Threads"], "1 (MYSTRAN runs on one core)")

    def test_openfoam_progress_and_divergence(self):
        case = os.path.dirname(os.path.dirname(self.write("case/system/controlDict", "startTime 0;\nendTime 100;\n")))
        m = monitors.make_monitor("openfoam", case, 1)
        for t in range(1, 51):
            m.feed("Time = %d\n" % t)
            m.feed("smoothSolver:  Solving for Ux, Initial residual = %g, Final residual = 1e-6, No Iterations 2\n"
                   % (1e-3 if t < 30 else 0.5))
            m.feed("GAMG:  Solving for p, Initial residual = 0.01, Final residual = 1e-4, No Iterations 5\n")
        self.assertAlmostEqual(m.fraction, 0.5)
        self.assertEqual(sorted(m.series), ["U", "p"])
        self.assertIn("U is rising", m.warnings[0])
        m.feed("End\n")
        self.assertTrue(m.finished_ok)


if __name__ == "__main__":
    unittest.main()


class OtherSetups(Folder):
    """Started from the desktop menu, the app has no PATH from ~/.bashrc; it must still find older setups."""

    def test_alias_file_loaded_by_bashrc(self):
        ccx = self.write("old_setup/envs/calculix/bin/ccx", "#!/bin/sh\n")
        os.chmod(ccx, 0o755)
        radioss = self.write("old_setup/bin/openradioss", "#!/bin/sh\n")
        os.chmod(radioss, 0o755)
        aliases = self.write("old_setup/free_solvers_aliases.sh",
                             'export PATH="%s/old_setup/bin:$PATH"\nalias ccx=\'%s\'\n' % (self.dir, ccx))
        self.write("home/.bashrc", '[ -f "%s" ] && source "%s"    # free FE tools\n' % (aliases, aliases))
        install = os.path.join(self.dir, "solverbridge")
        self.assertEqual(solvers.find_command(("ccx",), install), ccx)
        self.assertEqual(solvers.find_command(("opencourant", "openradioss"), install), radioss)
        self.assertIsNone(solvers.find_command(("mystran",), install))

    def test_folders_recorded_by_earlier_installs(self):
        tool = self.write("elsewhere/bin/mystran", "#!/bin/sh\n")
        os.chmod(tool, 0o755)
        self.write("home/.config/solverbridge/locations", "install|%s/elsewhere\n" % self.dir)
        self.assertEqual(solvers.find_command(("mystran",), os.path.join(self.dir, "x")), tool)


class Preference(Folder):

    def test_opencourant_anywhere_beats_openradioss_on_path(self):
        self.install("openradioss")                                  # on PATH
        newer = self.write("other/bin/opencourant", "#!/bin/sh\n")   # in another setup
        os.chmod(newer, 0o755)
        self.write("home/.config/solverbridge/locations", "install|%s/other\n" % self.dir)
        found = solvers.find_command(("opencourant", "openradioss"), os.path.join(self.dir, "x"))
        self.assertEqual(found, newer)
        self.assertFalse(solvers.older_name(found))

    def test_openradioss_when_it_is_all_there_is(self):
        self.install("openradioss")
        found = solvers.find_command(("opencourant", "openradioss"), os.path.join(self.dir, "x"))
        self.assertTrue(solvers.older_name(found))


class LiveEnergies(Folder):
    """OpenCourant: energies read from the engine listing while it grows."""

    HEADER = ("   CYCLE    TIME      TIME-STEP  ELEMENT          ERROR  I-ENERGY    K-ENERGY T  K-ENERGY R  "
              "EXT-WORK     MAS.ERR     TOTAL MASS  MASS ADDED\n")
    ROW = "%8d  %.4E  0.7314E-06 SHELL         33   0.0%%   %s      %s   %s       0.000       0.000      0.5047E-01   0.000    \n"

    def test_energies_grow_with_the_listing(self):
        listing = self.write("drop_0001.out", self.HEADER + self.ROW % (0, 0.0, "0.000", "0.2500E+07", "0.000")
                             + "     ANIMATION FILE: dropA001 WRITTEN\n")
        m = monitors.make_monitor("opencourant", os.path.join(self.dir, "drop.k"), 4)
        m.poll()
        self.assertEqual(m.energies["kinetic"], [(0.0, 2.5e6)])
        with open(listing, "a") as f:
            f.write(self.ROW % (100, 1e-4, "7186.", "0.2492E+07", "9.518"))
            f.write("     300  0.2145E-03")                 # a line the engine is still writing
        m.poll()
        self.assertEqual(m.energies["internal"], [(0.0, 0.0), (1e-4, 7186.0)])
        self.assertAlmostEqual(m.energies["total"][1][1], 7186.0 + 2.492e6 + 9.518)
        self.assertEqual(list(m.views)[1], m.ENERGY_TITLE)

    def test_other_solvers_have_one_view(self):
        m = monitors.make_monitor("mystran", os.path.join(self.dir, "plate.bdf"), 1)
        self.assertEqual(len(m.views), 1)
