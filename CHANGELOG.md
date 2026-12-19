# Changelog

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
