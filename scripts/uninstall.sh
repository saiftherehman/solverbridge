#!/bin/bash
# ---------------------------------------------------------------------------
# uninstall.sh
# Removes SolverBridge: the application, its menu entry and command,
# and (unless told otherwise) the installed tools and the downloads.
#
# Usage:   solverbridge --uninstall           (asks before removing)
#          bash scripts/uninstall.sh [--keep-tools] [--keep-downloads] [--yes]
#
# Only folders this setup created itself are deleted (they carry a marker
# file). Folders that existed before are left alone and listed at the end.
# ---------------------------------------------------------------------------

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/select_tools.sh"

KEEP_TOOLS=""; KEEP_DOWNLOADS=""; YES=""
for a in "$@"; do
    case "$a" in
        --keep-tools)     KEEP_TOOLS=1 ;;
        --keep-downloads) KEEP_DOWNLOADS=1 ;;
        --yes)            YES=1 ;;
        *) echo "unknown option: $a"; exit 1 ;;
    esac
done

# folders recorded by the scripts, plus the defaults
mapfile -t INSTALL_DIRS  < <({ grep '^install|'  "$LOCATIONS_FILE" 2>/dev/null | cut -d'|' -f2-; echo "$DEFAULT_INSTALL_DIR";  } | sort -u)
mapfile -t DOWNLOAD_DIRS < <({ grep '^download|' "$LOCATIONS_FILE" 2>/dev/null | cut -d'|' -f2-; echo "$DEFAULT_DOWNLOAD_DIR"; } | sort -u)

echo "SolverBridge will be removed:"
echo "  application   $APP_DIR"
echo "  menu entry    $DESKTOP_FILE"
echo "  command       $LAUNCHER"
[ -d "$QT_ENV" ] && echo "  Qt window     $QT_ENV ($(du -sh "$QT_ENV" 2>/dev/null | cut -f1))"
[ -z "$KEEP_TOOLS" ]     && for d in "${INSTALL_DIRS[@]}";  do [ -d "$d" ] && echo "  tools         $d ($(du -sh "$d" 2>/dev/null | cut -f1))"; done
[ -z "$KEEP_DOWNLOADS" ] && for d in "${DOWNLOAD_DIRS[@]}"; do [ -d "$d" ] && echo "  downloads     $d ($(du -sh "$d" 2>/dev/null | cut -f1))"; done
if [ -z "$YES" ]; then
    read -r -p "Continue? [y/N] " answer
    [[ "$answer" =~ ^[Yy] ]] || { echo "Nothing removed."; exit 0; }
fi

KEPT=()
remove_dir() {   # $1 folder: deleted only if this setup created it
    local d="$1"
    [ -d "$d" ] || return 0
    if [ -f "$d/$MARKER" ]; then
        rm -rf "$d" && echo "removed  $d"
    else
        KEPT+=("$d")
    fi
}

# downloads first: the default download folder lies inside the tools folder
if [ -z "$KEEP_DOWNLOADS" ]; then
    for d in "${DOWNLOAD_DIRS[@]}"; do remove_dir "$d"; done
fi
if [ -z "$KEEP_TOOLS" ]; then
    for d in "${INSTALL_DIRS[@]}"; do
        inner=""
        [ -n "$KEEP_DOWNLOADS" ] && for k in "${DOWNLOAD_DIRS[@]}"; do [ "$(dirname "$k")" = "$d" ] && [ -d "$k" ] && inner="$k"; done
        if [ -n "$inner" ] && [ -f "$d/$MARKER" ]; then
            # keep the downloads folder that lies inside the tools folder
            find "$d" -mindepth 1 -maxdepth 1 ! -path "$inner" ! -name "$MARKER" -exec rm -rf {} +
            echo "removed  $d (kept $inner)"
        else
            remove_dir "$d"
        fi
    done
    # the line the installer added to ~/.bashrc (backup kept)
    # (free_solvers_aliases.sh: the name used by versions before SolverBridge)
    BASHRC_LINE='(solverbridge|free_solvers)_aliases.sh" ] && source'
    if grep -qE "$BASHRC_LINE" "$HOME/.bashrc" 2>/dev/null; then
        cp "$HOME/.bashrc" "$HOME/.bashrc.before-solverbridge-uninstall"
        grep -vE "$BASHRC_LINE" "$HOME/.bashrc.before-solverbridge-uninstall" > "$HOME/.bashrc"
        echo "removed  the SolverBridge line from ~/.bashrc (backup: ~/.bashrc.before-solverbridge-uninstall)"
    fi
fi

rm -f "$DESKTOP_FILE" "$OLD_DESKTOP_FILE" && echo "removed  menu entry"
rm -f "$SYMBOLIC_ICON"
[ -L "$LAUNCHER" ] && rm -f "$LAUNCHER" && echo "removed  command $LAUNCHER"
rm -rf "$CONFIG_DIR"
remove_dir "$QT_ENV"

if [ ${#KEPT[@]} -gt 0 ]; then
    echo
    echo "Kept, because they existed before this setup (delete them yourself if you don't need them):"
    printf '  %s\n' "${KEPT[@]}"
fi

# the application folder last: this script may be running from it
rm -rf "$APP_DIR"
echo
echo "SolverBridge is uninstalled."
progress uninstall-finished all
