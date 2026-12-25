"""The shared style keys (dim, run, ok, fail) as CSS classes of the GTK window."""

STYLE_CLASS = {"dim": "dim-label", "run": "state-run", "ok": "state-ok", "fail": "state-fail"}


def set_style(label, style):
    ctx = label.get_style_context()
    for css in STYLE_CLASS.values():
        ctx.remove_class(css)
    ctx.add_class(STYLE_CLASS[style])
