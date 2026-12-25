"""Where the solvers a conversion checks with are found: the same lookup as the Run page
(SolverBridge's install folder, then PATH and older setups), so a solver found elsewhere on this
computer is used for the check too."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "runner"))
from solvers import find_command          # noqa: E402,F401
