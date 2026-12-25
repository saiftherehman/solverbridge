"""Starting the installer scripts from the Qt window, and stopping them with everything they started.

On Linux and macOS a script runs in its own session, so Stop ends its whole process group (the
installers install.py starts, the commands remove_tools.sh runs). Windows has no process groups;
there taskkill ends the process tree.
"""

import os
import signal
import subprocess
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment

WINDOWS = sys.platform == "win32"
TASKKILL_TIMEOUT = 10             # seconds


def start(parent, script, args, env_extra):
    """A running QProcess for a .py script (this Python) or a .sh script (bash), output merged."""
    proc = QProcess(parent)
    env = QProcessEnvironment.systemEnvironment()
    for key, value in env_extra.items():
        env.insert(key, value)
    proc.setProcessEnvironment(env)
    proc.setProcessChannelMode(QProcess.MergedChannels)
    if not WINDOWS:
        proc.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
    proc.start(sys.executable if script.endswith(".py") else "bash", [script] + list(args))
    return proc


def stop(proc):
    """Ask the script and everything it started to end."""
    if proc is None or proc.state() == QProcess.NotRunning:
        return
    pid = proc.processId()
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=TASKKILL_TIMEOUT)
    else:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
