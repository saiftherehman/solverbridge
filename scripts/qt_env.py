#!/usr/bin/env python3
"""The Qt window's own Python environment with PySide6 (requirements-qt.txt).

  qt_env.py check     prints the environment's Python and exits 0 when it is ready
  qt_env.py install   creates or updates it (about 85 MB download), or says why it cannot

setup.sh runs install when it opens the window from a terminal; started from the menu without a
ready environment it opens the GTK window. The folder carries the uninstall marker.
"""

import os
import platform
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))      # scripts/
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "installer"))
import platforms                                         # noqa: E402

REQUIREMENTS = os.path.join(ROOT, "requirements-qt.txt")
MIN_PYTHON = (3, 10)              # PySide6 6.12 wheels
MIN_GLIBC = (2, 34)               # its Linux wheels are manylinux_2_34
CHECK_TIMEOUT = 60                # seconds; the first import of Qt can be slow
INSTALL_TIMEOUT = 1800


def env_python(env=None):
    env = env or platforms.QT_ENV
    return os.path.join(env, "Scripts", "python.exe") if platforms.WINDOWS else os.path.join(env, "bin", "python")


def pinned(path=REQUIREMENTS):
    """The PySide6-Essentials version requirements-qt.txt asks for."""
    with open(path) as f:
        match = re.search(r"^pyside6-essentials==(\S+)", f.read(), re.M | re.I)
    return match.group(1) if match else None


def ready():
    """True when the environment has the pinned PySide6."""
    python = env_python()
    if not os.path.isfile(python):
        return False
    try:
        out = subprocess.run([python, "-c", "import PySide6; print(PySide6.__version__)"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=CHECK_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.returncode == 0 and out.stdout.strip() == pinned()


def why_not(version=None, libc=None):
    """The reason this computer cannot run the Qt window, or None."""
    version = version or sys.version_info[:2]
    if tuple(version) < MIN_PYTHON:
        return "Python %d.%d is older than %d.%d" % (tuple(version) + MIN_PYTHON)
    name, number = libc or (platform.libc_ver() if platforms.LINUX else ("", ""))
    if name == "glibc" and number:
        found = tuple(int(part) for part in number.split(".")[:2])
        if found < MIN_GLIBC:
            return "glibc %s is older than %d.%d (RHEL 8 and similar systems)" % ((number,) + MIN_GLIBC)
    return None


def run(command, timeout=INSTALL_TIMEOUT, quiet=False):
    try:
        out = subprocess.DEVNULL if quiet else None
        return subprocess.run(command, stdout=out, stderr=out, timeout=timeout).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def pip_command(python):
    """pip inside the environment, else the system's pip pointed at it (needs pip 22.3 or newer)."""
    if run([python, "-m", "pip", "--version"], CHECK_TIMEOUT, quiet=True):
        return [python, "-m", "pip"]
    if run([sys.executable, "-m", "pip", "--version"], CHECK_TIMEOUT, quiet=True):
        return [sys.executable, "-m", "pip", "--python", python]
    return None


def install():
    if ready():
        print("Qt window: ready (%s)" % platforms.QT_ENV)
        return 0
    reason = why_not()
    if reason:
        print("Qt window not installed: %s. The GTK window is used instead." % reason)
        return 1
    env, fresh = platforms.QT_ENV, not os.path.isfile(env_python())
    print("Installing the Qt window into %s (PySide6 %s, about 85 MB download) ..." % (env, pinned()))
    if fresh:
        # Debian and Ubuntu leave out ensurepip unless python3-venv is installed
        if not run([sys.executable, "-m", "venv", env], quiet=True):
            shutil.rmtree(env, ignore_errors=True)
            if not run([sys.executable, "-m", "venv", "--without-pip", env]):
                print("Could not create %s. The GTK window is used instead." % env)
                return 1
        open(os.path.join(env, platforms.MARKER), "a").close()
    pip = pip_command(env_python())
    if pip is None:
        print("No pip to install Qt with. Ubuntu: sudo apt install python3-venv python3-pip, then run setup.sh "
              "again. The GTK window is used until then.")
        if fresh:
            shutil.rmtree(env, ignore_errors=True)
        return 1
    if not run(pip + ["install", "--disable-pip-version-check", "--require-hashes", "-r", REQUIREMENTS]) or not ready():
        print("Installing Qt failed (see the lines above). The GTK window is used; run setup.sh again to retry.")
        if fresh:
            shutil.rmtree(env, ignore_errors=True)      # no half-made environment left behind
        return 1
    print("Qt window installed.")
    return 0


def main(argv):
    if argv[:1] == ["check"]:
        if ready():
            print(env_python())
            return 0
        return 1
    if argv[:1] == ["install"]:
        return install()
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
