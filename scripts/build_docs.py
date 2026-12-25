#!/usr/bin/env python3
"""Builds the HTML guides in docs/ from their sources in docs/src/, and their PDFs.

Pictures are embedded as data addresses, so a page works as a single file (a snap or Flatpak
browser gets only the page it opens, not the folders around it). @VERSION@ becomes the version
from VERSION. The PDF is printed with Chrome or Chromium when one is installed.

  python3 scripts/build_docs.py          (from the project folder)
"""

import base64
import glob
import mimetypes
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SOURCES = os.path.join(ROOT, "docs", "src")
OUT = os.path.join(ROOT, "docs")
BROWSERS = ("google-chrome", "chromium", "chromium-browser")
PDF_TIMEOUT = 120                 # seconds


def version():
    with open(os.path.join(ROOT, "VERSION")) as f:
        return f.read().strip()


def build(source):
    """The finished page for one source file."""
    with open(source) as f:
        text = f.read().replace("@VERSION@", version())

    def embed(match):
        path = os.path.normpath(os.path.join(os.path.dirname(source), match.group(2)))
        kind = mimetypes.guess_type(path)[0]
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return '%s="data:%s;base64,%s"' % (match.group(1), kind, data)

    return re.sub(r'(src)="((?!data:|https?:)[^"]+\.(?:png|jpg|jpeg|svg))"', embed, text)


def print_pdf(page):
    browser = next((shutil.which(b) for b in BROWSERS if shutil.which(b)), None)
    if browser is None:
        print("  no Chrome or Chromium here: PDF not rebuilt")
        return
    pdf = os.path.splitext(page)[0] + ".pdf"
    subprocess.run([browser, "--headless", "--no-pdf-header-footer", "--print-to-pdf=" + pdf, page],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PDF_TIMEOUT, check=True)
    print("  " + os.path.relpath(pdf, ROOT))


def main():
    for source in sorted(glob.glob(os.path.join(SOURCES, "*.html"))):
        page = os.path.join(OUT, os.path.basename(source))
        with open(page, "w") as f:
            f.write(build(source))
        print(os.path.relpath(page, ROOT))
        print_pdf(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
