#!/usr/bin/env python3
"""Download the chosen tools: every tool, or what a learning track needs (tracks.conf).

    download.py [track or tool ...]     (no argument: every tool)
    download.py --list

Downloads go to ~/solverbridge/downloads (DOWNLOAD_DIR to change), one log
per file in logs/. They run in parallel and resume after an interruption.
OpenFOAM comes as an Apptainer/Singularity image when one of those is
installed; otherwise the installer takes it from conda-forge. The output
and the "@@" progress lines (FS_PROGRESS=1) are the ones the app window reads.
"""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import catalog                   # noqa: E402
import fetch                     # noqa: E402
import platforms                 # noqa: E402
import sources                   # noqa: E402
from progress import event, say  # noqa: E402

STAGGER = 1                      # seconds between download starts: GitHub drops too many at once
GIT_TIMEOUT = 1800
APPTAINER_TIMEOUT = 7200


def human(n):
    for unit in ("B", "K", "M", "G"):
        if n < 1024 or unit == "G":
            return "%.0f%s" % (n, unit) if unit == "B" else "%.1f%s" % (n, unit)
        n /= 1024.0


def download_file(tool, name, url, folder, logs):
    if not url:
        say("SKIPPED  %s (download URL could not be resolved)" % name)
        event("dl-fail", tool, "-")
        return
    filename = os.path.basename(url.split("?")[0])
    path = os.path.join(folder, filename)
    say("STARTED  %s  ->  %s" % (name, filename))
    event("dl-start", tool, filename, fetch.remote_size(url))
    retry = lambda n: say("RETRY    %s  (attempt %d failed, trying again in %d s)"   # noqa: E731
                          % (name, n, fetch.RETRY_PAUSE))
    if fetch.download(url, path, os.path.join(logs, filename + ".log"), on_retry=retry):
        say("DONE     %s  (%s)" % (name, human(os.path.getsize(path))))
        event("dl-done", tool, filename)
    else:
        say("FAILED   %s  - see %s" % (name, os.path.join(logs, filename + ".log")))
        event("dl-fail", tool, filename)


def mystran_source(folder, logs):
    """MYSTRAN has no Linux binary: its source, built by the installer."""
    say("STARTED  MYSTRAN (Nastran-compatible linear solver) source")
    event("dl-start", "mystran", "MYSTRAN", 0)
    log = os.path.join(logs, "MYSTRAN.log")
    repo = os.path.join(folder, "MYSTRAN")
    ok = False
    with open(log, "w") as out:
        try:
            if shutil.which("git"):
                cmd = (["git", "-C", repo, "pull", "-q"] if os.path.isdir(os.path.join(repo, ".git"))
                       else ["git", "clone", "-q", "--depth", "1", sources.MYSTRAN_REPO + ".git", repo])
                ok = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, timeout=GIT_TIMEOUT).returncode == 0
            else:
                ok = fetch.download(sources.MYSTRAN_REPO + "/archive/HEAD.zip",
                                    os.path.join(folder, "MYSTRAN-source.zip"), log)
        except (OSError, subprocess.SubprocessError) as err:
            out.write(str(err))
    if ok:
        say("DONE     MYSTRAN source")
        event("dl-done", "mystran", "MYSTRAN")
    else:
        say("FAILED   MYSTRAN - see %s" % log)
        event("dl-fail", "mystran", "MYSTRAN")


def openfoam_image(apptainer, folder, logs):
    """The OpenCFD run-time image (about 1 GB) for Apptainer/Singularity."""
    version = sources.openfoam_version()
    sif = "openfoam-run_%s.sif" % version
    path = os.path.join(folder, sif)
    say("STARTED  OpenFOAM v%s (CFD) container image  ->  %s" % (version, sif))
    event("dl-start", "openfoam", sif, 0)
    if os.path.isfile(path) and os.path.getsize(path):
        say("DONE     OpenFOAM image (already complete)")
        event("dl-done", "openfoam", sif)
        return
    with open(os.path.join(logs, sif + ".log"), "w") as out:
        try:
            ok = subprocess.run([apptainer, "pull", path + ".part", "docker://opencfd/openfoam-run:" + version],
                                stdout=out, stderr=subprocess.STDOUT, timeout=APPTAINER_TIMEOUT).returncode == 0
        except (OSError, subprocess.SubprocessError) as err:
            out.write(str(err))
            ok = False
    if ok:
        os.replace(path + ".part", path)
        say("DONE     OpenFOAM image (%s)" % human(os.path.getsize(path)))
        event("dl-done", "openfoam", sif)
    else:
        if os.path.exists(path + ".part"):
            os.remove(path + ".part")
        say("FAILED   OpenFOAM image - see %s" % os.path.join(logs, sif + ".log"))
        event("dl-fail", "openfoam", sif)


def check_freecad(folder, items):
    """Compare the FreeCAD AppImage with its published SHA256, when there is one."""
    appimage = next((u for t, n, u in items if t == "freecad" and u.endswith(".AppImage")), "")
    path = os.path.join(folder, os.path.basename(appimage))
    sums = path + "-SHA256.txt"
    if appimage and os.path.isfile(path) and os.path.isfile(sums):
        with open(sums) as f:
            expected = (re.findall(r"[0-9a-f]{64}", f.read()) or [""])[0]
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        say("FreeCAD checksum OK" if digest.hexdigest() == expected
            else "FreeCAD checksum MISMATCH - delete %s and run again" % os.path.basename(path))


def main(args):
    if args[:1] == ["--list"]:
        say(catalog.list_choices())
        return 0
    try:
        want = catalog.resolve(args)
    except catalog.UnknownChoice as err:
        say(str(err))
        return 1
    folder = platforms.download_dir()
    logs = os.path.join(folder, "logs")
    platforms.use_folder("download", folder)
    os.makedirs(logs, exist_ok=True)
    if "mystran" in want and not platforms.WINDOWS and not shutil.which("git"):
        say("note: git is missing, MYSTRAN source will be downloaded as zip instead")

    items = sources.download_list(want, say)
    apptainer = sources.apptainer()
    say("Download folder: %s" % folder)
    say("Tools          : %s " % " ".join(want))
    say("-" * 68)

    workers = []
    for tool, name, url in items:
        workers.append(threading.Thread(target=download_file, args=(tool, name, url, folder, logs)))
        workers[-1].start()
        time.sleep(STAGGER)
    if "mystran" in want and not platforms.WINDOWS:     # Windows: a ready-made program (sources.py)
        workers.append(threading.Thread(target=mystran_source, args=(folder, logs)))
        workers[-1].start()
    if "openfoam" in want:
        if apptainer and not platforms.WINDOWS:
            workers.append(threading.Thread(target=openfoam_image, args=(apptainer, folder, logs)))
            workers[-1].start()
        else:
            event("dl-none", "openfoam")      # the installer takes OpenFOAM from conda-forge
    if "reports" in want:
        event("dl-none", "reports")           # the installer takes the libraries from conda-forge
    for worker in workers:
        worker.join()
    say("-" * 68)

    if "freecad" in want:
        check_freecad(folder, items)
    for name in os.listdir(folder):
        if name.endswith(".AppImage") or (name.startswith("Miniforge3-") and name.endswith(".sh")):
            path = os.path.join(folder, name)
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    say()
    say("All downloads finished. Contents of %s:" % folder)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        say("  %-60s %s" % (name, "folder" if os.path.isdir(path) else human(os.path.getsize(path))))
    say()
    say("Not downloaded automatically (large or Windows-only):")
    say("  Salome-Meca / Code_Aster (about 6 GB container): https://www.code-aster.org  (Download section)")
    say("  PrePoMax (Windows CalculiX GUI):               https://prepomax.fs.um.si")
    if "openfoam" in want and platforms.WINDOWS:
        say("  OpenFOAM: no Windows version; it runs in WSL (Windows Subsystem for Linux), see the guide")
    elif "openfoam" in want and not apptainer:
        say("  OpenFOAM: no Apptainer/Singularity here, the installer takes it from conda-forge (needs internet)")
    say("Next: install.py %s" % " ".join(args))
    event("dl-finished", "all")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
