#!/usr/bin/env python3
"""Make documents of a finished run, or compare 2 to 4 runs.

    make_documents.py <results folder>/run.json [more run.json ...]
        [--label A --label B ...] [--formats pptx,pdf,docx,csv]
        [--template deck.pptx|deck.potx] [--logo logo.png] [--credit] [--name ..] [--email ..] [--company ..]
        [--project ..] [--install-dir ~/solverbridge]

run.json is written by the Run page when a run ends. One run.json: documents
of that run in <results folder>/documents/. Two to four: one set of
comparison documents in comparison_<date-time>/, in the --out folder, else the
folder holding all variants, else the latest variant's folder; the first run
is the reference. Needs the "Result documents" tool (its Python
environment has python-pptx, python-docx, reportlab and matplotlib).
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from collect import collect, compare, comparison_folder   # noqa: E402

FORMATS = ("pptx", "pdf", "docx", "csv")
MAX_VARIANTS = 4
DEFAULT_INSTALL_DIR = os.path.join(os.path.expanduser("~"), "solverbridge")


def usable_logo(path):
    """An existing PNG or JPG that can be read (SVG must be converted first; the app does that)."""
    if not os.path.isfile(path) or not path.lower().endswith((".png", ".jpg", ".jpeg")):
        return False
    try:
        from PIL import Image
        with Image.open(path) as img:
            img.verify()
    except ImportError:
        return True                   # cannot check without Pillow; the writers will say if it fails
    except Exception:                 # Pillow raises many kinds for broken files
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Make documents of a finished run.")
    parser.add_argument("run_json", nargs="+")
    parser.add_argument("--label", action="append", default=[], help="name of each variant, in order")
    parser.add_argument("--formats", default=",".join(FORMATS))
    parser.add_argument("--out", help="folder for comparison documents (default: the variants' main folder, "
                                      "else the latest variant's folder)")
    parser.add_argument("--template", help=".pptx or .potx file for the slide deck")
    parser.add_argument("--logo", help="PNG or JPG logo for the title page and the footers")
    parser.add_argument("--credit", action="store_true", help='"Made with SolverBridge" on the title page')
    for field in ("name", "email", "company", "project"):
        parser.add_argument("--" + field, default="")
    parser.add_argument("--install-dir", default=os.environ.get("INSTALL_PREFIX") or DEFAULT_INSTALL_DIR)
    args = parser.parse_args()

    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    unknown = set(formats) - set(FORMATS)
    if unknown or not formats:
        sys.exit("Unknown format(s): %s. Choose from %s." % (", ".join(sorted(unknown)) or "none", ", ".join(FORMATS)))
    if args.template and not (os.path.isfile(args.template) and args.template.lower().endswith((".pptx", ".potx"))):
        sys.exit("The template must be an existing .pptx or .potx file: %s" % args.template)
    if args.logo and not usable_logo(args.logo):
        sys.exit("The logo must be an existing PNG or JPG image: %s" % args.logo)
    if len(args.run_json) > MAX_VARIANTS:
        sys.exit("Compare at most %d runs." % MAX_VARIANTS)
    if args.label and len(args.label) != len(args.run_json):
        sys.exit("Give one --label per run, or none.")
    runs = []
    for path in args.run_json:
        try:
            with open(path) as f:
                runs.append(json.load(f))
        except (OSError, ValueError, KeyError) as err:
            sys.exit("Cannot read the run summary %s: %s" % (path, err))

    author = {k: getattr(args, k).strip() for k in ("name", "email", "company", "project") if getattr(args, k).strip()}
    if len(runs) == 1:
        run = runs[0]
        out_dir = os.path.join(os.path.dirname(os.path.abspath(args.run_json[0])), "documents")
        os.makedirs(out_dir, exist_ok=True)
        print("Collecting the results of %s (%s) ..." % (run["name"], run["solver"]), flush=True)
        content = collect(run, out_dir, author, args.install_dir)
        base = re.sub(r"[^\w.-]+", "_", run["name"]) + "_results"
    else:
        labels = args.label or ["%s (%s)" % (chr(65 + i), r["name"]) for i, r in enumerate(runs)]
        out_dir = comparison_folder(runs, args.out)
        os.makedirs(out_dir, exist_ok=True)
        print("Comparing %s ..." % ", ".join(labels), flush=True)
        content = compare(runs, labels, out_dir, author, args.install_dir)
        base = "comparison"

    content.logo = os.path.abspath(args.logo) if args.logo else None
    content.credit = args.credit
    made, skipped = [], []
    writers = (("pptx", "deck", "python-pptx and Pillow"), ("pdf", "pdf", "reportlab and Pillow"),
               ("docx", "word", "python-docx"))
    for fmt, module, libs in writers:
        if fmt not in formats:
            continue
        try:
            writer = __import__(module)
        except ImportError as err:
            skipped.append("%s skipped: it needs %s (%s)." % (fmt, libs, err))
            continue
        path = os.path.join(out_dir, base + "." + fmt)
        made.append(writer.write(content, path, args.template) if fmt == "pptx" else writer.write(content, path))
    if "csv" in formats:
        made += content.csv_files
    elif content.csv_files:
        # the CSV files are written while collecting; keep them only when asked for
        for path in content.csv_files:
            os.remove(path)
        try:
            os.rmdir(os.path.join(out_dir, "csv"))
        except OSError:
            pass

    print("Folder: " + out_dir)
    print("Written:")
    for path in made:
        print("  " + os.path.relpath(path, out_dir))
    for note in skipped + content.notes:
        print("Note: " + note)

    if skipped and not made and not ("csv" in formats and content.csv_files):
        sys.exit("No documents made: " + " ".join(skipped))


if __name__ == "__main__":
    main()
