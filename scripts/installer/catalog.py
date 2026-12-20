"""The tools and learning tracks of tracks.conf, and which tools a choice means.

The same rules as select_tools.sh: arguments are track ids and tool ids, no
argument means every tool, "openradioss" means OpenCourant, and Miniforge is
added when a chosen tool needs conda.
"""

import os
import subprocess

from platforms import LINUX, WINDOWS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
TRACKS_FILE = os.path.join(ROOT, "tracks.conf")
# tools that may need conda: on Linux for CalculiX on older systems, compilers, OpenFOAM and
# libGLU for Gmsh; on Windows only for the document libraries (the rest are ready-made programs)
NEEDS_CONDA = {"reports"} if WINDOWS else {"ccx", "mystran", "openfoam", "reports", "gmsh"}
HELPERS = ["miniforge"]


class UnknownChoice(Exception):
    pass


def read(path=TRACKS_FILE):
    """(tools {id: (name, description)} in file order, tracks [dict id, title, tools, summary, steps])."""
    tools, tracks, by_id = {}, [], {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|")
            if parts[0] == "tool":
                tools[parts[1]] = (parts[2], parts[3])
            elif parts[0] == "track":
                track = {"id": parts[1], "title": parts[2], "tools": parts[3].split(), "summary": parts[4],
                         "steps": []}
                tracks.append(track)
                by_id[track["id"]] = track
            elif parts[0] == "learn" and parts[1] in by_id:
                by_id[parts[1]]["steps"].append(parts[2])
    return tools, tracks


def has_libquadmath():
    """OpenCourant needs libquadmath.so.0; where the system lacks it, conda supplies it."""
    if not LINUX:
        return True
    try:
        out = subprocess.run(["ldconfig", "-p"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    return "libquadmath.so.0" in out


def resolve(choices, path=TRACKS_FILE):
    """Tool ids to handle, in install order (Miniforge first, then tracks.conf order)."""
    tools, tracks = read(path)
    track_tools = {t["id"]: t["tools"] for t in tracks}
    picked = set()
    for choice in choices or ["all"]:
        choice = choice.replace("openradioss", "opencourant")
        if choice in track_tools:
            picked.update(track_tools[choice])
        elif choice in tools or choice in HELPERS:
            picked.add(choice)
        else:
            raise UnknownChoice("Unknown track or tool: %s\n%s" % (choice, list_choices(path)))
    if picked & NEEDS_CONDA or ("opencourant" in picked and not has_libquadmath()):
        picked.add("miniforge")
    return [t for t in HELPERS + list(tools) if t in picked]


def list_choices(path=TRACKS_FILE):
    tools, tracks = read(path)
    lines = ["Tracks:"]
    lines += ["  %-8s %s (%s)" % (t["id"], t["title"], " ".join(t["tools"])) for t in tracks]
    lines.append("Tools:  %s miniforge" % " ".join(tools))
    return "\n".join(lines)
