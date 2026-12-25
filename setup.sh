#!/bin/bash
# ---------------------------------------------------------------------------
# setup.sh - start here
#   ./setup.sh               installs the app (menu entry "SolverBridge",
#                            command solverbridge) and opens its window
#                            (the Qt window, installed on the first run; the
#                            GTK window where Qt cannot run)
#   ./setup.sh <track>       the same in the terminal: download and install a
#                            track (design, nvh, crash, cfd, all); tools already
#                            on this computer are skipped (--reinstall: install anyway)
#   ./setup.sh --list        shows the tracks and tools
#   ./setup.sh --version     shows the version
#   ./setup.sh --convert <model> [--to <solver>] [--check]
#                            converts a LS-DYNA, Abaqus, Nastran, PAM-CRASH or
#                            Fluent model to a free solver (see docs)
#   ./setup.sh --documents <run.json> [more run.json] [options]
#                            documents of a finished run, or a comparison of
#                            2 to 4 runs (options: make_documents.py --help)
#   ./setup.sh --remove <tool>...   removes single installed tools again
#   ./setup.sh --uninstall   removes the app, and the tools if you want
#
# The first run copies this folder to ~/.local/share/solverbridge, so the
# downloaded copy can be deleted afterwards. Running a newer download's
# setup.sh updates the installed app.
# ---------------------------------------------------------------------------

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
HERE="$ROOT/scripts"
source "$HERE/select_tools.sh"

case "$1" in
    --list)      exec python3 "$HERE/installer/download.py" --list ;;
    --version)   echo "SolverBridge $(cat "$ROOT/VERSION")"; exit 0 ;;
    --convert)   shift; exec python3 "$HERE/converter/convert_model.py" "$@" ;;
    --documents) shift
                 PY="${INSTALL_PREFIX:-$DEFAULT_INSTALL_DIR}/envs/reports/bin/python"
                 [ -x "$PY" ] || { echo "The Result documents tool is not installed: solverbridge reports"; exit 1; }
                 exec "$PY" "$HERE/reports/make_documents.py" "$@" ;;
    --remove)    shift; exec bash "$HERE/remove_tools.sh" "$@" ;;
    --uninstall) shift; exec bash "$HERE/uninstall.sh" "$@" ;;
esac

# ---- install or update the app itself ---------------------------------------
if [ "$ROOT" != "$APP_DIR" ]; then
    echo "Installing SolverBridge into $APP_DIR"
    rm -rf "$APP_DIR"
    mkdir -p "$APP_DIR" "$(dirname "$DESKTOP_FILE")" "$(dirname "$LAUNCHER")"
    tar -C "$ROOT" --exclude=.git -cf - . | tar -C "$APP_DIR" -xf -
    cat > "$DESKTOP_FILE" <<DESKTOP
[Desktop Entry]
Type=Application
Name=SolverBridge
Comment=Install free FE and CFD tools, convert models, run simulations
Exec=$APP_DIR/setup.sh
Icon=$APP_DIR/assets/logo.svg
Terminal=false
Categories=Education;Science;Engineering;
StartupWMClass=$APP_ID
DESKTOP
    rm -f "$OLD_DESKTOP_FILE"
    ln -sf "$APP_DIR/setup.sh" "$LAUNCHER"
    mkdir -p "$(dirname "$SYMBOLIC_ICON")" && cp "$APP_DIR/assets/$APP_NAME-symbolic.svg" "$SYMBOLIC_ICON"
    command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$DESKTOP_FILE")" 2>/dev/null
    echo "Done: \"SolverBridge\" is in the applications menu, and the command solverbridge opens it."
    case ":$PATH:" in *":$(dirname "$LAUNCHER"):"*) ;; *) echo "(the command works after the next login, when ~/.local/bin is on PATH)";; esac
    exec bash "$APP_DIR/setup.sh" "$@"
fi

# ---- from here on we run from the installed app ------------------------------
# terminal mode: download, then install the chosen tracks or tools
# Tools already on this computer (installed earlier, or by another setup) are skipped
# unless --reinstall is given.
if [ $# -gt 0 ]; then
    REINSTALL=""; ARGS=()
    for a in "$@"; do if [ "$a" = "--reinstall" ]; then REINSTALL=1; else ARGS+=("$a"); fi; done
    WANT=$(resolve_tools "${ARGS[@]}") || exit 1
    if [ -z "$REINSTALL" ]; then
        WANT=$(python3 "$HERE/runner/tool_status.py" "${INSTALL_PREFIX:-$DEFAULT_INSTALL_DIR}" $WANT)
        [ -z "$WANT" ] && { echo "Everything chosen is already on this computer."; exit 0; }
    fi
    python3 "$HERE/installer/download.py" $WANT || exit 1
    exec python3 "$HERE/installer/install.py" $WANT
fi

# window mode: the Qt window from its own environment, made once from a terminal (about 85 MB);
# started from the menu without it, or with SOLVERBRIDGE_WINDOW=gtk, the GTK window opens
if [ "${SOLVERBRIDGE_WINDOW:-qt}" != "gtk" ]; then
    if ! QT_PYTHON=$(python3 "$HERE/qt_env.py" check) && [ -t 1 ]; then
        python3 "$HERE/qt_env.py" install && QT_PYTHON=$(python3 "$HERE/qt_env.py" check)
    fi
    [ -n "$QT_PYTHON" ] && exec "$QT_PYTHON" "$HERE/solverbridge_qt.py"
fi

# the GTK window: needs Python 3 with GTK 3 (PyGObject), standard on Linux desktops
if python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
    exec python3 "$HERE/solverbridge_gui.py"
fi

cat <<MSG
The installer window needs Python 3 with GTK 3, which is not installed here.
  Ubuntu:      sudo apt install python3-gi gir1.2-gtk-3.0
  RHEL/Rocky:  sudo dnf install python3-gobject gtk3

Or install in the terminal, one learning track at a time:
  solverbridge design      (or nvh, crash, cfd, all)

MSG
python3 "$HERE/installer/download.py" --list
