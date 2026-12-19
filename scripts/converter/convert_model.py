#!/usr/bin/env python3
"""Convert a model from a commercial solver format to a free solver.

Usage:  convert_model.py <model file> [--to <target>] [--out <folder>] [--check]
        convert_model.py <model file> --targets      (format and possible targets)

The converted model goes into <model folder>/<name>_<target>/ together with
REPORT.txt, which lists what was converted, what was changed and what needs
manual work. --check also runs the target solver's model check where there is
one (OpenCourant starter).
"""

import argparse
import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from detect import FORMATS, detect_format      # noqa: E402
from report import Report                       # noqa: E402

# source format -> [(target id, target name, converter module)], first = default
TARGETS = {
    "lsdyna": [("opencourant", "OpenCourant", "lsdyna_to_opencourant")],
    "abaqus": [("calculix", "CalculiX", "abaqus_to_calculix")],
    "nastran": [("mystran", "MYSTRAN", "nastran_to_mystran"),
                ("calculix", "CalculiX", "nastran_to_calculix")],
    "pamcrash": [("opencourant", "OpenCourant", "pamcrash_to_opencourant")],
    "fluent": [("openfoam", "OpenFOAM", "fluent_to_openfoam")],
    "starccm": [("openfoam", "OpenFOAM", "fluent_to_openfoam")],
    "starcd": [("openfoam", "OpenFOAM", "fluent_to_openfoam")],
}

DEFAULT_INSTALL_DIR = os.path.join(os.path.expanduser("~"), "solverbridge")


def main():
    parser = argparse.ArgumentParser(description="Convert a model to a free solver.")
    parser.add_argument("model")
    parser.add_argument("--to", dest="target", help="target solver (default: the first one for the format)")
    parser.add_argument("--out", help="output folder (default: next to the model)")
    parser.add_argument("--check", action="store_true", help="run the target solver's model check")
    parser.add_argument("--targets", action="store_true", help="only print the format and possible targets")
    args = parser.parse_args()

    path = os.path.abspath(args.model)
    if not os.path.isfile(path):
        sys.exit("File not found: %s" % path)
    fmt = detect_format(path)
    if fmt is None:
        sys.exit("Format not recognised. Supported: %s" % ", ".join(FORMATS.values()))
    choices = TARGETS[fmt]
    if args.targets:
        print("format|%s|%s" % (fmt, FORMATS[fmt]))
        for target_id, target_name, _ in choices:
            print("target|%s|%s" % (target_id, target_name))
        return

    match = [c for c in choices if c[0] == (args.target or choices[0][0])]
    if not match:
        sys.exit("%s cannot be converted to %s. Possible: %s"
                 % (FORMATS[fmt], args.target, ", ".join(c[0] for c in choices)))
    target_id, target_name, module_name = match[0]

    base = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.abspath(args.out or os.path.join(os.path.dirname(path), "%s_%s" % (base, target_id)))
    os.makedirs(out_dir, exist_ok=True)
    install_dir = os.environ.get("INSTALL_PREFIX") or DEFAULT_INSTALL_DIR

    report = Report(path, FORMATS[fmt], target_name)
    print("Converting %s (%s) to %s ..." % (os.path.basename(path), FORMATS[fmt], target_name), flush=True)
    module = importlib.import_module(module_name)
    module.convert(path, out_dir, report, install_dir, check=args.check)
    report.outputs.append(report.save(out_dir))
    print()
    print(report.text())
    if os.environ.get("FS_PROGRESS"):       # for the app window
        print("@@ convert-finished %s %s" % (target_id, os.path.join(out_dir, "REPORT.txt")), flush=True)


if __name__ == "__main__":
    main()
