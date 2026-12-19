#!/bin/bash
# ---------------------------------------------------------------------------
# download_free_solvers.sh
# Downloads free FE / CFD solvers, pre- and post-processors: all of them, or
# only the ones a learning track needs (tracks are defined in tracks.conf).
#
# Folders (independent of where the script is started from):
#   ~/solverbridge/downloads/        <- created, downloads go here (DOWNLOAD_DIR to change)
#   ~/solverbridge/downloads/logs/   <- one log per download
# All downloads start in parallel. Interrupted downloads resume when the
# script is started again.
#
# Usage:   bash scripts/download_free_solvers.sh         (every tool)
#          bash scripts/download_free_solvers.sh design  (one learning track)
#          bash download_free_solvers.sh cfd gmsh        (tracks and tools can be mixed)
#          bash download_free_solvers.sh --list          (show tracks and tools)
# Other download folder: DOWNLOAD_DIR=/path bash download_free_solvers.sh
# Works on Ubuntu and RHEL/CentOS (needs: bash, curl, git).
# OpenFOAM is fetched as an Apptainer/Singularity image when one of those is
# installed; otherwise install_free_solvers.sh takes it from conda-forge.
#
# Versions: most tools are resolved to their newest release at run time.
# Fixed values that may need a change later are collected here:
CCX_FALLBACK=2.24              # CalculiX version if dhondt.de can't be read
OPENFOAM_FALLBACK=2606         # OpenFOAM.com version if Docker Hub can't be read
MYSTRAN_REPO=https://github.com/MystranSolver/MYSTRANSolver
# ---------------------------------------------------------------------------

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/select_tools.sh"
[ "$1" = "--list" ] && { list_choices; exit 0; }
WANT=$(resolve_tools "$@") || exit 1
want() { [[ " $WANT " == *" $1 "* ]]; }

DL="${DOWNLOAD_DIR:-$DEFAULT_DOWNLOAD_DIR}"
LOG="$DL/logs"
use_folder download "$DL"
mkdir -p "$LOG"
cd "$DL" || exit 1

command -v curl >/dev/null || { echo "curl is missing (Ubuntu: sudo apt install curl)"; exit 1; }
if want mystran && ! command -v git >/dev/null; then
    echo "note: git is missing, MYSTRAN source will be downloaded as zip instead"
fi

# ---- resolve current versions (only for the chosen tools) -----------------
gh_asset() {   # $1 = owner/repo  $2 = regex for asset name  -> prints URL of latest release asset
    local url tag
    url=$(curl -s "https://api.github.com/repos/$1/releases/latest" \
        | grep -oE '"browser_download_url": *"[^"]+"' | cut -d'"' -f4 | grep -E "$2" | head -1)
    if [ -z "$url" ]; then
        # the API allows 60 requests per hour without login; read the release page instead
        tag=$(curl -sI "https://github.com/$1/releases/latest" | tr -d '\r' \
            | awk 'tolower($1)=="location:" {print $2}' | grep -oE '/releases/tag/[^/]+$' | cut -d/ -f4)
        [ -n "$tag" ] && url=$(curl -s "https://github.com/$1/releases/expanded_assets/$tag" \
            | grep -oE "href=\"/$1/releases/download/[^\"]+\"" | cut -d'"' -f2 \
            | grep -E "$2" | head -1 | sed 's|^|https://github.com|')
    fi
    echo "$url"
}

# OpenCourant is the community continuation of OpenRadioss (the OpenRadioss
# repository was deleted by Siemens in October 2026)
want opencourant && OPENCOURANT_URL=$(gh_asset OpenCourant/OpenCourant 'OpenCourant_linux64\.zip$')
if want freecad; then
    FREECAD_URL=$(gh_asset FreeCAD/FreeCAD 'Linux-x86_64.*\.AppImage$')
    # checksum file: older releases had one, 26.3 has none
    FREECAD_SHA_URL=$(gh_asset FreeCAD/FreeCAD 'Linux-x86_64.*\.AppImage-SHA256\.txt$')
fi

# CalculiX: newest version listed on dhondt.de
if want ccx; then
    CCX_VER=$(curl -s http://www.dhondt.de/ | grep -oE 'ccx_[0-9]+\.[0-9]+\.tar\.bz2' | sort -V | tail -1 | sed -E 's/ccx_([0-9.]+)\.tar\.bz2/\1/')
    CCX_VER=${CCX_VER:-$CCX_FALLBACK}
fi

# ParaView: newest stable (non-RC) Linux binary
if want paraview; then
    for v in $(curl -s https://www.paraview.org/files/ | grep -oE 'v[0-9]+\.[0-9]+/' | sort -uV | tac | head -4); do
        f=$(curl -s "https://www.paraview.org/files/$v" | grep -oE 'ParaView-[0-9.]+-MPI-Linux-Python[0-9.]+-x86_64\.tar\.gz' | sort -uV | tail -1)
        if [ -n "$f" ]; then PV_URL="https://www.paraview.org/files/${v}${f}"; break; fi
    done
fi

# Gmsh: the stable build from gmsh.info; when that site does not answer (it
# was down several times in December 2026), the official Gmsh wheel from PyPI,
# which holds the same program (install_free_solvers.sh handles both)
GMSH_TGZ=https://gmsh.info/bin/Linux/gmsh-stable-Linux64.tgz
if want gmsh; then
    if curl -sfIL --max-time 20 -o /dev/null "$GMSH_TGZ"; then
        GMSH_URL=$GMSH_TGZ
    else
        echo "gmsh.info does not answer: taking Gmsh from PyPI instead"
        GMSH_URL=$(curl -sf --max-time 30 https://pypi.org/pypi/gmsh/json | python3 -c '
import json, sys
files = json.load(sys.stdin)["urls"]
print(next((f["url"] for f in files if f["filename"].endswith("manylinux_2_24_x86_64.whl")), ""))' 2>/dev/null)
    fi
fi

# OpenFOAM (OpenCFD release): newest numeric tag of the official run-time image
APPTAINER=$(command -v apptainer || command -v singularity)
if want openfoam && [ -n "$APPTAINER" ]; then
    OPENFOAM_VER=$(curl -s "https://hub.docker.com/v2/repositories/opencfd/openfoam-run/tags?page_size=50" \
        | grep -oE '"name":"[0-9]{4}"' | grep -oE '[0-9]{4}' | sort -n | tail -1)
    OPENFOAM_VER=${OPENFOAM_VER:-$OPENFOAM_FALLBACK}
fi

# ---- download list:  tool | name | url -------------------------------------
LIST=(
  "opencourant|OpenCourant (explicit, LS-DYNA/PAM-CRASH alternative)|$OPENCOURANT_URL"
  "ccx|CalculiX ccx solver executable|http://www.dhondt.de/ccx_${CCX_VER}.tar.bz2"
  "ccx|CalculiX ccx source|http://www.dhondt.de/ccx_${CCX_VER}.src.tar.bz2"
  "ccx|CalculiX ccx manual|http://www.dhondt.de/ccx_${CCX_VER}.pdf"
  "ccx|CalculiX cgx pre/post executable|http://www.dhondt.de/cgx_${CCX_VER}.bz2"
  "ccx|CalculiX cgx manual|http://www.dhondt.de/cgx_${CCX_VER}.pdf"
  "paraview|ParaView (post-processing)|$PV_URL"
  "freecad|FreeCAD AppImage (CAD + FEM with CalculiX)|$FREECAD_URL"
  "freecad|FreeCAD checksum|$FREECAD_SHA_URL"
  "gmsh|Gmsh (mesher)|$GMSH_URL"
  "miniforge|Miniforge (conda, e.g. for CalculiX on CentOS)|https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh"
)

echo "Download folder: $DL"
echo "Tools          : $WANT"
echo "--------------------------------------------------------------------"

remote_size() {   # $1 url -> size in bytes (0 if the server does not say)
    curl -sIL --max-time 20 "$1" | tr -d '\r' \
        | awk 'tolower($1)=="content-length:" {n=$2} END {print n+0}'
}

download() {   # $1 tool  $2 name  $3 url
    local tool="$1" name="$2" url="$3" file try
    if [ -z "$url" ]; then
        echo "SKIPPED  $name (download URL could not be resolved)"
        progress dl-fail "$tool" "-"
        return
    fi
    file="$(basename "${url%%\?*}")"
    echo "STARTED  $name  ->  $file"
    progress dl-start "$tool" "$file" "$(remote_size "$url")"
    for try in 1 2 3 4 5; do
        # -C - resumes a partial file; a complete file makes the server answer 416.
        # A download slower than 1 KB/s for 2 minutes is treated as stalled and restarted.
        if curl -L --fail --retry 3 --retry-delay 5 --connect-timeout 30 --speed-limit 1024 --speed-time 120 \
                -C - -o "$file" "$url" >> "$LOG/$file.log" 2>&1; then
            echo "DONE     $name  ($(du -h "$file" | cut -f1))"
            progress dl-done "$tool" "$file"
            return
        fi
        if [ -s "$file" ] && grep -q "416" "$LOG/$file.log"; then
            echo "DONE     $name  (already complete)"
            progress dl-done "$tool" "$file"
            return
        fi
        echo "RETRY    $name  (attempt $try failed, trying again in 10 s)"
        sleep 10
    done
    echo "FAILED   $name  - see $LOG/$file.log"
    progress dl-fail "$tool" "$file"
}

for entry in "${LIST[@]}"; do
    IFS='|' read -r tool name url <<< "$entry"
    want "$tool" || continue
    # optional files (FreeCAD checksum) are left out quietly when missing
    [ -z "$url" ] && [[ "$name" == *checksum* ]] && continue
    download "$tool" "$name" "$url" &
    sleep 1        # stagger the starts, GitHub drops too many simultaneous connections
done

# MYSTRAN has no Linux binary -> source code (built by install_free_solvers.sh)
if want mystran; then
    (
        echo "STARTED  MYSTRAN (Nastran-compatible linear solver) source"
        progress dl-start mystran MYSTRAN 0
        if command -v git >/dev/null; then
            if [ -d MYSTRAN/.git ]; then
                git -C MYSTRAN pull -q > "$LOG/MYSTRAN.log" 2>&1
            else
                git clone -q --depth 1 "$MYSTRAN_REPO.git" MYSTRAN > "$LOG/MYSTRAN.log" 2>&1
            fi
        else
            curl -L --fail -o MYSTRAN-source.zip "$MYSTRAN_REPO/archive/HEAD.zip" > "$LOG/MYSTRAN.log" 2>&1
        fi && { echo "DONE     MYSTRAN source"; progress dl-done mystran MYSTRAN; } \
           || { echo "FAILED   MYSTRAN - see $LOG/MYSTRAN.log"; progress dl-fail mystran MYSTRAN; }
    ) &
fi

# OpenFOAM container image (about 1 GB), only when Apptainer/Singularity exists
if want openfoam; then
    if [ -n "$APPTAINER" ]; then
        OF_SIF="openfoam-run_${OPENFOAM_VER}.sif"
        (
            echo "STARTED  OpenFOAM v$OPENFOAM_VER (CFD) container image  ->  $OF_SIF"
            progress dl-start openfoam "$OF_SIF" 0
            if [ -s "$OF_SIF" ]; then
                echo "DONE     OpenFOAM image (already complete)"; progress dl-done openfoam "$OF_SIF"
            elif "$APPTAINER" pull "$OF_SIF.part" "docker://opencfd/openfoam-run:$OPENFOAM_VER" > "$LOG/$OF_SIF.log" 2>&1 \
                 && mv "$OF_SIF.part" "$OF_SIF"; then
                echo "DONE     OpenFOAM image ($(du -h "$OF_SIF" | cut -f1))"; progress dl-done openfoam "$OF_SIF"
            else
                rm -f "$OF_SIF.part"; echo "FAILED   OpenFOAM image - see $LOG/$OF_SIF.log"; progress dl-fail openfoam "$OF_SIF"
            fi
        ) &
    else
        # nothing to download: the installer takes OpenFOAM from conda-forge
        progress dl-none openfoam
    fi
fi

# Result documents: nothing to download, the installer takes them from conda-forge
want reports && progress dl-none reports

wait
echo "--------------------------------------------------------------------"

# verify FreeCAD checksum
if want freecad; then
    FC="$(basename "$FREECAD_URL")"
    if [ -f "$FC" ] && [ -f "$FC-SHA256.txt" ] && command -v sha256sum >/dev/null; then
        sum_expected=$(grep -oE '[0-9a-f]{64}' "$FC-SHA256.txt" | head -1)
        sum_file=$(sha256sum "$FC" | cut -d' ' -f1)
        [ "$sum_expected" = "$sum_file" ] && echo "FreeCAD checksum OK" || echo "FreeCAD checksum MISMATCH - delete $FC and run again"
    fi
fi
chmod +x "$DL"/*.AppImage "$DL"/Miniforge3-*.sh 2>/dev/null

echo
echo "All downloads finished. Contents of $DL:"
ls -lh "$DL" | grep -v '^total'
echo
echo "Not downloaded automatically (large or Windows-only):"
echo "  Salome-Meca / Code_Aster (about 6 GB container): https://www.code-aster.org  (Download section)"
echo "  PrePoMax (Windows CalculiX GUI):               https://prepomax.fs.um.si"
if want openfoam && [ -z "$APPTAINER" ]; then
    echo "  OpenFOAM: no Apptainer/Singularity here, the installer takes it from conda-forge (needs internet)"
fi
echo "Next: bash $HERE/install_free_solvers.sh $*"
progress dl-finished all
