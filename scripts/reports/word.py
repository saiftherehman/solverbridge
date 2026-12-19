"""Word report (.docx) of a run."""

import datetime
import shutil

from docx import Document
from docx.enum.text import WD_BREAK
from docx.shared import Inches, Pt, RGBColor

from collect import author_lines

GREY = RGBColor(0x66, 0x66, 0x66)
IMAGE_WIDTH = Inches(6.3)


def write(content, path):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.size = Pt(10.5)

    doc.add_heading(content.title, level=0)
    intro = doc.add_paragraph()
    intro.add_run(content.subtitle).bold = True
    for line in author_lines(content.author) + [datetime.date.today().strftime("%d %B %Y").lstrip("0")]:
        intro.add_run().add_break(WD_BREAK.LINE)
        intro.add_run(line)

    for section in content.sections:
        doc.add_heading(section.heading, level=1)
        if section.text:
            doc.add_paragraph(section.text)
        for bullet in section.bullets:
            doc.add_paragraph(bullet, style="List Bullet")
        if section.table:
            cols = max(len(r) for r in section.table)
            table = doc.add_table(rows=len(section.table), cols=cols)
            table.style = "Light Grid Accent 1"
            for r, row in enumerate(section.table):
                for c in range(cols):
                    table.cell(r, c).text = str(row[c]) if c < len(row) else ""
            doc.add_paragraph()
        if section.image:
            doc.add_picture(section.image, width=IMAGE_WIDTH)
            if section.caption:
                caption = doc.add_paragraph().add_run(section.caption)
                caption.italic = True
                caption.font.color.rgb = GREY

    if content.notes:
        doc.add_heading("Not included", level=1)
        for note in content.notes:
            doc.add_paragraph(note, style="List Bullet")

    props = doc.core_properties
    props.title = content.title
    props.author = props.last_modified_by = content.author.get("name", "")
    props.subject = content.subtitle
    props.comments = props.keywords = props.category = ""
    props.revision = 1
    doc.save(path + ".part")
    shutil.move(path + ".part", path)
    return path
