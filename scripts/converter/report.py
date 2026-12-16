"""Conversion report: what was converted, approximated, or needs manual work.

Every converter fills one Report. It is printed in the terminal, shown in the
app and saved as REPORT.txt next to the converted model, so the user always
knows how far the converted model can be trusted.
"""

import os

SECTIONS = (
    ("converted", "Converted"),
    ("approximated", "Converted with changes (check these)"),
    ("manual", "Needs manual work"),
    ("info", "Notes"),
)


class Report:

    def __init__(self, source, source_format, target):
        self.source = source
        self.source_format = source_format
        self.target = target
        self.items = {key: [] for key, _ in SECTIONS}
        self.outputs = []            # files written by the converter
        self.run_command = None      # how to run the converted model

    def converted(self, text):
        self.items["converted"].append(text)

    def approximated(self, text):
        self.items["approximated"].append(text)

    def manual(self, text):
        self.items["manual"].append(text)

    def info(self, text):
        self.items["info"].append(text)

    def verdict(self):
        if self.items["manual"]:
            return "Partly converted: some parts need manual work before the results can be trusted."
        if self.items["approximated"]:
            return "Converted with changes: check the listed items, then run."
        return "Converted: ready to run."

    def rel(self, path):
        """Paths are shown relative to the model's folder, which keeps the report short."""
        return os.path.relpath(path, os.path.dirname(self.source))

    def text(self):
        lines = [
            "MODEL CONVERSION REPORT",
            "=======================",
            "Folder : %s" % os.path.dirname(self.source),
            "Source : %s (%s)" % (os.path.basename(self.source), self.source_format),
            "Target : %s" % self.target,
            "Result : %s" % self.verdict(),
            "",
        ]
        for key, title in SECTIONS:
            if self.items[key]:
                lines.append("%s (%d)" % (title, len(self.items[key])))
                lines.append("-" * len(lines[-1]))
                lines.extend("  " + item for item in self.items[key])
                lines.append("")
        if self.outputs:
            lines.append("Files written")
            lines.append("-------------")
            lines.extend("  " + self.rel(path) for path in self.outputs)
            lines.append("")
        if self.run_command:
            lines.append("Run it with (in the folder above)")
            lines.append("---------------------------------")
            lines.append("  " + self.run_command.replace(os.path.dirname(self.source) + os.sep, ""))
        return "\n".join(lines).rstrip() + "\n"

    def save(self, folder):
        path = os.path.join(folder, "REPORT.txt")
        with open(path, "w") as f:
            f.write(self.text())
        return path


def summarize_counts(counts, limit=12):
    """'NODE (1200), ELEMENT_SHELL (800), ...' for the most frequent names."""
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    text = ", ".join("%s (%d)" % kv for kv in items[:limit])
    if len(items) > limit:
        text += ", and %d more" % (len(items) - limit)
    return text
