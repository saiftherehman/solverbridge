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
