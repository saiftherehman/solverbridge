"""Plots for the documents (matplotlib, PNG). Plain white style, one palette."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt          # noqa: E402

COLORS = ("#1f5fa8", "#c62828", "#2e7d32", "#ef6c00", "#6a1b9a", "#00838f")
SIZE = (10, 5.2)                         # inches; 160 dpi gives 1600 x 832 pixels
DPI = 160


def _axes():
    fig, ax = plt.subplots(figsize=SIZE, dpi=DPI)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(True, color="#dddddd", linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def lines(path, series, xlabel, ylabel, log=False):
    """series: {name: [(x, y)]}"""
    fig, ax = _axes()
    for i, (name, points) in enumerate(series.items()):
        if log:
            points = [p for p in points if p[1] > 0]
        if points:
            ax.plot([p[0] for p in points], [p[1] for p in points], color=COLORS[i % len(COLORS)],
                    linewidth=1.6, label=name)
    if log:
        ax.set_yscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if len(series) > 1:
        ax.legend(frameon=False)
    return _save(fig, path)


def bars(path, items, ylabel):
    """items: [(label, value)]"""
    fig, ax = _axes()
    ax.bar([i[0] for i in items], [i[1] for i in items], color=COLORS[0])
    ax.set_ylabel(ylabel)
    ax.grid(axis="x", visible=False)
    if len(items) > 10:
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    return _save(fig, path)


def grouped_bars(path, groups, ylabel):
    """groups: {variant: {category: value}}; bars of the variants side by side per category."""
    categories = []
    for values in groups.values():
        categories += [c for c in values if c not in categories]
    fig, ax = _axes()
    width = 0.8 / len(groups)
    for i, (name, values) in enumerate(groups.items()):
        xs = [j + (i - (len(groups) - 1) / 2) * width for j, c in enumerate(categories) if c in values]
        ax.bar(xs, [values[c] for c in categories if c in values], width, color=COLORS[i % len(COLORS)], label=name)
    ax.set_xticks(range(len(categories)))
    ax.set_xticklabels(categories, rotation=45 if len(categories) > 10 else 0, ha="right" if len(categories) > 10 else "center")
    ax.set_ylabel(ylabel)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False)
    return _save(fig, path)
