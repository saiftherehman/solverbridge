"""Follows the "@@" progress lines of download.py and install.py for a window: the download and
install state of each tool, the overall fraction and the texts to show. No window toolkit here, so
every window uses the same rules.

Texts come with a style key that each window maps to its own colours: "dim" (secondary text),
"run", "ok" or "fail".
"""

import os

DOWNLOAD_TEXT = {"waiting": "waiting", "done": "downloaded", "failed": "download failed",
                 "none": "nothing to download"}
INSTALL_TEXT = {"waiting": ("waiting", "dim"), "running": ("installing", "run"), "ok": ("installed", "ok"),
                "failed": ("failed", "fail"), "skipped": ("skipped", "fail"), "missing": ("not installed", "fail")}


def human_mb(n):
    return "%.1f MB" % (n / 1048576.0)


class ToolState:
    """Download and install state of one tool while the scripts run."""

    def __init__(self, tool_id, name):
        self.id = tool_id
        self.name = name
        self.files = {}               # file name -> expected size in bytes (0 = unknown)
        self.files_done = set()
        self.dl = "waiting"           # waiting, downloading, done, failed, none
        self.inst = "waiting"         # waiting, running, ok, failed, skipped, missing
        self.inst_results = []        # "ok" / "fail" / "skip" from the install script

    def dl_fraction(self, download_dir):
        """Fraction 0..1, or None when the total size is unknown."""
        if self.dl in ("done", "failed", "none"):
            return 1.0
        total = sum(self.files.values())
        if total <= 0 or any(size == 0 for size in self.files.values()):
            return None
        have = 0
        for name, size in self.files.items():
            path = os.path.join(download_dir, name)
            have += size if name in self.files_done else (os.path.getsize(path) if os.path.isfile(path) else 0)
        return min(have / float(total), 1.0)

    def finish_install(self):
        if "fail" in self.inst_results:
            self.inst = "failed"
        elif "ok" in self.inst_results:
            self.inst = "ok"
        elif self.inst_results:
            self.inst = "skipped"


class InstallProgress:
    """All tools of one download and install. tools: [(tool id, name)], empty for remove and uninstall."""

    def __init__(self, tools, download_dir):
        self.states = {tool_id: ToolState(tool_id, name) for tool_id, name in tools}
        self.download_dir = download_dir
        self.report_path = None       # the installer's command overview, once it is written

    def handle(self, line):
        """Take one output line. False for a plain line (it belongs in the log), True for an event."""
        if not line.startswith("@@ "):
            return False
        parts = line[3:].rstrip("\n").split(" ", 2)
        event, tool_id = parts[0], parts[1] if len(parts) > 1 else ""
        rest = parts[2] if len(parts) > 2 else ""
        if event == "inst-finished":
            self.report_path = rest.strip('"') or None
        state = self.states.get(tool_id)
        if state is None:
            return True
        if event == "dl-start":
            name, _, size = rest.rpartition(" ")
            state.files[name] = int(size) if size.isdigit() else 0
            state.dl = "downloading"
        elif event == "dl-done":
            state.files_done.add(rest)
            if state.dl != "failed" and state.files_done >= set(state.files):
                state.dl = "done"
        elif event == "dl-fail":
            state.dl = "failed"
        elif event == "dl-none":
            state.dl = "none"
        elif event == "inst-start":
            for other in self.states.values():
                if other.inst == "running":
                    other.finish_install()
            state.inst = "running"
        elif event in ("inst-ok", "inst-fail", "inst-skip"):
            state.inst_results.append(event[5:])
        return True

    def download_ended(self):
        for state in self.states.values():
            if state.dl in ("waiting", "downloading"):
                state.dl = "failed"     # the script ended without reporting this tool

    def install_ended(self):
        """Settle every tool and return the names of those not installed."""
        for state in self.states.values():
            if state.inst == "running":
                state.finish_install()
            elif state.inst == "waiting":
                state.inst = "missing"
        return [s.name for s in self.states.values() if s.inst != "ok"]

    def download_view(self, state):
        """(fraction, text) for a tool's download bar; fraction None means the size is unknown."""
        fraction = state.dl_fraction(self.download_dir)
        if state.dl != "downloading":
            return (1.0 if state.dl in ("done", "none") else 0.0), DOWNLOAD_TEXT[state.dl]
        if fraction is None:
            return None, "downloading"
        total = sum(state.files.values())
        return fraction, "%s of %s" % (human_mb(fraction * total), human_mb(total))

    def overall(self):
        """Fraction 0..1 of all downloads and installs together."""
        if not self.states:
            return 0.0
        done = 0.0
        for state in self.states.values():
            fraction = 0.0 if state.dl == "waiting" else state.dl_fraction(self.download_dir)
            done += fraction if fraction is not None else 0.5
            done += {"waiting": 0.0, "running": 0.5}.get(state.inst, 1.0)
        return done / (2.0 * len(self.states))


def end_message(failed, returncode):
    """(title, message) when an install has ended; failed: names of the tools not installed."""
    if returncode == 0 and not failed:
        return "Finished", "Everything is installed. Open a new terminal to use the commands."
    if failed:
        return "Finished with problems", "Not installed: %s. Open Details for the reason." % ", ".join(failed)
    return "Finished with problems", "The installer stopped with an error. Open Details."


STOPPED = ("Stopped", "Stopped by you. Downloads resume where they left off next time.")
