"""The live plot of a running solver (energy error, residuals ...), drawn with QPainter.

The data comes from the job's monitor (runner/monitors.py): views {title: ({series: [(x, y)]}, log)}.
Axis ranges and colours are shared with the GTK window (runner/jobs.py).
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from jobs import PLOT_COLORS, plot_ranges

MARGINS = (64, 12, 24, 26)        # left, right, top, bottom in pixels


class Plot(QWidget):

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.view = None              # (title, data, log)
        self.setAccessibleName("Live plot of the run")

    def show_view(self, title, data, log):
        self.view = (title, data, log)
        self.update()

    def paintEvent(self, _event):
        if not self.view:
            return
        title, data, log = self.view
        ranges = plot_ranges(data, log) if data else None
        if ranges is None:
            return
        x0, x1, y0, y1 = ranges
        left, right, top, bottom = MARGINS
        w, h = self.width(), self.height()
        text = self.palette().color(QPalette.WindowText)
        dark = self.palette().color(QPalette.Window).lightness() < 128

        def px(x):
            return left + (x - x0) / (x1 - x0) * (w - left - right)

        def py(y):
            return top + (y1 - y) / (y1 - y0) * (h - top - bottom)

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        frame = QColor(text)
        frame.setAlphaF(0.35)
        p.setPen(QPen(frame, 1))
        p.drawRect(QRectF(left, top, w - left - right, h - top - bottom))
        p.setPen(text)
        metrics = p.fontMetrics()
        p.drawText(QPointF(left, 15), title)
        for y in (y0, (y0 + y1) / 2, y1):
            p.drawText(QPointF(4, py(y) + 4), ("%.0e" % 10 ** y) if log else ("%.3g" % y))
        for x in (x0, x1):
            label = "%.4g" % x
            p.drawText(QPointF(min(px(x), w - right - metrics.horizontalAdvance(label)), h - 7), label)

        # legend in the title row, right-aligned, so no curve runs through it
        names = sorted(data)
        legend_x = w - right - sum(14 + metrics.horizontalAdvance(n) for n in names) + 14
        for i, name in enumerate(names):
            r, g, b = PLOT_COLORS[i % len(PLOT_COLORS)]
            color = QColor.fromRgbF(r, g, b)
            if dark:
                color = color.lighter(170)        # the dark shades are too dim on a dark window
            path = QPainterPath()
            first = True
            for x, y in data[name]:
                if log and y <= 0:
                    continue
                point = QPointF(px(x), py(math.log10(y) if log else y))
                if first:
                    path.moveTo(point)
                    first = False
                else:
                    path.lineTo(point)
            p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
            p.drawText(QPointF(legend_x, 15), name)
            legend_x += 14 + metrics.horizontalAdvance(name)
        p.end()
