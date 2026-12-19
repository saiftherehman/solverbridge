"""Which Python on this computer can make the result documents, and what it is missing.

The documents need a few Python libraries. They may come from the Result
documents tool (its own environment) or already be in the system's Python.
best_python() checks both, prefers the one that can make the most, and says
which library each missing document type needs, so nothing is installed that
the computer already has.
"""

import os
import subprocess
import sys

# import name -> name to show (and to install)
LIBRARIES = {"pptx": "python-pptx", "docx": "python-docx", "reportlab": "reportlab", "matplotlib": "matplotlib",
             "PIL": "Pillow"}
# document type -> libraries it needs; plots (matplotlib) are optional for all of them
NEEDS = {"pptx": ("pptx", "PIL"), "pdf": ("reportlab", "PIL"), "docx": ("docx",), "csv": ()}
PROBE_TIMEOUT = 20               # seconds; importing matplotlib the first time can be slow
_cache = {}


class Libraries:
    def __init__(self, python, present):
        self.python = python          # interpreter to run make_documents.py with, None if none found
        self.present = set(present)   # import names it has

    def missing_for(self, fmt):
        return [LIBRARIES[m] for m in NEEDS[fmt] if m not in self.present]

    @property
    def plots(self):
        return "matplotlib" in self.present

    @property
    def complete(self):
        return set(LIBRARIES) <= self.present

    def missing(self):
        return [name for mod, name in LIBRARIES.items() if mod not in self.present]


def candidates(install_dir):
    """The Result documents tool's Python first, then the system's."""
    found = []
    for path in (os.path.join(install_dir, "envs", "reports", "bin", "python"),
                 os.path.join(install_dir, "envs", "reports", "python.exe"),
                 sys.executable, "/usr/bin/python3"):
        if path and os.access(path, os.X_OK) and os.path.realpath(path) not in [os.path.realpath(p) for p in found]:
            found.append(path)
    return found


def probe(python):
    """Import names (of LIBRARIES) this interpreter has; cached per interpreter."""
    if python not in _cache:
        code = ("import importlib.util as u; print(' '.join(m for m in %r if u.find_spec(m)))"
                % (list(LIBRARIES),))
        try:
            out = subprocess.run([python, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 universal_newlines=True, timeout=PROBE_TIMEOUT).stdout
            _cache[python] = set(out.split())
        except (OSError, subprocess.SubprocessError):
            _cache[python] = set()
    return _cache[python]


def best_python(install_dir, refresh=False):
    """Libraries of the interpreter that can make the most document types (the tool's own on a tie)."""
    if refresh:
        _cache.clear()
    best = Libraries(None, ())
    for python in candidates(install_dir):
        libs = Libraries(python, probe(python))
        score = (sum(not libs.missing_for(f) for f in NEEDS), libs.plots)
        if best.python is None or score > (sum(not best.missing_for(f) for f in NEEDS), best.plots):
            best = libs
    return best
