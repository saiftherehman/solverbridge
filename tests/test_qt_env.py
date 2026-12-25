"""Tests for the Qt window's environment: the pinned version and when a computer cannot run it."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import qt_env                    # noqa: E402


class QtEnv(unittest.TestCase):

    def test_pinned_version(self):
        self.assertRegex(qt_env.pinned(), r"^\d+\.\d+\.\d+$")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("shiboken6==1.0\n")
        self.addCleanup(os.remove, f.name)
        self.assertIsNone(qt_env.pinned(f.name))

    def test_why_not(self):
        self.assertIsNone(qt_env.why_not((3, 12), ("glibc", "2.39")))
        self.assertIn("Python 3.9", qt_env.why_not((3, 9), ("glibc", "2.39")))
        self.assertIn("RHEL 8", qt_env.why_not((3, 12), ("glibc", "2.28")))
        self.assertIsNone(qt_env.why_not((3, 12), ("", "")))          # not glibc (Windows, macOS, musl)

    def test_environment_python(self):
        python = qt_env.env_python("/x/env")
        self.assertTrue(python.endswith(os.path.join("Scripts", "python.exe") if os.name == "nt"
                                        else os.path.join("bin", "python")))

    def test_check_without_environment(self):
        old = qt_env.platforms.QT_ENV
        qt_env.platforms.QT_ENV = os.path.join(tempfile.gettempdir(), "no-such-solverbridge-qt-env")
        self.addCleanup(setattr, qt_env.platforms, "QT_ENV", old)
        self.assertEqual(qt_env.main(["check"]), 1)


if __name__ == "__main__":
    unittest.main()
