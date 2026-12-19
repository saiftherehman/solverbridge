"""PDF report of a run (reportlab), A4 portrait."""

import datetime
import shutil

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)
from xml.sax.saxutils import escape

from collect import CREDIT_ICON, CREDIT_TEXT, author_lines

ACCENT = colors.HexColor("#1f5fa8")
GREY = colors.HexColor("#666666")
LINE = colors.HexColor("#cccccc")
MARGIN = 18 * mm


def write(content, path):
    styles = getSampleStyleSheet()
    title = ParagraphStyle("title", parent=styles["Title"], alignment=0, fontSize=22, leading=27, spaceAfter=6)
    heading = ParagraphStyle("heading", parent=styles["Heading2"], textColor=ACCENT, spaceBefore=12)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=10, leading=13.5)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11, textColor=GREY)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=10.5)

    width = A4[0] - 2 * MARGIN
    story = [Paragraph(escape(content.title), title), Paragraph("<b>%s</b>" % escape(content.subtitle), body)]
    for line in author_lines(content.author) + [datetime.date.today().strftime("%d %B %Y").lstrip("0")]:
        story.append(Paragraph(escape(line), body))
    story.append(Spacer(1, 6 * mm))

    for section in content.sections:
        parts = [Paragraph(escape(section.heading), heading)]
        if section.text:
            parts.append(Paragraph(escape(section.text), body))
        if section.bullets:
            parts.append(ListFlowable([ListItem(Paragraph(escape(b), body), leftIndent=10)
                                       for b in section.bullets], bulletType="bullet", start="-"))
        if section.table:
            rows = [[Paragraph(("<b>%s</b>" if r == 0 else "%s") % escape(str(v)), cell) for v in row]
                    for r, row in enumerate(section.table)]
            table = Table(rows, colWidths=[width / len(section.table[0])] * len(section.table[0]), repeatRows=1)
            table.setStyle(TableStyle([
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACCENT),
                ("LINEBELOW", (0, 1), (-1, -1), 0.3, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]))
            parts += [Spacer(1, 2 * mm), table]
        if section.image:
            with PILImage.open(section.image) as img:
                w, h = img.size
            parts += [Spacer(1, 3 * mm), Image(section.image, width=width, height=width * h / w)]
            if section.caption:
                parts.append(Paragraph(escape(section.caption), small))
        story.append(KeepTogether(parts))

    if content.notes:
        story.append(Paragraph("Not included", heading))
        story += [Paragraph(escape(n), body) for n in content.notes]

    def logo(canvas, height, top):
        """The logo with its right edge at the right margin and its top at top."""
        if content.logo:
            with PILImage.open(content.logo) as img:
                w, h = img.size
            canvas.drawImage(content.logo, A4[0] - MARGIN - height * w / h, top - height, height * w / h, height,
                             mask="auto")

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(MARGIN, 10 * mm, content.title)
        canvas.drawRightString(A4[0] - MARGIN - (14 * mm if content.logo else 0), 10 * mm, "Page %d" % doc.page)
        logo(canvas, 6 * mm, 13 * mm)
        canvas.restoreState()

    def first_page(canvas, doc):
        footer(canvas, doc)
        logo(canvas, 16 * mm, A4[1] - 10 * mm)
        if content.credit:                      # above the footer line, title page only
            canvas.saveState()
            canvas.drawImage(CREDIT_ICON, MARGIN, 15 * mm, 4 * mm, 4 * mm, mask="auto")
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(GREY)
            canvas.drawString(MARGIN + 5.5 * mm, 16 * mm, CREDIT_TEXT)
            canvas.restoreState()

    doc = SimpleDocTemplate(path + ".part", pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN + 4 * mm, title=content.title,
                            author=content.author.get("name", ""), subject=content.subtitle,
                            creator="SolverBridge")
    doc.build(story, onFirstPage=first_page, onLaterPages=footer)
    shutil.move(path + ".part", path)
    return path
