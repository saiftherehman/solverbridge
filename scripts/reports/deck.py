"""Slide deck (.pptx) of a run, on the user's template or a plain 16:9 layout."""

import datetime
import os
import shutil
import tempfile
import zipfile

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Emu, Inches, Pt

from collect import CREDIT_ICON, CREDIT_TEXT, author_lines

ACCENT = RGBColor(0x1F, 0x5F, 0xA8)
DARK = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x66, 0x66, 0x66)
MARGIN = Inches(0.6)
POTX_TYPE = b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
PPTX_TYPE = b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
TITLE_TYPES = (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)


def open_template(path):
    """Presentation from a .pptx or .potx, with any example slides removed."""
    if path is None:
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        return prs, False
    if path.lower().endswith(".potx"):
        # python-pptx opens presentations only: copy the template with the presentation content type
        tmp = tempfile.NamedTemporaryFile(suffix=".pptx", delete=False)
        tmp.close()
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    data = data.replace(POTX_TYPE, PPTX_TYPE)
                dst.writestr(item, data)
        prs = Presentation(tmp.name)
        os.remove(tmp.name)
    else:
        prs = Presentation(path)
    slide_ids = prs.slides._sldIdLst
    for sld_id in list(slide_ids):
        prs.part.drop_rel(sld_id.rId)
        slide_ids.remove(sld_id)
    return prs, True


def pick_layouts(prs):
    """(title layout, content layout): the content layout is the one with a title and the fewest other boxes."""
    layouts = list(prs.slide_layouts)
    with_title = [l for l in layouts if any(p.placeholder_format.type in TITLE_TYPES for p in l.placeholders)]
    title_layout = layouts[0]
    content = min(with_title or layouts, key=lambda l: len(l.placeholders))
    return title_layout, content


def drop_placeholders(slide, keep):
    """Remove the layout's placeholders except the ones whose idx is in keep."""
    for p in list(slide.placeholders):
        if p.placeholder_format.idx not in keep:
            p._element.getparent().remove(p._element)


def text_box(slide, left, top, width, height, lines, size=14, color=DARK, bold=False):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    for i, line in enumerate(lines):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.text = line
        para.font.size = Pt(size)
        para.font.color.rgb = color
        para.font.bold = bold
    return box


def add_logo(slide, logo, right, top, height):
    """The logo with its right edge at right, keeping its proportions."""
    if not logo:
        return
    from PIL import Image
    with Image.open(logo) as img:
        w, h = img.size
    width = int(height * w / h)
    slide.shapes.add_picture(logo, right - width, top, Emu(width), Emu(int(height)))


def add_credit(slide, prs):
    """Small icon and line at the bottom left of the title slide."""
    size = Inches(0.3)
    top = prs.slide_height - Inches(0.6)
    slide.shapes.add_picture(CREDIT_ICON, MARGIN, top, size, size)
    text_box(slide, MARGIN + size + Inches(0.1), top - Inches(0.02), Inches(8), Inches(0.35), [CREDIT_TEXT],
             size=10, color=GREY)


def title_slide(prs, layout, content, templated):
    slide = prs.slides.add_slide(layout)
    date = datetime.date.today().strftime("%d %B %Y").lstrip("0")
    lines = [content.subtitle] + author_lines(content.author) + [date]
    title = next((p for p in slide.placeholders if p.placeholder_format.type in TITLE_TYPES), None)
    subtitle = next((p for p in slide.placeholders if p.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
    if templated and title is not None:
        title.text = content.title
        if subtitle is not None:
            subtitle.text = "\n".join(lines)
        else:
            text_box(slide, MARGIN, prs.slide_height - Inches(2.2), prs.slide_width - 2 * MARGIN, Inches(1.6), lines)
        keep = {x.placeholder_format.idx for x in (title, subtitle) if x is not None}
        drop_placeholders(slide, keep)            # other boxes of the template's title layout stay empty
        add_logo(slide, content.logo, prs.slide_width - MARGIN, Inches(0.4), Inches(0.9))
        if content.credit:
            add_credit(slide, prs)
        return
    drop_placeholders(slide, set())
    bar = slide.shapes.add_shape(1, MARGIN, Inches(2.3), Inches(1.2), Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    text_box(slide, MARGIN, Inches(2.5), prs.slide_width - 2 * MARGIN, Inches(1.4), [content.title], size=36, bold=True)
    text_box(slide, MARGIN, Inches(3.9), prs.slide_width - 2 * MARGIN, Inches(2.0), lines, size=16, color=GREY)
    add_logo(slide, content.logo, prs.slide_width - MARGIN, Inches(0.5), Inches(0.9))
    if content.credit:
        add_credit(slide, prs)


def section_slide(prs, layout, section, footer, templated, logo=None):
    slide = prs.slides.add_slide(layout)
    width, height = prs.slide_width, prs.slide_height
    title = next((p for p in slide.placeholders if p.placeholder_format.type in TITLE_TYPES), None)
    if templated and title is not None:
        drop_placeholders(slide, {title.placeholder_format.idx})
        title.text = section.heading
        top = title.top + title.height + Inches(0.2)
    else:
        drop_placeholders(slide, set())
        text_box(slide, MARGIN, Inches(0.4), width - 2 * MARGIN, Inches(0.8), [section.heading], size=28, bold=True)
        top = Inches(1.3)
    bottom = height - Inches(0.7)
    left, usable = MARGIN, width - 2 * MARGIN

    words = ([section.text] if section.text else []) + ["- " + b for b in section.bullets]
    if words:
        lines_height = Inches(0.35) * (len(words) + sum(len(w) // 110 for w in words))
        box_height = min(lines_height, bottom - top) if (section.table or section.image) else bottom - top
        text_box(slide, left, top, usable, box_height, words, size=14 if section.bullets else 13)
        top += box_height + Inches(0.1)

    if section.table and section.image:
        table_width = int(usable * 0.42)
        add_table(slide, section.table, left, top, table_width, bottom - top)
        add_picture(slide, section.image, section.caption, left + table_width + Inches(0.3), top,
                    usable - table_width - Inches(0.3), bottom - top)
    elif section.table:
        add_table(slide, section.table, left, top, usable, bottom - top)
    elif section.image:
        add_picture(slide, section.image, section.caption, left, top, usable, bottom - top)
    if footer:
        text_box(slide, MARGIN, height - Inches(0.5), usable, Inches(0.3), [footer], size=10, color=GREY)
    add_logo(slide, logo, width - MARGIN, height - Inches(0.55), Inches(0.35))


def add_table(slide, rows, left, top, width, height):
    cols = max(len(r) for r in rows)
    row_height = min(Inches(0.36), int(height / max(len(rows), 1)))
    shape = slide.shapes.add_table(len(rows), cols, left, top, width, row_height * len(rows))
    size = Pt(12 if len(rows) <= 10 else 10)
    for r, row in enumerate(rows):
        for c in range(cols):
            cell = shape.table.cell(r, c)
            cell.text = str(row[c]) if c < len(row) else ""
            for para in cell.text_frame.paragraphs:
                para.font.size = size
                para.font.bold = r == 0
    return shape


def add_picture(slide, image, caption, left, top, width, height):
    from PIL import Image
    with Image.open(image) as img:
        w, h = img.size
    caption_height = Inches(0.4) if caption else 0
    scale = min(width / w, (height - caption_height) / h)
    pic_w, pic_h = int(w * scale), int(h * scale)
    slide.shapes.add_picture(image, left + (width - pic_w) // 2, top, Emu(pic_w), Emu(pic_h))
    if caption:
        text_box(slide, left, top + pic_h + Inches(0.05), width, caption_height, [caption], size=11, color=GREY)


def write(content, path, template=None):
    prs, templated = open_template(template)
    title_layout, content_layout = pick_layouts(prs)
    title_slide(prs, title_layout, content, templated)
    footer = " | ".join(p for p in (content.author.get("name"), content.author.get("company"),
                                    content.author.get("project")) if p)
    for section in content.sections:
        section_slide(prs, content_layout, section, footer, templated, content.logo)
    if content.notes:
        section_slide(prs, content_layout, type(content.sections[0])("Not included", bullets=content.notes),
                      footer, templated, content.logo)
    props = prs.core_properties
    props.title = content.title
    props.author = props.last_modified_by = content.author.get("name", "")
    props.subject = content.subtitle
    props.comments = props.keywords = props.category = ""
    props.revision = 1
    prs.save(path + ".part")
    shutil.move(path + ".part", path)
    return path
