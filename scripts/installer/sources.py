"""Where each tool is downloaded from, resolved to the newest release at run time.

download_list() returns (tool, name, url) for the chosen tools; an empty url
means the source could not be resolved (shown as SKIPPED). MYSTRAN (source
from git) and the OpenFOAM container image are handled in download.py.
Linux and Windows sources; macOS follows.
"""

import json
import re
import shutil

import fetch
from platforms import WINDOWS

# fixed values that may need a change later
CCX_FALLBACK = "2.24"            # CalculiX version if dhondt.de can't be read
OPENFOAM_FALLBACK = "2606"       # OpenFOAM.com version if Docker Hub can't be read
MYSTRAN_REPO = "https://github.com/MystranSolver/MYSTRANSolver"
MINIFORGE_RELEASE = "https://github.com/conda-forge/miniforge/releases/latest/download/"

# per system: file names and patterns
if WINDOWS:
    OPENCOURANT_ASSET = r"OpenCourant_win64\.zip$"
    FREECAD_ASSET = r"Windows-x86_64-installer\.exe$"     # Python cannot unpack the .7z
    PARAVIEW_FILE = r"ParaView-[0-9.]+-Windows-Python[0-9.]+-msvc[0-9]+-AMD64\.zip"
    GMSH_TGZ = "https://gmsh.info/bin/Windows/gmsh-stable-Windows64.zip"
    GMSH_WHEEL = "win_amd64.whl"
    MINIFORGE = MINIFORGE_RELEASE + "Miniforge3-Windows-x86_64.exe"
else:
    OPENCOURANT_ASSET = r"OpenCourant_linux64\.zip$"
    FREECAD_ASSET = r"Linux-x86_64.*\.AppImage$"
    PARAVIEW_FILE = r"ParaView-[0-9.]+-MPI-Linux-Python[0-9.]+-x86_64\.tar\.gz"
    GMSH_TGZ = "https://gmsh.info/bin/Linux/gmsh-stable-Linux64.tgz"
    GMSH_WHEEL = "manylinux_2_24_x86_64.whl"
    MINIFORGE = MINIFORGE_RELEASE + "Miniforge3-Linux-x86_64.sh"


def gh_asset(repo, pattern):
    """URL of the newest release's asset matching pattern ("" if none). The API allows 60 requests
    an hour without login; when it refuses, the release page is read instead."""
    try:
        assets = json.loads(fetch.text("https://api.github.com/repos/%s/releases/latest" % repo) or "{}")
        urls = [a["browser_download_url"] for a in assets.get("assets", [])]
    except (ValueError, KeyError, TypeError):
        urls = []
    match = next((u for u in urls if re.search(pattern, u)), "")
    if match:
        return match
    tag = fetch.final_url("https://github.com/%s/releases/latest" % repo).rpartition("/releases/tag/")[2]
    if not tag:
        return ""
    page = fetch.text("https://github.com/%s/releases/expanded_assets/%s" % (repo, tag))
    links = re.findall(r'href="(/%s/releases/download/[^"]+)"' % re.escape(repo), page)
    return next(("https://github.com" + l for l in links if re.search(pattern, l)), "")


def ccx_version():
    versions = re.findall(r"ccx_([0-9]+\.[0-9]+)\.tar\.bz2", fetch.text("https://www.dhondt.de/"))
    return max(versions, key=lambda v: [int(p) for p in v.split(".")], default=CCX_FALLBACK)


def paraview_url():
    """Newest stable (not RC) binary for this system; the four newest version folders are tried."""
    listing = fetch.text("https://www.paraview.org/files/")
    folders = sorted(set(re.findall(r"v([0-9]+)\.([0-9]+)/", listing)), key=lambda v: (int(v[0]), int(v[1])))
    for major, minor in reversed(folders[-4:]):
        folder = "v%s.%s/" % (major, minor)
        names = set(re.findall(PARAVIEW_FILE, fetch.text("https://www.paraview.org/files/" + folder)))
        if names:
            newest = max(names, key=lambda n: [int(p) for p in re.findall(r"[0-9]+", n)])
            return "https://www.paraview.org/files/" + folder + newest
    return ""


def gmsh_url(say):
    """gmsh.info's stable build; when that site does not answer (down several times in December
    2026), the official Gmsh wheel from PyPI, which holds the same program."""
    if fetch.reachable(GMSH_TGZ):
        return GMSH_TGZ
    say("gmsh.info does not answer: taking Gmsh from PyPI instead")
    try:
        files = json.loads(fetch.text("https://pypi.org/pypi/gmsh/json") or "{}").get("urls", [])
    except ValueError:
        files = []
    return next((f["url"] for f in files if f["filename"].endswith(GMSH_WHEEL)), "")


def apptainer():
    return shutil.which("apptainer") or shutil.which("singularity")


def openfoam_version():
    """Newest numeric tag of OpenCFD's run-time image (only used when Apptainer exists)."""
    tags = re.findall(r'"name":"([0-9]{4})"',
                      fetch.text("https://hub.docker.com/v2/repositories/opencfd/openfoam-run/tags?page_size=50"))
    return max(tags, key=int, default=OPENFOAM_FALLBACK)


def download_list(want, say):
    """[(tool, name, url)] for the chosen tools that are plain file downloads."""
    items = []
    if "opencourant" in want:
        # OpenCourant continues OpenRadioss (its repository was deleted by Siemens in October 2026)
        items.append(("opencourant", "OpenCourant (explicit, LS-DYNA/PAM-CRASH alternative)",
                      gh_asset("OpenCourant/OpenCourant", OPENCOURANT_ASSET)))
    if "ccx" in want:
        v = ccx_version()
        if WINDOWS:
            items.append(("ccx", "CalculiX ccx and cgx for Windows", "https://www.dhondt.de/calculix_%s_4win.zip" % v))
        else:
            items += [("ccx", "CalculiX ccx solver executable", "https://www.dhondt.de/ccx_%s.tar.bz2" % v),
                      ("ccx", "CalculiX ccx source", "https://www.dhondt.de/ccx_%s.src.tar.bz2" % v),
                      ("ccx", "CalculiX cgx pre/post executable", "https://www.dhondt.de/cgx_%s.bz2" % v)]
        items += [("ccx", "CalculiX ccx manual", "https://www.dhondt.de/ccx_%s.pdf" % v),
                  ("ccx", "CalculiX cgx manual", "https://www.dhondt.de/cgx_%s.pdf" % v)]
    if "mystran" in want and WINDOWS:          # Linux: built from source (download.py)
        items.append(("mystran", "MYSTRAN (Nastran-compatible linear solver)",
                      gh_asset("MystranSolver/MYSTRANSolver", r"windows-x86_64\.exe$")))
    if "paraview" in want:
        items.append(("paraview", "ParaView (post-processing)", paraview_url()))
    if "freecad" in want:
        items.append(("freecad", "FreeCAD (CAD + FEM with CalculiX)", gh_asset("FreeCAD/FreeCAD", FREECAD_ASSET)))
        # checksum file: older releases had one, newer ones have none (left out quietly then)
        checksum = gh_asset("FreeCAD/FreeCAD", FREECAD_ASSET[:-1] + r"-SHA256\.txt$")
        if checksum:
            items.append(("freecad", "FreeCAD checksum", checksum))
    if "gmsh" in want:
        items.append(("gmsh", "Gmsh (mesher)", gmsh_url(say)))
    if "miniforge" in want:
        items.append(("miniforge", "Miniforge (conda, e.g. for CalculiX on CentOS)", MINIFORGE))
    return items
