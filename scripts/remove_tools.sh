#!/bin/bash
# ---------------------------------------------------------------------------
# remove_tools.sh
# Removes single installed tools again, keeps the others, and rewrites the
# command list. The app itself stays (uninstall.sh removes everything).
#
# Usage:   bash scripts/remove_tools.sh openfoam gmsh     (tool ids from tracks.conf)
#          solverbridge --remove openfoam gmsh
# Install folder: $HOME/solverbridge (INSTALL_PREFIX to change)
#
# The paths per tool below match the install sections in
# install_free_solvers.sh; keep both in step when a tool's install changes.
# Miniforge is not removed here, other tools may depend on it.
# ---------------------------------------------------------------------------

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/select_tools.sh"
PREFIX="${INSTALL_PREFIX:-$DEFAULT_INSTALL_DIR}"
BIN="$PREFIX/bin"

[ $# -eq 0 ] && { echo "usage: remove_tools.sh <tool>...   tools: $ALL_TOOLS"; exit 1; }
[ -d "$PREFIX" ] || { echo "Install folder $PREFIX not found"; exit 1; }

tool_paths() {   # $1 tool -> everything the installer created for it
    case "$1" in
        opencourant) echo "$PREFIX/OpenCourant $BIN/opencourant $BIN/oc_starter $BIN/oc_engine $BIN/oc_anim2vtk $BIN/oc_th2csv"
                     echo "$BIN/openradioss $BIN/or_starter $BIN/or_engine $BIN/or_anim2vtk $BIN/or_th2csv" ;;
        ccx)         echo "$PREFIX/calculix $PREFIX/envs/calculix $BIN/ccx $BIN/cgx" ;;
        mystran)     echo "$PREFIX/src/MYSTRAN $PREFIX/envs/build $BIN/mystran" ;;
        openfoam)    echo "$PREFIX/openfoam $PREFIX/envs/openfoam $BIN/openfoam" ;;
        paraview)    echo "$PREFIX/paraview $BIN/paraview $BIN/pvpython"; ls -d "$PREFIX"/ParaView-*-Linux-* 2>/dev/null ;;
        freecad)     echo "$PREFIX/freecad $BIN/freecad" ;;
        gmsh)        echo "$PREFIX/gmsh $BIN/gmsh"; ls -d "$PREFIX"/gmsh-*-Linux64 "$PREFIX"/gmsh-*-pypi 2>/dev/null ;;
        reports)     echo "$PREFIX/envs/reports" ;;
    esac
}

for tool in "$@"; do
    if [[ " $ALL_TOOLS " != *" $tool "* ]]; then
        echo "SKIPPED  $tool (not a tool that can be removed; choose from: $ALL_TOOLS)"
        progress rm-fail "$tool"; continue
    fi
    progress rm-start "$tool"
    found=""
    for p in $(tool_paths "$tool"); do
        [ -e "$p" ] || [ -L "$p" ] || continue
        rm -rf "$p" && echo "removed  $p" && found=1
    done
    [ -z "$found" ] && echo "SKIPPED  $tool (not installed in $PREFIX)"
    # forget the tool in the installer's registries
    for reg in "$PREFIX/.alias_registry" "$PREFIX/.status_registry"; do
        [ -f "$reg" ] && grep -v "^$tool|" "$reg" > "$reg.new"; mv -f "$reg.new" "$reg" 2>/dev/null
    done
    [ -n "$found" ] && echo "DONE     $tool removed"
    progress rm-ok "$tool"
done

# rewrite the alias file and the command list without the removed tools
INSTALL_PREFIX="$PREFIX" bash "$HERE/install_free_solvers.sh" --aliases-only > /dev/null
echo "The command list is updated. Open a new terminal for the change to take effect."
progress rm-finished all
