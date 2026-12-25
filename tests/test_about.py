"""Tests for the version and the About texts."""

import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import about                     # noqa: E402


class About(unittest.TestCase):

    def test_version_matches_changelog(self):
        with open(os.path.join(ROOT, "CHANGELOG.md")) as f:
            newest = re.search(r"^## (\d\S*)", f.read(), re.M).group(1)   # an "Unreleased" section may come first
        self.assertEqual(about.version(), newest)

    def test_every_track_tool_has_a_licence(self):
        with open(os.path.join(ROOT, "tracks.conf")) as f:
            names = {line.split("|")[2].strip() for line in f if line.startswith("tool|")}
        credited = {name for name, _, _ in about.TOOLS}
        self.assertTrue(names - {"Result documents"} <= credited, names - credited)

    @unittest.skipIf(os.name == "nt", "setup.sh is Linux only")
    def test_setup_version(self):
        out = subprocess.run(["bash", os.path.join(ROOT, "setup.sh"), "--version"], stdout=subprocess.PIPE,
                             universal_newlines=True, timeout=30).stdout
        self.assertEqual(out.strip(), "SolverBridge " + about.version())


if __name__ == "__main__":
    unittest.main()
