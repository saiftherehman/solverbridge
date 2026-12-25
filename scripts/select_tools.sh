# ---------------------------------------------------------------------------
# select_tools.sh
# Shared by setup.sh, remove_tools.sh, uninstall.sh (installer/platforms.py and
# installer/catalog.py hold the same values for the Python installer and the window).
# Turns command line arguments (track ids and/or tool ids from tracks.conf) into
# the list of tools to handle, and prints progress lines for the window.
# ---------------------------------------------------------------------------

ROOT="$(dirname "$HERE")"                      # project folder (HERE = scripts/)
TRACKS_FILE="$ROOT/tracks.conf"
# default folders, used by both scripts and the window; DOWNLOAD_DIR and
# INSTALL_PREFIX override them
DEFAULT_INSTALL_DIR="$HOME/solverbridge"
DEFAULT_DOWNLOAD_DIR="$DEFAULT_INSTALL_DIR/downloads"

# the application itself (installed by setup.sh, removed by uninstall.sh)
APP_NAME="solverbridge"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/$APP_NAME"
# the window's application id; GNOME matches the window to the menu entry (and shows the
# logo in the overview) through it, so the .desktop file is named after it
APP_ID="io.github.saiftherehman.SolverBridge"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/$APP_ID.desktop"
OLD_DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/$APP_NAME.desktop"   # name before 0.4.0
LAUNCHER="$HOME/.local/bin/$APP_NAME"
QT_ENV="$APP_DIR-qt"                   # the Qt window's Python environment (scripts/qt_env.py)
SYMBOLIC_ICON="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/symbolic/apps/$APP_NAME-symbolic.svg"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/$APP_NAME"
LOCATIONS_FILE="$CONFIG_DIR/locations"       # every folder this setup has used
MARKER=".created_by_solverbridge"      # uninstall only deletes folders that carry it
ALL_TOOLS=$(awk -F'|' '$1=="tool" {printf "%s ", $2}' "$TRACKS_FILE")

list_choices() {
    echo "Tracks:"
    awk -F'|' '$1=="track" {printf "  %-8s %s (%s)\n", $2, $3, $4}' "$TRACKS_FILE"
    echo "Tools:  $ALL_TOOLS miniforge"
}

# resolve_tools <track or tool>...  -> prints the tools in install order
# No arguments means every tool. Miniforge is added when a tool needs it.
resolve_tools() {
    local picked="" a t
    [ $# -eq 0 ] && set -- all
    for a in "$@"; do
        a=${a/openradioss/opencourant}
        t=$(awk -F'|' -v id="$a" '$1=="track" && $2==id {print $4}' "$TRACKS_FILE")
        if [ -n "$t" ]; then picked+=" $t"
        elif [[ " $ALL_TOOLS miniforge " == *" $a "* ]]; then picked+=" $a"
        else
            echo "Unknown track or tool: $a" >&2; list_choices >&2; return 1
        fi
    done
    # (gmsh: conda-forge supplies libGLU where the system lacks it)
    [[ " $picked " =~ \ (ccx|mystran|openfoam|reports|gmsh)\  ]] && picked+=" miniforge"
    # OpenCourant needs libquadmath; conda provides it where the system lacks it
    if [[ " $picked " == *" opencourant "* ]] && ! ldconfig -p 2>/dev/null | grep -q libquadmath.so.0; then
        picked+=" miniforge"
    fi
    for t in miniforge $ALL_TOOLS; do
        [[ " $picked " == *" $t "* ]] && printf '%s ' "$t"
    done
    return 0
}

# progress <event> <tool> [details]: one line for the GUI, only when it runs us
progress() { [ -n "$FS_PROGRESS" ] && echo "@@ $*"; return 0; }

# use_folder <download|install> <dir>: create the folder if needed, mark it as
# ours when this setup creates it (or made it before: install folders with the
# alias file), and remember it for uninstall.sh
use_folder() {
    local kind="$1" dir="$2"
    # (free_solvers_aliases.sh: the alias file of versions before SolverBridge)
    if [ ! -d "$dir" ] || { [ "$kind" = install ] && ls "$dir"/{solverbridge,free_solvers}_aliases.sh >/dev/null 2>&1; }; then
        mkdir -p "$dir" && touch "$dir/$MARKER"
    fi
    mkdir -p "$CONFIG_DIR"
    grep -qxF "$kind|$dir" "$LOCATIONS_FILE" 2>/dev/null || echo "$kind|$dir" >> "$LOCATIONS_FILE"
}
