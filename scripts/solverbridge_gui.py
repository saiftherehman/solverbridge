#!/usr/bin/env python3
"""Graphical installer for the free FE and CFD tools.

Pick a learning track (or single tools), then the window runs
download_free_solvers.sh and install_free_solvers.sh and shows the progress
of every tool. Tracks and tools come from tracks.conf, so the window and the
scripts always offer the same choices.

Start:  ./setup.sh   (or python3 scripts/solverbridge_gui.py)
Needs:  Python 3.6+ with PyGObject and GTK 3 (standard on Ubuntu and RHEL
        desktops; otherwise: sudo apt install python3-gi gir1.2-gtk-3.0
        or sudo dnf install python3-gobject gtk3).
"""

import os
import signal
import subprocess
import sys
import threading

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
except (ImportError, ValueError):
    sys.exit("GTK 3 for Python is missing. Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0\n"
             "RHEL: sudo dnf install python3-gobject gtk3\n"
             "The scripts work without it: bash download_free_solvers.sh <track>; "
             "bash install_free_solvers.sh <track>")

HERE = os.path.dirname(os.path.realpath(__file__))      # scripts/
sys.path.insert(0, HERE)
from convert_page import ConvertPage                      # noqa: E402  (needs Gtk loaded first)
from run_page import RunPage                              # noqa: E402  (also puts runner/ on the path)
from tool_status import installed_tools, tool_status     # noqa: E402
ROOT = os.path.dirname(HERE)                              # project folder
TRACKS_FILE = os.path.join(ROOT, "tracks.conf")
DOWNLOAD_SCRIPT = os.path.join(HERE, "download_free_solvers.sh")
INSTALL_SCRIPT = os.path.join(HERE, "install_free_solvers.sh")
UNINSTALL_SCRIPT = os.path.join(HERE, "uninstall.sh")
REMOVE_SCRIPT = os.path.join(HERE, "remove_tools.sh")
INTRO_GUIDE = os.path.join(ROOT, "docs", "SolverBridge_Introduction.html")
LOGO = os.path.join(ROOT, "assets", "logo.svg")
POLL_MS = 500                    # how often download sizes are refreshed
APP_ID = "io.github.saiftherehman.SolverBridge"   # same as APP_ID in select_tools.sh (menu entry name)

# Miniforge is not in tracks.conf: the scripts add it when a tool needs it
HELPER_TOOLS = {"miniforge": ("Miniforge", "conda package manager, needed by the chosen tools")}

CSS = """
.track-title { font-weight: bold; }
.section { font-weight: bold; margin-top: 14px; }
.big { font-size: 18px; font-weight: bold; }
.state-ok { color: %(ok)s; }
.state-fail { color: %(fail)s; }
.state-run { color: %(run)s; }
.log { font-family: monospace; font-size: 12px; }
row:selected label { color: inherit; }
"""
# status colours with WCAG AA contrast on the theme's background: darker shades
# on a light window, lighter ones on a dark window
STATE_COLORS = {"light": {"ok": "#2e7d32", "fail": "#c62828", "run": "#1f5fa8"},
                "dark": {"ok": "#81c784", "fail": "#ef9a9a", "run": "#90caf9"}}


# --------------------------------------------------------------------------- data
def read_tracks():
    """Return (tools, tracks) from tracks.conf.

    tools:  {id: (name, description)} in file order
    tracks: list of dicts with id, title, tools, summary, steps
    """
    tools, tracks, by_id = {}, [], {}
    with open(TRACKS_FILE) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if parts[0] == "tool":
                tools[parts[1]] = (parts[2], parts[3])
            elif parts[0] == "track":
                track = {"id": parts[1], "title": parts[2], "tools": parts[3].split(),
                         "summary": parts[4], "steps": []}
                tracks.append(track)
                by_id[track["id"]] = track
            elif parts[0] == "learn" and parts[1] in by_id:
                by_id[parts[1]]["steps"].append(parts[2])
    return tools, tracks


def resolve_tools(selection):
    """Ask select_tools.sh for the final tool list (adds Miniforge when needed)."""
    cmd = 'HERE="$1"; shift; source "$HERE/select_tools.sh"; resolve_tools "$@"'
    out = subprocess.check_output(["bash", "-c", cmd, "resolve", HERE] + selection,
                                  universal_newlines=True)
    return out.split()


def default_dirs():
    """Default download and install folders, as set in select_tools.sh."""
    cmd = 'HERE="$1"; source "$HERE/select_tools.sh"; echo "$DEFAULT_DOWNLOAD_DIR"; echo "$DEFAULT_INSTALL_DIR"'
    out = subprocess.check_output(["bash", "-c", cmd, "dirs", HERE], universal_newlines=True)
    return out.splitlines()[:2]


DEFAULT_DOWNLOAD_DIR, DEFAULT_INSTALL_DIR = default_dirs()
# the same environment variables as the scripts override the defaults
DEFAULT_DOWNLOAD_DIR = os.environ.get("DOWNLOAD_DIR") or DEFAULT_DOWNLOAD_DIR
DEFAULT_INSTALL_DIR = os.environ.get("INSTALL_PREFIX") or DEFAULT_INSTALL_DIR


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


# --------------------------------------------------------------------------- window
class InstallerWindow(Gtk.ApplicationWindow):

    def __init__(self, app):
        Gtk.ApplicationWindow.__init__(self, application=app, title="SolverBridge")
        self.set_default_size(1000, 780)
        self.tools, self.tracks = read_tracks()
        self.proc = None
        self.stopped = False
        self.states = {}
        self.report_path = None
        self.after_install = None       # callback of an installation another page asked for

        header = Gtk.HeaderBar(show_close_button=True, title="SolverBridge",
                               subtitle="Free FE and CFD tools, chosen by learning track")
        self.set_titlebar(header)
        # logo as window icon and in the title bar (skipped if SVG support is missing)
        try:
            self.set_icon_from_file(LOGO)
            header.pack_start(Gtk.Image.new_from_pixbuf(
                GdkPixbuf.Pixbuf.new_from_file_at_size(LOGO, 28, 28)))
        except GLib.Error:
            pass

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(self.build_choose_page(), "choose")
        self.stack.add_named(self.build_progress_page(), "progress")
        # three sections, switched in the title bar
        install_dir = lambda: self.install_entry.get_text().strip() or DEFAULT_INSTALL_DIR   # noqa: E731
        self.sections = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.run_page = RunPage(install_dir, self.show_install_tool, self.show_convert, self.install_only)
        self.convert_page = ConvertPage(install_dir, self.show_run)
        self.sections.add_titled(self.stack, "install", "Install tools")
        self.sections.add_titled(self.convert_page, "convert", "Convert a model")
        self.sections.add_titled(self.run_page, "run", "Run a simulation")
        header.set_custom_title(Gtk.StackSwitcher(stack=self.sections))
        self.add(self.sections)
        self.connect("destroy", lambda *_: (self.stop_process(), self.run_page.shutdown()))

        self.track_list.select_row(self.track_list.get_row_at_index(0))

    # ------------------------------------------------------------ moving between sections
    def show_install_tool(self, tool_id):
        """Install tools page with this tool ticked (the Run page found it missing)."""
        if self.proc is None:
            self.stack.set_visible_child_name("choose")
            if tool_id in self.tool_checks:
                self.tool_checks[tool_id].set_active(True)
        self.sections.set_visible_child_name("install")

    def install_only(self, tool_ids, when_done):
        """Install just these tools (the Run page needs them); when any installation ends, the Run
        page's waiting documents are made (see on_script_end). False when another one is running."""
        if self.proc is not None:
            return False
        for tool_id, check in self.tool_checks.items():
            check.set_active(tool_id in tool_ids)
        self.after_install = when_done
        self.sections.set_visible_child_name("install")
        self.on_start(None)
        return True

    def show_convert(self, path):
        self.convert_page.set_model(path)
        self.sections.set_visible_child_name("convert")

    def show_run(self, path):
        self.run_page.load(path)
        self.sections.set_visible_child_name("run")

    # ------------------------------------------------------------ choose page
    def build_choose_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        page.pack_start(body, True, True, 0)

        # left: track list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=16)
        left.set_size_request(300, -1)
        left.pack_start(self.section_label("What do you want to learn?", top=False), False, False, 0)
        self.track_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.track_list.get_style_context().add_class("frame")
        for track in self.tracks:
            row = Gtk.ListBoxRow()
            row.track = track
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin=10)
            title = Gtk.Label(label=track["title"], xalign=0)
            title.get_style_context().add_class("track-title")
            summary = Gtk.Label(label=track["summary"], xalign=0, wrap=True, max_width_chars=34)
            summary.get_style_context().add_class("dim-label")
            box.pack_start(title, False, False, 0)
            box.pack_start(summary, False, False, 0)
            row.add(box)
            self.track_list.add(row)
        self.track_list.connect("row-selected", self.on_track_selected)
        left.pack_start(self.track_list, False, False, 0)
        guide = Gtk.LinkButton(uri="file://" + INTRO_GUIDE, label="Read the introduction to all tools")
        guide.set_halign(Gtk.Align.START)
        left.pack_start(guide, False, False, 0)
        body.pack_start(left, False, False, 0)
        body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)

        # right: details of the selected track
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=20)
        scroll.add(right)
        body.pack_start(scroll, True, True, 0)

        self.track_title = Gtk.Label(xalign=0)
        self.track_title.get_style_context().add_class("big")
        self.track_summary = Gtk.Label(xalign=0, wrap=True)
        right.pack_start(self.track_title, False, False, 0)
        right.pack_start(self.track_summary, False, False, 0)

        right.pack_start(self.section_label("Learning path"), False, False, 0)
        self.steps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right.pack_start(self.steps_box, False, False, 0)

        right.pack_start(self.section_label("Tools to download and install"), False, False, 0)
        self.tool_checks, self.installed_labels, self.remove_buttons = {}, {}, {}
        grid = Gtk.Grid(column_spacing=12, row_spacing=4)
        for i, (tool_id, (name, desc)) in enumerate(self.tools.items()):
            check = Gtk.CheckButton(label=name)
            check.connect("toggled", lambda *_: self.update_selection_note())
            info = Gtk.Label(label=desc, xalign=0, wrap=True)
            info.get_style_context().add_class("dim-label")
            grid.attach(check, 0, i, 1, 1)
            grid.attach(info, 1, i, 1, 1)
            installed = Gtk.Label(xalign=0, width_chars=11)
            grid.attach(installed, 2, i, 1, 1)
            remove = Gtk.Button(label="Remove", relief=Gtk.ReliefStyle.NONE, no_show_all=True)
            remove.connect("clicked", self.on_remove_tool, tool_id)
            grid.attach(remove, 3, i, 1, 1)
            self.tool_checks[tool_id] = check
            self.installed_labels[tool_id] = installed
            self.remove_buttons[tool_id] = remove
        right.pack_start(grid, False, False, 0)
        note = Gtk.Label(label="Miniforge (conda) is added automatically when a chosen tool needs it.", xalign=0)
        note.get_style_context().add_class("dim-label")
        right.pack_start(note, False, False, 4)
        self.outside_note = Gtk.Label(xalign=0, wrap=True, no_show_all=True)
        self.outside_note.get_style_context().add_class("dim-label")
        right.pack_start(self.outside_note, False, False, 0)

        right.pack_start(self.section_label("Folders"), False, False, 0)
        folders = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.download_entry = self.folder_row(folders, 0, "Downloads", DEFAULT_DOWNLOAD_DIR)
        self.install_entry = self.folder_row(folders, 1, "Install into", DEFAULT_INSTALL_DIR)
        right.pack_start(folders, False, False, 0)
        self.install_entry.connect("changed", lambda *_: self.update_installed())

        # bottom bar
        page.pack_start(Gtk.Separator(), False, False, 0)
        bar = Gtk.Box(spacing=12, margin=12)
        self.selection_note = Gtk.Label(xalign=0)
        self.start_button = Gtk.Button(label="Download and install")
        self.start_button.get_style_context().add_class("suggested-action")
        self.start_button.connect("clicked", self.on_start)
        uninstall = Gtk.Button(label="Uninstall")
        uninstall.connect("clicked", self.on_uninstall)
        bar.pack_start(uninstall, False, False, 0)
        bar.pack_start(self.selection_note, True, True, 0)
        bar.pack_end(self.start_button, False, False, 0)
        page.pack_start(bar, False, False, 0)
        return page

    def section_label(self, text, top=True):
        label = Gtk.Label(label=text, xalign=0)
        if top:
            label.get_style_context().add_class("section")
        else:
            label.get_style_context().add_class("track-title")
        return label

    def folder_row(self, grid, row, text, default):
        entry = Gtk.Entry(text=default, hexpand=True)
        button = Gtk.Button(label="Choose")
        button.connect("clicked", self.on_choose_folder, entry)
        grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
        grid.attach(entry, 1, row, 1, 1)
        grid.attach(button, 2, row, 1, 1)
        return entry

    def on_choose_folder(self, _button, entry):
        dialog = Gtk.FileChooserDialog(title="Choose a folder", transient_for=self,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
        if os.path.isdir(entry.get_text()):
            dialog.set_current_folder(entry.get_text())
        if dialog.run() == Gtk.ResponseType.OK:
            entry.set_text(dialog.get_filename())
        dialog.destroy()

    def on_track_selected(self, _listbox, row):
        if row is None:
            return
        track = row.track
        self.track_title.set_text(track["title"])
        self.track_summary.set_text(track["summary"])
        for child in self.steps_box.get_children():
            self.steps_box.remove(child)
        for n, step in enumerate(track["steps"], 1):
            label = Gtk.Label(label="%d.  %s" % (n, step), xalign=0, wrap=True)
            self.steps_box.pack_start(label, False, False, 0)
        self.steps_box.show_all()
        for tool_id, check in self.tool_checks.items():
            check.set_active(tool_id in track["tools"])

    def update_installed(self):
        """Mark each tool: installed here, found elsewhere on this computer, or found but not starting."""
        install_dir = self.install_entry.get_text().strip() or DEFAULT_INSTALL_DIR
        done = installed_tools(install_dir)
        outside = []
        for tool_id, label in self.installed_labels.items():
            status = tool_status(tool_id, install_dir, done)
            text, css, tip = {
                "installed": ("installed", "state-ok", "Installed by SolverBridge in %s" % install_dir),
                "elsewhere": ("elsewhere", "dim-label", "Found at %s, installed outside SolverBridge. The Run page "
                              "uses it; install it here to keep all tools in one place." % status.path),
                "older": ("older here", "dim-label", "Found OpenRadioss at %s, the older name of OpenCourant. "
                          "The Run page uses it until OpenCourant is installed; installing gets you OpenCourant."
                          % status.path),
                "broken": ("won't start", "state-fail", "Found at %s, but it cannot start: missing %s. Install it "
                           "here to get a working copy." % (status.path, ", ".join(status.missing))),
                "partial": ("partly here", "dim-label", "Some of its libraries are in %s; missing: %s. Documents "
                            "that need only what is there can be made now; install it here for all of them."
                            % (status.path, ", ".join(status.missing))),
                "missing": ("", "dim-label", None)}[status.state]
            label.set_text(text)
            label.set_tooltip_text(tip)
            ctx = label.get_style_context()
            for c in ("state-ok", "state-fail", "dim-label"):
                ctx.remove_class(c)
            ctx.add_class(css)
            self.remove_buttons[tool_id].set_visible(status.state == "installed")
            if status.state in ("elsewhere", "older", "broken") and tool_id != "reports":
                outside.append(os.path.dirname(os.path.dirname(status.path)))      # .../bin/ccx -> ...
        self.outside_note.set_visible(bool(outside))
        if outside:
            self.outside_note.set_text(
                "Tools marked elsewhere, older here or won't start were found in %s, outside the install folder below. "
                "Hover over them for details. Install them here to manage them with SolverBridge."
                % ", ".join(sorted(set(p.replace(os.path.expanduser("~"), "~") for p in outside))[:3]))

    def selected_tools(self):
        return [t for t, check in self.tool_checks.items() if check.get_active()]

    def update_selection_note(self):
        n = len(self.selected_tools())
        self.selection_note.set_text("%d tool%s selected" % (n, "" if n == 1 else "s"))
        self.start_button.set_sensitive(n > 0)

    # ------------------------------------------------------------ progress page
    def build_progress_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=20)
        self.phase_label = Gtk.Label(xalign=0)
        self.phase_label.get_style_context().add_class("big")
        self.overall_bar = Gtk.ProgressBar(show_text=True)
        page.pack_start(self.phase_label, False, False, 0)
        page.pack_start(self.overall_bar, False, False, 0)

        self.rows_grid = Gtk.Grid(column_spacing=16, row_spacing=8, margin_top=8)
        page.pack_start(self.rows_grid, False, False, 0)

        expander = Gtk.Expander(label="Details (full output of the scripts)", margin_top=16)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.get_style_context().add_class("log")
        log_scroll = Gtk.ScrolledWindow(min_content_height=200)
        log_scroll.add(self.log_view)
        expander.add(log_scroll)
        page.pack_start(expander, True, True, 0)

        bar = Gtk.Box(spacing=8)
        self.stop_button = Gtk.Button(label="Stop")
        self.stop_button.get_style_context().add_class("destructive-action")
        self.stop_button.connect("clicked", self.on_stop)
        self.back_button = Gtk.Button(label="Back")
        self.back_button.connect("clicked", self.on_back)
        self.report_button = Gtk.Button(label="Show installed commands")
        self.report_button.connect("clicked", self.on_open_report)
        bar.pack_end(self.stop_button, False, False, 0)
        bar.pack_end(self.report_button, False, False, 0)
        bar.pack_start(self.back_button, False, False, 0)
        page.pack_end(bar, False, False, 0)
        return page

    def on_back(self, _button):
        self.update_installed()
        self.stack.set_visible_child_name("choose")

    def build_rows(self, tool_ids):
        for child in self.rows_grid.get_children():
            self.rows_grid.remove(child)
        self.states, self.widgets = {}, {}
        if not tool_ids:              # uninstall: no tool table
            return
        for col, text in enumerate(("Tool", "Download", "Install")):
            label = Gtk.Label(label=text, xalign=0)
            label.get_style_context().add_class("track-title")
            self.rows_grid.attach(label, col, 0, 1, 1)
        self.states, self.widgets = {}, {}
        for i, tool_id in enumerate(tool_ids, 1):
            name = (self.tools.get(tool_id) or HELPER_TOOLS.get(tool_id, (tool_id, "")))[0]
            self.states[tool_id] = ToolState(tool_id, name)
            name_label = Gtk.Label(label=name, xalign=0, width_chars=14)
            bar = Gtk.ProgressBar(show_text=True, hexpand=True, valign=Gtk.Align.CENTER)
            bar.set_text("waiting")
            status = Gtk.Label(label="waiting", xalign=0, width_chars=22,
                               ellipsize=Pango.EllipsizeMode.END)
            self.rows_grid.attach(name_label, 0, i, 1, 1)
            self.rows_grid.attach(bar, 1, i, 1, 1)
            self.rows_grid.attach(status, 2, i, 1, 1)
            self.widgets[tool_id] = (bar, status)
        self.rows_grid.show_all()

    # ------------------------------------------------------------ running
    def on_start(self, _button):
        selection = self.selected_tools()
        if self.after_install is None:              # asked for by the user, not by another page
            selection = self.skip_present(selection)
            if not selection:
                return
        try:
            tool_ids = resolve_tools(selection)
        except (OSError, subprocess.CalledProcessError) as err:
            self.show_error("Could not read the tool list: %s" % err)
            return
        self.download_dir = self.download_entry.get_text().strip() or DEFAULT_DOWNLOAD_DIR
        self.install_dir = self.install_entry.get_text().strip() or DEFAULT_INSTALL_DIR
        self.selection = selection
        self.stopped = False
        self.report_path = None
        self.log_view.get_buffer().set_text("")
        self.build_rows(tool_ids)
        self.stop_button.show()
        self.stop_button.set_sensitive(True)
        self.back_button.hide()
        self.report_button.hide()
        self.stack.set_visible_child_name("progress")
        self.phase = "download"
        self.phase_label.set_text("Downloading")
        self.run_script(DOWNLOAD_SCRIPT, self.selection)
        GLib.timeout_add(POLL_MS, self.refresh)

    def run_script(self, script, args):
        env = dict(os.environ, FS_PROGRESS="1", DOWNLOAD_DIR=self.download_dir,
                   INSTALL_PREFIX=self.install_dir)
        self.append_log("$ bash %s %s\n" % (os.path.basename(script), " ".join(args)))
        # own process group, so Stop also ends the parallel downloads
        self.proc = subprocess.Popen(["bash", script] + args, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     universal_newlines=True, bufsize=1, preexec_fn=os.setsid)
        threading.Thread(target=self.read_output, args=(self.proc,), daemon=True).start()

    def read_output(self, proc):
        for line in proc.stdout:
            GLib.idle_add(self.on_line, line)
        GLib.idle_add(self.on_script_end, proc.wait())

    def on_line(self, line):
        if not line.startswith("@@ "):
            self.append_log(line)
            return False
        parts = line[3:].rstrip("\n").split(" ", 2)
        event, tool_id = parts[0], parts[1] if len(parts) > 1 else ""
        rest = parts[2] if len(parts) > 2 else ""
        state = self.states.get(tool_id)
        if event == "inst-finished":
            self.report_path = rest.strip('"') or None
        if state is None:
            return False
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
        self.refresh(once=True)
        return False

    def on_script_end(self, returncode):
        self.proc = None
        if self.phase == "remove":
            self.finish("Removed" if returncode == 0 else "Removing stopped with an error",
                        "Open a new terminal for the updated command list." if returncode == 0
                        else "Open Details for the reason.")
            self.overall_bar.set_fraction(1.0)
        elif self.phase == "uninstall":
            if returncode == 0:
                self.finish("Uninstalled", "SolverBridge is removed. You can close this window.")
                self.overall_bar.set_fraction(1.0)
                self.back_button.hide()
            else:
                self.finish("Uninstall stopped with an error", "Open Details for the reason.")
        elif self.stopped:
            self.after_install = None
            self.finish("Stopped", "Stopped by you. Downloads resume where they left off next time.")
        elif self.phase == "download":
            for state in self.states.values():
                if state.dl in ("waiting", "downloading"):
                    state.dl = "failed"     # the script ended without reporting this tool
            self.phase = "install"
            self.phase_label.set_text("Installing")
            self.run_script(INSTALL_SCRIPT, self.selection)
        else:
            for state in self.states.values():
                if state.inst == "running":
                    state.finish_install()
                elif state.inst == "waiting":
                    state.inst = "missing"
            failed = [s.name for s in self.states.values() if s.inst != "ok"]
            self.after_install = None
            if self.run_page.pending_documents:
                # documents were waiting for their libraries: go back and make them
                self.update_installed()
                self.sections.set_visible_child_name("run")
                GLib.idle_add(lambda: (self.run_page.tool_installed(), False)[1])
            if returncode == 0 and not failed:
                self.finish("Finished", "Everything is installed. Open a new terminal to use the commands.")
            elif failed:
                self.finish("Finished with problems",
                            "Not installed: %s. Open Details for the reason." % ", ".join(failed))
            else:
                self.finish("Finished with problems", "The installer stopped with an error. Open Details.")
        return False

    def finish(self, title, message):
        self.phase = "done"
        self.phase_label.set_text(title)
        self.overall_bar.set_text(message)
        self.refresh(once=True)
        self.stop_button.hide()
        self.back_button.show()
        self.report_button.set_visible(bool(self.report_path and os.path.isfile(self.report_path)))

    def skip_present(self, selection):
        """Leave out tools that are already on this computer and work; ask once, with the
        option to install them anyway. Returns the tools to install ([] to stop)."""
        install_dir = self.install_entry.get_text().strip() or DEFAULT_INSTALL_DIR
        done = installed_tools(install_dir)
        statuses = {t: tool_status(t, install_dir, done) for t in selection}
        here = [t for t in selection if statuses[t].state in ("installed", "elsewhere")]
        if not here:
            return selection
        name = lambda t: self.tools[t][0]                                        # noqa: E731
        why = {"older": "only the older OpenRadioss is here", "broken": "the one here won't start",
               "partial": "only partly here", "missing": "not on this computer"}
        rest = [t for t in selection if t not in here]
        dialog = Gtk.MessageDialog(transient_for=self, message_type=Gtk.MessageType.QUESTION,
                                   text="Some tools are already on this computer")
        lines = ["Already here, skipped: " + ", ".join(name(t) for t in here) + "."]
        if rest:
            lines.append("To install: " + ", ".join("%s (%s)" % (name(t), why[statuses[t].state]) for t in rest) + ".")
        dialog.format_secondary_text("\n\n".join(lines))
        again = Gtk.CheckButton(label="Install the ones already here again anyway (SolverBridge's own copy)")
        dialog.get_message_area().pack_start(again, False, False, 0)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Install" if rest else "Nothing to install", Gtk.ResponseType.OK)
        dialog.set_response_sensitive(Gtk.ResponseType.OK, bool(rest))
        again.connect("toggled", lambda c: dialog.set_response_sensitive(Gtk.ResponseType.OK, bool(rest) or c.get_active()))
        dialog.show_all()
        answer = dialog.run()
        reinstall = again.get_active()
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            return []
        return selection if reinstall else rest

    def on_remove_tool(self, _button, tool_id):
        name = self.tools[tool_id][0]
        dialog = Gtk.MessageDialog(transient_for=self, message_type=Gtk.MessageType.QUESTION,
                                   text="Remove %s?" % name)
        dialog.format_secondary_text("%s is deleted from %s. The other tools and the app stay. "
                                     "You can install it again at any time." % (name, self.install_entry.get_text()))
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Remove", Gtk.ResponseType.OK)
        dialog.get_widget_for_response(Gtk.ResponseType.OK).get_style_context().add_class("destructive-action")
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            self.start_maintenance("remove", "Removing %s" % name, REMOVE_SCRIPT, [tool_id])

    def start_maintenance(self, phase, title, script, args):
        """Run remove_tools.sh or uninstall.sh on the progress page (no tool table)."""
        self.download_dir = self.download_entry.get_text().strip() or DEFAULT_DOWNLOAD_DIR
        self.install_dir = self.install_entry.get_text().strip() or DEFAULT_INSTALL_DIR
        self.stopped = False
        self.report_path = None
        self.log_view.get_buffer().set_text("")
        self.build_rows([])
        self.stop_button.hide()
        self.back_button.hide()
        self.report_button.hide()
        self.stack.set_visible_child_name("progress")
        self.phase = phase
        self.phase_label.set_text(title)
        self.overall_bar.set_fraction(0.0)
        self.overall_bar.set_text("removing files")
        self.run_script(script, args)

    def on_uninstall(self, _button):
        dialog = Gtk.MessageDialog(transient_for=self, message_type=Gtk.MessageType.QUESTION,
                                   text="Uninstall SolverBridge?")
        dialog.format_secondary_text("The app, its menu entry and the solverbridge command are removed. "
                                     "Folders that existed before this setup are always kept.")
        tools = Gtk.CheckButton(label="Also remove the installed tools (%s)" % self.install_entry.get_text())
        downloads = Gtk.CheckButton(label="Also remove the downloads (%s)" % self.download_entry.get_text())
        tools.set_active(True)
        downloads.set_active(True)
        box = dialog.get_message_area()
        box.pack_start(tools, False, False, 0)
        box.pack_start(downloads, False, False, 0)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Uninstall", Gtk.ResponseType.OK)
        dialog.get_widget_for_response(Gtk.ResponseType.OK).get_style_context().add_class("destructive-action")
        dialog.show_all()
        answer = dialog.run()
        args = ["--yes"] + ([] if tools.get_active() else ["--keep-tools"]) \
            + ([] if downloads.get_active() else ["--keep-downloads"])
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            self.start_maintenance("uninstall", "Uninstalling", UNINSTALL_SCRIPT, args)

    def on_stop(self, _button):
        self.stopped = True
        self.stop_button.set_sensitive(False)
        self.stop_process()

    def stop_process(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                pass

    def on_open_report(self, _button):
        Gio.AppInfo.launch_default_for_uri("file://" + self.report_path, None)

    # ------------------------------------------------------------ display
    def refresh(self, once=False):
        if not self.states:
            return False
        done_units = 0.0
        for tool_id, state in self.states.items():
            bar, status = self.widgets[tool_id]
            fraction = state.dl_fraction(self.download_dir)
            if state.dl == "downloading":
                if fraction is None:
                    bar.pulse()
                    bar.set_text("downloading")
                else:
                    bar.set_fraction(fraction)
                    total = sum(state.files.values())
                    bar.set_text("%s of %s" % (human_mb(fraction * total), human_mb(total)))
            else:
                bar.set_fraction(1.0 if state.dl in ("done", "none") else 0.0)
                bar.set_text({"waiting": "waiting", "done": "downloaded", "failed": "download failed",
                              "none": "nothing to download"}[state.dl])
            text, css = {"waiting": ("waiting", "dim-label"), "running": ("installing", "state-run"),
                         "ok": ("installed", "state-ok"), "failed": ("failed", "state-fail"),
                         "skipped": ("skipped", "state-fail"),
                         "missing": ("not installed", "state-fail")}[state.inst]
            status.set_text(text)
            ctx = status.get_style_context()
            for c in ("dim-label", "state-run", "state-ok", "state-fail"):
                ctx.remove_class(c)
            if css:
                ctx.add_class(css)
            if state.dl == "waiting":
                fraction = 0.0
            done_units += fraction if fraction is not None else 0.5
            done_units += {"waiting": 0.0, "running": 0.5}.get(state.inst, 1.0)
        overall = done_units / (2.0 * len(self.states))
        self.overall_bar.set_fraction(overall)
        if self.phase != "done":
            self.overall_bar.set_text("%d %%" % round(overall * 100))
        # keep polling only while a script runs
        return (not once) and self.phase != "done"

    def append_log(self, text):
        buf = self.log_view.get_buffer()
        buf.insert(buf.get_end_iter(), text)
        self.log_view.scroll_to_mark(buf.get_insert(), 0.0, False, 0.0, 1.0)

    def show_error(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, message_type=Gtk.MessageType.ERROR,
                                   buttons=Gtk.ButtonsType.CLOSE, text=message)
        dialog.run()
        dialog.destroy()


def is_dark(widget):
    """True when the theme's window background is dark (works for any theme, not only *-dark names)."""
    found, color = widget.get_style_context().lookup_color("theme_bg_color")
    if not found:
        return False
    return 0.2126 * color.red + 0.7152 * color.green + 0.0722 * color.blue < 0.5


class InstallerApp(Gtk.Application):

    def __init__(self):
        Gtk.Application.__init__(self, application_id=APP_ID)

    def do_activate(self):
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window = InstallerWindow(self)
        # follow the system's light or dark mode, also when it changes while the window is open
        settings = Gtk.Settings.get_default()
        for prop in ("notify::gtk-theme-name", "notify::gtk-application-prefer-dark-theme"):
            settings.connect(prop, lambda *_: GLib.idle_add(self.load_css, window))
        self.load_css(window)
        window.show_all()
        window.update_selection_note()
        window.update_installed()

    def load_css(self, window):
        colors = STATE_COLORS["dark" if is_dark(window) else "light"]
        self.provider.load_from_data((CSS % colors).encode())
        return False


if __name__ == "__main__":
    GLib.set_prgname(APP_ID)          # X11 window class, so the overview finds the menu entry there too
    sys.exit(InstallerApp().run(sys.argv[:1]))
