<img src="assets/logo.svg" width="64" height="64" alt="SolverBridge logo">

# SolverBridge

Download and install free, open-source FE and CFD tools on Linux, chosen by
what you want to learn. No root rights needed, no licence server, and only
the tools your learning track needs.

It sets up free alternatives to LS-DYNA, PAM-CRASH, Abaqus, Nastran and
commercial CFD codes: CalculiX, MYSTRAN, OpenCourant (formerly OpenRadioss),
OpenFOAM, FreeCAD, Gmsh and ParaView. It also converts existing models from
those commercial formats, so the many freely available LS-DYNA, Abaqus or
Nastran models can run in a free solver.

![The installer window](assets/screenshot.png)

## Learning tracks

| Track | For | Tools |
|---|---|---|
| `design` | Strength and stiffness of parts | FreeCAD, CalculiX, Gmsh, ParaView |
| `nvh` | Natural frequencies, mode shapes, vibration | MYSTRAN, CalculiX, Gmsh, ParaView |
| `crash` | Crash, impact and drop tests | OpenCourant, Gmsh, ParaView |
| `cfd` | Fluid flow and heat transfer | OpenFOAM, FreeCAD, Gmsh, ParaView |
| `all` | Everything, in the order design, nvh, crash, cfd | all of the above |

Each track comes with a five-step learning path, shown in the window and in
`docs/SolverBridge_Introduction.html`.

## Quick start

```bash
git clone https://github.com/saiftherehman/solverbridge.git
cd solverbridge
./setup.sh
```

The first run installs the app: **SolverBridge** appears in your
applications menu, and the command `solverbridge` opens it. The cloned
folder can be deleted afterwards.

In the window, pick a track, check the tools, press **Download and install**
and follow the progress. When it is finished, open a new terminal and type
`sb_help` to see the installed commands.

Come back to the app at any time to install another track, remove single
tools (the **Remove** button next to an installed tool) or uninstall
everything (**Uninstall**, bottom left).

The same in the terminal:

```bash
solverbridge crash               # download and install one track (design, nvh, crash, cfd, all)
solverbridge --list              # show all tracks and tools
solverbridge --remove openfoam   # remove single tools again
solverbridge --uninstall         # remove the app, and the tools if you want
```

Uninstall only deletes folders the setup created itself. It removes the line
it added to `~/.bashrc` and keeps a backup (`~/.bashrc.before-solverbridge-uninstall`).

## Converting models

Many public models (crash, stiffness, CFD) are only available in the input
format of a paid solver. The **Convert a model** page of the app, or
`solverbridge --convert <file>`, turns them into a model for a free
solver:

| From | To | How far it gets |
|---|---|---|
| LS-DYNA `.k` | OpenCourant | Good. Include files merged, every keyword checked against the installed OpenCourant, unsupported ones commented out, OpenCourant's model check run |
| Abaqus `.inp` | CalculiX | Good. Part/Assembly flattened, element types, boundary types and output requests mapped |
| Nastran `.bdf` | MYSTRAN | Good for linear statics, normal modes and buckling: run as is, unsupported cards commented out |
| Nastran `.bdf` | CalculiX | Good for linear models: mesh, properties, MAT1, SPC, loads and subcases translated |
| PAM-CRASH `.pc` | OpenCourant | Limited: mesh and parts only; materials, thicknesses and contacts are placeholders to fill in |
| Fluent `.msh`, STAR-CCM+ `.ccm` | OpenFOAM | Mesh converted; a runnable starting case is set up around it |

```bash
solverbridge --convert car_crash.k --check             # LS-DYNA -> OpenCourant, with model check
solverbridge --convert bracket.bdf --to calculix       # Nastran -> CalculiX
```

The converted model goes into a folder next to the original
(`<name>_<solver>/`), together with `REPORT.txt`, which lists what was
converted, what was changed and what still needs manual work. The report is
there because a conversion is only as good as the features both solvers
share: a mesh always converts, but materials, contacts and load cases only
where the free solver has the same feature.

## Requirements

- Linux x86-64: Ubuntu 22.04 or newer, RHEL / Rocky / CentOS 8 or newer
- `bash`, `curl`, `git` and an internet connection
- For the window: Python 3 with GTK 3 (PyGObject). Desktop installs already
  have it; otherwise `sudo apt install python3-gi gir1.2-gtk-3.0` (Ubuntu) or
  `sudo dnf install python3-gobject gtk3` (RHEL)
- Disk space, downloads included: about 4 GB for `crash`, 8 to 10 GB for the
  other tracks, about 15 GB for everything (ParaView, FreeCAD and Miniforge
  are the largest)

Everything is installed into `~/solverbridge`, downloads go to
`~/solverbridge/downloads`. Interrupted downloads resume when you start again.

## Project layout

| Path | What it is |
|---|---|
| `setup.sh` | Start here: installs the app, opens the window, or works in the terminal |
| `tracks.conf` | The tools, the learning tracks and their learning steps |
| `scripts/solverbridge_gui.py` | The installer window: runs the two scripts and shows the progress per tool |
| `scripts/download_free_solvers.sh` | Finds the newest release of each chosen tool and downloads it |
| `scripts/install_free_solvers.sh` | Installs each chosen tool, writes the commands to `~/solverbridge/bin` and the alias file |
| `scripts/remove_tools.sh` | Removes single installed tools and updates the command list |
| `scripts/uninstall.sh` | Removes the app, its menu entry and command, and optionally the tools and downloads |
| `scripts/convert_page.py` | The "Convert a model" page of the window |
| `scripts/converter/` | The model converter: `convert_model.py` (command), `detect.py` (format), `decks.py` (deck readers), `report.py`, and one module per conversion |
| `scripts/select_tools.sh` | Shared by the scripts and the window: tracks to tools, default folders, app locations |
| `docs/` | Introduction to the tools and the learning tracks, installation guide (HTML and PDF) |
| `assets/` | Logo and screenshot |

## Where to change things

- **Tracks and learning steps:** `tracks.conf` only. The scripts and the
  window read it, so a new track shows up everywhere.
- **Folders:** the defaults are at the top of `scripts/select_tools.sh`.
  For one run, set `DOWNLOAD_DIR` and `INSTALL_PREFIX`, or use the folder
  fields in the window.
- **Versions:** most are resolved to the newest release at download time.
  The fixed fallbacks (CalculiX, OpenFOAM) and the MYSTRAN repository address
  are at the top of `scripts/download_free_solvers.sh`.
- **A tool's install steps:** each tool has its own section in
  `scripts/install_free_solvers.sh`, marked by a `# ----- <tool>` line. A new
  tool also needs a `tool|...` line in `tracks.conf` and its paths in
  `scripts/remove_tools.sh`.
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
- **PDFs:** rebuild them from the HTML after editing a guide, for example
  `google-chrome --headless --no-pdf-header-footer --print-to-pdf=docs/X.pdf docs/X.html`

## Licence

SolverBridge is released under the MIT licence (see `LICENSE`).

Every tool installed here is free and open source (CalculiX GPL-2.0,
MYSTRAN, OpenCourant AGPL-3.0, OpenFOAM GPL-3.0, FreeCAD LGPL, Gmsh GPL,
ParaView BSD). Each tool keeps its own licence; this project only downloads
and installs them from their official sources.
