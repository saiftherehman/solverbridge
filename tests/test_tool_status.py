"""Tests for the Install page's tool states: installed, elsewhere, won't start, missing."""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "runner"))

import tool_status               # noqa: E402


class ToolStatus(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.install = os.path.join(self.dir, "solverbridge")
        self.other = os.path.join(self.dir, "free_solvers", "bin")
        os.makedirs(os.path.join(self.install, "bin"))
        os.makedirs(self.other)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = self.other
        self.addCleanup(os.environ.__setitem__, "PATH", old_path)
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = os.path.join(self.dir, "home")      # no setups from the real home folder
        self.addCleanup(os.environ.__setitem__, "HOME", old_home)
        import solvers
        solvers._setups = None
        self.addCleanup(setattr, solvers, "_setups", None)

    def command(self, folder, name):
        path = os.path.join(folder, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(path, 0o755)
        return path

    def test_installed_from_the_status_file(self):
        with open(os.path.join(self.install, ".status_registry"), "w") as f:
            f.write("ccx|OK       CalculiX ccx -> somewhere\nmystran|FAILED   MYSTRAN build\n")
        self.assertEqual(tool_status.installed_tools(self.install), {"ccx"})
        self.assertEqual(tool_status.tool_status("ccx", self.install).state, "installed")

    def test_found_elsewhere_on_path(self):
        path = self.command(self.other, "mystran")
        status = tool_status.tool_status("mystran", self.install)
        self.assertEqual((status.state, status.path), ("elsewhere", path))

    def test_old_openradioss_is_older_and_still_to_install(self):
        self.command(self.other, "openradioss")
        status = tool_status.tool_status("opencourant", self.install)
        self.assertEqual(status.state, "older")
        self.assertFalse(tool_status.present(status))

    def test_skip_list_for_the_terminal(self):
        import contextlib, io
        self.command(self.other, "ccx")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            tool_status.main([self.install, "miniforge", "ccx", "openfoam"])
        self.assertEqual(out.getvalue().split(), ["openfoam"])
        self.assertIn("SKIPPED  ccx, already on this computer", err.getvalue())

    def test_found_but_not_starting(self):
        self.command(self.other, "gmsh")
        old = tool_status.missing_libraries
        tool_status.missing_libraries = lambda path: ["libGLU.so.1"]
        try:
            status = tool_status.tool_status("gmsh", self.install)
        finally:
            tool_status.missing_libraries = old
        self.assertEqual((status.state, status.missing), ("broken", ["libGLU.so.1"]))

    def test_missing_and_scripts_have_no_library_check(self):
        self.assertEqual(tool_status.tool_status("openfoam", self.install).state, "missing")
        self.assertEqual(tool_status.missing_libraries(self.command(self.other, "mystran")), [])

    def test_real_program_has_its_libraries(self):
        self.assertEqual(tool_status.missing_libraries(sys.executable), [])


if __name__ == "__main__":
    unittest.main()
