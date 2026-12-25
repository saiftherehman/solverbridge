"""Choices for the result documents: formats, author fields and the remembered settings.

No window toolkit here. Drawing an SVG logo to PNG needs one, so the window passes its own drawing
function to logo_for_documents().
"""

import json
import os

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "solverbridge")
DOCUMENT_SETTINGS = os.path.join(CONFIG_DIR, "documents.json")
DOC_FORMATS = (("pptx", "Slide deck (.pptx)"), ("pdf", "PDF report"),
               ("docx", "Word report (.docx)"), ("csv", "Data files (CSV)"))
AUTHOR_FIELDS = (("name", "Name"), ("email", "Email"), ("company", "Company or school"),
                 ("project", "Project"))
MAX_VARIANTS = 4                  # runs in one comparison
LOGO_HEIGHT_PX = 400              # an SVG logo is drawn at this height for the documents


def logo_for_documents(path, draw_svg):
    """A PNG or JPG the document libraries can place. An SVG is drawn to PNG first with
    draw_svg(svg, height_px, png), which returns False when it cannot. None without a logo or when
    it cannot be read."""
    if not path or not os.path.isfile(path):
        return None
    if not path.lower().endswith(".svg"):
        return path
    os.makedirs(CONFIG_DIR, exist_ok=True)
    out = os.path.join(CONFIG_DIR, "logo-from-svg.png")
    return out if draw_svg(path, LOGO_HEIGHT_PX, out) else None


def load_document_settings():
    try:
        with open(DOCUMENT_SETTINGS) as f:
            settings = json.load(f)
        return settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        return {}


def save_document_settings(settings):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    path = DOCUMENT_SETTINGS + ".new"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(settings, f, indent=1)
    os.replace(path, DOCUMENT_SETTINGS)


FORMAT_NAMES = {"pptx": "slide deck", "pdf": "PDF report", "docx": "Word report", "csv": "CSV data"}
DOCUMENTS_TIMEOUT = 1800          # seconds for make_documents.py


def missing_libraries(libs, formats):
    """None when this computer can make all chosen formats with plots, else (formats possible now,
    the question's text). libs: doc_libs.best_python()."""
    missing = sorted({name for f in formats for name in libs.missing_for(f)} | (set() if libs.plots else {"matplotlib"}))
    if not missing:
        return None
    possible = [f for f in formats if not libs.missing_for(f)]
    text = "Missing: %s." % ", ".join(missing)
    if possible:
        text += " With what is here SolverBridge can make: %s%s." % (
            ", ".join(FORMAT_NAMES[f] for f in possible), "" if libs.plots else " (without plots)")
    text += (" The Result documents tool brings everything (about 550 MB, installed once); the documents "
             "are then made automatically.")
    return possible, text


def documents_command(python, script, variants, options, install_dir, logo):
    """The make_documents.py command. variants: [(run.json, label)]; options from the documents dialog."""
    argv = [python, script] + [path for path, _ in variants]
    for _path, label in variants if len(variants) > 1 else ():
        argv += ["--label", label]
    argv += ["--formats", ",".join(options["formats"]), "--install-dir", install_dir]
    if options.get("out") and len(variants) > 1:
        argv += ["--out", options["out"]]
    if options.get("template"):
        argv += ["--template", options["template"]]
    if logo:
        argv += ["--logo", logo]
    if options.get("credit"):
        argv.append("--credit")
    for key, _label in AUTHOR_FIELDS:
        if options.get("author", {}).get(key):
            argv += ["--" + key, options["author"][key]]
    return argv


def documents_folder(output):
    """Where make_documents.py wrote the documents (its "Folder: ..." line), else None."""
    return next((line[len("Folder: "):] for line in output.splitlines() if line.startswith("Folder: ")), None)
