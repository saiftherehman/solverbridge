"""How each tool is installed (Linux). One function per tool, in install order; each reports
through the Installer (ok, fail, skip) and adds the commands it provides (alias).

Windows and macOS recipes follow in phase 3 of the port.
"""

import bz2
import glob
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import time
import zipfile

from progress import say

GIT_RETRIES = 6
GIT_PAUSE = 15                   # seconds between submodule attempts
BUILD_TIMEOUT = 7200
EXTRACT_TIMEOUT = 1800


# --------------------------------------------------------------------------- shared helpers
def gzip_ok(path):
    """True when the gzip archive is complete (gzip -t where it exists, else reading it through)."""
    if shutil.which("gzip"):
        return subprocess.run(["gzip", "-t", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=EXTRACT_TIMEOUT).returncode == 0
    try:
        with tarfile.open(path, "r:gz") as tar:
            for _member in tar:
                pass
        return True
    except (OSError, tarfile.TarError, EOFError):
        return False


def untar(path, folder):
    """Extract with the system tar (keeps links and permissions, fast for large archives)."""
    return subprocess.run(["tar", "xf", path, "-C", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=EXTRACT_TIMEOUT).returncode == 0


def tar_top(path):
    """First path component of the archive's first entry."""
    with tarfile.open(path) as tar:
        first = tar.next()
    return first.name.split("/")[0] if first else ""


def unzip(path, folder):
    """Extract a zip; refuses members that would land outside folder."""
    root = os.path.realpath(folder)
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            target = os.path.realpath(os.path.join(root, name))
            if target != root and not target.startswith(root + os.sep):
                raise zipfile.BadZipFile("unsafe path in %s: %s" % (os.path.basename(path), name))
        z.extractall(root)


def remove(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


# --------------------------------------------------------------------------- Miniforge
def miniforge(ins):
    """Installed first: it provides CalculiX, compilers, OpenFOAM and the document libraries."""
    ins.step("miniforge", "Miniforge (conda package manager, conda-forge)")
    if ins.has_conda():
        ins.ok("Miniforge (already installed)")
    else:
        installer = ins.newest("Miniforge3-Linux-x86_64.sh")
        if not installer:
            ins.skip("Miniforge (installer not found in %s)" % ins.dl)
        elif ins.run(["bash", installer, "-b", "-p", os.path.join(ins.prefix, "miniforge3")], "miniforge.log"):
            ins.ok("Miniforge -> %s" % os.path.join(ins.prefix, "miniforge3"))
        else:
            ins.fail("Miniforge (see %s)" % ins.log("miniforge.log"))
    if ins.has_conda():
        miniforge_alias(ins)


def miniforge_alias(ins):
    ins.alias("conda_on", "source %s" % os.path.join(ins.prefix, "miniforge3", "bin", "activate"), "conda_on",
              "Activate the conda base environment (then: conda install -c conda-forge <package>)")


# --------------------------------------------------------------------------- OpenCourant
def opencourant(ins):
    """Community continuation of OpenRadioss (same solver, same input decks)."""
    ins.step("opencourant", "OpenCourant (explicit solver, ex OpenRadioss; reads LS-DYNA .k/.key and Radioss decks)")
    archive = ins.newest("OpenCourant_linux64.zip")
    if not archive:
        ins.skip("OpenCourant (OpenCourant_linux64.zip not found)")
        return
    try:
        with zipfile.ZipFile(archive) as z:
            broken = z.testzip()
    except (OSError, zipfile.BadZipFile):
        broken = True
    if broken:
        ins.fail("OpenCourant (zip is incomplete - download again)")
        return
    oc = os.path.join(ins.prefix, "OpenCourant")
    remove(oc)
    try:
        unzip(archive, ins.prefix)
    except (OSError, zipfile.BadZipFile) as err:
        ins.fail("OpenCourant (%s)" % err)
        return
    for program in glob.glob(os.path.join(oc, "exec", "*")):
        os.chmod(program, 0o755)
    syslibs = os.path.join(oc, "extlib", "syslibs")
    os.makedirs(syslibs, exist_ok=True)
    # libquadmath is not installed on every system: take it from conda if missing
    if not _system_has("libquadmath.so.0"):
        found = glob.glob(os.path.join(ins.prefix, "miniforge3", "lib", "libquadmath.so.0"))
        if not found and ins.has_conda():
            python = os.path.join(ins.prefix, "miniforge3", "bin", "python")
            ins.run([python, "-m", "conda", "install", "-y", "-q", "-p", os.path.join(ins.prefix, "miniforge3"),
                     "-c", "conda-forge", "libgfortran5"], "opencourant_libs.log", timeout=1800)
            found = glob.glob(os.path.join(ins.prefix, "miniforge3", "lib", "libquadmath.so.0"))
        if found:
            shutil.copy(os.path.realpath(found[0]), os.path.join(syslibs, "libquadmath.so.0"))
    with open(os.path.join(oc, "oc_env.sh"), "w") as f:
        f.write("export OPENCOURANT_PATH=%s\n"
                "export RAD_CFG_PATH=$OPENCOURANT_PATH/hm_cfg_files\n"
                "export RAD_H3D_PATH=$OPENCOURANT_PATH/extlib/h3d/lib/linux64\n"
                "export LD_LIBRARY_PATH=$OPENCOURANT_PATH/extlib/hm_reader/linux64:$OPENCOURANT_PATH/extlib/h3d/lib/"
                "linux64:$OPENCOURANT_PATH/extlib/syslibs:$LD_LIBRARY_PATH\n"
                "export KMP_STACKSIZE=400m\n"
                "export OMP_STACKSIZE=400m\n"
                "ulimit -s unlimited 2>/dev/null\n" % oc)
    # wrapper: starter + engine in one command
    ins.script("opencourant", """#!/bin/bash
# opencourant <model.key|model_0000.rad> [threads]  -> runs starter and engine
[ -z "$1" ] && { echo "usage: opencourant <model.key | model_0000.rad> [threads]"; exit 1; }
source "%(oc)s/oc_env.sh"
NT=${2:-%(nproc)d}
export OMP_NUM_THREADS=$NT
IN="$1"; BASE="${IN%%.*}"; BASE="${BASE%%_0000}"
"$OPENCOURANT_PATH/exec/starter_linux64_gf" -i "$IN" -np 1 -nt $NT || exit 1
ENG=$(ls -1 "${BASE}"_0001.rad 2>/dev/null | head -1)
[ -z "$ENG" ] && { echo "engine file ${BASE}_0001.rad not found"; exit 1; }
"$OPENCOURANT_PATH/exec/engine_linux64_gf" -i "$ENG" -nt $NT
""" % {"oc": oc, "nproc": ins.nproc})
    # helper commands: oc_<name> runs exec/<program>_linux64_gf with the environment loaded
    for name, program in (("starter", "starter"), ("engine", "engine"), ("anim2vtk", "anim_to_vtk"),
                          ("th2csv", "th_to_csv")):
        ins.script("oc_" + name, '#!/bin/bash\nsource "%s/oc_env.sh"\nexec "%s/exec/%s_linux64_gf" "$@"\n'
                   % (oc, oc, program))
    # old OpenRadioss command names keep working
    for old in ("or_anim_to_vtk", "or_th_to_csv"):
        remove(os.path.join(ins.bin, old))
    ins.link("opencourant", "openradioss")
    for name in ("starter", "engine", "anim2vtk", "th2csv"):
        ins.link("oc_" + name, "or_" + name)
    env = _sourced_env(os.path.join(oc, "oc_env.sh"))
    missing = sorted(set(ins.missing_libs(os.path.join(oc, "exec", "starter_linux64_gf"), env) +
                         ins.missing_libs(os.path.join(oc, "exec", "engine_linux64_gf"), env)))
    if missing:
        ins.fail("OpenCourant installed, but libraries are missing: %s" % " ".join(missing))
    else:
        ins.ok("OpenCourant -> %s" % oc)
    b = ins.bin
    ins.alias("opencourant", os.path.join(b, "opencourant"), "opencourant <model.key> [threads]",
              "Run an OpenCourant job: starter + engine (LS-DYNA .key or Radioss _0000.rad). Old name: openradioss")
    ins.alias("oc_starter", os.path.join(b, "oc_starter"), "oc_starter -i <model.key> -np 1 -nt <n>",
              "Starter only (model check, writes _0000.out)")
    ins.alias("oc_engine", os.path.join(b, "oc_engine"), "oc_engine -i <model_0001.rad> -nt <n>",
              "Engine only (the time integration)")
    ins.alias("oc_anim2vtk", os.path.join(b, "oc_anim2vtk"), "oc_anim2vtk <modelA001> > modelA001.vtk",
              "Convert an animation file to VTK for ParaView")
    ins.alias("oc_th2csv", os.path.join(b, "oc_th2csv"), "oc_th2csv <modelT01>", "Convert the time history file to CSV")
    ins.alias("oc_env", "source %s/oc_env.sh" % oc, "oc_env", "Load the OpenCourant environment into the current shell")


def _system_has(library):
    try:
        out = subprocess.run(["ldconfig", "-p"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    return library in out


def _sourced_env(script):
    """The environment after sourcing a shell script (for the library check)."""
    try:
        out = subprocess.run(["bash", "-c", 'source "$1" >/dev/null 2>&1; env -0', "env", script],
                             stdout=subprocess.PIPE, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return dict(item.split("=", 1) for item in out.decode(errors="replace").split("\0") if "=" in item)


# --------------------------------------------------------------------------- CalculiX
def ccx(ins):
    ins.step("ccx", "CalculiX (implicit solver ccx, Abaqus-like input; pre/post cgx)")
    folder = os.path.join(ins.prefix, "calculix")
    for sub in ("bin", "doc"):
        os.makedirs(os.path.join(folder, sub), exist_ok=True)
    for manual in glob.glob(os.path.join(ins.dl, "ccx_*.pdf")) + glob.glob(os.path.join(ins.dl, "cgx_*.pdf")):
        shutil.copy(manual, os.path.join(folder, "doc"))
    command, exe = None, None
    # 1) ready-made binary from dhondt.de (runs where libgfortran.so.4 exists)
    archive = ins.newest("ccx_[0-9]*.[0-9]*.tar.bz2")
    if archive and not archive.endswith(".src.tar.bz2") and untar(archive, folder):
        found = [p for p in glob.glob(os.path.join(folder, "CalculiX", "**", "ccx_*"), recursive=True)
                 if os.path.isfile(p)]
        plain = [p for p in found if re.match(r"ccx_[0-9]", os.path.basename(p)) and
                 os.path.basename(p).count(".") < 2]
        exe = (plain or found or [None])[0]
        if exe:
            os.chmod(exe, 0o755)
            if not ins.missing_libs(exe):
                command = os.path.join(folder, "bin", "ccx")
                shutil.copy(exe, command)
    # 2) conda-forge package (works on older and newer Linux alike)
    if not command and ins.has_conda():
        say("  ready-made ccx does not run here (missing: %s) -> installing CalculiX from conda-forge"
            % " ".join(ins.missing_libs(exe)))
        env = os.path.join(ins.prefix, "envs", "calculix")
        if ins.conda_create(env, ["calculix"], "calculix_conda.log") and os.access(os.path.join(env, "bin", "ccx"), os.X_OK):
            command = os.path.join(env, "bin", "ccx")
    if command:
        ins.link(command, "ccx")
        ins.ok("CalculiX ccx -> %s" % command)
        ins.alias("ccx", command, "ccx -i <jobname>   (no .inp extension)",
                  "CalculiX solver: reads jobname.inp (Abaqus-style deck), writes .frd/.dat")
    else:
        ins.fail("CalculiX ccx (no working binary; see %s). Ubuntu alternative: sudo apt install calculix-ccx"
                 % ins.log("calculix_conda.log"))
    # cgx (pre/post GUI): the ready-made binary needs glibc >= 2.34 (Ubuntu 22.04+)
    cgx_archive = ins.newest("cgx_[0-9]*.[0-9]*.bz2")
    if cgx_archive:
        cgx = os.path.join(folder, "bin", "cgx")
        with bz2.open(cgx_archive) as src, open(cgx, "wb") as out:
            shutil.copyfileobj(src, out)
        os.chmod(cgx, 0o755)
        if not ins.missing_libs(cgx):
            ins.link(cgx, "cgx")
            ins.ok("CalculiX cgx -> %s" % cgx)
            ins.alias("cgx", cgx, "cgx <job.frd>", "CalculiX pre/post-processor (view .frd results, build .inp models)")
        else:
            ins.skip("CalculiX cgx (ready-made binary needs a newer system library, e.g. glibc 2.34 / Ubuntu 22.04+). "
                     "Use ParaView or FreeCAD for results.")
    ins.alias("ccx_manual", "ls %s/doc" % folder, "ccx_manual", "List the CalculiX manuals (ccx / cgx PDF) in %s/doc" % folder)


# --------------------------------------------------------------------------- MYSTRAN
def mystran(ins):
    ins.step("mystran", "MYSTRAN (Nastran-compatible linear solver) - build from source")
    source = os.path.join(ins.dl, "MYSTRAN")
    if not os.path.isdir(source):
        archive = ins.newest("MYSTRAN-source.zip")
        if archive:
            try:
                unzip(archive, os.path.join(ins.prefix, "src"))
            except (OSError, zipfile.BadZipFile) as err:
                ins.fail("MYSTRAN (%s - download again)" % err)
                return
            unpacked = sorted(glob.glob(os.path.join(ins.prefix, "src", "MYSTRAN-*")))
            source = unpacked[0] if unpacked else source
    if not os.path.isdir(source):
        ins.skip("MYSTRAN (source folder MYSTRAN not found in %s)" % ins.dl)
        return
    build = os.path.join(ins.prefix, "src", "MYSTRAN")
    if os.path.abspath(source) != os.path.abspath(build):
        remove(build)
        os.makedirs(os.path.dirname(build), exist_ok=True)
        shutil.copytree(source, build, symlinks=True)
    # build tools: the system's gfortran, otherwise conda-forge compilers
    build_env = None
    env = dict(os.environ)
    if not shutil.which("gfortran") and ins.has_conda():
        say("  gfortran not found -> creating a conda build environment (compilers, cmake, ninja)")
        candidate = os.path.join(ins.prefix, "envs", "build")
        if ins.conda_create(candidate, ["gcc", "gxx", "gfortran", "cmake", "ninja", "make", "git"], "mystran_env.log"):
            build_env = candidate
            env.update(PATH=os.path.join(candidate, "bin") + os.pathsep + env.get("PATH", ""),
                       CC="gcc", CXX="g++", FC="gfortran")
    log = "mystran_build.log"
    open(ins.log(log), "w").close()
    built = True
    # submodules (SuperLU, METIS, LAPACK ...): GitHub sometimes resets connections, so retry
    if os.path.isdir(os.path.join(build, ".git")):
        for attempt in range(1, GIT_RETRIES + 1):
            depth = ["--depth", "1"] if attempt <= 3 else []
            if ins.run(["git", "submodule", "update", "--init", "--recursive"] + depth, log, cwd=build, env=env,
                       append=True, timeout=BUILD_TIMEOUT):
                break
            with open(ins.log(log), "a") as f:
                f.write("submodule download failed (attempt %d), retrying in %d s\n" % (attempt, GIT_PAUSE))
            if attempt == GIT_RETRIES:
                built = False
            else:
                time.sleep(GIT_PAUSE)
    if built:
        generator = ["-G", "Unix Makefiles"]
        ninja = shutil.which("ninja", path=env.get("PATH"))
        if ninja:
            version = subprocess.run([ninja, "--version"], stdout=subprocess.PIPE, universal_newlines=True,
                                     env=env).stdout.strip()
            if [int(p) for p in re.findall(r"\d+", version)[:2]] >= [1, 10]:   # older Ninja cannot build Fortran
                generator = ["-G", "Ninja"]
        built = (ins.run(["cmake"] + generator + [".", "-DCMAKE_BUILD_TYPE=Release"], log, cwd=build, env=env,
                         append=True, timeout=BUILD_TIMEOUT) and
                 ins.run(["cmake", "--build", ".", "-j", str(ins.nproc)], log, cwd=build, env=env, append=True,
                         timeout=BUILD_TIMEOUT))
    exe = os.path.join(build, "Binaries", "mystran")
    if built and os.path.isfile(exe):
        if build_env:                      # runtime libraries of the conda compilers
            ins.script("mystran", '#!/bin/bash\nexport LD_LIBRARY_PATH="%s/lib:$LD_LIBRARY_PATH"\nexec "%s" "$@"\n'
                       % (build_env, exe))
        else:
            ins.link(exe, "mystran")
        ins.ok("MYSTRAN -> %s" % exe)
        ins.alias("mystran", os.path.join(ins.bin, "mystran"), "mystran <model.bdf>",
                  "MYSTRAN solver: Nastran bulk data (SOL 101 static, SOL 103 modal, buckling)")
    else:
        ins.fail("MYSTRAN build (see %s; Ubuntu: sudo apt install gfortran g++ cmake ninja-build libopenblas-dev)"
                 % ins.log(log))


# --------------------------------------------------------------------------- OpenFOAM
OPENFOAM_WRAPPER = """#!/bin/bash
# openfoam                -> shell with OpenFOAM loaded (type exit to leave)
# openfoam <cmd> [args]   -> run one OpenFOAM command, e.g.  openfoam blockMesh
RUN=(%s)
RC="%s"
INNER='source $0 > /dev/null 2>&1; export PS1="[OpenFOAM] \\w\\$ "; [ $# -eq 0 ] && exec bash --norc -i; exec "$@"'
exec "${RUN[@]}" bash -c "$INNER" "$RC" "$@"
"""


def openfoam(ins):
    """Three ways, the first available wins: a system install (sudo apt / dnf, newest version),
    the Apptainer image from the download step (newest, no root), conda-forge (older, no root).
    Each ends in the same wrapper: "openfoam" opens a shell with OpenFOAM loaded, "openfoam <cmd>"
    runs one command in it."""
    ins.step("openfoam", "OpenFOAM (CFD: incompressible and compressible flow, heat transfer, multiphase)")
    folder = os.path.join(ins.prefix, "openfoam")
    os.makedirs(folder, exist_ok=True)
    done = None

    def natural(path):
        return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", path)]

    system = sorted(glob.glob("/usr/lib/openfoam/openfoam*/etc/bashrc") + glob.glob("/opt/openfoam*/etc/bashrc"),
                    key=natural)
    image = ins.newest("openfoam-run_*.sif")
    apptainer = shutil.which("apptainer") or shutil.which("singularity")
    if system:
        ins.script("openfoam", OPENFOAM_WRAPPER % ("", system[-1]))
        done = "system install %s" % os.path.dirname(os.path.dirname(system[-1]))
    elif image and apptainer:
        version = os.path.basename(image)[len("openfoam-run_"):-len(".sif")]
        target = os.path.join(folder, os.path.basename(image))
        shutil.copy(image, target)
        # $HOME and the current folder are visible inside the container by default
        ins.script("openfoam", OPENFOAM_WRAPPER % ('"%s" exec "%s"' % (apptainer, target),
                                                   "/usr/lib/openfoam/openfoam%s/etc/bashrc" % version))
        done = "OpenFOAM v%s container %s" % (version, target)
    elif ins.has_conda():
        say("  no system install and no Apptainer image -> installing OpenFOAM from conda-forge (older release)")
        env = os.path.join(ins.prefix, "envs", "openfoam")
        block_mesh = os.path.join(env, "bin", "blockMesh")
        if os.access(block_mesh, os.X_OK) or ins.conda_create(env, ["openfoam"], "openfoam_conda.log"):
            if os.access(block_mesh, os.X_OK):
                # the conda package does not set FOAM_TUTORIALS, so add it here
                with open(os.path.join(folder, "of_env.sh"), "w") as f:
                    f.write('source "%s" "%s"\nexport FOAM_TUTORIALS="%s/tutorials"\n'
                            % (os.path.join(ins.prefix, "miniforge3", "bin", "activate"), env, env))
                ins.script("openfoam", OPENFOAM_WRAPPER % ("", os.path.join(folder, "of_env.sh")))
                meta = glob.glob(os.path.join(env, "conda-meta", "openfoam-[0-9]*.json"))
                version = re.search(r"openfoam-(\d+)", meta[0]).group(1) if meta else ""
                done = "OpenFOAM v%s (conda-forge) %s" % (version, env)
    if done:
        ins.ok("OpenFOAM -> %s" % done)
        ins.alias("openfoam", os.path.join(ins.bin, "openfoam"), "openfoam   or   openfoam <command> [args]",
                  "Shell with OpenFOAM loaded, or run one command (blockMesh, simpleFoam, checkMesh ...) in the case folder")
        ins.alias("of_case", "touch case.foam", "of_case   (inside a case folder)",
                  "Create the empty case.foam file that ParaView opens to show OpenFOAM results")
    else:
        ins.fail("OpenFOAM (no system install, no Apptainer image, conda-forge failed: see %s). "
                 "See the guide for sudo apt / dnf install." % ins.log("openfoam_conda.log"))


# --------------------------------------------------------------------------- ParaView
def paraview(ins):
    ins.step("paraview", "ParaView (post-processing)")
    archive = ins.newest("ParaView-*-Linux-*x86_64.tar.gz")
    if not archive:
        ins.skip("ParaView (tar.gz not found)")
        return
    if not gzip_ok(archive):
        ins.fail("ParaView (archive incomplete - download again)")
        return
    folder = os.path.join(ins.prefix, os.path.basename(archive)[:-len(".tar.gz")])
    remove(folder)
    untar(archive, ins.prefix)
    if not os.access(os.path.join(folder, "bin", "paraview"), os.X_OK):
        ins.fail("ParaView (bin/paraview not found after extraction)")
        return
    link = os.path.join(ins.prefix, "paraview")
    if os.path.lexists(link):
        os.remove(link) if os.path.islink(link) else shutil.rmtree(link)
    os.symlink(folder, link)
    ins.link(os.path.join(folder, "bin", "paraview"), "paraview")
    ins.link(os.path.join(folder, "bin", "pvpython"), "pvpython")
    ins.ok("ParaView -> %s" % folder)
    ins.alias("paraview", os.path.join(link, "bin", "paraview"), "paraview [file.vtk]",
              "ParaView GUI (.vtk from oc_anim2vtk, OpenFOAM case.foam, CalculiX results via ccx2paraview)")
    ins.alias("pvpython", os.path.join(link, "bin", "pvpython"), "pvpython [script.py]",
              "ParaView Python shell for scripted post-processing")


# --------------------------------------------------------------------------- FreeCAD
def freecad(ins):
    ins.step("freecad", "FreeCAD (CAD + FEM workbench with CalculiX and Gmsh)")
    appimage = ins.newest("FreeCAD_*-Linux-x86_64*.AppImage")
    if not appimage:
        ins.skip("FreeCAD (AppImage not found)")
        return
    sums = appimage + "-SHA256.txt"
    if os.path.isfile(sums):
        with open(sums) as f:
            expected = (re.findall(r"[0-9a-f]{64}", f.read()) or [""])[0]
        digest = hashlib.sha256()
        with open(appimage, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != expected:
            ins.fail("FreeCAD (checksum mismatch - download again)")
            return
    # extract the AppImage: runs without FUSE on every system
    folder = os.path.join(ins.prefix, "freecad")
    remove(folder)
    os.makedirs(folder)
    os.chmod(appimage, 0o755)
    ins.run([appimage, "--appimage-extract"], "freecad_extract.log", cwd=folder, timeout=EXTRACT_TIMEOUT)
    app_run = os.path.join(folder, "squashfs-root", "AppRun")
    if not os.access(app_run, os.X_OK):
        ins.fail("FreeCAD (AppImage extraction failed, see %s)" % ins.log("freecad_extract.log"))
        return
    ins.link(app_run, "freecad")
    ins.ok("FreeCAD -> %s" % os.path.join(folder, "squashfs-root"))
    ins.alias("freecad", app_run, "freecad [file.FCStd]", "FreeCAD GUI (FEM workbench: CalculiX solver + Gmsh mesher built in)")
    cmd = os.path.join(folder, "squashfs-root", "usr", "bin", "freecadcmd")
    if os.access(cmd, os.X_OK):
        ins.alias("freecadcmd", cmd, "freecadcmd [script.py]", "FreeCAD command line / Python without GUI")
    inner_ccx = os.path.join(folder, "squashfs-root", "usr", "bin", "ccx")
    if os.path.exists(inner_ccx):
        ins.alias("ccx_freecad", inner_ccx, "ccx_freecad -i <jobname>", "CalculiX that ships inside FreeCAD (alternative ccx)")


# --------------------------------------------------------------------------- Gmsh
def gmsh(ins):
    """The gmsh.info build, or the PyPI wheel when gmsh.info was down (the wheel holds libgmsh,
    gmsh.py and its own start script, run with python3). Where the system lacks libGLU (minimal
    desktops), libGLU.so.1 is taken from conda-forge into gmsh/syslibs and bin/gmsh loads it."""
    ins.step("gmsh", "Gmsh (mesher)")
    tgz = ins.newest("gmsh-*Linux64*.tgz")
    wheel = ins.newest("gmsh-*manylinux*x86_64.whl")
    folder, library = None, None
    if tgz and gzip_ok(tgz):
        top = tar_top(tgz)
        # an empty or "." top folder would make the removal below delete the whole install folder
        if top and top not in (".", ".."):
            remove(os.path.join(ins.prefix, top))
            if untar(tgz, ins.prefix):
                folder = os.path.join(ins.prefix, top)
                library = os.path.join(folder, "bin", "gmsh")
    elif wheel:
        folder = _gmsh_from_wheel(ins, wheel)
        if folder:
            library = (glob.glob(os.path.join(folder, "lib", "libgmsh.so*")) or [None])[0]
    if not folder or not os.access(os.path.join(folder, "bin", "gmsh"), os.X_OK):
        ins.fail("Gmsh (no complete download in %s, or an unexpected archive layout)" % ins.dl)
        return
    link = os.path.join(ins.prefix, "gmsh")
    if os.path.lexists(link):
        os.remove(link) if os.path.islink(link) else shutil.rmtree(link)
    os.symlink(folder, link)
    for old in glob.glob(os.path.join(ins.prefix, "gmsh-*-Linux64")) + glob.glob(os.path.join(ins.prefix, "gmsh-*-pypi")):
        if os.path.isdir(old) and os.path.abspath(old) != os.path.abspath(folder):   # earlier versions or the other source
            shutil.rmtree(old)
    syslibs = os.path.join(folder, "syslibs")
    if any(l.startswith("libGLU") for l in ins.missing_libs(library)) and ins.has_conda():
        say("  libGLU is missing here -> taking it from conda-forge")
        glu = os.path.join(ins.prefix, "envs", "glu-download")
        os.makedirs(syslibs, exist_ok=True)
        if ins.conda_create(glu, ["libglu"], "gmsh_libglu.log", extra=["--override-channels"]):
            shutil.copy(os.path.realpath(os.path.join(glu, "lib", "libGLU.so.1")), os.path.join(syslibs, "libGLU.so.1"))
        remove(glu)
    if os.path.isfile(os.path.join(syslibs, "libGLU.so.1")):
        ins.script("gmsh", '#!/bin/bash\nexport LD_LIBRARY_PATH="%s:$LD_LIBRARY_PATH"\nexec "%s" "$@"\n'
                   % (os.path.join(link, "syslibs"), os.path.join(link, "bin", "gmsh")))
    else:
        ins.link(os.path.join(link, "bin", "gmsh"), "gmsh")
    try:
        check = subprocess.run([os.path.join(ins.bin, "gmsh"), "-version"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
        version = check.stdout.strip().splitlines()[-1] if check.returncode == 0 and check.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        version = None
    if version:
        ins.ok("Gmsh %s -> %s" % (version, folder))
        ins.alias("gmsh", os.path.join(ins.bin, "gmsh"), "gmsh [part.step]",
                  "Gmsh mesher: STEP/IGES geometry -> tet/hex mesh (.msh, .inp, .unv, .bdf)")
    else:
        ins.fail("Gmsh installed but does not start (missing: %s; Ubuntu: sudo apt install libglu1-mesa, "
                 "RHEL: sudo dnf install mesa-libGLU)" % " ".join(ins.missing_libs(library)))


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
        # Gmsh's own files only: the module, the library and the wheel's start script
        shutil.copy(os.path.join(tmp, "gmsh.py"), dest)
        for lib in glob.glob(os.path.join(data, "data", "lib", "libgmsh.so*")):
            shutil.copy(lib, os.path.join(dest, "lib"))
        shutil.copy(os.path.join(data, "scripts", "gmsh"), os.path.join(dest, "bin", "gmsh-start"))
    except (OSError, IndexError, zipfile.BadZipFile):
        remove(tmp)
        return None
    remove(tmp)
    # the start script says "python", which many systems only have as python3
    with open(os.path.join(dest, "bin", "gmsh"), "w") as f:
        f.write('#!/bin/bash\nexport PYTHONPATH="%s${PYTHONPATH:+:$PYTHONPATH}"\nexec python3 "%s/bin/gmsh-start" "$@"\n'
                % (dest, dest))
    os.chmod(os.path.join(dest, "bin", "gmsh"), 0o755)
    return dest


# --------------------------------------------------------------------------- Result documents
def reports(ins):
    """Python libraries for the documents (slide deck, PDF, Word, plots), pinned in
    scripts/reports/environment.txt."""
    ins.step("reports", "Result documents (python-pptx, python-docx, reportlab, matplotlib)")
    env = os.path.join(ins.prefix, "envs", "reports")
    if not ins.has_conda():
        ins.skip("Result documents (Miniforge is needed and not installed)")
        return
    spec = os.path.join(ins.root, "scripts", "reports", "environment.txt")
    ok = ins.conda_create(env, [], "reports_conda.log", extra=["--override-channels", "--file", spec])
    if ok:
        ok = ins.run([os.path.join(env, "bin", "python"), "-c", "import pptx, docx, reportlab, matplotlib"],
                     "reports_check.log")
    if ok:
        ins.ok("Result documents -> %s" % env)
    else:
        ins.fail("Result documents (see %s)" % ins.log("reports_conda.log"))

