"""Starting scripts and solvers from the Qt window, and stopping them with everything they started.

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
CLOSE_WAIT_MS = 3000              # how long a closing window waits for a stopped process


def script_command(script, args):
    """The command for a .py script (this Python) or a .sh script (bash)."""
    return [sys.executable if script.endswith(".py") else "bash", script] + list(args)


def start(parent, argv, env_extra, cwd=None):
    """A running QProcess in its own session (Linux, macOS), output merged."""
    proc = QProcess(parent)
    env = QProcessEnvironment.systemEnvironment()
    for key, value in env_extra.items():
        env.insert(key, value)
    proc.setProcessEnvironment(env)
    proc.setProcessChannelMode(QProcess.MergedChannels)
    if cwd:
        proc.setWorkingDirectory(cwd)
    if not WINDOWS:
        proc.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
    proc.start(argv[0], argv[1:])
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


def stop_and_wait(proc):
    """The window closes: stop the process without its signals reaching widgets that are going away."""
    if proc is None or proc.state() == QProcess.NotRunning:
        return
    for signal_ in (proc.readyReadStandardOutput, proc.finished, proc.errorOccurred):
        try:
            signal_.disconnect()
        except (RuntimeError, TypeError):
            pass
    stop(proc)
    if not proc.waitForFinished(CLOSE_WAIT_MS):
        proc.kill()
        proc.waitForFinished(CLOSE_WAIT_MS)
