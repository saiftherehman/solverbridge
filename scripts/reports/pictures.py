"""Make ParaView pictures through pvbatch, and put variants side by side."""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "runner"))
from solvers import find_command        # noqa: E402

RENDER_TIMEOUT = 900                     # seconds for all pictures of one document
AUTO_WARP = 0.08                         # keep in step with pv_render.py
LABEL_HEIGHT = 70                        # pixels above each variant in a side-by-side picture


class NoParaView(Exception):
    pass


def pvbatch(install_dir):
    paraview = find_command(("paraview",), install_dir)
    if not paraview:
        raise NoParaView("ParaView is not installed, so the documents have plots and tables but no pictures "
                         "of the model. Install ParaView on the Install tools page.")
    path = os.path.join(os.path.dirname(os.path.realpath(paraview)), "pvbatch")
    if not os.access(path, os.X_OK):
        raise NoParaView("pvbatch was not found next to ParaView, so no pictures were made.")
    return path


def run_views(views, install_dir, workdir):
    """Run pv_render.py on a list of view specs; returns its output lines."""
    spec = os.path.join(workdir, "views.json")
    with open(spec, "w") as f:
        json.dump({"views": views}, f)
    try:
        done = subprocess.run([pvbatch(install_dir), os.path.join(HERE, "pv_render.py"), spec],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                              timeout=RENDER_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise NoParaView("ParaView pictures failed: %s" % err)
    finally:
        os.remove(spec)
    return done.stdout.splitlines()


def render(views, install_dir, workdir, notes):
    """Draw the views (each has "out"); returns {png: warp scale text} for the ones made."""
    try:
        lines = run_views(views, install_dir, workdir) if views else []
    except NoParaView as err:
        notes.append(str(err))
        return {}
    made = {}
    for line in lines:
        parts = line.split(" ", 2)
        if parts[0] == "ok" and len(parts) == 3:
            made[parts[1]] = parts[2]
        elif parts[0] == "skip" and len(parts) == 3:
            notes.append("Picture %s not made: %s" % (os.path.basename(parts[1]), parts[2]))
    return made


def probe(views, install_dir, workdir):
    """{out: (low, high, largest deformation, model size)} without drawing."""
    found = {}
    for line in run_views([dict(v, probe=True) for v in views], install_dir, workdir):
        parts = line.split()
        if parts[0] == "range" and len(parts) == 6:
            found[parts[1]] = tuple(float(p) for p in parts[2:])
    return found


def shape_text(scale):
    if scale in ("-", "1"):
        return "deformed shape, real scale"
    return "deformed shape, scale %s" % scale


def side_by_side(images, labels, out):
    """One picture of 2 to 4 variants: in a row for 2, two by two for 3 and 4."""
    from PIL import Image, ImageDraw, ImageFont
    tiles = [Image.open(p).convert("RGB") for p in images]
    w, h = tiles[0].size
    cols = 2
    rows = (len(tiles) + 1) // 2
    sheet = Image.new("RGB", (cols * w, rows * (h + LABEL_HEIGHT)), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=44)
    except TypeError:                    # Pillow before 10.1 has one fixed size
        font = ImageFont.load_default()
    for i, (tile, label) in enumerate(zip(tiles, labels)):
        x, y = (i % cols) * w, (i // cols) * (h + LABEL_HEIGHT)
        draw.text((x + 24, y + 12), label, fill=(34, 34, 34), font=font)
        sheet.paste(tile.resize((w, h)), (x, y + LABEL_HEIGHT))
        tile.close()
    if len(tiles) > 1:
        draw.line([(w, 0), (w, sheet.height)], fill=(200, 200, 200), width=3)
    sheet.save(out)
    return out
