"""Which free solver runs a model, and how to start and stop it.

detect_job() looks at a model file (or an OpenFOAM case folder) and returns a
Plan: the solver to use, or the problem that stops the run (solver not
installed, model needs converting first, format not supported). The Run page
shows that problem instead of starting anything.

No GTK here, so the logic can be tested on its own (tests/test_runner.py).
"""

import glob
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "converter"))
from detect import FORMATS, detect_format      # noqa: E402

DEFAULT_INSTALL_DIR = os.path.join(os.path.expanduser("~"), "solverbridge")


class Solver:
    def __init__(self, sid, name, tool, commands, results):
        self.id = sid
        self.name = name
        self.tool = tool              # tool id in tracks.conf (for "install it" hints)
        self.commands = commands      # command names, first found wins
        self.results = results        # what the results are and how to view them


SOLVERS = {s.id: s for s in (
    Solver("opencourant", "OpenCourant", "opencourant", ("opencourant", "openradioss"),
           "animation files (A001 ...) and time history (T01), shown in ParaView"),
    Solver("ccx", "CalculiX", "ccx", ("ccx",),
           ".frd results and .dat tables, shown in ParaView"),
    Solver("mystran", "MYSTRAN", "mystran", ("mystran",),
           ".F06 listing with displacements, stresses and frequencies"),
    Solver("openfoam", "OpenFOAM", "openfoam", ("openfoam",),
           "time folders in the case, shown in ParaView through case.foam"),
)}

# memory of an OpenCourant run per byte of model file (Dodge RAM: 289 MB of decks, 11.6 GB peak)
MEMORY_PER_MODEL_BYTE = 40
MEMORY_SHARE = 0.8               # warn when a run needs more than this share of the free memory

# formats that a free solver cannot read as they are: convert them first
CONVERT_FIRST = {"pamcrash", "fluent", "starccm"}


class Plan:
    """What happens when the user presses Run for this model."""

    def __init__(self, model, solver=None, command=None, problem=None, action=None, format_name=""):
        self.model = model            # model file, or the case folder for OpenFOAM
        self.solver = solver          # Solver or None
        self.command = command        # full path of the solver command, None if not installed
        self.problem = problem        # text shown on the page when the run cannot start
        self.action = action          # "install", "convert" or None: the way out of the problem
        self.format_name = format_name
        self.notice = None            # a warning that does not stop the run (memory)

    @property
    def ok(self):
        return self.problem is None


# where tools may already be set up: SolverBridge's default folder, the folder of the setup
# scripts before SolverBridge, and the shell start files that load their alias files
KNOWN_SETUPS = ("~/solverbridge", "~/free_solvers")
SHELL_START_FILES = ("~/.bashrc", "~/.bash_profile", "~/.profile", "~/.zshrc")
_setups = None


def other_setups(refresh=False):
    """(bin folders, {command: path}) of tool setups on this computer, found without PATH.

    Programs started from the desktop menu do not get the PATH a terminal builds from
    ~/.bashrc, so the folders and aliases that file loads are read here directly."""
    global _setups
    if _setups is not None and not refresh:
        return _setups
    home = os.path.expanduser("~")
    folders = [os.path.expanduser(f) for f in KNOWN_SETUPS]
    config = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "solverbridge")
    try:
        with open(os.path.join(config, "locations")) as f:
            folders += [line.split("|", 1)[1].strip() for line in f if line.startswith("install|")]
    except OSError:
        pass
    alias_files = []
    for start in SHELL_START_FILES:
        try:
            with open(os.path.expanduser(start), errors="replace") as f:
                alias_files += re.findall(r"source\s+[\"']?([^\"'\s]+_aliases\.sh)", f.read())
        except OSError:
            pass
    for folder in folders:
        alias_files += glob.glob(os.path.join(glob.escape(folder), "*_aliases.sh"))
    bins, commands = [], {}
    for alias_file in dict.fromkeys(alias_files):
        try:
            with open(alias_file, errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        folders.append(os.path.dirname(alias_file))
        for name, target in re.findall(r"^alias ([\w.-]+)='([^' ]+)'$", text, re.M):
            if os.access(target, os.X_OK) and not os.path.isdir(target):
                commands.setdefault(name, target)
        bins += [b for b in re.findall(r'^export PATH="([^":$]+)', text, re.M)]
    bins += [os.path.join(f, "bin") for f in folders]
    _setups = ([b for b in dict.fromkeys(bins) if os.path.isdir(b)], commands)
    return _setups


def find_command(names, install_dir):
    """Path of the first of names found anywhere: names are in order of preference (OpenCourant
    before its older name OpenRadioss), and each is looked for in <install_dir>/bin, on PATH and
    in other setups on this computer before the next name is tried."""
    bins, commands = other_setups()
    for name in names:
        path = os.path.join(install_dir, "bin", name)
        if os.access(path, os.X_OK):
            return path
        path = shutil.which(name)
        if path:
            return path
        if name in commands:
            return commands[name]
        for folder in bins:
            path = os.path.join(folder, name)
            if os.access(path, os.X_OK) and not os.path.isdir(path):
                return path
    return None


def older_name(command):
    """True when the command found is OpenRadioss, the older name of OpenCourant."""
    return bool(command) and os.path.basename(command).startswith("openradioss")


def openfoam_case(path):
    """The case folder if path is one (or a file inside system/), else None."""
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    for candidate in (folder, os.path.dirname(folder)):
        if os.path.isfile(os.path.join(candidate, "system", "controlDict")):
            return candidate
    return None


def detect_job(path, install_dir=DEFAULT_INSTALL_DIR):
    path = os.path.abspath(path)
    case = openfoam_case(path)
    if case:
        return _with_command(Plan(case, SOLVERS["openfoam"], format_name="OpenFOAM case"), install_dir)
    if os.path.isdir(path):
        return Plan(path, problem="This folder is not an OpenFOAM case (no system/controlDict). "
                                  "Choose a model file or a case folder.")
    if path.lower().endswith("_0000.rad"):
        return _with_command(Plan(path, SOLVERS["opencourant"], format_name="Radioss starter deck"), install_dir)
    try:
        fmt = detect_format(path)
    except OSError as err:
        return Plan(path, problem="The file cannot be read: %s" % err.strerror)
    name = FORMATS.get(fmt, "")
    if fmt == "lsdyna":
        return _with_command(Plan(path, SOLVERS["opencourant"], format_name=name), install_dir)
    if fmt == "nastran":
        return _with_command(Plan(path, SOLVERS["mystran"], format_name=name), install_dir)
    if fmt == "abaqus":
        if _has_parts(path):
            return Plan(path, format_name=name, action="convert", problem=(
                "This Abaqus deck uses Parts and an Assembly, which CalculiX does not read. "
                "Convert it to CalculiX first (Convert a model page), then run the converted deck."))
        return _with_command(Plan(path, SOLVERS["ccx"], format_name="Abaqus-style deck (CalculiX)"), install_dir)
    if fmt in CONVERT_FIRST:
        return Plan(path, format_name=name, action="convert", problem=(
            "No free solver reads a %s directly. Convert it first (Convert a model page), "
            "then run the converted model." % name))
    return Plan(path, problem=(
        "No free solver here reads this file. Supported: LS-DYNA .k/.key and Radioss _0000.rad (OpenCourant), "
        "CalculiX/Abaqus .inp (CalculiX), Nastran .bdf/.dat (MYSTRAN), OpenFOAM case folders (OpenFOAM)."))


def available_memory():
    """Free memory in bytes (MemAvailable), None where /proc/meminfo is not readable."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def model_bytes(model):
    """Size of a model with the files next to it that it may include (same extension family)."""
    folder = os.path.dirname(model)
    ext = os.path.splitext(model)[1].lower()
    family = (".k", ".key", ".dyn") if ext in (".k", ".key", ".dyn") else (ext,)
    return sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)
               if os.path.splitext(f)[1].lower() in family and os.path.isfile(os.path.join(folder, f)))


def memory_notice(plan, free=None):
    if plan.solver.id != "opencourant" or os.path.isdir(plan.model):
        return None
    need = model_bytes(plan.model) * MEMORY_PER_MODEL_BYTE
    free = available_memory() if free is None else free
    if free is None or need <= MEMORY_SHARE * free:
        return None
    return ("This model may need about %.0f GB of memory and %.0f GB are free. Close other programs before "
            "running, or the computer may become very slow." % (need / 1e9, free / 1e9))


def _with_command(plan, install_dir):
    plan.command = find_command(plan.solver.commands, install_dir)
    plan.notice = memory_notice(plan)
    if plan.command is None:
        plan.action = "install"
        plan.problem = ("%s is needed for this model but is not installed. Install it on the "
                        "Install tools page, then come back." % plan.solver.name)
    return plan


def _has_parts(path):
    with open(path, errors="replace") as f:
        return re.search(r"^\*(PART|ASSEMBLY)\s*,", f.read(2000000), re.I | re.M) is not None


def model_in_folder(folder):
    """The model a converter wrote into folder (the folder itself for an OpenFOAM case)."""
    if openfoam_case(folder):
        return openfoam_case(folder)
    for pattern in (r"_0000\.rad$", r"\.(k|key)$", r"\.inp$", r"\.bdf$"):
        for name in sorted(os.listdir(folder)):
            if re.search(pattern, name, re.I):
                return os.path.join(folder, name)
    return None


# --------------------------------------------------------------------------- running
def job_name(model):
    """Short name of a run: file name without extension, or the case folder name."""
    base = os.path.basename(model.rstrip(os.sep))
    return base if os.path.isdir(model) else re.sub(r"_0000$", "", os.path.splitext(base)[0])


def results_dir(model):
    """Folder for the run log, run summary and documents, next to the model."""
    return os.path.join(os.path.dirname(model.rstrip(os.sep)), job_name(model) + "_results")


def openfoam_application(case):
    """The solver named in system/controlDict (simpleFoam, pimpleFoam ...)."""
    value = read_foam_entry(os.path.join(case, "system", "controlDict"), "application")
    return value or "simpleFoam"


def read_foam_entry(path, key):
    try:
        with open(path, errors="replace") as f:
            text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    except OSError:
        return None
    match = re.search(r"^\s*%s\s+([^;]+);" % re.escape(key), text, re.M)
    return match.group(1).strip() if match else None


def build_command(plan, threads):
    """(argv, working folder, extra environment) to start the run."""
    solver, model = plan.solver.id, plan.model
    env = {"OMP_NUM_THREADS": str(threads)}
    if solver == "opencourant":
        return [plan.command, os.path.basename(model), str(threads)], os.path.dirname(model), env
    if solver == "ccx":
        env.update(CCX_NPROC_EQUATION_SOLVER=str(threads), CCX_NPROC_STIFFNESS=str(threads))
        return [plan.command, "-i", job_name(model)], os.path.dirname(model), env
    if solver == "mystran":
        return [plan.command, os.path.basename(model)], os.path.dirname(model), env
    return [plan.command, openfoam_application(model)], model, env


def physical_cores():
    """Cores without hyperthreads: OpenCourant ran 2.5 times slower on 8 logical
    CPUs than on the 4 real cores of the same machine."""
    pairs = set()
    try:
        with open("/proc/cpuinfo") as f:
            phys = None
            for line in f:
                key, _, value = line.partition(":")
                if key.strip() == "physical id":
                    phys = value.strip()
                elif key.strip() == "core id":
                    pairs.add((phys, value.strip()))
    except OSError:
        pass
    return len(pairs) or os.cpu_count() or 1


def uses_threads(solver_id):
    """MYSTRAN and serial OpenFOAM runs use one core whatever is asked."""
    return solver_id in ("opencourant", "ccx")


def request_clean_stop(plan):
    """Ask the solver to stop and write its results. False if it has no way to."""
    if plan.solver.id == "opencourant":
        # the engine reads <root>_0001.ctl while running: /STOP writes a restart and ends
        with open(_oc_control_file(plan.model), "w") as f:
            f.write("/STOP\n")
        return True
    if plan.solver.id == "openfoam":
        # controlDict is re-read during the run: stopAt writeNow writes the current time and ends
        path = os.path.join(plan.model, "system", "controlDict")
        with open(path) as f:
            text = f.read()
        if not os.path.exists(path + ".before-stop"):
            with open(path + ".before-stop", "w") as f:
                f.write(text)
        new, n = re.subn(r"^(\s*stopAt\s+)[^;]+;", r"\1writeNow;", text, flags=re.M)
        with open(path, "w") as f:
            f.write(new if n else text.rstrip() + "\nstopAt writeNow;\n")
        return True
    return False


def clean_up_after_run(plan):
    """Undo what request_clean_stop changed, so the next run starts normally."""
    if plan.solver.id == "opencourant":
        try:
            os.remove(_oc_control_file(plan.model))
        except OSError:
            pass
    elif plan.solver.id == "openfoam":
        path = os.path.join(plan.model, "system", "controlDict")
        if os.path.exists(path + ".before-stop"):
            os.replace(path + ".before-stop", path)


def _oc_control_file(model):
    return os.path.join(os.path.dirname(model), job_name(model) + "_0001.ctl")
