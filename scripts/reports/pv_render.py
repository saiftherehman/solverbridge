"""Render result pictures with ParaView (run by pvbatch, not by plain Python).

    pvbatch pv_render.py <views.json>

views.json: {"views": [{"files": [...], "reader": "vtk" | "foam", "time": "first" |
"middle" | "last" | <index>, "color": [["POINTS" | "CELLS", <array>], ...],
"warp": <point vector array> | null, "warp_scale": "auto" | "fit" | <number>,
"out": <png>, "label": <colour bar title>, "range": [low, high] (optional),
"probe": true (optional)}]}

The first colour array that exists is used. Prints one line per picture:
"ok <png> <scale>" or "skip <png> <reason>". With "probe" nothing is drawn;
the line is "range <png> <low> <high> <largest deformation> <model size>",
used to give all variants of a comparison the same colour and deformation scale.
"""

import json
import math
import sys

from paraview.simple import (ColorBy, CreateView, Delete, GetColorTransferFunction, GetScalarBar, Hide,
                             LegacyVTKReader, OpenFOAMReader, SaveScreenshot, Show, Slice, WarpByVector)

SIZE = [1600, 900]
AUTO_WARP = 0.08                  # largest displacement drawn as this share of the model size
VIEW_DIRECTION = (0.6, -0.8, 0.55)  # from the camera to the model, for 3D models
MODEL_WIDTH = 0.82                # share of the picture width the model may use


def arrays(source, association):
    info = source.GetPointDataInformation() if association == "POINTS" else source.GetCellDataInformation()
    return {info.GetArray(i).GetName(): info.GetArray(i) for i in range(info.GetNumberOfArrays())}


def pick_time(times, choice):
    if not times:
        return 0.0
    if choice == "first":
        return times[0]
    if choice == "middle":
        return times[len(times) // 2]
    if choice == "last":
        return times[-1]
    return times[min(int(choice), len(times) - 1)]


def fit_camera(view, bounds, flat):
    """Parallel view along a fixed direction, scaled so the model fills the picture
    and stays clear of the colour bar on the right."""
    def unit(v):
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    direction = unit([0, 0, 1] if flat else VIEW_DIRECTION)
    up = [0, 1, 0] if flat else [0, 0, 1]
    up = unit([u - dot(up, direction) * d for u, d in zip(up, direction)])
    right = [up[1] * direction[2] - up[2] * direction[1], up[2] * direction[0] - up[0] * direction[2],
             up[0] * direction[1] - up[1] * direction[0]]
    center = [(bounds[2 * i] + bounds[2 * i + 1]) / 2 for i in range(3)]
    corners = [[x - c for x, c in zip((bx, by, bz), center)]
               for bx in bounds[0:2] for by in bounds[2:4] for bz in bounds[4:6]]
    half_h = max(abs(dot(c, up)) for c in corners)
    half_w = max(abs(dot(c, right)) for c in corners)
    aspect = SIZE[0] / float(SIZE[1])
    scale = max(half_h, half_w / (aspect * MODEL_WIDTH), 1e-9) * 1.06
    shift = scale * aspect * (1 - MODEL_WIDTH)          # move the model left, away from the colour bar
    focal = [c + r * shift for c, r in zip(center, right)]
    distance = 4 * max(half_h, half_w, 1e-9)
    view.CameraParallelProjection = 1
    view.CameraFocalPoint = focal
    view.CameraPosition = [f + d * distance for f, d in zip(focal, direction)]
    view.CameraViewUp = up
    view.CameraParallelScale = scale


def render(view, spec):
    if spec["reader"] == "foam":
        source = OpenFOAMReader(FileName=spec["files"][0])
        source.MeshRegions = ["internalMesh"]
    else:
        source = LegacyVTKReader(FileNames=spec["files"])
    times = list(source.TimestepValues) if hasattr(source.TimestepValues, "__len__") \
        else [source.TimestepValues]
    t = pick_time(times, spec.get("time", "last"))
    view.ViewTime = t
    source.UpdatePipeline(t)
    bounds = source.GetDataInformation().GetBounds()
    size = math.sqrt(sum((bounds[2 * i + 1] - bounds[2 * i]) ** 2 for i in range(3))) or 1.0
    flat = (bounds[5] - bounds[4]) < 0.02 * size              # 2D case or a plane model
    shown, scale = source, None

    warp = spec.get("warp")
    if warp and warp in arrays(source, "POINTS"):
        biggest = arrays(source, "POINTS")[warp].GetRange(-1)[1]
        scale = spec.get("warp_scale", 1.0)
        if scale in ("auto", "fit"):
            # auto: enlarge small deformations only; fit: always the same size (mode shapes)
            scale = AUTO_WARP * size / biggest if biggest > 0 else 1.0
            scale = max(scale, 1.0) if spec["warp_scale"] == "auto" else scale
        shown = WarpByVector(Input=source, Vectors=["POINTS", warp], ScaleFactor=scale)
    elif spec["reader"] == "foam" and not flat:
        shown = Slice(Input=source)                            # 3D flow: a cut through the middle
        shown.SliceType.Normal = [0, 0, 1]
        shown.SliceType.Origin = [(bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2,
                                  (bounds[4] + bounds[5]) / 2]
        flat = True

    color = next(((a, n) for a, n in spec["color"] if n in arrays(source, a)), None)
    if color is None:
        Delete(shown)
        return "skip %s none of the arrays %s" % (spec["out"], [n for _, n in spec["color"]])
    vector = arrays(source, color[0])[color[1]].GetNumberOfComponents() > 1
    if spec.get("probe"):
        # comparison runs: report the colour range and deformation size, draw nothing
        low, high = arrays(source, color[0])[color[1]].GetRange(-1 if vector else 0)
        biggest = arrays(source, "POINTS")[warp].GetRange(-1)[1] if warp in arrays(source, "POINTS") else 0.0
        if shown is not source:
            Delete(shown)
        Delete(source)
        return "range %s %r %r %r %r" % (spec["out"], low, high, biggest, size)

    display = Show(shown, view)
    display.SetRepresentationType("Surface With Edges")
    display.EdgeColor = [0.35, 0.35, 0.35]
    ColorBy(display, (color[0], color[1], "Magnitude") if vector else color)
    lut = GetColorTransferFunction(color[1])
    lut.ApplyPreset("Jet", True)
    if spec.get("range"):                       # the same scale for every variant of a comparison
        lut.AutomaticRescaleRangeMode = "Never"
        lut.RescaleTransferFunction(*spec["range"])
    else:
        display.RescaleTransferFunctionToDataRange(False, True)
    display.SetScalarBarVisibility(view, True)
    bar = GetScalarBar(lut, view)
    bar.Title = spec.get("label") or color[1]
    bar.ComponentTitle = "magnitude" if vector else ""
    bar.TitleColor = bar.LabelColor = [0.1, 0.1, 0.1]
    bar.TitleFontSize, bar.LabelFontSize = 20, 18

    fit_camera(view, shown.GetDataInformation().GetBounds(), flat)
    SaveScreenshot(spec["out"], view, ImageResolution=SIZE)
    Hide(shown, view)
    if shown is not source:
        Delete(shown)
    Delete(source)
    return "ok %s %s" % (spec["out"], "%.4g" % scale if scale else "-")


def main():
    with open(sys.argv[1]) as f:
        views = json.load(f)["views"]
    view = CreateView("RenderView")
    view.ViewSize = SIZE
    if hasattr(view, "UseColorPaletteForBackground"):
        view.UseColorPaletteForBackground = 0
    view.Background = [1, 1, 1]
    view.OrientationAxesVisibility = 1
    for spec in views:
        try:
            print(render(view, spec), flush=True)
        except Exception as err:                # one bad picture must not stop the others
            print("skip %s %s" % (spec["out"], err), flush=True)


if __name__ == "__main__":
    main()
