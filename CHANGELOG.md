# Changelog

## 0.7.0 (2026-12-26)

Changed
- The menu entry and the `solverbridge` command open the Qt window. The
  first `./setup.sh` from a terminal installs it into
  `~/.local/share/solverbridge-qt` (`scripts/qt_env.py`, pinned hashes); the
  GTK window opens where Qt cannot run (Python before 3.10, glibc before
  2.34 as on RHEL 8), from the menu before Qt is installed, or with
  `SOLVERBRIDGE_WINDOW=gtk`. Uninstall removes the Qt folder too.
- The window's logic that needs no GTK moved into shared modules, so the
  coming Qt window uses the same rules: `scripts/installer/tracking.py`
  (installer progress per tool), `scripts/runner/jobs.py` (runs in the queue),
  `scripts/runner/doc_settings.py` (document settings and logo) and the
  Install page texts in `scripts/runner/tool_status.py`. No visible change.
  Tests in `tests/test_window_logic.py`.
- The Convert page's table and output parsing moved to
  `scripts/converter/choices.py`, shared by both windows.
- Which tools to skip, the note about tools found elsewhere and the end
  messages of an install moved to `runner/tool_status.py` and
  `installer/tracking.py`, used by both windows.
- A run's end state and run.json, the solver line, the plot's axis ranges,
  the documents command and the missing-libraries question moved to
  `runner/jobs.py` and `runner/doc_settings.py`, used by both windows.
- The theme button opens three icons: sun (light), moon (dark) and
  monitor (follow the system); the button shows the current one.
- All three guides are built from `docs/src/` by `scripts/build_docs.py`;
  the installation guide takes the version from `VERSION`.

Added
- New Qt window, in progress (`scripts/solverbridge_qt.py`,
  `scripts/qtwindow/`): the three sections in the top bar, the Convert page,
  a Theme button (System, Light, Dark; remembered in `window.ini`), a Manual
  button with F1 and an About dialog. PySide6-Essentials 6.12.1 pinned with
  hashes in `requirements-qt.txt`.
- Windows (preview) section in the README and the installation guide:
  installing the tools from the Command Prompt with Python from python.org,
  `truststore`, `download.py` and `install.py`, until the Windows version
  with its own window is ready.
- Install page in the Qt window: learning tracks, tool states, folders,
  download and install with a bar per tool, Stop (ends the script and
  everything it started, also on Windows), Remove and Uninstall (Linux).
  Checked with a real Gmsh install and a stopped ParaView download.
- Icon buttons in the Qt window's top bar: sun or moon for the theme, a book
  for the manual, i for About (Lucide icons, ISC, in `assets/icons/`).
- Run page in the Qt window: queue, live progress and plot, warnings,
  solver output, Stop and Force stop, Open results, documents of one run and
  comparisons of 2 to 4 variants; missing document libraries are installed
  through the Install page, which reports back when it is done. Checked with
  an OpenRadioss crash run, a CalculiX run waiting in the queue, a PDF and
  CSV of the results and a clean stop.
- About in the Qt window links to the manual on this computer and,
  separately, to the source code and releases on GitHub.
- SolverBridge manual (`docs/SolverBridge_Manual.html` and PDF): every
  page, button and dialog with steps, folders and files, troubleshooting.
  The book button, F1 and About open it; the tools introduction stays on
  the Install page. Built from `docs/src/` by `scripts/build_docs.py`, which
  embeds the screenshots so the page works as a single file.
- New screenshots of the Qt window in light and dark (README and manual),
  taken with neutral demo paths.

Fixed
- The guides stayed light when the browser did not report the system's dark
  setting (a snap Brave, or a browser set to light). Each guide now has the
  window's sun, moon and monitor control at the top right, opens in the
  window's theme when SolverBridge opens it (a copy with the theme set, in
  `~/.config/solverbridge/guides`, opened as a plain file so sandboxed
  browsers still get it), and remembers a choice made in a guide.
- The logo was missing at the top of the introduction and the installation
  guide when they opened in a snap or Flatpak browser, which gets only the
  page and not the folder next to it. The logo is now embedded in both pages
  (`tests/test_docs.py` checks that it matches `assets/logo.svg`).
- Unticked checkboxes were almost invisible in the Qt window's light theme;
  their border now has 3:1 contrast (tested).
- Closing the Qt window during a run or install no longer leaves Qt errors:
  the process is stopped and waited for before the window goes.
- The old convert screenshot showed a home folder path; the new one shows a
  neutral demo folder.
- The converter's model check said a solver was not installed when it was
  only found elsewhere (for example an older setup in `~/free_solvers`);
  it now looks for CalculiX, MYSTRAN, OpenCourant and OpenFOAM the same way
  as the Run page (`scripts/converter/solver_commands.py`).
- The introduction and the installation guide follow a dark system setting
  like the manual.
- The manual's links to the introduction and the installation guide did not
  open in snap and Flatpak browsers; the manual now carries both guides and
  opens them from inside.

## 0.6.0 (2026-12-24)

Changed
- The installer is now Python (`scripts/installer/`, standard library only)
  instead of the two bash scripts `download_free_solvers.sh` and
  `install_free_solvers.sh`, the first step towards Windows and macOS
  versions. Same tools, folders, commands, alias file and progress in the
  window; checked side by side with the old scripts on a real install.
  Terminal use: `python3 scripts/installer/download.py <track>` and
  `python3 scripts/installer/install.py <track>`, or `./setup.sh <track>` as before.
- `curl` is no longer needed; Python 3.6 or newer is.

Added
- Windows install steps (`scripts/installer/recipes_windows.py`): OpenCourant,
  CalculiX, MYSTRAN, ParaView, FreeCAD, Gmsh, Miniforge and the document
  libraries from their official Windows builds, each command as a `.cmd` file
  in `<install folder>\bin` on the user's PATH. OpenFOAM is skipped (it runs
  in WSL). Tested on Windows 10 from the Command Prompt; the window does
  not run on Windows yet.
- Version number (`VERSION`), shown by `solverbridge --version` and in a
  new About dialog (the i button in the title bar) with a link to the
  project and the licence of each tool it installs.
- Download section in the README and the installation guide: the release
  archive from the Releases page, or `git clone`.

Fixed
- Downloads on a fresh Windows failed with CERTIFICATE_VERIFY_FAILED: its
  root store is filled only when Windows itself asks, and Python never asks.
  The installer now checks certificates with `truststore` (the system's own
  check, which also works behind company HTTPS inspection), else `certifi`,
  else Python's default. The download log names the one used.
- FreeCAD did not install on Windows from an administrator account: its
  installer asks for the highest rights, so Windows refused to start it
  (error 740). It now starts with the user's own rights, which its
  per-user install needs, and shows no UAC prompt.
- After installing a single tool, Miniforge dropped out of the summary and
  the window, because refreshing its command also cleared its status line.
- Windows `.cmd` commands were written with doubled line endings
  (`\r\r\n`); found by the first test run on Windows.
- A short network or DNS hiccup while looking up a download no longer
  counts as "not available": page lookups are tried three times.
- Zip archives are checked so no file can land outside its folder, and only
  web addresses are downloaded. CalculiX now comes over HTTPS.

## 0.5.0 (2026-12-19)

Added
- Run page, OpenCourant: a second live graph, the internal, kinetic and total
  energy, read from the engine listing while it grows; a choice above the
  graph switches between it and the energy error and added mass.

Changed
- The live graph's legend sits in the title row, clear of the curves.

## 0.4.0 (2026-12-19)

Added
- Run page: **Compare variants ...** sets up a comparison of 2 to 4 variants
  in one window. A variant can be existing results (a model with its results
  next to it, or a `<name>_results` folder; nothing is run again, also for
  results made outside SolverBridge), a model to run first, or a run from this
  session. Models to run go through the queue; the comparison documents are
  made when the last one has finished.
- Comparison documents go to the folder chosen in that window; without one,
  to the folder that holds all variants (also in subfolders), otherwise to the
  latest variant's folder. `make_documents.py --out` does the same.
- Documents: an optional logo (PNG, JPG, or SVG converted to PNG) on the title
  page and small in the footer of every slide and page (`--logo`), and an
  optional credit, off by default: a small "Made with SolverBridge" line with
  its icon on the title page (`--credit`).
- A one-colour icon (`assets/solverbridge-symbolic.svg`) is installed with the
  app.

Changed
- SolverBridge uses what is already on the computer:
  - Solvers are found in its install folder, on PATH and in older setups
    (folders recorded by earlier installs, the alias files the shell start
    files load, the usual install folders). OpenCourant is preferred wherever
    it is; OpenRadioss, its older name, is used only when there is no
    OpenCourant, and the Run page says so.
  - Install tools marks tools from elsewhere as "elsewhere", OpenRadioss as
    "older here", and found programs that cannot start (missing libraries,
    checked with ldd) as "won't start".
  - Installing skips tools that are already there and work: in the window
    after one question listing what is skipped and what is installed, in the
    terminal with a SKIPPED line; `--reinstall` installs anyway. Tools that
    won't start, are only partly there, or are the older OpenRadioss are
    installed.
  - Documents use the libraries of the Result documents tool or of the
    system's Python, whichever can make more. The dialog shows what each
    document type still needs; on Make, SolverBridge offers to install the
    tool or to make what is possible now. Without matplotlib the documents
    are made without plots and say so. Install tools shows Result documents
    as elsewhere or partly here.
- Run a simulation: the page says which model files each solver takes, and
  the folder button is "Choose a folder" (OpenFOAM models are folders).
- README: screenshots of all three pages in light and dark (GitHub shows the
  one matching the reader's theme), a quick start covering converting and
  running, the terminal commands with --convert and --documents, updating,
  and a licence table for every tool and library (MYSTRAN was missing; Gmsh
  5 is AGPL-3.0-or-later).
- Gmsh from PyPI starts through Gmsh's own start script from the wheel, so
  SolverBridge's files contain no code that imports Gmsh.

Fixed
- The window showed a generic icon in the GNOME overview: the window, the
  menu entry and its file name now share one id
  (`io.github.saiftherehman.SolverBridge`). Running `./setup.sh` again
  replaces the old menu entry.
- Status colours (installed, running, failed) were made for a light window
  and hard to read in dark mode. They now follow the theme, with WCAG AA
  contrast in both, and switch when the system mode changes.
- Started from the applications menu, the app did not find solvers of an
  older setup (it gets no PATH from ~/.bashrc) and asked to install
  OpenCourant although OpenRadioss was there.
- "Yes, choose documents" jumped to the Install page when the document
  libraries were missing, before the document types could be chosen.
- After installing the Result documents tool, the waiting documents were only
  made when the install was started from the documents question, and the app
  said the libraries were missing until it was restarted (it remembered an
  earlier check). The libraries are now checked fresh each time, and any
  finished installation that brings them makes the waiting documents and
  returns to the Run page.

## 0.3.0 (2026-12-19)

Tested with real models: the CCSA vehicle models (Toyota Yaris, Camry, Dodge
RAM, Nissan Rogue, generic ADS vehicle), PAM-CRASH, Abaqus and Nastran decks written by a
pre-processor, a Fluent mesh written by OpenFOAM and
the OpenFOAM pitzDaily tutorial. Everything below came out of those tests.

Changed
- LS-DYNA: models with spot welds get `*CONTROL_UNITS` (OpenCourant needs it
  to convert them), with the units worked out from the material densities.
  The CCSA models went from about 2,800 starter errors to none.
- LS-DYNA: blank lines inside a keyword are kept (they are cards with default
  values); files placed with `*INCLUDE_TRANSFORM` are copied next to the deck.
- LS-DYNA: keywords with a hyphen (`*MAT_BLATZ-KO_RUBBER`) are recognised as
  supported instead of being commented out.
- LS-DYNA: the report states the memory a large model needs, and the model
  check is skipped when it would not fit in the free memory (measured: 11.6 GB
  for the 2.7 million node Dodge RAM).
- PAM-CRASH: part cards whose id and type run together (`       1SHELL`) are
  read; before, their names and materials were lost.
- PAM-CRASH: groups, fixed boundary conditions (BOUNC), initial velocities
  (INVEL), automatic contacts (CNTAC 33, 34, 36) and node time history (THNOD)
  are translated instead of left for manual work.
- Abaqus: names CalculiX cannot read (such as `P1;TUBE`) are renamed
  everywhere; `*BOUNDARY, FIXED` before the first step becomes a plain fixed
  boundary; unknown initial-condition types and face-less surfaces that only
  unread keywords use are commented out.
- Abaqus and Nastran: materials that properties use but the deck does not
  define get a marked placeholder (steel, mm-t-s); decks without a step or
  `SOL` get a normal modes analysis, or statics when the deck has loads.
- Nastran: case control written before `BEGIN BULK` without `CEND` is read as
  case control; placeholder reals always carry a decimal point (MYSTRAN
  refuses them otherwise).
- STAR-CD / PROSTAR meshes (.vrt, .cel, .bnd) are converted to OpenFOAM with
  star4ToFoam. STAR-CCM+ .ccm files still need libccmio; the report explains
  the export to use instead.
- CFD meshes: the report gives the converted mesh size in metres instead of a
  general units note.
- Fluent: meshes one cell thick are recognised as 2D and their front and back
  patches set to `empty`.
- Documents: modes at about 0 Hz are reported as rigid-body motion (a missing
  support or an unconnected part).
- Run page: a warning before an OpenCourant run that may not fit in the free
  memory; OpenFOAM cases show the folder name and whether the run can stop
  early on convergence.
- PAM-CRASH: shell thicknesses from PART cards, elastic materials (types 1,
  101) and elasto-plastic shells (type 103, table or Krupkowski hardening) are
  translated; type 103 becomes `*MAT_PIECEWISE_LINEAR_PLASTICITY`. A converted
  tube crash model runs to the end (energy error 4.4 %, within the warning
  limit; the original LS-DYNA deck gives 0.1 %, the difference comes from the
  contacts being set up as two automatic contacts after translation).
- README and introduction: why a Linux distribution is recommended.
- Gmsh: when gmsh.info does not answer, the official Gmsh wheel from PyPI is
  downloaded and installed instead (same program, version 5.0.0 at present).

## 0.2.0 (2026-12-19)

Added
- Run a simulation page: picks the free solver from the model file, says
  when the solver is missing or the model needs converting, runs models in a
  queue and shows the solver's progress, time left, a live plot and
  warnings. Clean stop for OpenCourant and OpenFOAM, force stop for all.
- Open results: OpenCourant animations and CalculiX `.frd` results are
  converted to VTK and opened in ParaView.
- Result documents: slide deck, PDF report, Word report and CSV data of a
  run, with an optional slide template and optional author details.
- Comparison documents for 2 to 4 runs: key results with the change against
  the first run, overlaid plots, pictures side by side on one colour scale.
- `solverbridge --documents` to make the same documents in the terminal.
- New tool "Result documents" (conda environment with pinned python-pptx,
  python-docx, reportlab and matplotlib), ticked in every track.
- "Run the converted model" button on the Convert page.
- Unit tests in `tests/`.

Changed
- The thread count defaults to the real cores, not the logical CPUs
  (OpenCourant took 23 s on 4 cores and 59 s on 8 hyperthreads).
- Gmsh: where the system lacks libGLU, the installer copies it from
  conda-forge and starts Gmsh through a wrapper, instead of reporting a
  Gmsh that cannot start as installed.

Fixed
- The Gmsh install step could delete the whole install folder if the
  archive's first entry was `./`.

## 0.1.0 (2026-12-16)

- First version: install free FE and CFD tools by learning track (window and
  terminal), remove single tools, uninstall, and convert LS-DYNA, Abaqus,
  Nastran, PAM-CRASH and Fluent models to free solvers.
