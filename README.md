<img src="assets/logo.svg" width="64" height="64" alt="SolverBridge logo">

# SolverBridge

Download and install free, open-source FE and CFD tools on Linux, chosen by
what you want to learn. No root rights needed, no licence server, and only
the tools your learning track needs.

It sets up free alternatives to LS-DYNA, PAM-CRASH, Abaqus, Nastran and
commercial CFD codes: CalculiX, MYSTRAN, OpenCourant (formerly OpenRadioss),
OpenFOAM, FreeCAD, Gmsh and ParaView. It also converts existing models from
those commercial formats, so the many freely available LS-DYNA, Abaqus or
Nastran models can run in a free solver. Then it runs them, shows the
solver's progress, and makes a slide deck, PDF and Word report of the
results, for one run or as a comparison of up to four variants.

**Download:** [newest release](https://github.com/saiftherehman/solverbridge/releases/latest)
for Linux, then follow [Download and start](#download-and-start).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/run-dark.png">
  <img src="assets/screenshots/run-light.png" alt="Run a simulation: a crash model running, with progress, energy error plot and a queue">
</picture>

## Learning tracks

| Track | For | Tools |
|---|---|---|
| `design` | Strength and stiffness of parts | FreeCAD, CalculiX, Gmsh, ParaView |
| `nvh` | Natural frequencies, mode shapes, vibration | MYSTRAN, CalculiX, Gmsh, ParaView |
| `crash` | Crash, impact and drop tests | OpenCourant, Gmsh, ParaView |
| `cfd` | Fluid flow and heat transfer | OpenFOAM, FreeCAD, Gmsh, ParaView |
| `all` | Everything, in the order design, nvh, crash, cfd | all of the above |

Every track also ticks **Result documents** (the libraries for the slide
deck, PDF and Word report, about 550 MB). Untick it if you don't need
documents, or if your system's Python already has them (the Install page
shows them as *elsewhere* or *partly here*).

Each track comes with a five-step learning path, shown in the window and in
`docs/SolverBridge_Introduction.html`.

## Download and start

SolverBridge runs on Linux (x86-64, see [Requirements](#requirements)).
On Windows the installer already works from the Command Prompt, see
[Windows (preview)](#windows-preview-command-prompt). A full Windows
version is in progress and a macOS version is planned.

1. Open the [Releases page](https://github.com/saiftherehman/solverbridge/releases/latest)
   and, under **Assets**, download **Source code (tar.gz)** (about 3.6 MB).
2. Unpack it and start the setup from that folder:

   ```bash
   tar -xzf solverbridge-0.7.0.tar.gz
   cd solverbridge-0.7.0
   ./setup.sh
   ```

With git instead of the download:

```bash
git clone https://github.com/saiftherehman/solverbridge.git
cd solverbridge
./setup.sh
```

The first run installs the app: **SolverBridge** appears in your
applications menu, and the command `solverbridge` opens it. The cloned
folder can be deleted afterwards.

The window has three pages, switched at the top:

1. **Install tools:** pick a learning track (or single tools), press
   **Download and install** and follow the progress per tool. Tools already
   on the computer are marked *elsewhere* (or *won't start* when their
   libraries are missing, *older here* for OpenRadioss, the older name of
   OpenCourant) and are skipped when installing; you are asked once, with
   the option to install SolverBridge's own copy anyway. When it is
   finished, open a new terminal and type `sb_help` to see the installed
   commands. **Remove** next to a tool removes it again; **Uninstall**
   (bottom left) removes everything.
2. **Convert a model:** choose an LS-DYNA, Abaqus, Nastran, PAM-CRASH,
   Fluent or STAR-CD file; the model for the free solver is written next to
   it with a report of what was converted and what needs checking.
3. **Run a simulation:** choose a model (or an OpenFOAM case folder), press
   **Run**, watch the progress, open the results in ParaView and make
   documents of them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/install-dark.png">
  <img src="assets/screenshots/install-light.png" alt="Install tools: learning tracks and the tools of the crash track">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/convert-dark.png">
  <img src="assets/screenshots/convert-light.png" alt="Convert a model: an LS-DYNA crash model converted for OpenCourant, with its report">
</picture>

The same in the terminal:

```bash
solverbridge crash                    # install one track (design, nvh, crash, cfd, all), skipping tools already here
solverbridge crash --reinstall        # the same, installing SolverBridge's own copy of every tool
solverbridge --list                   # show all tracks and tools
solverbridge --version                # show the version
solverbridge --convert model.k --check            # convert a model for a free solver
solverbridge --documents model_results/run.json   # documents of a finished run
solverbridge --remove openfoam        # remove single tools again
solverbridge --uninstall              # remove the app, and the tools if you want
```

The version is shown by `solverbridge --version` and in the About dialog
(the **i** button in the title bar), which also lists each tool's licence.

To update, get the newest version (a new download from the Releases page,
or `git pull` in the cloned folder) and run `./setup.sh` again. It replaces the installed app and
keeps the installed tools.

Uninstall only deletes folders the setup created itself. It removes the line
it added to `~/.bashrc` and keeps a backup (`~/.bashrc.before-solverbridge-uninstall`).

### Windows (preview, Command Prompt)

On 64-bit Windows the tools can already be downloaded and
installed from the Command Prompt. The window, the converter and the Run
page don't run on Windows yet; a Windows version with its own window, as a
single program that needs no Python, is in progress. Until then:

1. Install Python 3.10 or newer from
   [python.org](https://www.python.org/downloads/windows/), the
   **Windows installer (64-bit)**. On its first screen tick
   **Add python.exe to PATH**, then press **Install Now**.
2. From the [Releases page](https://github.com/saiftherehman/solverbridge/releases/latest)
   download **Source code (zip)**, right-click it and choose **Extract All**.
3. In File Explorer open the folder that holds `setup.sh` and `scripts`
   (Extract All puts it at `solverbridge-0.7.0\solverbridge-0.7.0`), type
   `cmd` in the address bar and press Enter. A Command Prompt opens in that
   folder.
4. Install the certificate check. A fresh Windows refuses Python's
   downloads without it:

   ```bat
   python -m pip install --user truststore
   ```

5. Download and install a track (`design`, `nvh`, `crash`, `cfd` or `all`)
   or single tools:

   ```bat
   python scripts\installer\download.py crash
   python scripts\installer\install.py crash
   ```

   Downloads go to `%USERPROFILE%\solverbridge\downloads`, the tools to
   `%USERPROFILE%\solverbridge`. No administrator rights are needed.
   `install.py` puts `%USERPROFILE%\solverbridge\bin` on your user PATH.
6. Open a new Command Prompt and type `sb_help`. It lists the installed
   commands, for example `opencourant model.key`, `ccx -i job`,
   `gmsh part.step` and `paraview`.

OpenFOAM has no Windows version, so the `cfd` track installs everything
except OpenFOAM (it runs in WSL, the Windows Subsystem for Linux). The
`all` track downloads about 2.4 GB. Both steps were tested on Windows 10
with Python 3.14.

## Converting models

Many public models (crash, stiffness, CFD) are only available in the input
format of a paid solver. The **Convert a model** page of the app, or
`solverbridge --convert <file>`, turns them into a model for a free
solver:

| From | To | How far it gets |
|---|---|---|
| LS-DYNA `.k` | OpenCourant | Good. Include files merged (`*INCLUDE_TRANSFORM` files copied), every keyword checked against the installed OpenCourant, `*CONTROL_UNITS` added for spot welds, OpenCourant's model check run. All CCSA vehicle models pass the check |
| Abaqus `.inp` | CalculiX | Good. Part/Assembly flattened, element types, boundary types and output requests mapped, names cleaned; missing materials and steps get marked placeholders |
| Nastran `.bdf` | MYSTRAN | Good for linear statics, normal modes and buckling: run as is, unsupported cards commented out; decks without `SOL` or materials are completed |
| Nastran `.bdf` | CalculiX | Good for linear models: mesh, properties, MAT1, SPC, loads and subcases translated |
| PAM-CRASH `.pc` | OpenCourant | Mesh, parts and shell thicknesses, elastic and elasto-plastic materials (types 1, 101, 103), groups, fixed boundary conditions, initial velocities, automatic contacts and time history; other material types become marked placeholders |
| Fluent `.msh`, STAR-CD `.vrt/.cel/.bnd` | OpenFOAM | Mesh converted (2D meshes recognised, size reported); a runnable starting case is set up around it |
| STAR-CCM+ `.ccm` | OpenFOAM | Only with an OpenFOAM built with Siemens' libccmio, which the free builds leave out. Look under File > Export in STAR-CCM+ for a format listed above and convert that file instead |

```bash
solverbridge --convert car_crash.k --check             # LS-DYNA -> OpenCourant, with model check
solverbridge --convert bracket.bdf --to calculix       # Nastran -> CalculiX
```

These were tested with the public CCSA vehicle models (up to the 2.7 million
node Dodge RAM, which needs about 12 GB of memory) and with PAM-CRASH, Abaqus
and Nastran decks written by a pre-processor. Anything a converter adds on its own
(units, placeholder materials, an analysis step) is listed in the report as a
change to check.

The converted model goes into a folder next to the original
(`<name>_<solver>/`), together with `REPORT.txt`, which lists what was
converted, what was changed and what still needs manual work. The report is
there because a conversion is only as good as the features both solvers
share: a mesh always converts, but materials, contacts and load cases only
where the free solver has the same feature.

## Running a simulation

The **Run a simulation** page picks the free solver from the file:

| Model | Solver |
|---|---|
| LS-DYNA `.k`, `.key`, Radioss `_0000.rad` | OpenCourant |
| CalculiX or Abaqus-style `.inp` (no Parts) | CalculiX |
| Nastran `.bdf`, `.dat`, `.nas` | MYSTRAN |
| OpenFOAM case folder (with `system/controlDict`) | OpenFOAM |

Solvers are found automatically wherever they already are: SolverBridge's
install folder, PATH, and older setups on the computer (folders recorded by
earlier installs, and the alias files `~/.bashrc` loads), also when the app
is started from the applications menu, which does not get a terminal's PATH.
Only if a solver is nowhere does the page say so and offer to install it.
OpenCourant is preferred wherever it is; OpenRadioss, its older name, is used
only when there is no OpenCourant, and the page says so.
PAM-CRASH, Fluent, STAR-CCM+ and Abaqus decks with Parts have to be
converted first; the page sends you to **Convert a model**, and after a
conversion **Run the converted model** brings you back.

Runs wait in a queue and start one after another. While a run goes the page
shows progress, time left, the solver's own numbers (energy error and added
mass, increments, residuals) with a live plot, and warnings such as a fast
growing energy error or rising residuals. The plot shows what the solver
reports: energy error and added mass, or (chosen above the plot) the
internal, kinetic and total energy for OpenCourant; residuals per iteration
for CalculiX and OpenFOAM. MYSTRAN, a linear solver that finishes in
moments, shows its current phase instead. **Stop** asks OpenCourant (through
`<name>_0001.ctl`) and OpenFOAM (`stopAt writeNow`, put back afterwards) to
end cleanly and write results; **Force stop** ends any solver at once.

The solver writes its results next to the model, as in the terminal.
SolverBridge's own files go to `<name>_results/` beside the model: the full
solver output (`solver.log`), the run summary (`run.json`), VTK files for
ParaView (`vtk/`) and the documents (`documents/`). **Open results** converts
OpenCourant animation files and CalculiX `.frd` results to VTK and opens them
in ParaView.

The thread count starts at the number of real cores. On a 4-core laptop with
hyperthreading, a small crash model took 23 s on 4 threads, 29 s on 2 and
59 s on 8.

## Result documents and comparisons

When a run ends, the page asks whether to make documents (also under **Make
documents**). Pick any of a slide deck (`.pptx`), a PDF report, a Word report (`.docx`) and CSV files. An own
slide template (`.pptx` or `.potx`), name, email, company and project, and a
logo (PNG, JPG or SVG; on the title page and small in every footer) are
optional; without them the documents are made without those fields. A
"Credit SolverBridge" tick box, off by default, adds a small "Made with
SolverBridge" line with its icon to the title page.
The documents need a few Python libraries: python-pptx (deck), reportlab
(PDF), python-docx (Word), Pillow, and matplotlib for the plots. SolverBridge
uses them wherever they already are, in its Result documents tool or in the
system's Python, and the dialog shows what each document type still needs.
When something is missing it offers to install the Result documents tool
(and then makes the documents on its own) or to make what is possible now.
Microsoft Office is not needed; LibreOffice opens the deck and the Word
report.

**Compare variants ...** on the Run page sets up a comparison of 2 to 4
variants in one go. Each variant is one of:

- **existing results:** a model file (or OpenFOAM case) with its results next
  to it, or its `<name>_results` folder. Nothing is run again, also for
  results from runs made outside SolverBridge.
- **a model to run:** it goes into the queue; the comparison is made when the
  last of these runs has finished.
- **a run from this session.**

Each variant gets a short name; the first is the reference. Pick the
documents to make (deck, PDF, Word, CSV) in the same window.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/compare-dark.png">
  <img src="assets/screenshots/compare-light.png" width="560" alt="Compare variants: two existing results and one model to run, with the document options">
</picture>
 The documents
show a key results table with the change of each variant in percent, plots
with all variants overlaid, and pictures side by side on one colour scale.
They go to `comparison_<date-time>/` in the folder you choose; without one, in
the folder that holds all variants (also when they are in its subfolders),
otherwise in the latest variant's folder.

The same in the terminal:

```bash
solverbridge --documents beam_results/run.json --name "Your Name" --formats pptx,pdf
solverbridge --documents t1_results/run.json t2_results/run.json \
    --label "t = 1.0 mm" --label "t = 1.5 mm" --template company.potx
```

Pictures of the model need ParaView (rendered in the background with
`pvbatch`). MYSTRAN writes nothing ParaView can open, so its documents have
tables and plots only.

### The window: Qt, or GTK as a fallback

The window is built with Qt, so the same window can run on Windows too. The
first `./setup.sh` from a terminal installs Qt into its own folder,
`~/.local/share/solverbridge-qt` (about 85 MB download, 250 MB on disk;
updates keep it). The top bar has the three pages and, on the right, the
theme button (sun for light, moon for dark, monitor to follow the system;
remembered), the book for the
manual (also F1) and the i for About, with links to
the manual on this computer and to the source code and releases on GitHub.

The older GTK window opens instead when Qt cannot be installed (Python older
than 3.10, or glibc older than 2.34 as on RHEL 8; setup.sh says why), when
SolverBridge is started from the menu before Qt was installed, or with
`SOLVERBRIDGE_WINDOW=gtk solverbridge`. Uninstall removes the Qt folder too.

To run the Qt window from a project folder without installing the app
(needs Python 3.10 or newer, and on Ubuntu the `python3-venv` package):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-qt.txt
.venv/bin/python scripts/solverbridge_qt.py
```

On Windows: `python -m venv .venv`, `.venv\Scripts\python -m pip install
--require-hashes -r requirements-qt.txt` and `.venv\Scripts\python
scripts\solverbridge_qt.py`. Remove and Uninstall are hidden there until
those steps exist on Windows.

## Linux recommended

SolverBridge works best on Linux, and we recommend a Linux distribution
(Ubuntu, Fedora, Rocky Linux and others) for simulation work:

- Every tool here has a native Linux build. OpenCourant, OpenFOAM and MYSTRAN
  are developed on Linux first; on Windows OpenFOAM needs WSL, and on macOS
  OpenCourant needs a container.
- The compute clusters you may move to later run Linux, so models, scripts
  and habits carry over unchanged.
- The system can be shaped to the work: scripts, job queues, file systems,
  and no updates that restart the computer in the middle of a long run.
- It is free, so a spare workstation can become a calculation machine.

A Windows version is in progress and a macOS version is planned.

## Requirements

- Linux x86-64: Ubuntu 22.04 or newer, RHEL / Rocky / CentOS 8 or newer
- `bash`, Python 3.6 or newer (standard on these systems; the installer uses
  only its standard library), `git` and an internet connection. Optional:
  the Python package `truststore` (Python 3.10+) or `certifi` for checking
  web certificates; the installer uses the first one it finds and otherwise
  Python's own check, which works on Linux
- For the window: Python 3.10 or newer and glibc 2.34 or newer (Ubuntu
  22.04, RHEL 9 and newer) for the Qt window, which setup.sh installs; pip
  or the `python3-venv` package to install it. Otherwise the GTK window:
  Python 3 with GTK 3 (PyGObject). Desktop installs already
  have it; otherwise `sudo apt install python3-gi gir1.2-gtk-3.0` (Ubuntu) or
  `sudo dnf install python3-gobject gtk3` (RHEL)
- Disk space, downloads included: about 4 GB for `crash`, 8 to 10 GB for the
  other tracks, about 15 GB for everything (ParaView, FreeCAD and Miniforge
  are the largest), plus about 550 MB for Result documents and 250 MB for
  the Qt window

Everything is installed into `~/solverbridge`, downloads go to
`~/solverbridge/downloads`. Interrupted downloads resume when you start again.

## Project layout

| Path | What it is |
|---|---|
| `setup.sh` | Start here: installs the app, opens the window, or works in the terminal |
| `tracks.conf` | The tools, the learning tracks and their learning steps |
| `VERSION` | The version number, shown by `--version` and in the About dialog |
| `scripts/about.py` | The About texts: description, links and the licence of each tool it installs |
| `scripts/solverbridge_gui.py` | The installer window: runs the download and install steps and shows the progress per tool |
| `scripts/installer/` | The installer, Python standard library only: `download.py` and `install.py` (the two commands), `sources.py` (where each tool comes from), `fetch.py` (downloads with resume and retries), `recipes.py` (install steps per tool on Linux), `recipes_windows.py` (the same for Windows), `catalog.py` (tracks to tools), `platforms.py` (folders per operating system), `progress.py` (the lines the window reads), `tracking.py` (follows those lines for the window: state per tool, overall progress) |
| `scripts/remove_tools.sh` | Removes single installed tools and updates the command list |
| `scripts/uninstall.sh` | Removes the app, its menu entry and command, and optionally the tools and downloads |
| `scripts/convert_page.py` | The "Convert a model" page of the window |
| `scripts/run_page.py` | The "Run a simulation" page: queue, live progress, documents dialog |
| `scripts/solverbridge_qt.py` | Starts the Qt window |
| `scripts/qt_env.py` | Installs the Qt window's own environment (`check`, `install`); setup.sh uses it |
| `scripts/qtwindow/` | The Qt window: `main_window.py` (sections, Theme, Manual and About buttons), `theme.py` (light and dark colours), `icons.py` (the icons in the theme's colour), `install_page.py`, `convert_page.py`, `run_page.py` (queue, live progress), `plot.py` (the live plot), `document_dialogs.py` (documents of one run, comparison), `about_dialog.py`, `processes.py` (starts scripts and solvers, Stop ends them with everything they started) |
| `requirements-qt.txt` | PySide6-Essentials for the Qt window, pinned with the hashes of every wheel |
| `scripts/gtk_style.py` | The shared style keys (dim, run, ok, fail) as CSS classes of the GTK window |
| `scripts/runner/` | No window toolkit, shared by the windows: `jobs.py` (one run in the queue: state, timing, `run.json`), `doc_settings.py` (document formats, author fields, remembered settings, logo), `solvers.py` (which solver, commands, clean stop), `monitors.py` (reads solver output while it runs), `results.py` (`.frd` and `.F06` readers, VTK for ParaView), `imports.py` (run summaries from existing results), `tool_status.py` (where each tool is, and its text on the Install page), `doc_libs.py` (which Python can make the documents) |
| `scripts/reports/` | Documents, run in the reports environment: `make_documents.py` (command), `extract.py` (results per solver), `collect.py` (one run or a comparison), `deck.py`, `pdf.py`, `word.py`, `plots.py`, `pictures.py` with `pv_render.py` (ParaView pictures), `environment.txt` (pinned libraries) |
| `tests/` | Unit tests and real solver output excerpts in `tests/fixtures/` |
| `scripts/converter/` | The model converter: `convert_model.py` (command), `choices.py` (what the Convert page shows and reads, for both windows), `detect.py` (format), `decks.py` (deck readers), `report.py`, and one module per conversion |
| `scripts/select_tools.sh` | Shared by `setup.sh`, `remove_tools.sh` and `uninstall.sh`: tracks to tools, default folders, app locations |
| `docs/` | The SolverBridge manual (every page and button; the book button opens it), the introduction to the tools and the learning tracks, the installation guide; HTML and PDF |
| `docs/src/` | Sources of the three guides; `scripts/build_docs.py` builds `docs/` from them |
| `scripts/build_docs.py` | Builds `docs/` from `docs/src/`: embeds the pictures, fills in the version, prints the PDF |
| `assets/icons/` | Icons of the Qt window from Lucide (ISC licence, in `assets/icons/LICENSE`) |
| `assets/` | Logo (`logo.svg`, and `logo-128.png` for the optional credit in documents), the one-colour icon for top bars and docks (`solverbridge-symbolic.svg`, 16 px grid) and the screenshots of each page in light and dark (`screenshots/`) |

## Where to change things

- **Version:** `VERSION`, together with a new entry at the top of
  `CHANGELOG.md` (a test checks that the two match).
- **About texts and tool licences:** `scripts/about.py`.
- **Tracks and learning steps:** `tracks.conf` only. The scripts and the
  window read it, so a new track shows up everywhere.
- **Folders:** the defaults are in `scripts/installer/platforms.py` (and, for
  the shell scripts, at the top of `scripts/select_tools.sh`).
  For one run, set `DOWNLOAD_DIR` and `INSTALL_PREFIX`, or use the folder
  fields in the window.
- **Gmsh source:** gmsh.info first, the PyPI wheel when that site does not
  answer (`GMSH_TGZ` and `gmsh_url` in `scripts/installer/sources.py`).
- **Versions:** most are resolved to the newest release at download time.
  The fixed fallbacks (CalculiX, OpenFOAM) and the MYSTRAN repository address
  are at the top of `scripts/installer/sources.py`. Timeouts and retries are
  at the top of `scripts/installer/fetch.py`.
- **A tool's install steps:** each tool has its own function in
  `scripts/installer/recipes.py` (Linux) and `recipes_windows.py` (Windows),
  and its download in `download_list` in
  `scripts/installer/sources.py`. A new tool also needs a `tool|...` line in
  `tracks.conf`, its name in `ORDER` in `scripts/installer/install.py`, its paths in
  `scripts/remove_tools.sh` and its commands in `TOOL_COMMANDS` in
  `scripts/runner/tool_status.py` (how the Install page finds it).
- **Conversions:** the table `TARGETS` in `scripts/converter/convert_model.py`
  maps each format to its target solvers and converter module. A new
  conversion is one module with a `convert(path, out_dir, report,
  install_dir, check)` function plus one line in that table.
- **Starting values for converted CFD cases** (fluid, inlet speed): the
  constants at the top of `scripts/converter/fluent_to_openfoam.py`.
- **Where the app installs itself:** `APP_DIR`, `DESKTOP_FILE` and `LAUNCHER`
  at the top of `scripts/select_tools.sh` (standard `~/.local` locations).
- **Progress in the window:** the scripts print `@@ <event> <tool>` lines when
  `FS_PROGRESS=1` is set (the window does this), through the `progress` calls
  in both scripts.
- **OpenFOAM source:** the installer uses a system install
  (`/usr/lib/openfoam`, `/opt/openfoam*`) if found, then an Apptainer image
  from the download script, then conda-forge.
- **Warnings during a run** (energy error, added mass, cut-backs, rising
  residuals): the limits at the top of `scripts/runner/monitors.py`.
- **A new solver on the Run page:** a `Solver` entry and the format rule in
  `scripts/runner/solvers.py`, a `Monitor` in `monitors.py`, and an extract
  function in `scripts/reports/extract.py`.
- **Look of the documents:** colours and margins at the top of
  `scripts/reports/deck.py` and `pdf.py`, plot colours in `plots.py`, picture
  size, view direction and deformation scale at the top of
  `scripts/reports/pv_render.py`.
- **Versions of the document libraries:** `scripts/reports/environment.txt`.
  Which library each document type needs: `NEEDS` in
  `scripts/runner/doc_libs.py`.
- **Where older setups are looked for** (besides PATH and the folders earlier
  installs recorded): `KNOWN_SETUPS` and `SHELL_START_FILES` at the top of
  the find section in `scripts/runner/solvers.py`.
- **Status texts in the window** (download, install, run and tool states):
  `DOWNLOAD_TEXT` and `INSTALL_TEXT` in `scripts/installer/tracking.py`,
  `STATE_TEXT` in `scripts/runner/jobs.py` and `describe` in
  `scripts/runner/tool_status.py`; their colours in `STATE_COLORS` in
  `scripts/solverbridge_gui.py`.
- **Colours of the Qt window:** `COLORS` at the top of
  `scripts/qtwindow/theme.py` (a test checks WCAG AA contrast). The page the
  Manual button opens: `MANUAL` in `scripts/qtwindow/main_window.py`. The
  Theme choice is saved in `window.ini` in the settings folder
  (`~/.config/solverbridge` on Linux).
- **Icons of the Qt window:** SVG files in `assets/icons/` drawn with
  `stroke="currentColor"` (Lucide style), which `icons.py` replaces with the
  theme's text colour. Which icon each button uses: `THEME_ICONS` and the
  `icons.icon(...)` calls in `scripts/qtwindow/main_window.py`.
- **Where the Qt window's environment goes:** `QT_ENV` in
  `scripts/installer/platforms.py` and `scripts/select_tools.sh`; the
  minimum Python and glibc at the top of `scripts/qt_env.py`.
- **Qt version:** `requirements-qt.txt` (version and the hash of each wheel
  from PyPI).
- **Document formats and author fields:** the constants at the top of
  `scripts/runner/doc_settings.py`.
- **Logo and credit on the documents:** sizes in `deck.py` (`add_logo`,
  `add_credit`), `pdf.py` and `word.py` in `scripts/reports/`; the credit
  line is `CREDIT_TEXT` in `scripts/reports/collect.py`.
- **The guides** (manual, introduction, installation guide): edit their
  source in `docs/src/`, then run `python3 scripts/build_docs.py`. It writes
  `docs/` and the PDFs: it embeds the logo and the screenshots, writes the
  version for `@VERSION@`, and puts the introduction and the installation
  guide inside the manual so its links open them in sandboxed browsers too.
  Each guide gets the theme control from `docs/src/parts/theme_switch.html`
  (sun, moon, monitor at the top right). The window opens a copy of a
  guide with its own theme set, in `~/.config/solverbridge/guides`, as a
  plain file so sandboxed browsers get it; a choice made in a guide is
  remembered by the browser.
  A test fails while `docs/` is older than its sources. The manual's
  screenshots are in `assets/screenshots/` and `assets/screenshots/manual/`.

## Tests

```bash
python3 -m unittest discover tests                              # solver logic and result readers
~/solverbridge/envs/reports/bin/python -m unittest discover tests   # also the documents
```

With the system Python the document tests are skipped, since python-pptx and
the other libraries live in the reports environment.

## Licence

SolverBridge is released under the MIT licence (see `LICENSE`).

It contains no code of the tools it sets up. It downloads each tool from its
official source and runs it as a separate program, so every tool keeps its
own licence and the MIT licence covers only SolverBridge's own files. The
icons of the new window come from Lucide and keep their ISC licence
(`assets/icons/LICENSE`).

| Tool or library | Licence | Source |
|---|---|---|
| OpenCourant | AGPL-3.0 | github.com/OpenCourant/OpenCourant |
| CalculiX | GPL-2.0 | dhondt.de |
| MYSTRAN | MIT | github.com/MystranSolver/MYSTRAN |
| OpenFOAM | GPL-3.0 | openfoam.com, conda-forge |
| Gmsh 4 (gmsh.info) / Gmsh 5 (PyPI fallback) | GPL-2.0-or-later / AGPL-3.0-or-later | gmsh.info, pypi.org/project/gmsh |
| ParaView | BSD-3-Clause | paraview.org |
| FreeCAD | LGPL-2.1-or-later | github.com/FreeCAD/FreeCAD |
| Miniforge (conda) | BSD-3-Clause | github.com/conda-forge/miniforge |
| python-pptx, python-docx | MIT | conda-forge |
| reportlab | BSD | conda-forge |
| matplotlib | PSF-based (Matplotlib licence) | conda-forge |
| PyGObject, GTK 3 (the window) | LGPL-2.1-or-later | the Linux distribution |
| PySide6 / Qt 6 (the new window) | LGPL-3.0 | pypi.org/project/PySide6-Essentials |
| Lucide icons (the new window, bundled) | ISC | lucide.dev |

These licences cover the programs; they set no conditions on the models you
run with them or the results you get.
