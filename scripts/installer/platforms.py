"""Folders and names that differ per operating system, in one place.

Linux is complete; the Windows and macOS values are filled in when their
install recipes are written (phase 3 of the Windows port). Environment
variables override the defaults the same way on every system:
INSTALL_PREFIX (tools), DOWNLOAD_DIR (downloads), XDG_DATA_HOME and
XDG_CONFIG_HOME (Linux app and settings folders).
"""

import os
import sys

LINUX = sys.platform.startswith("linux")
WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"

APP_NAME = "solverbridge"
# the window's application id: GNOME matches the window to its menu entry through it
APP_ID = "io.github.saiftherehman.SolverBridge"
MARKER = ".created_by_solverbridge"      # uninstall deletes only folders that carry it

HOME = os.path.expanduser("~")


def _xdg(variable, default):
    return os.environ.get(variable) or os.path.join(HOME, default)


if WINDOWS:
    _local = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
    APP_DIR = os.path.join(_local, "SolverBridge", "app")
    QT_ENV = os.path.join(_local, "SolverBridge", "qt-env")
    CONFIG_DIR = os.path.join(_local, "SolverBridge", "settings")
    DESKTOP_FILE = None                  # Start menu shortcut: phase 3
    LAUNCHER = None
    SYMBOLIC_ICON = None
else:
    APP_DIR = os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), APP_NAME)
    QT_ENV = APP_DIR + "-qt"             # outside APP_DIR, which every update replaces
    CONFIG_DIR = os.path.join(_xdg("XDG_CONFIG_HOME", ".config"), APP_NAME)
    DESKTOP_FILE = os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "applications", APP_ID + ".desktop")
    LAUNCHER = os.path.join(HOME, ".local", "bin", APP_NAME)
    SYMBOLIC_ICON = os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "icons", "hicolor", "symbolic",
                                 "apps", APP_NAME + "-symbolic.svg")
LOCATIONS_FILE = os.path.join(CONFIG_DIR, "locations")    # every folder this setup has used

DEFAULT_INSTALL_DIR = os.path.join(HOME, APP_NAME)


def install_dir():
    return os.environ.get("INSTALL_PREFIX") or DEFAULT_INSTALL_DIR


def download_dir():
    return os.environ.get("DOWNLOAD_DIR") or os.path.join(DEFAULT_INSTALL_DIR, "downloads")


def use_folder(kind, folder):
    """Create folder if needed, mark it as SolverBridge's when this setup creates it (or when it is
    an install folder of an earlier setup, recognised by its alias file), and record it for
    uninstall. kind: "download" or "install"."""
    earlier = kind == "install" and any(
        os.path.isfile(os.path.join(folder, name)) for name in ("solverbridge_aliases.sh", "free_solvers_aliases.sh"))
    if not os.path.isdir(folder) or earlier:
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, MARKER), "a").close()
    os.makedirs(CONFIG_DIR, exist_ok=True)
    entry = "%s|%s" % (kind, folder)
    try:
        with open(LOCATIONS_FILE) as f:
            known = f.read().splitlines()
    except OSError:
        known = []
    if entry not in known:
        with open(LOCATIONS_FILE, "a") as f:
            f.write(entry + "\n")


def add_to_user_path(folder):
    """Windows: put folder on the user's PATH (no administrator rights needed) and tell open
    programs, so new Command Prompts see it."""
    import winreg
    import ctypes
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        parts = [p for p in value.split(";") if p]
        if any(os.path.normcase(p.rstrip("\\")) == os.path.normcase(folder.rstrip("\\")) for p in parts):
            return
        winreg.SetValueEx(key, "Path", 0, kind, ";".join(parts + [folder]))
    HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x1A, 0x2
    ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment",
                                             SMTO_ABORTIFHUNG, 5000, None)


def cpu_count():
    return os.cpu_count() or 4
