"""Gather what the documents show, the same for every format.

collect() (one run) and compare() (2 to 4 variants) return a Content: a
title block and a list of sections. Each section has a heading and any of:
text, bullets, a table, a picture. The writers (deck.py, word.py, pdf.py)
only lay out sections, so all documents carry the same facts. Plots, ParaView
pictures and CSV files are written on the way.
"""

import csv
import datetime
import os
import re

import pictures
from extract import extract

try:
    import plots                 # matplotlib; without it the documents are made without plots
except ImportError:
    plots = None

TABLE_ROWS = 12                  # longer tables are cut in the documents (the CSV has all rows)
STATUS = {"finished": "finished normally", "problems": "finished, with warnings",
          "stopped": "stopped before the end", "failed": "failed"}


class Section:
    def __init__(self, heading, text=None, bullets=None, table=None, image=None, caption=None):
        self.heading = heading
        self.text = text
        self.bullets = bullets or []
        self.table = table            # [header row, row, ...]
        self.image = image
        self.caption = caption


class Content:
    def __init__(self, title, subtitle, author):
        self.title = title
        self.subtitle = subtitle
        self.author = author          # {name, email, company, project}, any may be missing
        self.logo = None              # PNG or JPG for the title page and the footers, optional
        self.credit = False           # "Made with SolverBridge" on the title page, only when asked for
        self.sections = []
        self.csv_files = []
        self.notes = []               # what could not be made, shown at the end

    def add(self, *args, **kwargs):
        self.sections.append(Section(*args, **kwargs))


CREDIT_TEXT = "Made with SolverBridge, github.com/saiftherehman/solverbridge"
CREDIT_ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                           "assets", "logo-128.png")


def author_lines(author):
    parts = [author.get("name"), author.get("email"), author.get("company")]
    lines = [" | ".join(p for p in parts if p)] if any(parts) else []
    if author.get("project"):
        lines.append("Project: " + author["project"])
    return lines


def fmt(value):
    if isinstance(value, float):
        return "%.4g" % value
    return str(value)


def no_plots(content, wanted):
    if wanted and plots is None:
        content.notes.append("Plots left out: the matplotlib library is missing. Install the Result documents "
                             "tool (Install tools page) to get them.")


def cut(header, rows):
    """Table for the documents: at most TABLE_ROWS rows, with a note row when cut."""
    shown = [list(header)] + [[fmt(v) for v in r] for r in rows[:TABLE_ROWS]]
    if len(rows) > TABLE_ROWS:
        shown.append(["... %d more rows in the CSV files" % (len(rows) - TABLE_ROWS)] + [""] * (len(header) - 1))
    return shown


def write_csv(content, folder, name, header, rows):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    content.csv_files.append(path)


def model_folder(run):
    return os.path.dirname(run["model"].rstrip(os.sep))


def summary_rows(run):
    imported = run.get("imported")
    rows = [["Model", os.path.basename(run["model"].rstrip(os.sep))], ["Format", run["format"]],
            ["Solver", run["solver"]], ["Result", STATUS.get(run["status"], run["status"])],
            ["Results from" if imported else "Started", run["started"].replace("T", " ")],
            ["Wall time", "%.1f s" % run["elapsed_s"] if run.get("elapsed_s") is not None
             else "not recorded (existing results)"],
            ["Threads", str(run["threads"]) if run.get("threads") else "-"]]
    return rows + [[k, v] for k, v in run["fields"] if k != "Threads"]


# --------------------------------------------------------------------------- one run
def collect(run, out_dir, author, install_dir):
    content = Content("%s: %s results" % (run["name"], run["solver"]),
                      "%s, run on %s" % (run["format"] or run["solver"] + " model", run["started"][:10]), author)
    img_dir = os.path.join(out_dir, "images")
    csv_dir = os.path.join(out_dir, "csv")
    os.makedirs(img_dir, exist_ok=True)
    data = extract(run, install_dir)
    content.notes += data.notes

    content.add("Run summary", text="Folder: %s" % model_folder(run), table=[["Item", "Value"]] + summary_rows(run))
    if data.key:
        content.add("Key results", table=[["Result", "Value"]] + [[k, fmt(v)] for k, v in data.key])
    for table in data.tables:
        content.add(table.heading, text=table.text, table=cut(table.header, table.rows))
    for cid, c in data.curves.items() if plots else ():
        png = plots.lines(os.path.join(img_dir, cid + ".png"), c.series, c.xlabel, c.ylabel, log=c.log)
        content.add(c.title, image=png, caption=c.caption)
    for bid, b in data.bars.items() if plots else ():
        png = plots.bars(os.path.join(img_dir, bid + ".png"), b.items, b.ylabel)
        content.add(b.title, image=png, caption=b.caption)
    no_plots(content, data.curves or data.bars)

    views = [dict(p.spec, out=os.path.join(img_dir, p.slot + ".png")) for p in data.pictures]
    made = pictures.render(views, install_dir, img_dir, content.notes)
    for picture, view in zip(data.pictures, views):
        if view["out"] in made:
            content.add(picture.heading, image=view["out"],
                        caption=picture.caption.format(shape=pictures.shape_text(made[view["out"]])))

    if run["warnings"]:
        content.add("Warnings during the run", bullets=run["warnings"])
    for name, header, rows in data.csv:
        write_csv(content, csv_dir, name, header, rows)
    files = ["Solver results: next to the model in %s" % model_folder(run)]
    if run.get("solver_log"):
        files.append("Full solver output: %s" % run["solver_log"])
    content.add("Files", bullets=files + ["Data behind the plots and tables: %s" % csv_dir])
    return content


# --------------------------------------------------------------------------- 2 to 4 variants
def compare(runs, labels, out_dir, author, install_dir):
    """Comparison documents: the first run is the reference for the changes in percent."""
    names = ", ".join(labels)
    content = Content("Comparison: %s" % names,
                      "%d variants, %s" % (len(runs), " / ".join(sorted({r["solver"] for r in runs}))), author)
    img_dir = os.path.join(out_dir, "images")
    csv_dir = os.path.join(out_dir, "csv")
    os.makedirs(img_dir, exist_ok=True)
    data = [extract(run, install_dir) for run in runs]
    for label, d in zip(labels, data):
        content.notes += ["%s: %s" % (label, n) for n in d.notes]

    table = [["Item"] + labels]
    rows = [summary_rows(r) for r in runs]
    for i, (item, _) in enumerate(rows[0][:7]):
        table.append([item] + [r[i][1] for r in rows])
    content.add("Variants", table=table, bullets=["%s: %s" % (l, r["model"]) for l, r in zip(labels, runs)])

    # key results: one row per value, one column per variant, the change against the first
    keys = []
    for d in data:
        keys += [k for k, _ in d.key if k not in keys]
    values = [dict(d.key) for d in data]
    header = ["Result"] + labels + ["%s vs %s" % (l, labels[0]) for l in labels[1:]]
    key_rows = []
    for k in keys:
        row = [k] + [fmt(v[k]) if k in v else "-" for v in values]
        base = values[0].get(k)
        for v in values[1:]:
            row.append("%+.1f %%" % ((v[k] - base) / abs(base) * 100) if k in v and base else "-")
        key_rows.append(row)
    if key_rows:
        content.add("Key results", table=cut(header, key_rows),
                    text="The last columns show the change of each variant against %s." % labels[0])
        write_csv(content, csv_dir, "key_results.csv", header, key_rows)

    # line plots: one plot per curve name, one line per variant
    no_plots(content, data[0].curves or data[0].bars)
    for cid in [c for c in data[0].curves if all(c in d.curves for d in data)] if plots else ():
        first = data[0].curves[cid]
        for name in [n for n in first.series if all(n in d.curves[cid].series for d in data)]:
            series = {l: d.curves[cid].series[name] for l, d in zip(labels, data)}
            png = plots.lines(os.path.join(img_dir, "%s_%s.png" % (cid, slug(name))), series,
                              first.xlabel, first.ylabel, log=first.log)
            content.add(name if len(first.series) > 1 else first.title, image=png, caption=first.caption)
    for bid in [b for b in data[0].bars if all(b in d.bars for d in data)] if plots else ():
        groups = {l: dict(d.bars[bid].items) for l, d in zip(labels, data)}
        png = plots.grouped_bars(os.path.join(img_dir, bid + ".png"), groups, data[0].bars[bid].ylabel)
        content.add(data[0].bars[bid].title, image=png, caption=data[0].bars[bid].caption)

    compare_pictures(content, data, labels, img_dir, install_dir)

    for label, run in zip(labels, runs):
        if run["warnings"]:
            content.add("Warnings: %s" % label, bullets=run["warnings"])
    content.add("Files", bullets=["Data behind the plots and tables: %s" % csv_dir] +
                ["%s results: %s" % (l, r["results_dir"]) for l, r in zip(labels, runs)])
    return content


def compare_pictures(content, data, labels, img_dir, install_dir):
    """Same view of every variant, same colour range and deformation scale, side by side."""
    slots = [p.slot for p in data[0].pictures if all(p.slot in [q.slot for q in d.pictures] for d in data)]
    if not slots:
        return
    views, plan = [], []
    for slot in slots:
        specs = []
        for i, d in enumerate(data):
            picture = next(p for p in d.pictures if p.slot == slot)
            specs.append(dict(picture.spec, out=os.path.join(img_dir, "%s_%d.png" % (slot, i + 1))))
        plan.append((slot, next(p for p in data[0].pictures if p.slot == slot), specs))
        views += specs
    try:
        ranges = pictures.probe(views, install_dir, img_dir)
    except pictures.NoParaView as err:
        content.notes.append(str(err))
        return
    for slot, picture, specs in plan:
        found = [ranges[s["out"]] for s in specs if s["out"] in ranges]
        if len(found) != len(specs):
            content.notes.append("Picture %s left out: not every variant has the data for it." % slot)
            continue
        low, high = min(f[0] for f in found), max(f[1] for f in found)
        biggest, size = max(f[2] for f in found), min(f[3] for f in found)
        for s in specs:
            s["range"] = [low, high]
            if s.get("warp") and s.get("warp_scale") in ("auto", "fit") and biggest > 0:
                scale = pictures.AUTO_WARP * size / biggest
                s["warp_scale"] = max(scale, 1.0) if s["warp_scale"] == "auto" else scale
    made = pictures.render([s for _, _, specs in plan for s in specs], install_dir, img_dir, content.notes)
    for slot, picture, specs in plan:
        outs = [s["out"] for s in specs]
        if not all(o in made for o in outs):
            continue
        png = pictures.side_by_side(outs, labels, os.path.join(img_dir, slot + ".png"))
        for o in outs:
            os.remove(o)
        caption = picture.caption.format(shape=pictures.shape_text(made[outs[0]]))
        content.add(re.sub(r":\s*[\d.]+ Hz$", "", picture.heading), image=png,
                    caption=caption + " All variants use the same colour scale.")


def slug(text):
    return re.sub(r"\W+", "_", text).strip("_").lower()


def comparison_folder(runs, out=None):
    """Where the comparison documents go, as comparison_<date-time>/ inside:
    the folder the user chose; else the main folder when all variants lie in it or in its
    subfolders; else the folder of the latest variant (the last in the list)."""
    stamp = "comparison_" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    if out:
        return os.path.join(os.path.abspath(out), stamp)
    folders = [os.path.abspath(model_folder(r)) for r in runs]
    common = os.path.commonpath(folders)
    if common not in ("/", os.path.expanduser("~")) and os.path.splitdrive(common)[1] not in ("\\", "/"):
        return os.path.join(common, stamp)
    return os.path.join(folders[-1], stamp)
