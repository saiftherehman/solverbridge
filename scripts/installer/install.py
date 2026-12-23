#!/usr/bin/env python3
"""Install the downloaded tools, write their commands and the command list.

    install.py [track or tool ...]     (no argument: every tool)
    install.py --list
    install.py --aliases-only          (rewrite the alias file and command list only)

Downloads come from ~/solverbridge/downloads (DOWNLOAD_DIR), tools go to
~/solverbridge (INSTALL_PREFIX). No root rights needed. The output and the
"@@" lines (FS_PROGRESS=1) are the ones the app window reads; the results and
commands of each tool are kept in two small registry files, so installing
single tools keeps the entries of the others. NO_BASHRC=1 leaves ~/.bashrc
alone.
"""

import datetime
import glob
import os
import platform
import re
import shutil
import socket
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import catalog                   # noqa: E402
import platforms                 # noqa: E402
from progress import event, say  # noqa: E402

if platforms.WINDOWS:
    import recipes_windows as recipes      # noqa: E402
else:
    import recipes                         # noqa: E402

ORDER = ["miniforge", "opencourant", "ccx", "mystran", "openfoam", "paraview", "freecad", "gmsh", "reports", "help"]
CONDA_TIMEOUT = 3600             # seconds for one conda create
LDD_TIMEOUT = 20


class Installer:
    """State of one install run, and the helpers the recipes share."""

    def __init__(self, want, downloads, prefix):
        self.want = want
        self.dl = downloads
        self.prefix = prefix
        self.bin = os.path.join(prefix, "bin")
        self.logs = os.path.join(prefix, "install_logs")
        self.aliases_file = os.path.join(prefix, "solverbridge_aliases.sh")
        self.report_file = os.path.join(prefix, "SOLVERBRIDGE_COMMANDS.txt")
        self.reg_alias = os.path.join(prefix, ".alias_registry")
        self.reg_status = os.path.join(prefix, ".status_registry")
        self.windows = platforms.WINDOWS
        self.summary = []        # "tool|OK       text"
        self.aliases = []        # "tool|name|command|usage|description"
        self.current = ""
        self.nproc = platforms.cpu_count()
        self.root = catalog.ROOT

    # ---- reporting, as the window reads it
    def step(self, tool, title):
        self.current = tool
        say()
        say("=== [%s] %s" % (tool, title))
        event("inst-start", tool)

    def _result(self, kind, word, text):
        self.summary.append("%s|%-8s %s" % (self.current, word, text))
        say("  -> %s: %s" % (word, text))
        event("inst-" + kind, self.current, text)

    def ok(self, text):
        self._result("ok", "OK", text)

    def fail(self, text):
        self._result("fail", "FAILED", text)

    def skip(self, text):
        self._result("skip", "SKIPPED", text)

    def alias(self, name, command, usage, description):
        self.aliases.append("|".join((self.current, name, command, usage, description)))

    # ---- helpers
    def log(self, name):
        return os.path.join(self.logs, name)

    def newest(self, pattern):
        """Newest download matching a glob in the download folder (natural sort), or None."""
        def key(path):
            return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", os.path.basename(path))]
        found = sorted(glob.glob(os.path.join(glob.escape(self.dl), pattern)), key=key)
        return found[-1] if found else None

    def env_python(self, env):
        """The Python of a conda environment (or of Miniforge itself)."""
        return os.path.join(env, "python.exe") if self.windows else os.path.join(env, "bin", "python")

    def has_conda(self):
        return os.path.isfile(self.env_python(os.path.join(self.prefix, "miniforge3")))

    def conda_create(self, env, packages, log_name, extra=()):
        """conda create through Miniforge's own Python (works with very long install paths)."""
        python = self.env_python(os.path.join(self.prefix, "miniforge3"))
        cmd = [python, "-m", "conda", "create", "-y", "-q", "-p", env, "-c", "conda-forge"] + list(extra) + packages
        return self.run(cmd, log_name, timeout=CONDA_TIMEOUT)

    def run(self, cmd, log_name, timeout=None, cwd=None, env=None, append=False):
        """Run a command, output to the install log; True on success."""
        with open(self.log(log_name), "a" if append else "w") as out:
            try:
                return subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, timeout=timeout, cwd=cwd,
                                      env=env).returncode == 0
            except (OSError, subprocess.SubprocessError) as err:
                out.write("\n%s\n" % err)
                return False

    def missing_libs(self, path, env=None):
        """Libraries the loader cannot find for an ELF program ([] for scripts or when ldd is missing)."""
        if not path or not os.path.isfile(path) or not shutil.which("ldd"):
            return []
        try:
            out = subprocess.run(["ldd", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 universal_newlines=True, timeout=LDD_TIMEOUT, env=env).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        return [line.split()[0] for line in out.splitlines() if "not found" in line]

    def link(self, target, name):
        """bin/<name> -> target (replacing what was there); on Windows a <name>.cmd that runs it,
        since links there need administrator rights."""
        if self.windows:
            self.script(name, '@"%s" %%*\r\n' % target)
            return
        path = os.path.join(self.bin, name)
        if os.path.lexists(path):
            os.remove(path)
        os.symlink(target, path)

    def script(self, name, text):
        """An executable wrapper script in bin/ (<name>.cmd on Windows)."""
        path = os.path.join(self.bin, name + (".cmd" if self.windows else ""))
        if os.path.lexists(path):
            os.remove(path)
        with open(path, "w", newline="") as f:     # .cmd text already ends lines with \r\n
            f.write(text)
        os.chmod(path, 0o755)

    # ---- registries, alias file, command list
    def write_registries(self):
        # a tool that only refreshed its commands (Miniforge on every run) keeps its status line
        reported = {line.split("|", 1)[0] for line in self.summary}
        ran = reported | {line.split("|", 1)[0] for line in self.aliases}

        def merge(path, new, ran):
            try:
                with open(path) as f:
                    old = [l.rstrip("\n") for l in f if l.strip()]
            except OSError:
                old = []
            kept = [l for l in old if l.split("|", 1)[0] not in ran] + new
            with open(path + ".new", "w") as f:
                f.write("".join(l + "\n" for l in kept))
            os.replace(path + ".new", path)
            return kept

        def ordered(lines):
            return [l for tool in ORDER for l in lines if l.split("|", 1)[0] == tool]

        self.aliases = ordered(merge(self.reg_alias, self.aliases, ran))
        self.summary = [l.split("|", 1)[1] for l in ordered(merge(self.reg_status, self.summary, reported))]

    def write_alias_file(self):
        """Linux: the alias file, loaded from ~/.bashrc. Windows: every command is a .cmd file in
        bin, so bin only has to be on the user's PATH."""
        if self.windows:
            if not os.environ.get("NO_BASHRC"):
                platforms.add_to_user_path(self.bin)
            return
        with open(self.aliases_file, "w") as f:
            f.write("# Aliases for the free FE / CFD tools - written by SolverBridge's installer\n")
            f.write('export PATH="%s:$PATH"\n' % self.bin)
            for line in self.aliases:
                _tool, name, command, _usage, _what = line.split("|", 4)
                f.write("alias %s='%s'\n" % (name, command))
        if os.environ.get("NO_BASHRC"):
            return
        bashrc = os.path.join(platforms.HOME, ".bashrc")
        try:
            with open(bashrc) as f:
                present = self.aliases_file in f.read()
        except OSError:
            present = False
        if not present:
            with open(bashrc, "a") as f:
                f.write('[ -f "%s" ] && source "%s"    # SolverBridge tools\n' % (self.aliases_file, self.aliases_file))

    def write_report(self):
        try:
            system = platform.freedesktop_os_release().get("PRETTY_NAME", "")
        except (OSError, AttributeError):
            system = platform.platform()
        lines = ["FREE FE / CFD TOOLS - ALIASES", "=============================",
                 "Installed : %s  on  %s  (%s)" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                                   socket.gethostname(), system),
                 "Location  : %s" % self.prefix]
        if self.windows:
            lines += ["Commands  : %s  (on your PATH; open a new Command Prompt to use them)" % self.bin, ""]
        else:
            lines += ["Alias file: %s  (loaded automatically by ~/.bashrc in every new terminal)" % self.aliases_file,
                      "Activate now in an open terminal:  source %s" % self.aliases_file, ""]
        for line in self.aliases:
            _tool, name, command, usage, what = line.split("|", 4)
            lines += [name, "    what : %s" % what, "    usage: %s" % usage, "    runs : %s" % command, ""]
        lines += ["", "INSTALLATION RESULT", "-------------------"] + self.summary
        lines += ["", "Examples",
                  "  opencourant drop_test.key 8              # explicit run (LS-DYNA deck)",
                  "  ccx -i bracket                           # implicit run of bracket.inp (Abaqus deck)",
                  "  mystran plate.bdf                        # linear static / modal (Nastran deck)",
                  "  oc_anim2vtk modelA051 > modelA051.vtk && paraview modelA051.vtk",
                  "  openfoam blockMesh && openfoam simpleFoam   # CFD run inside an OpenFOAM case folder",
                  "  of_case && paraview case.foam            # view the OpenFOAM results",
                  "  freecad                                  # FEM workbench for small parts",
                  "  gmsh part.step                           # mesh a STEP file"]
        with open(self.report_file, "w") as f:
            f.write("\n".join(lines) + "\n")


def main(args):
    if args[:1] == ["--list"]:
        say(catalog.list_choices())
        return 0
    aliases_only = args[:1] == ["--aliases-only"]
    try:
        want = [] if aliases_only else catalog.resolve(args)
    except catalog.UnknownChoice as err:
        say(str(err))
        return 1
    downloads, prefix = platforms.download_dir(), platforms.install_dir()
    if want and not os.path.isdir(downloads):
        say("Download folder %s not found - run download.py first" % downloads)
        return 1
    platforms.use_folder("install", prefix)
    ins = Installer(want, downloads, prefix)
    os.makedirs(ins.bin, exist_ok=True)
    os.makedirs(ins.logs, exist_ok=True)
    for path in (ins.reg_alias, ins.reg_status):
        open(path, "a").close()
    say("Download folder : %s" % downloads)
    say("Install folder  : %s" % prefix)
    say("Tools           : %s" % " ".join(want))

    for tool in ORDER[:-1]:
        if tool in want:
            getattr(recipes, tool)(ins)
        elif tool == "miniforge" and ins.has_conda():
            ins.current = "miniforge"           # an earlier Miniforge keeps its command
            recipes.miniforge_alias(ins)

    ins.current = "help"
    if ins.windows:
        ins.script("sb_help", '@type "%s"\r\n' % ins.report_file)
    ins.alias("sb_help", ("type %s" if ins.windows else "cat %s") % ins.report_file, "sb_help", "Show this alias overview")
    ins.write_registries()
    ins.write_alias_file()
    ins.write_report()
    say()
    say("=" * 68)
    for line in ins.summary:
        say(line)
    say("=" * 68)
    say("Alias overview : %s  (or type sb_help)" % ins.report_file)
    say("Open a new terminal" + ("" if ins.windows else ", or run:  source %s" % ins.aliases_file))
    event("inst-finished", "all", ins.report_file)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
