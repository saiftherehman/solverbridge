"""The 'Convert a model' page of the app window.

Pick a model file, see the detected format, choose the free solver, convert,
and read the report. The work is done by converter/convert_model.py, the same
command as 'solverbridge --convert'.
"""

import os
import subprocess
import threading

from gi.repository import Gio, GLib, Gtk

HERE = os.path.dirname(os.path.realpath(__file__))
CONVERTER = os.path.join(HERE, "converter", "convert_model.py")

SUPPORTED = [
    ("LS-DYNA (.k, .key, .dyn)", "OpenCourant", "Good: read directly, keywords checked against OpenCourant"),
    ("Abaqus (.inp)", "CalculiX", "Good: Part/Assembly flattened, element and output types mapped"),
    ("Nastran (.bdf, .nas, .dat)", "MYSTRAN or CalculiX", "Good for linear statics, modes, buckling"),
    ("PAM-CRASH (.pc)", "OpenCourant", "Mesh and parts only; materials and contacts by hand"),
    ("Fluent (.msh) / STAR-CCM+ (.ccm)", "OpenFOAM", "Mesh, plus a ready starting case to adjust"),
]


class ConvertPage(Gtk.Box):

    def __init__(self, install_dir_getter, show_run):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=20)
        self.install_dir = install_dir_getter
        self.show_run = show_run                # callback(folder): run the converted model
        self.proc = None
        self.out_dir = None
        self.model_path = None

        title = Gtk.Label(label="Convert a model to a free solver", xalign=0)
        title.get_style_context().add_class("big")
        intro = Gtk.Label(xalign=0, wrap=True, label=(
            "Run models made for LS-DYNA, Abaqus, Nastran, PAM-CRASH or Fluent in a free solver. The converted model "
            "is written next to the original, with a report of what was converted, what was changed and what still "
            "needs manual work."))
        self.pack_start(title, False, False, 0)
        self.pack_start(intro, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin_top=8)
        self.file_button = Gtk.FileChooserButton(title="Choose a model file", action=Gtk.FileChooserAction.OPEN)
        self.file_button.set_hexpand(True)
        self.file_button.connect("file-set", self.on_file_set)
        self.format_label = Gtk.Label(label="choose a file", xalign=0)
        self.format_label.get_style_context().add_class("dim-label")
        self.target_combo = Gtk.ComboBoxText()
        self.check_box = Gtk.CheckButton(label="Check the converted model with the solver (recommended)")
        self.check_box.set_active(True)
        for row, (text, widget) in enumerate((("Model file", self.file_button), ("Format", self.format_label),
                                              ("Convert to", self.target_combo))):
            grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)
        grid.attach(self.check_box, 1, 3, 1, 1)
        self.pack_start(grid, False, False, 0)

        bar = Gtk.Box(spacing=8)
        self.convert_button = Gtk.Button(label="Convert")
        self.convert_button.get_style_context().add_class("suggested-action")
        self.convert_button.set_sensitive(False)
        self.convert_button.connect("clicked", self.on_convert)
        self.folder_button = Gtk.Button(label="Open result folder")
        self.folder_button.set_sensitive(False)
        self.folder_button.connect("clicked", self.on_open_folder)
        self.run_button = Gtk.Button(label="Run the converted model")
        self.run_button.set_sensitive(False)
        self.run_button.connect("clicked", lambda *_: self.show_run(self.out_dir))
        self.status = Gtk.Label(xalign=0)
        bar.pack_start(self.convert_button, False, False, 0)
        bar.pack_start(self.folder_button, False, False, 0)
        bar.pack_start(self.run_button, False, False, 0)
        bar.pack_start(self.status, True, True, 8)
        self.pack_start(bar, False, False, 0)

        self.report_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                        wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.report_view.get_style_context().add_class("log")
        scroll = Gtk.ScrolledWindow()
        scroll.add(self.report_view)
        frame = Gtk.Frame()
        frame.add(scroll)
        self.pack_start(frame, True, True, 0)
        self.show_supported()

    # ------------------------------------------------------------ actions
    def show_supported(self):
        lines = ["Supported conversions", "", "%-34s %-22s %s" % ("From", "To", "How far it gets")]
        lines += ["%-34s %-22s %s" % row for row in SUPPORTED]
        lines += ["", "The tools a conversion needs must be installed (Install tools page): OpenCourant for LS-DYNA "
                      "and PAM-CRASH, CalculiX or MYSTRAN for Abaqus and Nastran, OpenFOAM for Fluent."]
        self.report_view.get_buffer().set_text("\n".join(lines))

    def set_model(self, path):
        """Pre-select a model (the Run page sends models that need converting)."""
        self.file_button.set_filename(path)
        self.select(path)

    def on_file_set(self, _button):
        self.select(self.file_button.get_filename())

    def select(self, path):
        self.model_path = path
        self.target_combo.remove_all()
        self.convert_button.set_sensitive(False)
        try:
            out = subprocess.check_output(["python3", CONVERTER, path, "--targets"], stderr=subprocess.STDOUT,
                                          universal_newlines=True)
        except subprocess.CalledProcessError as err:
            self.format_label.set_text(err.output.strip().splitlines()[-1])
            return
        for line in out.splitlines():
            kind, key, name = line.split("|", 2)
            if kind == "format":
                self.format_label.set_text(name)
            else:
                self.target_combo.append(key, name)
        self.target_combo.set_active(0)
        self.convert_button.set_sensitive(True)

    def on_convert(self, _button):
        path = self.model_path
        args = ["python3", CONVERTER, path, "--to", self.target_combo.get_active_id()]
        if self.check_box.get_active():
            args.append("--check")
        env = dict(os.environ, FS_PROGRESS="1", INSTALL_PREFIX=self.install_dir())
        self.report_view.get_buffer().set_text("")
        self.convert_button.set_sensitive(False)
        self.folder_button.set_sensitive(False)
        self.run_button.set_sensitive(False)
        self.status.set_text("Converting ...")
        self.out_dir = None
        self.proc = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     universal_newlines=True, bufsize=1)
        threading.Thread(target=self.read_output, args=(self.proc,), daemon=True).start()

    def read_output(self, proc):
        for line in proc.stdout:
            GLib.idle_add(self.on_line, line)
        GLib.idle_add(self.on_end, proc.wait())

    def on_line(self, line):
        if line.startswith("@@ convert-finished"):
            self.out_dir = os.path.dirname(line.split(" ", 3)[3].strip())
            return False
        buf = self.report_view.get_buffer()
        buf.insert(buf.get_end_iter(), line)
        self.report_view.scroll_to_mark(buf.get_insert(), 0.0, False, 0.0, 1.0)
        return False

    def on_end(self, returncode):
        self.proc = None
        self.convert_button.set_sensitive(True)
        if returncode == 0 and self.out_dir:
            self.status.set_text("Done. The report is also saved as REPORT.txt in the result folder.")
            self.folder_button.set_sensitive(True)
            self.run_button.set_sensitive(True)
        else:
            self.status.set_text("The conversion stopped with an error, see the text above.")
        return False

    def on_open_folder(self, _button):
        if self.out_dir:
            Gio.AppInfo.launch_default_for_uri("file://" + self.out_dir, None)
