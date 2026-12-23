"""What the About dialog and `solverbridge --version` show: version, purpose, links and the
licences of the tools SolverBridge downloads (each keeps its own licence)."""

import os

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
NAME = "SolverBridge"
SUMMARY = ("Downloads and installs free FE and CFD tools, chosen by learning track, converts models "
           "from commercial formats, runs them and makes reports of the results.")
WEBSITE = "https://github.com/saiftherehman/solverbridge"
RELEASES = WEBSITE + "/releases"
COPYRIGHT = "Copyright (c) 2026 saiftherehman"
LICENCE = "MIT"

# (tool, licence, home page): checked against each project's own licence file, 2026-12-24
TOOLS = [
    ("CalculiX", "GPL-2.0", "https://www.dhondt.de"),
    ("MYSTRAN", "MIT", "https://github.com/MystranSolver/MYSTRANSolver"),
    ("OpenCourant", "AGPL-3.0", "https://github.com/OpenCourant/OpenCourant"),
    ("OpenFOAM", "GPL-3.0", "https://www.openfoam.com"),
    ("FreeCAD", "LGPL-2.1", "https://www.freecad.org"),
    ("Gmsh", "AGPL-3.0-or-later", "https://gmsh.info"),
    ("ParaView", "BSD-3-Clause", "https://www.paraview.org"),
    ("Miniforge", "BSD-3-Clause", "https://github.com/conda-forge/miniforge"),
]


def version():
    try:
        with open(os.path.join(ROOT, "VERSION")) as f:
            return f.read().strip()
    except OSError:
        return "unknown"
