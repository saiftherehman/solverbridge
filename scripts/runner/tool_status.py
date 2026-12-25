"""Where each tool is on this computer, for the Install tools page.

A tool counts as installed when SolverBridge's own status file says so. Tools
installed some other way (an older setup, the distribution's packages) are
found through their commands on PATH and shown as "elsewhere", so the
Install page agrees with the Run page, which uses them too. A found program
whose libraries are missing is reported as not starting. For Result documents
the Python libraries are checked instead: all there (elsewhere), some (partial)
or none.
"""

import os
import shutil
import subprocess

import sys

from solvers import find_command, older_name

# tool id (tracks.conf) -> commands that show it is there
TOOL_COMMANDS = {
    "opencourant": ("opencourant", "openradioss"),
    "ccx": ("ccx",),
    "mystran": ("mystran",),
    "openfoam": ("openfoam", "simpleFoam"),
    "paraview": ("paraview",),
    "freecad": ("freecad", "FreeCAD"),
    "gmsh": ("gmsh",),
}
LDD_TIMEOUT = 5                  # seconds


class Status:
    def __init__(self, state, path=None, missing=()):
        self.state = state            # "installed", "elsewhere", "older", "partial", "broken" or "missing"
        self.path = path              # the command found, for elsewhere and broken
        self.missing = list(missing)  # libraries a broken program cannot find


def installed_tools(install_dir):
    """Tools the install folder's status file lists as installed."""
    registry = os.path.join(install_dir, ".status_registry")
    try:
        with open(registry) as f:
            return {line.split("|")[0] for line in f if "|OK" in line}
    except OSError:
        return set()


def missing_libraries(path):
    """Libraries the dynamic loader cannot find for an ELF program (empty for scripts)."""
    real = os.path.realpath(path)
    try:
        with open(real, "rb") as f:
            if f.read(4) != b"\x7fELF":
                return []
        ldd = shutil.which("ldd")
        if not ldd:
            return []
        out = subprocess.run([ldd, real], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             universal_newlines=True, timeout=LDD_TIMEOUT).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({line.split()[0] for line in out.splitlines() if "not found" in line})


def tool_status(tool_id, install_dir, installed=None):
    installed = installed_tools(install_dir) if installed is None else installed
    if tool_id in installed:
        return Status("installed")
    if tool_id == "reports":
        # the document libraries may already be in the system's Python
        from doc_libs import LIBRARIES, best_python
        libs = best_python(install_dir)
        if libs.complete:
            return Status("elsewhere", libs.python)
        if libs.present & set(LIBRARIES) - {"PIL"}:
            return Status("partial", libs.python, libs.missing())
        return Status("missing")
    commands = TOOL_COMMANDS.get(tool_id)
    path = find_command(commands, install_dir) if commands else None
    if not path:
        return Status("missing")
    missing = missing_libraries(path)
    if missing:
        return Status("broken", path, missing)
    return Status("older" if older_name(path) else "elsewhere", path)


def present(status):
    """Working and current: no need to install it again."""
    return status.state in ("installed", "elsewhere")


# why a tool is still to install, for the question before installing
NOT_HERE = {"older": "only the older OpenRadioss is here", "broken": "the one here won't start",
            "partial": "only partly here", "missing": "not on this computer"}


def outside_note(statuses):
    """The note under the tool list when tools were found outside the install folder, else None.
    statuses: {tool id: Status}."""
    outside = sorted({os.path.dirname(os.path.dirname(st.path)).replace(os.path.expanduser("~"), "~")
                      for tool_id, st in statuses.items()
                      if st.state in ("elsewhere", "older", "broken") and tool_id != "reports"})   # .../bin/ccx -> ...
    if not outside:
        return None
    return ("Tools marked elsewhere, older here or won't start were found in %s, outside the install folder below. "
            "Hover over them for details. Install them here to manage them with SolverBridge."
            % ", ".join(outside[:3]))


def skip_question(selection, statuses, names):
    """Before installing: (tools already here, tools to install, the question's text), or None when
    nothing is here yet. names: {tool id: name}."""
    here = [t for t in selection if present(statuses[t])]
    if not here:
        return None
    rest = [t for t in selection if t not in here]
    lines = ["Already here, skipped: " + ", ".join(names[t] for t in here) + "."]
    if rest:
        lines.append("To install: " + ", ".join("%s (%s)" % (names[t], NOT_HERE[statuses[t].state]) for t in rest) + ".")
    return here, rest, "\n\n".join(lines)


def describe(status, install_dir):
    """(label, style, tooltip) for the Install page. style is a shared key: dim, ok or fail."""
    return {
        "installed": ("installed", "ok", "Installed by SolverBridge in %s" % install_dir),
        "elsewhere": ("elsewhere", "dim", "Found at %s, installed outside SolverBridge. The Run page "
                      "uses it; install it here to keep all tools in one place." % status.path),
        "older": ("older here", "dim", "Found OpenRadioss at %s, the older name of OpenCourant. "
                  "The Run page uses it until OpenCourant is installed; installing gets you OpenCourant."
                  % status.path),
        "broken": ("won't start", "fail", "Found at %s, but it cannot start: missing %s. Install it "
                   "here to get a working copy." % (status.path, ", ".join(status.missing))),
        "partial": ("partly here", "dim", "Some of its libraries are in %s; missing: %s. Documents "
                    "that need only what is there can be made now; install it here for all of them."
                    % (status.path, ", ".join(status.missing))),
        "missing": ("", "dim", None)}[status.state]


def main(argv):
    """tool_status.py <install folder> <tool>... : prints the tools that still need installing, one
    line each, and says on stderr which ones are skipped (used by setup.sh in the terminal)."""
    install_dir, tools = argv[0], argv[1:]
    installed = installed_tools(install_dir)
    for tool in tools:
        if tool == "miniforge":
            continue                  # the scripts add it again when a tool still to install needs it
        status = tool_status(tool, install_dir, installed)
        if present(status):
            where = "installed by SolverBridge" if status.state == "installed" else status.path
            print("SKIPPED  %s, already on this computer (%s). Use --reinstall to install it anyway."
                  % (tool, where), file=sys.stderr)
        else:
            print(tool)


if __name__ == "__main__":
    main(sys.argv[1:])
