"""Recognise the solver format of a model file from its content."""

import os
import re

FORMATS = {
    "lsdyna": "LS-DYNA keyword deck",
    "abaqus": "Abaqus input deck",
    "nastran": "Nastran bulk data deck",
    "pamcrash": "PAM-CRASH deck",
    "fluent": "Fluent mesh",
    "starccm": "STAR-CCM+ mesh",
    "starcd": "STAR-CD / PROSTAR mesh (.vrt .cel .bnd)",
}


def detect_format(path):
    """Return a key of FORMATS, or None if the file is not recognised."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ccm":
        return "starccm"
    if ext in (".vrt", ".cel", ".bnd"):
        return "starcd"
    if ext in (".msh", ".cas") and _looks_like_fluent(path):
        return "fluent"
    with open(path, errors="replace") as f:
        head = f.read(200000)
    upper = head.upper()
    lines = [l for l in upper.splitlines() if l.strip()]

    # PAM-CRASH: fixed keyword lines ending in '/' (NODE  /, SHELL /, MATER /)
    if re.search(r"^(INPUTVERSION|ANALYSIS|NODE  /|SHELL /|SOLID /|MATER /|PART  /)", upper, re.M):
        return "pamcrash"
    # LS-DYNA: *KEYWORD, or typical LS-DYNA keywords
    if re.search(r"^\*KEYWORD", upper, re.M) or re.search(
            r"^\*(ELEMENT_SHELL|ELEMENT_SOLID|SECTION_SHELL|MAT_[A-Z0-9_]+|CONTROL_TERMINATION|PART\s*$)", upper, re.M):
        if "$#" in head or re.search(r"^\*(KEYWORD|ELEMENT_|SECTION_|CONTROL_|DATABASE_)", upper, re.M):
            return "lsdyna"
    # Abaqus: *HEADING, *NODE / *ELEMENT, TYPE=, *STEP
    if re.search(r"^\*(HEADING|PART,|ELEMENT,\s*TYPE=|STEP|MATERIAL,\s*NAME=|SOLID SECTION|SHELL SECTION)", upper, re.M):
        return "abaqus"
    # Nastran: SOL / CEND / BEGIN BULK, or GRID cards
    if re.search(r"^(SOL\s|CEND|BEGIN\s+BULK)", upper, re.M) or \
            any(re.match(r"^(GRID|CQUAD4|CTRIA3|CHEXA|CTETRA|CBAR|PSHELL|MAT1)[ ,*]", l) for l in lines[:2000]):
        return "nastran"
    return None


def _looks_like_fluent(path):
    with open(path, "rb") as f:
        head = f.read(4096)
    return head.lstrip().startswith(b"(") or b"(0 " in head or b"(2 " in head or b"(10 " in head
