"""What the Convert page shows and how it reads convert_model.py's output. No window toolkit here,
so the GTK and Qt windows share it."""

import os

SUPPORTED = [
    ("LS-DYNA (.k, .key, .dyn)", "OpenCourant", "Good: read directly, keywords checked against OpenCourant"),
    ("Abaqus (.inp)", "CalculiX", "Good: Part/Assembly flattened, element and output types mapped"),
    ("Nastran (.bdf, .nas, .dat)", "MYSTRAN or CalculiX", "Good for linear statics, modes, buckling"),
    ("PAM-CRASH (.pc)", "OpenCourant", "Mesh and parts only; materials and contacts by hand"),
    ("Fluent (.msh) / STAR-CCM+ (.ccm)", "OpenFOAM", "Mesh, plus a ready starting case to adjust"),
]


def supported_text():
    """The table shown before a model is chosen."""
    lines = ["Supported conversions", "", "%-34s %-22s %s" % ("From", "To", "How far it gets")]
    lines += ["%-34s %-22s %s" % row for row in SUPPORTED]
    lines += ["", "The tools a conversion needs must be installed (Install tools page): OpenCourant for LS-DYNA "
                  "and PAM-CRASH, CalculiX or MYSTRAN for Abaqus and Nastran, OpenFOAM for Fluent."]
    return "\n".join(lines)


def read_targets(output):
    """The output of `convert_model.py <model> --targets`: (format name, [(target id, target name)])."""
    format_name, targets = "", []
    for line in output.splitlines():
        kind, key, name = line.split("|", 2)
        if kind == "format":
            format_name = name
        else:
            targets.append((key, name))
    return format_name, targets


def finished_folder(line):
    """The folder of the converted model from an "@@ convert-finished <target> <report>" line, else None."""
    if not line.startswith("@@ convert-finished "):
        return None
    parts = line.rstrip("\n").split(" ", 3)
    return os.path.dirname(parts[3].strip()) if len(parts) > 3 else None
