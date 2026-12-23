"""How each tool is installed on Windows. One function per tool, like recipes.py (Linux); every
command becomes a .cmd file in <install folder>\\bin, which the installer puts on the user's PATH.

Sources: OpenCourant's win64 zip, the CalculiX Windows zip linked from dhondt.de, MYSTRAN's
release .exe, ParaView's zip, FreeCAD's installer (per user, silent), Gmsh's zip or PyPI wheel
and the Miniforge installer. OpenFOAM has no Windows version and runs in WSL.
"""

import glob
import os
import shutil
import subprocess
import sys
import zipfile

from progress import say
from recipes import remove, reports, unzip      # noqa: F401  (reports: same steps on every system)

INSTALLER_TIMEOUT = 3600         # seconds for Miniforge's and FreeCAD's own installers
START_TIMEOUT = 60               # seconds a program may take to answer a version question


def _zip_ok(path):
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


def _starts(cmd):
    """First line of the program's answer, or None when it does not start."""
    try:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                              timeout=START_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [l.strip() for l in done.stdout.splitlines() if l.strip()]
    return lines[-1] if lines else ""


# --------------------------------------------------------------------------- Miniforge
def miniforge(ins):
    ins.step("miniforge", "Miniforge (conda package manager, conda-forge)")
    target = os.path.join(ins.prefix, "miniforge3")
    if ins.has_conda():
        ins.ok("Miniforge (already installed)")
    elif " " in target:
        # Miniforge's own advice: no spaces in its folder, conda packages break there
        ins.fail("Miniforge (the install folder %s has a space; choose one without, e.g. C:\\solverbridge)"
                 % ins.prefix)
    else:
        installer = ins.newest("Miniforge3-Windows-x86_64.exe")
        if not installer:
            ins.skip("Miniforge (installer not found in %s)" % ins.dl)
        elif ins.run([installer, "/InstallationType=JustMe", "/RegisterPython=0", "/S", "/D=" + target],
                     "miniforge.log", timeout=INSTALLER_TIMEOUT) and ins.has_conda():
            ins.ok("Miniforge -> %s" % target)
        else:
            ins.fail("Miniforge (see %s)" % ins.log("miniforge.log"))
    if ins.has_conda():
        miniforge_alias(ins)


def miniforge_alias(ins):
    activate = os.path.join(ins.prefix, "miniforge3", "Scripts", "activate.bat")
    ins.script("conda_on", '@call "%s"\r\n' % activate)
    ins.alias("conda_on", os.path.join(ins.bin, "conda_on.cmd"), "conda_on",
              "Activate the conda base environment (then: conda install -c conda-forge <package>)")


# --------------------------------------------------------------------------- OpenCourant
OC_ENV = r"""@set "OPENCOURANT_PATH={OC}"
@set "RAD_CFG_PATH={OC}\hm_cfg_files"
@set "RAD_H3D_PATH={OC}\extlib\h3d\lib\win64"
@set "PATH={OC}\extlib\hm_reader\win64;{OC}\extlib\h3d\lib\win64;{OC}\extlib\intelOneAPI_runtime\win64;%PATH%"
@set KMP_STACKSIZE=400m
@set OMP_STACKSIZE=400m
"""

OC_RUN = r"""@echo off
rem opencourant <model.key|model_0000.rad> [threads]  -> runs starter and engine
setlocal
if "%~1"=="" (echo usage: opencourant ^<model.key ^| model_0000.rad^> [threads] & exit /b 1)
call "{OC}\oc_env.cmd"
set NT=%~2
if "%NT%"=="" set NT={NPROC}
set OMP_NUM_THREADS=%NT%
set "BASE=%~dpn1"
if /i "%BASE:~-5%"=="_0000" set "BASE=%BASE:~0,-5%"
"{OC}\exec\starter_win64.exe" -i "%~1" -np 1 -nt %NT% || exit /b 1
if not exist "%BASE%_0001.rad" (echo engine file %BASE%_0001.rad not found & exit /b 1)
"{OC}\exec\engine_win64.exe" -i "%BASE%_0001.rad" -nt %NT%
"""

OC_HELPER = '@setlocal\r\n@call "{OC}\\oc_env.cmd"\r\n@"{OC}\\exec\\{PROGRAM}_win64.exe" %*\r\n'


def _windows_lines(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def opencourant(ins):
    ins.step("opencourant", "OpenCourant (explicit solver, ex OpenRadioss; reads LS-DYNA .k/.key and Radioss decks)")
    archive = ins.newest("OpenCourant_win64.zip")
    if not archive:
        ins.skip("OpenCourant (OpenCourant_win64.zip not found)")
        return
    if not _zip_ok(archive):
        ins.fail("OpenCourant (zip is incomplete - download again)")
        return
    oc = os.path.join(ins.prefix, "OpenCourant")
    remove(oc)
    try:
        unzip(archive, ins.prefix)
    except (OSError, zipfile.BadZipFile) as err:
        ins.fail("OpenCourant (%s)" % err)
        return
    missing = [p for p in ("starter_win64.exe", "engine_win64.exe")
               if not os.path.isfile(os.path.join(oc, "exec", p))]
    if missing:
        ins.fail("OpenCourant (not in the zip: %s)" % " ".join(missing))
        return
    with open(os.path.join(oc, "oc_env.cmd"), "w", newline="") as f:
        f.write(_windows_lines(OC_ENV.replace("{OC}", oc)))
    ins.script("opencourant", _windows_lines(OC_RUN.replace("{OC}", oc).replace("{NPROC}", str(ins.nproc))))
    for name, program in (("starter", "starter"), ("engine", "engine"), ("anim2vtk", "anim_to_vtk"),
                          ("th2csv", "th_to_csv")):
        ins.script("oc_" + name, OC_HELPER.replace("{OC}", oc).replace("{PROGRAM}", program))
        ins.script("or_" + name, '@"%s" %%*\r\n' % os.path.join(ins.bin, "oc_%s.cmd" % name))
    ins.script("openradioss", '@"%s" %%*\r\n' % os.path.join(ins.bin, "opencourant.cmd"))   # the old name
    ins.script("oc_env", '@call "%s"\r\n' % os.path.join(oc, "oc_env.cmd"))
    ins.ok("OpenCourant -> %s" % oc)
    b = ins.bin
    ins.alias("opencourant", os.path.join(b, "opencourant.cmd"), "opencourant <model.key> [threads]",
              "Run an OpenCourant job: starter + engine (LS-DYNA .key or Radioss _0000.rad). Old name: openradioss")
    ins.alias("oc_starter", os.path.join(b, "oc_starter.cmd"), "oc_starter -i <model.key> -np 1 -nt <n>",
              "Starter only (model check, writes _0000.out)")
    ins.alias("oc_engine", os.path.join(b, "oc_engine.cmd"), "oc_engine -i <model_0001.rad> -nt <n>",
              "Engine only (the time integration)")
    ins.alias("oc_anim2vtk", os.path.join(b, "oc_anim2vtk.cmd"), "oc_anim2vtk <modelA001> > modelA001.vtk",
              "Convert an animation file to VTK for ParaView")
    ins.alias("oc_th2csv", os.path.join(b, "oc_th2csv.cmd"), "oc_th2csv <modelT01>", "Convert the time history file to CSV")
    ins.alias("oc_env", os.path.join(b, "oc_env.cmd"), "oc_env",
              "Load the OpenCourant environment into the current Command Prompt")


# --------------------------------------------------------------------------- CalculiX
def ccx(ins):
    """The Windows build linked from dhondt.de. The static builds need no Intel MKL library
    (the others do, and it is not in the zip)."""
    ins.step("ccx", "CalculiX (implicit solver ccx, Abaqus-like input; pre/post cgx)")
    folder = os.path.join(ins.prefix, "calculix")
    for sub in ("bin", "doc"):
        os.makedirs(os.path.join(folder, sub), exist_ok=True)
    for manual in glob.glob(os.path.join(ins.dl, "ccx_*.pdf")) + glob.glob(os.path.join(ins.dl, "cgx_*.pdf")):
        shutil.copy(manual, os.path.join(folder, "doc"))
    ins.alias("ccx_manual", os.path.join(folder, "doc"), "ccx_manual",
              "The CalculiX manuals (ccx / cgx PDF) are in %s" % os.path.join(folder, "doc"))
    archive = ins.newest("calculix_*_4win.zip")
    if not archive:
        ins.skip("CalculiX (calculix_<version>_4win.zip not found)")
        return
    unpacked = os.path.join(folder, "windows")
    remove(unpacked)
    try:
        unzip(archive, unpacked)
    except (OSError, zipfile.BadZipFile) as err:
        ins.fail("CalculiX (%s - download again)" % err)
        return
    for program, name in (("ccx_i4_static.exe", "ccx"), ("cgx_STATIC.exe", "cgx")):
        found = glob.glob(os.path.join(unpacked, "*", program))
        if not found:
            ins.fail("CalculiX %s (%s not in the zip)" % (name, program))
            continue
        exe = os.path.join(folder, "bin", name + ".exe")
        shutil.copy(found[0], exe)
        ins.link(exe, name)
        if name == "ccx":
            answer = _starts([exe, "-v"])
            if answer is None:
                ins.fail("CalculiX ccx (does not start: %s)" % exe)
                continue
            ins.ok("CalculiX ccx -> %s" % exe)
            ins.alias("ccx", exe, "ccx -i <jobname>   (no .inp extension)",
                      "CalculiX solver: reads jobname.inp (Abaqus-style deck), writes .frd/.dat")
        else:
            ins.ok("CalculiX cgx -> %s" % exe)
            ins.alias("cgx", exe, "cgx <job.frd>", "CalculiX pre/post-processor (view .frd results, build .inp models)")


# --------------------------------------------------------------------------- MYSTRAN
def mystran(ins):
    ins.step("mystran", "MYSTRAN (Nastran-compatible linear solver)")
    program = ins.newest("mystran-*-windows-x86_64.exe")
    if not program:
        ins.skip("MYSTRAN (mystran-<version>-windows-x86_64.exe not found)")
        return
    folder = os.path.join(ins.prefix, "mystran")
    os.makedirs(folder, exist_ok=True)
    exe = os.path.join(folder, "mystran.exe")
    shutil.copy(program, exe)
    ins.link(exe, "mystran")
    ins.ok("MYSTRAN -> %s" % exe)
    ins.alias("mystran", exe, "mystran <model.bdf>",
              "MYSTRAN solver: Nastran bulk data (SOL 101 static, SOL 103 modal, buckling)")


# --------------------------------------------------------------------------- OpenFOAM
def openfoam(ins):
    ins.step("openfoam", "OpenFOAM (CFD)")
    ins.skip("OpenFOAM (no Windows version: it runs in WSL, the Windows Subsystem for Linux; see the guide)")


# --------------------------------------------------------------------------- ParaView
def paraview(ins):
    ins.step("paraview", "ParaView (post-processing)")
    archive = ins.newest("ParaView-*-Windows-*.zip")
    if not archive:
        ins.skip("ParaView (zip not found)")
        return
    folder = os.path.join(ins.prefix, os.path.basename(archive)[:-len(".zip")])
    remove(folder)
    try:
        unzip(archive, ins.prefix)
    except (OSError, zipfile.BadZipFile) as err:
        ins.fail("ParaView (%s - download again)" % err)
        return
    programs = {name: os.path.join(folder, "bin", name + ".exe") for name in ("paraview", "pvpython", "pvbatch")}
    if not os.path.isfile(programs["paraview"]):
        ins.fail("ParaView (bin\\paraview.exe not found after extraction)")
        return
    for old in glob.glob(os.path.join(ins.prefix, "ParaView-*-Windows-*")):      # earlier versions
        if os.path.isdir(old) and os.path.abspath(old) != os.path.abspath(folder):
            shutil.rmtree(old)
    for name, exe in programs.items():
        if os.path.isfile(exe):
            ins.link(exe, name)
    ins.ok("ParaView -> %s" % folder)
    ins.alias("paraview", programs["paraview"], "paraview [file.vtk]",
              "ParaView GUI (.vtk from oc_anim2vtk, CalculiX results via ccx2paraview)")
    ins.alias("pvpython", programs["pvpython"], "pvpython [script.py]", "ParaView Python shell for scripted post-processing")


# --------------------------------------------------------------------------- FreeCAD
def freecad(ins):
    """FreeCAD's own installer, silent and for the current user only, into <install folder>\\freecad."""
    ins.step("freecad", "FreeCAD (CAD + FEM workbench with CalculiX and Gmsh)")
    installer = ins.newest("FreeCAD_*-Windows-x86_64-installer.exe")
    if not installer:
        ins.skip("FreeCAD (installer not found)")
        return
    folder = os.path.join(ins.prefix, "freecad")
    # NSIS: /D= comes last and without quotes. Its manifest asks for the highest rights, so for an
    # admin account Windows refuses a plain start (error 740); RunAsInvoker starts it with the user's
    # own rights, which a /CurrentUser install needs, and without a UAC prompt.
    ins.run([installer, "/S", "/CurrentUser", "/D=" + folder], "freecad_install.log", timeout=INSTALLER_TIMEOUT,
            env=dict(os.environ, __COMPAT_LAYER="RunAsInvoker"))
    gui = os.path.join(folder, "bin", "FreeCAD.exe")
    if not os.path.isfile(gui):
        ins.fail("FreeCAD (its installer did not finish, see %s)" % ins.log("freecad_install.log"))
        return
    ins.link(gui, "freecad")
    ins.ok("FreeCAD -> %s" % folder)
    ins.alias("freecad", gui, "freecad [file.FCStd]", "FreeCAD GUI (FEM workbench: CalculiX solver + Gmsh mesher built in)")
    cmd = os.path.join(folder, "bin", "FreeCADCmd.exe")
    if os.path.isfile(cmd):
        ins.link(cmd, "freecadcmd")
        ins.alias("freecadcmd", cmd, "freecadcmd [script.py]", "FreeCAD command line / Python without GUI")
    inner_ccx = os.path.join(folder, "bin", "ccx.exe")
    if os.path.isfile(inner_ccx):
        ins.alias("ccx_freecad", inner_ccx, "ccx_freecad -i <jobname>", "CalculiX that ships inside FreeCAD (alternative ccx)")


# --------------------------------------------------------------------------- Gmsh
def gmsh(ins):
    """gmsh.info's Windows zip (gmsh.exe), or the PyPI wheel when gmsh.info was down (gmsh.py and
    the DLL, started with this Python)."""
    ins.step("gmsh", "Gmsh (mesher)")
    archive = ins.newest("gmsh-*-Windows64.zip")
    wheel = ins.newest("gmsh-*win_amd64.whl")
    folder, exe = None, None
    if archive and _zip_ok(archive):
        tmp = os.path.join(ins.prefix, ".gmsh-zip")
        remove(tmp)
        try:
            unzip(archive, tmp)
            found = glob.glob(os.path.join(tmp, "*", "gmsh.exe"))
            if found:
                folder = os.path.join(ins.prefix, os.path.basename(os.path.dirname(found[0])))
                remove(folder)
                shutil.move(os.path.dirname(found[0]), folder)
                exe = os.path.join(folder, "gmsh.exe")
                ins.link(exe, "gmsh")
        except (OSError, zipfile.BadZipFile):
            folder = None
        remove(tmp)
    elif wheel:
        folder = _gmsh_from_wheel(ins, wheel)
    if not folder:
        ins.fail("Gmsh (no complete download in %s, or an unexpected archive layout)" % ins.dl)
        return
    for old in glob.glob(os.path.join(ins.prefix, "gmsh-*")):     # earlier versions or the other source
        if os.path.isdir(old) and os.path.abspath(old) != os.path.abspath(folder):
            shutil.rmtree(old)
    version = _starts([os.path.join(ins.bin, "gmsh.cmd"), "-version"])
    if version:
        ins.ok("Gmsh %s -> %s" % (version, folder))
        ins.alias("gmsh", os.path.join(ins.bin, "gmsh.cmd"), "gmsh [part.step]",
                  "Gmsh mesher: STEP/IGES geometry -> tet/hex mesh (.msh, .inp, .unv, .bdf)")
    else:
        ins.fail("Gmsh installed but does not start (%s)" % folder)


def _gmsh_from_wheel(ins, wheel):
    version = os.path.basename(wheel).split("-")[1]
    dest = os.path.join(ins.prefix, "gmsh-%s-pypi" % version)
    tmp = os.path.join(ins.prefix, ".gmsh-wheel")
    remove(dest)
    remove(tmp)
    try:
        unzip(wheel, tmp)
        data = glob.glob(os.path.join(tmp, "gmsh-*.data"))[0]
        os.makedirs(os.path.join(dest, "lib"))
        os.makedirs(os.path.join(dest, "bin"))
        shutil.copy(os.path.join(tmp, "gmsh.py"), dest)       # finds the DLL in lib\ next to it
        for lib in glob.glob(os.path.join(data, "data", "lib", "gmsh*.dll")):
            shutil.copy(lib, os.path.join(dest, "lib"))
        shutil.copy(os.path.join(data, "scripts", "gmsh"), os.path.join(dest, "bin", "gmsh-start"))
    except (OSError, IndexError, zipfile.BadZipFile):
        remove(tmp)
        return None
    remove(tmp)
    ins.script("gmsh", '@setlocal\r\n@set "PYTHONPATH=%s;%%PYTHONPATH%%"\r\n@"%s" "%s" %%*\r\n'
               % (dest, sys.executable, os.path.join(dest, "bin", "gmsh-start")))
    say("  Gmsh from the PyPI wheel, started with %s" % sys.executable)
    return dest
