#!/bin/bash
# ---------------------------------------------------------------------------
# install_free_solvers.sh
# Installs the free FE / CFD tools downloaded by download_free_solvers.sh, one by one,
# creates aliases and writes the alias overview SOLVERBRIDGE_COMMANDS.txt.
#
# Folders (independent of where the script is started from):
#   ~/solverbridge/downloads/   <- downloads from download_free_solvers.sh (DOWNLOAD_DIR to change)
#   ~/solverbridge/             <- installed tools (INSTALL_PREFIX to change)
#
# Usage:   bash install_free_solvers.sh                 (every tool)
#          bash install_free_solvers.sh crash           (one learning track, see tracks.conf)
#          bash install_free_solvers.sh gmsh ccx        (selected tools; tracks and tools can be mixed)
#          bash install_free_solvers.sh --list          (show tracks and tools)
# Other download folder: DOWNLOAD_DIR=/path bash install_free_solvers.sh
# Tools:   opencourant ccx mystran openfoam paraview freecad gmsh reports miniforge
#          (opencourant is the continuation of OpenRadioss; "openradioss" is still accepted)
# The graphical installer solverbridge_gui.py runs this script and the download script.
#
# Install location: $HOME/solverbridge   (change with INSTALL_PREFIX=/path)
# No root rights needed. Works on Ubuntu and RHEL / CentOS.
# Internet is needed for three steps only: CalculiX from conda-forge (when the
# ready-made ccx binary does not run on this system), the MYSTRAN build
# (source submodules + Fortran compiler) and OpenFOAM from conda-forge (when
# there is neither a system install nor an Apptainer image).
# ---------------------------------------------------------------------------

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
source "$HERE/select_tools.sh"
[ "$1" = "--list" ] && { list_choices; exit 0; }
# --aliases-only: install nothing, just rewrite the alias file and command list
# (used by remove_tools.sh)
if [ "$1" = "--aliases-only" ]; then WANT=""; else WANT=$(resolve_tools "$@") || exit 1; fi
want() { [[ " $WANT " == *" $1 "* ]]; }
DL="${DOWNLOAD_DIR:-$DEFAULT_DOWNLOAD_DIR}"
[ -d "$DL" ] || [ -z "$WANT" ] || { echo "Download folder $DL not found - run download_free_solvers.sh first"; exit 1; }
PREFIX="${INSTALL_PREFIX:-$DEFAULT_INSTALL_DIR}"
BIN="$PREFIX/bin"
ALIASES="$PREFIX/solverbridge_aliases.sh"
REPORT_TXT="$PREFIX/SOLVERBRIDGE_COMMANDS.txt"
LOGDIR="$PREFIX/install_logs"
NPROC=$(nproc 2>/dev/null || echo 4)
use_folder install "$PREFIX"
mkdir -p "$BIN" "$LOGDIR"

declare -a SUMMARY
declare -a ALIAS_LINES      # "name|command|usage|description"
# results and aliases are kept per tool in two small registry files, so that
# re-running the script for single tools keeps the entries of the other tools
REG_ALIAS="$PREFIX/.alias_registry"
REG_STAT="$PREFIX/.status_registry"
touch "$REG_ALIAS" "$REG_STAT"
CUR=""
ok()   { SUMMARY+=("$CUR|OK       $1");   echo "  -> OK: $1";      progress inst-ok "$CUR" "$1"; }
fail() { SUMMARY+=("$CUR|FAILED   $1");   echo "  -> FAILED: $1";  progress inst-fail "$CUR" "$1"; }
skip() { SUMMARY+=("$CUR|SKIPPED  $1");   echo "  -> SKIPPED: $1"; progress inst-skip "$CUR" "$1"; }
add_alias() { ALIAS_LINES+=("$CUR|$1|$2|$3|$4"); }   # tool name command usage description
step() { CUR="$1"; echo; echo "=== [$1] $2"; progress inst-start "$1"; }
first() { ls -1 $1 2>/dev/null | sort -V | tail -1; }   # newest file matching a glob
missing_libs() { ldd "$1" 2>&1 | grep -E "not found|version .* not found"; }

echo "Download folder : $DL"
echo "Install folder  : $PREFIX"
echo "Tools           : $WANT"

# ---------------------------------------------------------------- Miniforge
# (installed first: it provides CalculiX and the Fortran compiler if needed)
CONDA="$PREFIX/miniforge3/bin/conda"
# call conda through its own python (works even when the install path is very long)
conda_run() { "$PREFIX/miniforge3/bin/python" -m conda "$@"; }
install_miniforge() {
    step miniforge "Miniforge (conda package manager, conda-forge)"
    if [ -x "$CONDA" ]; then ok "Miniforge (already installed)"; return 0; fi
    local f; f=$(first "$DL/Miniforge3-Linux-x86_64.sh")
    [ -z "$f" ] && { skip "Miniforge (installer not found in $DL)"; return 1; }
    if bash "$f" -b -p "$PREFIX/miniforge3" > "$LOGDIR/miniforge.log" 2>&1; then
        ok "Miniforge -> $PREFIX/miniforge3"
    else
        fail "Miniforge (see $LOGDIR/miniforge.log)"; return 1
    fi
}
want miniforge && install_miniforge
if [ -x "$CONDA" ]; then
    CUR=miniforge
    add_alias conda_on "source $PREFIX/miniforge3/bin/activate" "conda_on" "Activate the conda base environment (then: conda install -c conda-forge <package>)"
fi

# ---------------------------------------------------------------- OpenCourant
# community continuation of OpenRadioss (same solver, same input decks)
if want opencourant; then
    step opencourant "OpenCourant (explicit solver, ex OpenRadioss; reads LS-DYNA .k/.key and Radioss decks)"
    f=$(first "$DL/OpenCourant_linux64.zip")
    if [ -z "$f" ]; then skip "OpenCourant (OpenCourant_linux64.zip not found)"
    elif ! unzip -tq "$f" > /dev/null 2>&1; then fail "OpenCourant (zip is incomplete - download again)"
    else
        OC="$PREFIX/OpenCourant"
        rm -rf "$OC"
        unzip -q "$f" -d "$PREFIX" && chmod +x "$OC"/exec/*
        mkdir -p "$OC/extlib/syslibs"
        # libquadmath is not installed on every system: take it from conda if missing
        if ! ldconfig -p 2>/dev/null | grep -q "libquadmath.so.0"; then
            q=$(ls "$PREFIX"/miniforge3/lib/libquadmath.so.0 2>/dev/null | head -1)
            if [ -z "$q" ] && [ -x "$CONDA" ]; then
                conda_run install -y -q -p "$PREFIX/miniforge3" -c conda-forge libgfortran5 > "$LOGDIR/opencourant_libs.log" 2>&1
                q=$(ls "$PREFIX"/miniforge3/lib/libquadmath.so.0 2>/dev/null | head -1)
            fi
            [ -n "$q" ] && cp -L "$q" "$OC/extlib/syslibs/"
        fi
        cat > "$OC/oc_env.sh" <<EOF
export OPENCOURANT_PATH=$OC
export RAD_CFG_PATH=\$OPENCOURANT_PATH/hm_cfg_files
export RAD_H3D_PATH=\$OPENCOURANT_PATH/extlib/h3d/lib/linux64
export LD_LIBRARY_PATH=\$OPENCOURANT_PATH/extlib/hm_reader/linux64:\$OPENCOURANT_PATH/extlib/h3d/lib/linux64:\$OPENCOURANT_PATH/extlib/syslibs:\$LD_LIBRARY_PATH
export KMP_STACKSIZE=400m
export OMP_STACKSIZE=400m
ulimit -s unlimited 2>/dev/null
EOF
        # wrapper: starter + engine in one command
        cat > "$BIN/opencourant" <<EOF
#!/bin/bash
# opencourant <model.key|model_0000.rad> [threads]  -> runs starter and engine
[ -z "\$1" ] && { echo "usage: opencourant <model.key | model_0000.rad> [threads]"; exit 1; }
source "$OC/oc_env.sh"
NT=\${2:-$NPROC}
export OMP_NUM_THREADS=\$NT
IN="\$1"; BASE="\${IN%.*}"; BASE="\${BASE%_0000}"
"\$OPENCOURANT_PATH/exec/starter_linux64_gf" -i "\$IN" -np 1 -nt \$NT || exit 1
ENG=\$(ls -1 "\${BASE}"_0001.rad 2>/dev/null | head -1)
[ -z "\$ENG" ] && { echo "engine file \${BASE}_0001.rad not found"; exit 1; }
"\$OPENCOURANT_PATH/exec/engine_linux64_gf" -i "\$ENG" -nt \$NT
EOF
        # helper commands: oc_<name> runs exec/<program>_linux64_gf with the environment loaded
        for t in starter:starter engine:engine anim2vtk:anim_to_vtk th2csv:th_to_csv; do
            cat > "$BIN/oc_${t%%:*}" <<EOF
#!/bin/bash
source "$OC/oc_env.sh"
exec "$OC/exec/${t#*:}_linux64_gf" "\$@"
EOF
        done
        chmod +x "$BIN"/opencourant "$BIN"/oc_*
        # old OpenRadioss command names keep working
        rm -f "$BIN"/or_anim_to_vtk "$BIN"/or_th_to_csv
        ln -sf opencourant "$BIN/openradioss"
        for t in starter engine anim2vtk th2csv; do ln -sf "oc_$t" "$BIN/or_$t"; done
        miss=$(source "$OC/oc_env.sh"; missing_libs "$OC/exec/starter_linux64_gf"; missing_libs "$OC/exec/engine_linux64_gf")
        if [ -z "$miss" ]; then
            ok "OpenCourant -> $OC"
        else
            fail "OpenCourant installed, but libraries are missing: $(echo "$miss" | awk '{print $1}' | sort -u | tr '\n' ' ')"
        fi
        add_alias opencourant "$BIN/opencourant" "opencourant <model.key> [threads]" "Run an OpenCourant job: starter + engine (LS-DYNA .key or Radioss _0000.rad). Old name: openradioss"
        add_alias oc_starter  "$BIN/oc_starter" "oc_starter -i <model.key> -np 1 -nt <n>" "Starter only (model check, writes _0000.out)"
        add_alias oc_engine   "$BIN/oc_engine" "oc_engine -i <model_0001.rad> -nt <n>" "Engine only (the time integration)"
        add_alias oc_anim2vtk "$BIN/oc_anim2vtk" "oc_anim2vtk <modelA001> > modelA001.vtk" "Convert an animation file to VTK for ParaView"
        add_alias oc_th2csv   "$BIN/oc_th2csv" "oc_th2csv <modelT01>" "Convert the time history file to CSV"
        add_alias oc_env      "source $OC/oc_env.sh" "oc_env" "Load the OpenCourant environment into the current shell"
    fi
fi

# ---------------------------------------------------------------- CalculiX
if want ccx; then
    step ccx "CalculiX (implicit solver ccx, Abaqus-like input; pre/post cgx)"
    CCX_DIR="$PREFIX/calculix"; mkdir -p "$CCX_DIR/bin" "$CCX_DIR/doc"
    cp "$DL"/ccx_*.pdf "$DL"/cgx_*.pdf "$CCX_DIR/doc/" 2>/dev/null
    CCX_CMD=""
    # 1) ready-made binary from dhondt.de (runs where libgfortran.so.4 exists)
    f=$(first "$DL/ccx_[0-9]*.[0-9]*.tar.bz2")
    if [ -n "$f" ] && tar xjf "$f" -C "$CCX_DIR" 2>/dev/null; then
        exe=$(find "$CCX_DIR/CalculiX" -type f -name 'ccx_[0-9]*' ! -name '*.*.*' 2>/dev/null | head -1)
        [ -z "$exe" ] && exe=$(find "$CCX_DIR/CalculiX" -type f -name 'ccx_*' 2>/dev/null | head -1)
        if [ -n "$exe" ]; then
            chmod +x "$exe"
            if [ -z "$(missing_libs "$exe")" ]; then cp "$exe" "$CCX_DIR/bin/ccx"; CCX_CMD="$CCX_DIR/bin/ccx"; fi
        fi
    fi
    # 2) conda-forge package (works on older and newer Linux alike)
    if [ -z "$CCX_CMD" ] && [ -x "$CONDA" ]; then
        echo "  ready-made ccx does not run here (missing: $(missing_libs "$exe" | awk '{print $1}' | tr '\n' ' ')) -> installing CalculiX from conda-forge"
        if conda_run create -y -q -p "$PREFIX/envs/calculix" -c conda-forge calculix > "$LOGDIR/calculix_conda.log" 2>&1 \
           && [ -x "$PREFIX/envs/calculix/bin/ccx" ]; then
            CCX_CMD="$PREFIX/envs/calculix/bin/ccx"
        fi
    fi
    if [ -n "$CCX_CMD" ]; then
        ln -sf "$CCX_CMD" "$BIN/ccx"
        ok "CalculiX ccx -> $CCX_CMD"
        add_alias ccx "$CCX_CMD" "ccx -i <jobname>   (no .inp extension)" "CalculiX solver: reads jobname.inp (Abaqus-style deck), writes .frd/.dat"
    else
        fail "CalculiX ccx (no working binary; see $LOGDIR/calculix_conda.log). Ubuntu alternative: sudo apt install calculix-ccx"
    fi
    # cgx (pre/post GUI): ready-made binary needs glibc >= 2.34 (Ubuntu 22.04+)
    f=$(first "$DL/cgx_[0-9]*.[0-9]*.bz2")
    if [ -n "$f" ]; then
        bunzip2 -c "$f" > "$CCX_DIR/bin/cgx" && chmod +x "$CCX_DIR/bin/cgx"
        if [ -z "$(missing_libs "$CCX_DIR/bin/cgx")" ]; then
            ln -sf "$CCX_DIR/bin/cgx" "$BIN/cgx"
            ok "CalculiX cgx -> $CCX_DIR/bin/cgx"
            add_alias cgx "$CCX_DIR/bin/cgx" "cgx <job.frd>" "CalculiX pre/post-processor (view .frd results, build .inp models)"
        else
            skip "CalculiX cgx (ready-made binary needs a newer system library, e.g. glibc 2.34 / Ubuntu 22.04+). Use ParaView or FreeCAD for results."
        fi
    fi
    add_alias ccx_manual "ls $CCX_DIR/doc" "ccx_manual" "List the CalculiX manuals (ccx / cgx PDF) in $CCX_DIR/doc"
fi

# ---------------------------------------------------------------- MYSTRAN
if want mystran; then
    step mystran "MYSTRAN (Nastran-compatible linear solver) - build from source"
    SRC="$DL/MYSTRAN"
    if [ ! -d "$SRC" ]; then
        z=$(first "$DL/MYSTRAN-source.zip")
        [ -n "$z" ] && unzip -q "$z" -d "$PREFIX/src" && SRC=$(ls -d "$PREFIX"/src/MYSTRAN-* | head -1)
    fi
    if [ ! -d "$SRC" ]; then skip "MYSTRAN (source folder MYSTRAN not found in $DL)"
    else
        B="$PREFIX/src/MYSTRAN"; rm -rf "$B"; mkdir -p "$PREFIX/src"; cp -r "$SRC" "$B"
        # build tools: system gfortran, otherwise conda-forge compilers
        ENVB=""
        if ! command -v gfortran > /dev/null; then
            if [ -x "$CONDA" ]; then
                echo "  gfortran not found -> creating a conda build environment (compilers, cmake, ninja)"
                conda_run create -y -q -p "$PREFIX/envs/build" -c conda-forge gcc gxx gfortran cmake ninja make git > "$LOGDIR/mystran_env.log" 2>&1 \
                    && ENVB="$PREFIX/envs/build"
            fi
        fi
        (
            set -e
            [ -n "$ENVB" ] && export PATH="$ENVB/bin:$PATH" && export CC=gcc CXX=g++ FC=gfortran
            cd "$B"
            # submodules (SuperLU, METIS, LAPACK ...): GitHub sometimes resets connections -> retry
            if [ -d .git ]; then
                for try in 1 2 3 4 5 6; do
                    if [ $try -le 3 ]; then d="--depth 1"; else d=""; fi
                    git submodule update --init --recursive $d && break
                    echo "submodule download failed (attempt $try), retrying in 15 s"; sleep 15
                    [ $try = 6 ] && exit 1
                done
            fi
            # Ninja only if >= 1.10 (older versions can't build Fortran), else Makefiles
            G="-G Unix Makefiles"
            if command -v ninja > /dev/null; then
                nv=$(ninja --version); [ "$(printf '%s\n1.10\n' "$nv" | sort -V | head -1)" = "1.10" ] && G="-G Ninja"
            fi
            cmake "$G" . -DCMAKE_BUILD_TYPE=Release
            cmake --build . -j "$NPROC"
        ) > "$LOGDIR/mystran_build.log" 2>&1
        exe=$(ls "$B"/Binaries/mystran 2>/dev/null)
        if [ -n "$exe" ]; then
            if [ -n "$ENVB" ]; then       # runtime libs of the conda compilers
                cat > "$BIN/mystran" <<EOF
#!/bin/bash
export LD_LIBRARY_PATH="$ENVB/lib:\$LD_LIBRARY_PATH"
exec "$exe" "\$@"
EOF
                chmod +x "$BIN/mystran"
            else
                ln -sf "$exe" "$BIN/mystran"
            fi
            ok "MYSTRAN -> $exe"
            add_alias mystran "$BIN/mystran" "mystran <model.bdf>" "MYSTRAN solver: Nastran bulk data (SOL 101 static, SOL 103 modal, buckling)"
        else
            fail "MYSTRAN build (see $LOGDIR/mystran_build.log; Ubuntu: sudo apt install gfortran g++ cmake ninja-build libopenblas-dev)"
        fi
    fi
fi

# ---------------------------------------------------------------- OpenFOAM
# Three ways, the first one available wins:
#   1) a system install (sudo apt / dnf, see the guide)    newest version, needs root once
#   2) the Apptainer image from download_free_solvers.sh   newest version, no root
#   3) conda-forge                                         older version, no root
# Each ends in the same wrapper: "openfoam" opens a shell with OpenFOAM loaded,
# "openfoam <command>" runs one command in it.
of_wrapper() {   # $1 = runner command (may be empty)  $2 = what to source to load OpenFOAM
    {
        echo '#!/bin/bash'
        echo '# openfoam                -> shell with OpenFOAM loaded (type exit to leave)'
        echo '# openfoam <cmd> [args]   -> run one OpenFOAM command, e.g.  openfoam blockMesh'
        echo "RUN=($1)"
        echo "RC=\"$2\""
        cat <<'EOF'
INNER='source $0 > /dev/null 2>&1; export PS1="[OpenFOAM] \w\$ "; [ $# -eq 0 ] && exec bash --norc -i; exec "$@"'
exec "${RUN[@]}" bash -c "$INNER" "$RC" "$@"
EOF
    } > "$BIN/openfoam"
    chmod +x "$BIN/openfoam"
}
if want openfoam; then
    step openfoam "OpenFOAM (CFD: incompressible and compressible flow, heat transfer, multiphase)"
    OF_DIR="$PREFIX/openfoam"; mkdir -p "$OF_DIR"
    OF_DONE=""
    sys_rc=$(ls -d /usr/lib/openfoam/openfoam*/etc/bashrc /opt/openfoam*/etc/bashrc 2>/dev/null | sort -V | tail -1)
    sif=$(first "$DL/openfoam-run_*.sif")
    APPT=$(command -v apptainer || command -v singularity)
    if [ -n "$sys_rc" ]; then
        of_wrapper "" "$sys_rc"
        OF_DONE="system install $(dirname "$(dirname "$sys_rc")")"
    elif [ -n "$sif" ] && [ -n "$APPT" ]; then
        ver=$(basename "$sif" .sif); ver=${ver#openfoam-run_}
        cp -f "$sif" "$OF_DIR/" && sif="$OF_DIR/$(basename "$sif")"
        # $HOME and the current folder are visible inside the container by default
        of_wrapper "\"$APPT\" exec \"$sif\"" "/usr/lib/openfoam/openfoam$ver/etc/bashrc"
        OF_DONE="OpenFOAM v$ver container $sif"
    elif [ -x "$CONDA" ]; then
        echo "  no system install and no Apptainer image -> installing OpenFOAM from conda-forge (older release)"
        env="$PREFIX/envs/openfoam"
        if [ -x "$env/bin/blockMesh" ] || conda_run create -y -q -p "$env" -c conda-forge openfoam > "$LOGDIR/openfoam_conda.log" 2>&1; then
            if [ -x "$env/bin/blockMesh" ]; then
                # the conda package does not set FOAM_TUTORIALS, so add it here
                printf 'source "%s" "%s"\nexport FOAM_TUTORIALS="%s/tutorials"\n' \
                    "$PREFIX/miniforge3/bin/activate" "$env" "$env" > "$OF_DIR/of_env.sh"
                of_wrapper "" "$OF_DIR/of_env.sh"
                ver=$(ls "$env"/conda-meta/openfoam-[0-9]*.json 2>/dev/null | head -1 | grep -oE 'openfoam-[0-9]+' | cut -d- -f2)
                OF_DONE="OpenFOAM v$ver (conda-forge) $env"
            fi
        fi
    fi
    if [ -n "$OF_DONE" ]; then
        ok "OpenFOAM -> $OF_DONE"
        add_alias openfoam "$BIN/openfoam" "openfoam   or   openfoam <command> [args]" "Shell with OpenFOAM loaded, or run one command (blockMesh, simpleFoam, checkMesh ...) in the case folder"
        add_alias of_case "touch case.foam" "of_case   (inside a case folder)" "Create the empty case.foam file that ParaView opens to show OpenFOAM results"
    else
        fail "OpenFOAM (no system install, no Apptainer image, conda-forge failed: see $LOGDIR/openfoam_conda.log). See the guide for sudo apt / dnf install."
    fi
fi

# ---------------------------------------------------------------- ParaView
if want paraview; then
    step paraview "ParaView (post-processing)"
    f=$(first "$DL/ParaView-*-Linux-*x86_64.tar.gz")
    if [ -z "$f" ]; then skip "ParaView (tar.gz not found)"
    elif ! gzip -t "$f" 2>/dev/null; then fail "ParaView (archive incomplete - download again)"
    else
        d="$PREFIX/$(basename "$f" .tar.gz)"
        rm -rf "$d"; tar xzf "$f" -C "$PREFIX"
        if [ -x "$d/bin/paraview" ]; then
            ln -sfn "$d" "$PREFIX/paraview"
            ln -sf "$d/bin/paraview" "$BIN/paraview"; ln -sf "$d/bin/pvpython" "$BIN/pvpython"
            ok "ParaView -> $d"
            add_alias paraview "$PREFIX/paraview/bin/paraview" "paraview [file.vtk]" "ParaView GUI (.vtk from oc_anim2vtk, OpenFOAM case.foam, CalculiX results via ccx2paraview)"
            add_alias pvpython "$PREFIX/paraview/bin/pvpython" "pvpython [script.py]" "ParaView Python shell for scripted post-processing"
        else
            fail "ParaView (bin/paraview not found after extraction)"
        fi
    fi
fi

# ---------------------------------------------------------------- FreeCAD
if want freecad; then
    step freecad "FreeCAD (CAD + FEM workbench with CalculiX and Gmsh)"
    f=$(first "$DL/FreeCAD_*-Linux-x86_64*.AppImage")
    if [ -z "$f" ]; then skip "FreeCAD (AppImage not found)"
    else
        good=1
        if [ -f "$f-SHA256.txt" ] && command -v sha256sum > /dev/null; then
            [ "$(grep -oE '[0-9a-f]{64}' "$f-SHA256.txt" | head -1)" = "$(sha256sum "$f" | cut -d' ' -f1)" ] || good=0
        fi
        if [ $good = 0 ]; then fail "FreeCAD (checksum mismatch - download again)"
        else
            # extract the AppImage -> runs without FUSE on every system
            d="$PREFIX/freecad"; rm -rf "$d"; mkdir -p "$d"
            (cd "$d" && chmod +x "$f" && "$f" --appimage-extract > "$LOGDIR/freecad_extract.log" 2>&1)
            if [ -x "$d/squashfs-root/AppRun" ]; then
                ln -sf "$d/squashfs-root/AppRun" "$BIN/freecad"
                ok "FreeCAD -> $d/squashfs-root"
                add_alias freecad "$d/squashfs-root/AppRun" "freecad [file.FCStd]" "FreeCAD GUI (FEM workbench: CalculiX solver + Gmsh mesher built in)"
                if [ -x "$d/squashfs-root/usr/bin/freecadcmd" ]; then
                    add_alias freecadcmd "$d/squashfs-root/usr/bin/freecadcmd" "freecadcmd [script.py]" "FreeCAD command line / Python without GUI"
                fi
                fc_ccx=$(ls "$d"/squashfs-root/usr/bin/ccx 2>/dev/null)
                [ -n "$fc_ccx" ] && add_alias ccx_freecad "$fc_ccx" "ccx_freecad -i <jobname>" "CalculiX that ships inside FreeCAD (alternative ccx)"
            else
                fail "FreeCAD (AppImage extraction failed, see $LOGDIR/freecad_extract.log)"
            fi
        fi
    fi
fi

# ---------------------------------------------------------------- Gmsh
# Gmsh: the gmsh.info build, or the PyPI wheel when gmsh.info was down (the
# wheel holds libgmsh, gmsh.py and its own start script, run with python3). Where the
# system lacks libGLU (minimal desktops), libGLU.so.1 is taken from conda-forge
# into gmsh/syslibs and bin/gmsh becomes a wrapper that loads it.
gmsh_from_tgz() {   # $1 archive -> prints the Gmsh folder
    local top; top=$(tar tzf "$1" | head -1 | cut -d/ -f1)
    # an empty or "." top folder would make the rm below delete the whole install folder
    if [ -z "$top" ] || [ "$top" = . ] || [ "$top" = .. ]; then return 1; fi
    rm -rf "${PREFIX:?}/$top"; tar xzf "$1" -C "$PREFIX" && echo "$PREFIX/$top"
}
gmsh_from_wheel() {   # $1 wheel -> prints the Gmsh folder
    local ver dest tmp
    ver=$(basename "$1" | cut -d- -f2)
    dest="$PREFIX/gmsh-$ver-pypi"; tmp="$PREFIX/.gmsh-wheel"
    rm -rf "${dest:?}" "${tmp:?}"; mkdir -p "$dest/lib" "$dest/bin"
    python3 -m zipfile -e "$1" "$tmp" || { rm -rf "$tmp"; return 1; }
    # Gmsh's own files only: the module, the library and the wheel's start script
    cp "$tmp/gmsh.py" "$dest/" && cp "$tmp"/gmsh-*.data/data/lib/libgmsh.so* "$dest/lib/" \
        && cp "$tmp"/gmsh-*.data/scripts/gmsh "$dest/bin/gmsh-start" || { rm -rf "$tmp"; return 1; }
    rm -rf "$tmp"
    # the start script says "python", which many systems only have as python3
    printf '#!/bin/bash\nexport PYTHONPATH="%s${PYTHONPATH:+:$PYTHONPATH}"\nexec python3 "%s/bin/gmsh-start" "$@"\n' \
        "$dest" "$dest" > "$dest/bin/gmsh"
    chmod +x "$dest/bin/gmsh"
    echo "$dest"
}
if want gmsh; then
    step gmsh "Gmsh (mesher)"
    tgz=$(first "$DL/gmsh-*Linux64*.tgz")
    whl=$(first "$DL/gmsh-*manylinux*x86_64.whl")
    dir=""
    if [ -n "$tgz" ] && gzip -t "$tgz" 2>/dev/null; then dir=$(gmsh_from_tgz "$tgz"); lib="$dir/bin/gmsh"
    elif [ -n "$whl" ]; then dir=$(gmsh_from_wheel "$whl"); lib=$(ls "$dir"/lib/libgmsh.so* 2>/dev/null | head -1)
    fi
    if [ -z "$dir" ] || [ ! -x "$dir/bin/gmsh" ]; then
        fail "Gmsh (no complete download in $DL, or an unexpected archive layout)"
    else
        ln -sfn "$dir" "$PREFIX/gmsh"
        for old in "$PREFIX"/gmsh-*-Linux64 "$PREFIX"/gmsh-*-pypi; do     # earlier versions or the other source
            [ -d "$old" ] && [ "$old" != "$dir" ] && rm -rf "$old"
        done
        if missing_libs "$lib" | grep -q libGLU && [ -x "$CONDA" ]; then
            echo "  libGLU is missing here -> taking it from conda-forge"
            glu="$PREFIX/envs/glu-download"
            mkdir -p "$dir/syslibs"
            conda_run create -y -q -p "$glu" -c conda-forge --override-channels libglu > "$LOGDIR/gmsh_libglu.log" 2>&1 \
                && cp -L "$glu/lib/libGLU.so.1" "$dir/syslibs/"
            rm -rf "$glu"
        fi
        rm -f "$BIN/gmsh"
        if [ -f "$dir/syslibs/libGLU.so.1" ]; then
            printf '#!/bin/bash\nexport LD_LIBRARY_PATH="%s:$LD_LIBRARY_PATH"\nexec "%s" "$@"\n' \
                "$PREFIX/gmsh/syslibs" "$PREFIX/gmsh/bin/gmsh" > "$BIN/gmsh"
            chmod +x "$BIN/gmsh"
        else
            ln -sf "$PREFIX/gmsh/bin/gmsh" "$BIN/gmsh"
        fi
        if "$BIN/gmsh" -version > /dev/null 2>&1; then
            ok "Gmsh $("$BIN/gmsh" -version 2>&1 | tail -1) -> $dir"
            add_alias gmsh "$BIN/gmsh" "gmsh [part.step]" "Gmsh mesher: STEP/IGES geometry -> tet/hex mesh (.msh, .inp, .unv, .bdf)"
        else
            fail "Gmsh installed but does not start (missing: $(missing_libs "$lib" | awk '{print $1}' | tr '\n' ' '); Ubuntu: sudo apt install libglu1-mesa, RHEL: sudo dnf install mesa-libGLU)"
        fi
    fi
fi

# ---------------------------------------------------------------- Result documents
# Python libraries for the documents the Run page makes (slide deck, PDF, Word,
# plots). Pinned versions; the list is in scripts/reports/environment.txt.
if want reports; then
    step reports "Result documents (python-pptx, python-docx, reportlab, matplotlib)"
    env="$PREFIX/envs/reports"
    if [ ! -x "$CONDA" ]; then
        skip "Result documents (Miniforge is needed and not installed)"
    elif conda_run create -y -q -p "$env" -c conda-forge --override-channels \
            --file "$HERE/reports/environment.txt" > "$LOGDIR/reports_conda.log" 2>&1 \
         && "$env/bin/python" -c "import pptx, docx, reportlab, matplotlib" 2>> "$LOGDIR/reports_conda.log"; then
        ok "Result documents -> $env"
    else
        fail "Result documents (see $LOGDIR/reports_conda.log)"
    fi
fi

# ---------------------------------------------------------------- aliases
CUR=help
add_alias sb_help "cat $REPORT_TXT" "sb_help" "Show this alias overview"
# merge into the registries: drop old entries of the tools handled in this run
ran=$(printf '%s\n' "${SUMMARY[@]}" "${ALIAS_LINES[@]}" | cut -d'|' -f1 | sort -u)
merge() {   # $1 registry file, rest = new lines
    local reg="$1"; shift
    local pat; pat="^($(echo $ran | tr ' ' '|'))[|]"
    { grep -v -E "$pat" "$reg" 2>/dev/null; printf '%s\n' "$@"; } | grep -v '^$' > "$reg.new"
    mv "$reg.new" "$reg"
}
merge "$REG_ALIAS" "${ALIAS_LINES[@]}"
merge "$REG_STAT" "${SUMMARY[@]}"
ORDER="miniforge opencourant ccx mystran openfoam paraview freecad gmsh reports help"
sorted() { for t in $ORDER; do grep "^$t|" "$1"; done; }
mapfile -t ALIAS_LINES < <(sorted "$REG_ALIAS")
mapfile -t SUMMARY < <(sorted "$REG_STAT" | cut -d'|' -f2-)
{
    echo "# Aliases for the free FE / CFD tools - written by install_free_solvers.sh"
    echo "export PATH=\"$BIN:\$PATH\""
    for l in "${ALIAS_LINES[@]}"; do
        IFS='|' read -r t n c u d <<< "$l"
        echo "alias $n='$c'"
    done
} > "$ALIASES"

if [ -z "$NO_BASHRC" ]; then
    LINE="[ -f \"$ALIASES\" ] && source \"$ALIASES\"    # SolverBridge tools"
    grep -qF "$ALIASES" "$HOME/.bashrc" 2>/dev/null || echo "$LINE" >> "$HOME/.bashrc"
fi

# ---------------------------------------------------------------- report txt
{
    echo "FREE FE / CFD TOOLS - ALIASES"
    echo "============================="
    echo "Installed : $(date '+%Y-%m-%d %H:%M')  on  $(hostname)  ($(. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME"))"
    echo "Location  : $PREFIX"
    echo "Alias file: $ALIASES  (loaded automatically by ~/.bashrc in every new terminal)"
    echo "Activate now in an open terminal:  source $ALIASES"
    echo
    for l in "${ALIAS_LINES[@]}"; do
        IFS='|' read -r t n c u d <<< "$l"
        echo "$n"
        echo "    what : $d"
        echo "    usage: $u"
        echo "    runs : $c"
        echo
    done
    echo
    echo "INSTALLATION RESULT"
    echo "-------------------"
    for s in "${SUMMARY[@]}"; do echo "$s"; done
    echo
    echo "Examples"
    echo "  opencourant drop_test.key 8              # explicit run (LS-DYNA deck)"
    echo "  ccx -i bracket                           # implicit run of bracket.inp (Abaqus deck)"
    echo "  mystran plate.bdf                        # linear static / modal (Nastran deck)"
    echo "  oc_anim2vtk modelA051 > modelA051.vtk && paraview modelA051.vtk"
    echo "  openfoam blockMesh && openfoam simpleFoam   # CFD run inside an OpenFOAM case folder"
    echo "  of_case && paraview case.foam            # view the OpenFOAM results"
    echo "  freecad                                  # FEM workbench for small parts"
    echo "  gmsh part.step                           # mesh a STEP file"
} > "$REPORT_TXT"

echo
echo "===================================================================="
for s in "${SUMMARY[@]}"; do echo "$s"; done
echo "===================================================================="
echo "Alias overview : $REPORT_TXT  (or type sb_help)"
echo "Open a new terminal, or run:  source $ALIASES"
progress inst-finished all "$REPORT_TXT"
