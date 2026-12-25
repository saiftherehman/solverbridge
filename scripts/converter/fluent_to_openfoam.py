"""Fluent mesh (or STAR-CCM+ .ccm) -> OpenFOAM case.

Only the mesh can be converted directly; it goes through OpenFOAM's own
fluentMeshToFoam (ccmToFoam, star4ToFoam). Around it the converter writes a complete,
runnable starting case for steady incompressible flow (simpleFoam, k-omega
SST), with boundary conditions chosen from the patch names: inlet, outlet,
wall, symmetry. Every assumption (fluid, inlet velocity, units) is listed in
the report so it can be changed before the real run.
"""

import os
import re
import subprocess

FOAM_HEADER = """/*--------------------------------*- C++ -*----------------------------------*\\
  written by SolverBridge (converted from %s)
\\*---------------------------------------------------------------------------*/
FoamFile
{
    version     2.0;
    format      ascii;
    class       %s;
    object      %s;
}
"""

# starting values, all listed in the report as assumptions
NU = "1.5e-05"               # kinematic viscosity of air at 20 C [m2/s]
INLET_SPEED = "1"            # [m/s], normal to the inlet
TURB_INTENSITY = "0.05"
MIXING_LENGTH = "0.01"       # [m]


def _openfoam_command(install_dir):
    from solver_commands import find_command
    return find_command(("openfoam",), install_dir)


def _openfoam(install_dir, args, case):
    return subprocess.run([_openfoam_command(install_dir)] + args, cwd=case, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, timeout=3600)


def _write(case, rel, cls, body, source):
    path = os.path.join(case, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(FOAM_HEADER % (source, cls, os.path.basename(rel)) + body)


def _system_files(case, source):
    _write(case, "system/controlDict", "dictionary", """
application     simpleFoam;
startFrom       latestTime;
startTime       0;
stopAt          endTime;
endTime         1000;
deltaT          1;
writeControl    timeStep;
writeInterval   100;
purgeWrite      2;
writeFormat     ascii;
writePrecision  8;
runTimeModifiable true;
""", source)
    _write(case, "system/fvSchemes", "dictionary", """
ddtSchemes      { default steadyState; }
gradSchemes     { default Gauss linear; }
divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linearUpwind grad(U);
    div(phi,k)      bounded Gauss upwind;
    div(phi,omega)  bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes   { default corrected; }
wallDist        { method meshWave; }
""", source)
    _write(case, "system/fvSolution", "dictionary", """
solvers
{
    p
    {
        solver          GAMG;
        tolerance       1e-06;
        relTol          0.1;
        smoother        GaussSeidel;
    }
    "(U|k|omega)"
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-05;
        relTol          0.1;
    }
}
SIMPLE
{
    nNonOrthogonalCorrectors 0;
    consistent      yes;
    residualControl { p 1e-4; U 1e-5; "(k|omega)" 1e-5; }
}
relaxationFactors
{
    equations { U 0.9; ".*" 0.9; }
}
""", source)
    _write(case, "constant/transportProperties", "dictionary", """
transportModel  Newtonian;
nu              %s;
""" % NU, source)
    _write(case, "constant/turbulenceProperties", "dictionary", """
simulationType  RAS;
RAS
{
    RASModel        kOmegaSST;
    turbulence      on;
    printCoeffs     on;
}
""", source)


STAR_CD = (".vrt", ".cel", ".bnd")
LARGE_MESH_M = 100.0             # a flow domain bigger than this in metres was most likely in mm


def _text(path):
    with open(path, errors="replace") as f:
        return f.read()


def _patches(case):
    """[(name, type)] from constant/polyMesh/boundary."""
    path = os.path.join(case, "constant", "polyMesh", "boundary")
    if not os.path.isfile(path):
        return []
    text = _text(path)
    return re.findall(r"\n\s*([\w.:-]+)\s*\{[^}]*?\btype\s+(\w+);", text)


def _role(name, ptype):
    if ptype in ("empty", "wedge", "symmetry", "symmetryPlane", "cyclic", "cyclicAMI", "processor"):
        return ptype
    low = name.lower()
    if re.search(r"(^|[_\-.])(inlet|inflow|in)([_\-.\d]|$)", low) or "inlet" in low:
        return "inlet"
    if re.search(r"(^|[_\-.])(outlet|outflow|out)([_\-.\d]|$)", low) or "outlet" in low:
        return "outlet"
    if "sym" in low:
        return "symmetry"
    return "wall"


FIELDS = {
    # field: (class, dimensions, internal value, {role: boundary condition text})
    "U": ("volVectorField", "[0 1 -1 0 0 0 0]", "uniform (0 0 0)", {
        "inlet": "type surfaceNormalFixedValue; refValue uniform -%s;" % INLET_SPEED,
        "outlet": "type inletOutlet; inletValue uniform (0 0 0); value uniform (0 0 0);",
        "wall": "type noSlip;"}),
    "p": ("volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0", {
        "inlet": "type zeroGradient;", "outlet": "type fixedValue; value uniform 0;", "wall": "type zeroGradient;"}),
    "k": ("volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0.00375", {
        "inlet": "type turbulentIntensityKineticEnergyInlet; intensity %s; value uniform 0.00375;" % TURB_INTENSITY,
        "outlet": "type inletOutlet; inletValue uniform 0.00375; value uniform 0.00375;",
        "wall": "type kqRWallFunction; value uniform 0.00375;"}),
    "omega": ("volScalarField", "[0 0 -1 0 0 0 0]", "uniform 1", {
        "inlet": "type turbulentMixingLengthFrequencyInlet; mixingLength %s; value uniform 1;" % MIXING_LENGTH,
        "outlet": "type inletOutlet; inletValue uniform 1; value uniform 1;",
        "wall": "type omegaWallFunction; value uniform 1;"}),
    "nut": ("volScalarField", "[0 2 -1 0 0 0 0]", "uniform 0", {
        "inlet": "type calculated; value uniform 0;", "outlet": "type calculated; value uniform 0;",
        "wall": "type nutkWallFunction; value uniform 0;"}),
}


def _read_list(path):
    """Items of an ASCII OpenFOAM list file (points, faces): the lines between the outer brackets."""
    with open(path, errors="replace") as f:
        text = f.read()
    start = re.search(r"^\d+\s*\n\(", text, re.M)
    if not start:
        return []
    body = text[start.end():text.rfind(")")]
    return re.findall(r"\(([^()]*)\)", body)


def _mesh_size(case):
    """Extent of the converted mesh in x, y, z (metres), None if the points cannot be read."""
    try:
        points = [[float(v) for v in p.split()] for p in _read_list(os.path.join(case, "constant", "polyMesh", "points"))]
    except (OSError, ValueError):
        return None
    if not points:
        return None
    return [max(p[a] for p in points) - min(p[a] for p in points) for a in range(3)]


def _flat_patches(case):
    """(axis, [patch names]) when the mesh is one cell thick (a 2D case): every point lies on one of
    two planes, and the named patches cover those planes. OpenFOAM needs them as 'empty'."""
    mesh = os.path.join(case, "constant", "polyMesh")
    try:
        points = [[float(v) for v in p.split()] for p in _read_list(os.path.join(mesh, "points"))]
        faces = [[int(v) for v in f.split()] for f in _read_list(os.path.join(mesh, "faces"))]
        with open(os.path.join(mesh, "boundary")) as f:
            boundary = f.read()
    except (OSError, ValueError):
        return None, []
    if not points or not faces:
        return None, []
    extent = [max(p[a] for p in points) - min(p[a] for p in points) for a in range(3)]
    for axis in sorted(range(3), key=lambda a: extent[a]):      # the thin direction first
        planes = sorted({round(p[axis], 9) for p in points})
        if len(planes) != 2:
            continue
        names = []
        for name, body in re.findall(r"\n\s*([\w.:-]+)\s*\{([^}]*)\}", boundary):
            n = re.search(r"nFaces\s+(\d+);", body)
            s0 = re.search(r"startFace\s+(\d+);", body)
            if not n or not s0:
                continue
            patch = faces[int(s0.group(1)):int(s0.group(1)) + int(n.group(1))]
            # a face on a plane has all its points at the same coordinate
            if patch and all(len({round(points[i][axis], 9) for i in f}) == 1 for f in patch):
                names.append(name)
        if names:
            return "xyz"[axis], names
    return None, []


def _make_empty(case, names):
    path = os.path.join(case, "constant", "polyMesh", "boundary")
    text = _text(path)
    for name in names:
        text = re.sub(r"(\n\s*%s\s*\{[^}]*?\btype\s+)\w+;" % re.escape(name), r"\1empty;", text)
        text = re.sub(r"(\n\s*%s\s*\{[^}]*?)\s*inGroups[^;]*;" % re.escape(name), r"\1", text)
    with open(path, "w") as f:
        f.write(text)


def _make_walls(case, names):
    """Set the mesh patch type to wall for patches treated as walls (wall functions need it)."""
    path = os.path.join(case, "constant", "polyMesh", "boundary")
    text = _text(path)
    for name in names:
        text = re.sub(r"(\n\s*%s\s*\{[^}]*?\btype\s+)patch;" % re.escape(name), r"\1wall;", text)
    with open(path, "w") as f:
        f.write(text)


def _initial_fields(case, patches, source):
    for field, (cls, dims, internal, bcs) in FIELDS.items():
        body = ["", "dimensions      %s;" % dims, "internalField   %s;" % internal, "boundaryField", "{"]
        for name, ptype in patches:
            role = _role(name, ptype)
            bc = bcs.get(role) or "type %s;" % role
            body.append("    %s\n    {\n        %s\n    }" % (name, bc.replace("; ", ";\n        ")))
        body.append("}")
        _write(case, "0/" + field, cls, "\n".join(body) + "\n", source)


def convert(path, out_dir, report, install_dir, check=False):
    source = os.path.basename(path)
    case = out_dir
    if not _openfoam_command(install_dir):
        report.manual("OpenFOAM is not installed (cfd track): the mesh cannot be converted. Install it and run again.")
        return
    _system_files(case, source)

    ext = os.path.splitext(path)[1].lower()
    if ext == ".ccm":
        tools = ["ccmToFoam"]
    elif ext in STAR_CD:
        tools = ["star4ToFoam"]            # reads <name>.vrt/.cel/.bnd, coordinates in mm by default
        missing = [e for e in STAR_CD if not os.path.isfile(os.path.splitext(path)[0] + e)]
        if missing:
            report.manual("A STAR-CD mesh needs all three files next to each other; missing: %s."
                          % ", ".join(os.path.basename(os.path.splitext(path)[0]) + e for e in missing))
            return
    else:
        tools = ["fluentMeshToFoam", "fluent3DMeshToFoam"]
    done = None
    for tool in tools:
        target = os.path.splitext(path)[0] if tool == "star4ToFoam" else path
        proc = _openfoam(install_dir, [tool, target], case)
        with open(os.path.join(case, "log.%s" % tool), "w") as f:
            f.write(proc.stdout)
        if proc.returncode == 0 and os.path.isfile(os.path.join(case, "constant", "polyMesh", "boundary")):
            done = tool
            break
    if not done:
        if ext == ".ccm":
            report.manual("ccmToFoam could not read the STAR-CCM+ file: it needs OpenFOAM built with the libccmio "
                          "library, which Siemens licenses separately and the free OpenFOAM builds leave out. Check "
                          "File > Export in STAR-CCM+ for a format SolverBridge reads (Fluent .msh, STAR-CD "
                          ".vrt/.cel/.bnd) and convert that file instead.")
        else:
            report.manual("The Fluent mesh could not be read (see log.fluentMeshToFoam). Export it as an ASCII .msh "
                          "file from Fluent or the mesher and convert again.")
        return
    report.converted("Mesh converted with OpenFOAM %s (log.%s)." % (done, done))
    if done == "star4ToFoam":
        report.approximated("STAR-CD coordinates were read as millimetres and scaled to metres (star4ToFoam "
                            "default); the mesh size below shows the result.")

    axis, flat = _flat_patches(case)
    if flat:
        _make_empty(case, flat)
        report.converted("The mesh is one cell thick in %s (a 2D case): %s set to empty, as OpenFOAM needs for "
                         "2D flow." % (axis, ", ".join(flat)))
    patches = _patches(case)
    roles = {}
    for name, ptype in patches:
        roles.setdefault(_role(name, ptype), []).append(name)
    report.converted("Boundary patches: " + "; ".join("%s: %s" % (r, ", ".join(n)) for r, n in sorted(roles.items())))
    if "inlet" not in roles or "outlet" not in roles:
        report.manual("No patch was recognised as %s from its name. Rename the patches (inlet, outlet, wall) in "
                      "constant/polyMesh/boundary and in the 0/ files, or set their conditions by hand."
                      % " and ".join(r for r in ("inlet", "outlet") if r not in roles))
    walls = [n for n, t in patches if _role(n, t) == "wall" and "wall" not in n.lower() and t != "wall"]
    if walls:
        report.approximated("Treated as walls because their names say nothing else: %s." % ", ".join(walls))
    _make_walls(case, [n for n, t in patches if _role(n, t) == "wall" and t == "patch"])
    _initial_fields(case, patches, source)

    report.approximated("Starting setup, change it to your case: steady incompressible flow (simpleFoam), "
                        "k-omega SST turbulence, air (nu = %s m2/s), inlet speed %s m/s normal to the inlet, "
                        "outlet at p = 0, 1000 iterations." % (NU, INLET_SPEED))
    size = _mesh_size(case)
    if size:
        hint = ("; that looks like millimetres read as metres, scale it once: openfoam transformPoints -scale 0.001"
                if max(size) > LARGE_MESH_M else ". If that is not the real size, scale it with openfoam "
                "transformPoints -scale <factor>")
        report.approximated("Mesh size %s m (OpenFOAM works in metres)%s." % (" x ".join("%.4g" % v for v in size), hint))
    report.info("Boundary conditions, physics and solver settings of the original Fluent or STAR-CCM+ case are "
                "not part of the mesh file and are not converted.")
    report.info("Files: 0/ (U, p, k, omega, nut), constant/ (mesh, fluid, turbulence), system/ (solver settings).")

    if check:
        proc = _openfoam(install_dir, ["checkMesh"], case)
        with open(os.path.join(case, "log.checkMesh"), "w") as f:
            f.write(proc.stdout)
        failed = re.search(r"Failed (\d+) mesh checks", proc.stdout)
        if "Mesh OK" in proc.stdout:
            report.converted("Mesh check: checkMesh reports Mesh OK.")
        elif failed:
            report.manual("Mesh check: checkMesh failed %s check(s), see log.checkMesh." % failed.group(1))
        else:
            report.manual("Mesh check: checkMesh did not finish, see log.checkMesh.")
    report.outputs.append(case)
    report.run_command = "cd %s && openfoam simpleFoam  (then: of_case && paraview case.foam)" % case
