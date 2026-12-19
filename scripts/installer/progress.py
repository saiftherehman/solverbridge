"""Progress lines for the app window: "@@ <event> <tool> [details]", only when FS_PROGRESS is set."""

import os
import sys
import threading

_lock = threading.Lock()


def say(text=""):
    """A line of normal output (also from worker threads, one line at a time)."""
    with _lock:
        print(text, flush=True)


def event(name, tool, *details):
    if os.environ.get("FS_PROGRESS"):
        say("@@ " + " ".join([name, tool] + [str(d) for d in details]))


def error(text):
    with _lock:
        print(text, file=sys.stderr, flush=True)
