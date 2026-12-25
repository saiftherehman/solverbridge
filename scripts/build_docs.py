#!/usr/bin/env python3
"""Builds the HTML guides in docs/ from their sources in docs/src/, and their PDFs.

Pictures are embedded as data addresses, so a page works as a single file (a snap or Flatpak
browser gets only the page it opens, not the folders around it). For the same reason a page that
links to another guide carries that guide inside it and opens it from there (PAGE_SCRIPT); the
plain link stays for browsers without scripts. Every page gets the theme control from
docs/src/parts/theme_switch.html (light, dark or the browser's setting; the window opens a copy
with its own theme set as window.SB_THEME). @VERSION@ becomes the version from VERSION. The PDF is printed with Chrome or
Chromium when one is installed.

  python3 scripts/build_docs.py          (from the project folder)
"""

import base64
import glob
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SOURCES = os.path.join(ROOT, "docs", "src")
OUT = os.path.join(ROOT, "docs")
THEME_SWITCH = os.path.join(SOURCES, "parts", "theme_switch.html")
ICONS = os.path.join(ROOT, "assets", "icons")
BROWSERS = ("google-chrome", "chromium", "chromium-browser")
PDF_TIMEOUT = 120                 # seconds
PAGE_SCRIPT = """<script type="application/json" id="embedded-pages">%s</script>
<script>
  (function () {
    var pages = JSON.parse(document.getElementById("embedded-pages").textContent);
    document.querySelectorAll("a[data-page]").forEach(function (link) {
      link.addEventListener("click", function (event) {
        var data = pages[link.getAttribute("data-page")];
        if (!data) { return; }
        event.preventDefault();
        var bytes = Uint8Array.from(atob(data), function (c) { return c.charCodeAt(0); });
        // hand the current theme on: the opened page has no address of its own to read it from
        var html = new TextDecoder().decode(bytes).replace("<head>",
            "<head><script>window.SB_THEME = " + JSON.stringify(window.SB_THEME || "system") + ";<\\/script>");
        window.location.href = URL.createObjectURL(new Blob([html], {type: "text/html"}));
      });
    });
  })();
</script>
"""


def version():
    with open(os.path.join(ROOT, "VERSION")) as f:
        return f.read().strip()


def icon(name):
    """A Lucide icon as inline SVG (it draws in the text colour through currentColor)."""
    with open(os.path.join(ICONS, name + ".svg")) as f:
        svg = re.sub(r"<!--.*?-->", "", f.read(), flags=re.S)
    return re.sub(r"\s+", " ", svg).replace("> <", "><").strip()


def theme_switch():
    with open(THEME_SWITCH) as f:
        return re.sub(r"@ICON:([a-z-]+)@", lambda m: icon(m.group(1)), f.read())


def build(source):
    """The finished page for one source file."""
    with open(source) as f:
        text = f.read().replace("@VERSION@", version())
    text = text.replace("<body>", "<body>\n" + theme_switch(), 1)

    def embed(match):
        path = os.path.normpath(os.path.join(os.path.dirname(source), match.group(2)))
        kind = mimetypes.guess_type(path)[0]
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return '%s="data:%s;base64,%s"' % (match.group(1), kind, data)

    return re.sub(r'(src)="((?!data:|https?:)[^"]+\.(?:png|jpg|jpeg|svg))"', embed, text)


def link_pages(text, pages):
    """Carry the guides this page links to inside it. pages: {file name: finished page}."""
    linked = {}

    def mark(match):
        name = match.group(1)
        if name not in pages:
            return match.group(0)
        linked[name] = base64.b64encode(pages[name].encode()).decode()
        return 'href="%s" data-page="%s"' % (name, name)

    text = re.sub(r'href="([A-Za-z0-9_]+\.html)"', mark, text)
    if not linked:
        return text
    return text.replace("</body>", PAGE_SCRIPT % json.dumps(linked, sort_keys=True) + "</body>", 1)


def render_all():
    """{file name: finished page} for every source in docs/src."""
    built = {os.path.basename(s): build(s) for s in sorted(glob.glob(os.path.join(SOURCES, "*.html")))}
    return {name: link_pages(text, {n: t for n, t in built.items() if n != name}) for name, text in built.items()}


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
    for name, text in render_all().items():
        page = os.path.join(OUT, name)
        with open(page, "w") as f:
            f.write(text)
        print(os.path.relpath(page, ROOT))
        print_pdf(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
