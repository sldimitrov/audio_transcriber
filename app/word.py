"""Writes a finished lecture as a Word file, in the look of the earlier lecture files."""
import re
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

INLINE = re.compile(r"(\*\*.+?\*\*|\*[^*\s](?:[^*]*[^*\s])?\*)")


def _add_text(paragraph, text):
    for part in INLINE.split(text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            paragraph.add_run(part[1:-1]).italic = True
        elif part:
            paragraph.add_run(part)


def _style(document, name, size, before, after, bold=None):
    style = document.styles[name]
    style.font.name = "Arial"
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for key in list(fonts.attrib):
        if "Theme" in key:
            del fonts.attrib[key]  # a theme font would win over Arial
    for key in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(key), "Arial")
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(0, 0, 0)
    if bold is not None:
        style.font.bold = bold
    style.paragraph_format.space_before = Pt(before)
    style.paragraph_format.space_after = Pt(after)
    style.paragraph_format.line_spacing = 1.05


def _page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        element = OxmlElement("w:fldChar" if kind else "w:instrText")
        if kind:
            element.set(qn("w:fldCharType"), kind)
        else:
            element.text = text
        run._r.append(element)


def to_docx(markdown):
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.8)
    section.top_margin = section.bottom_margin = Cm(1.5)

    _style(document, "Normal", 10.5, 0, 6)
    _style(document, "Heading 1", 15, 0, 8, bold=True)
    _style(document, "Heading 2", 11.5, 8, 4, bold=True)
    _style(document, "Heading 3", 10.5, 6, 3, bold=True)
    _style(document, "List Bullet", 10.5, 0, 3)
    _page_number(section.footer.paragraphs[0])

    buffer = []

    def flush():
        if buffer:
            _add_text(document.add_paragraph(), " ".join(buffer))
            buffer.clear()

    for line in markdown.splitlines():
        line = line.strip()
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        bullet = re.match(r"[-*]\s+(.*)", line)
        numbered = re.match(r"\d+[.)]\s+", line)
        if not line or re.fullmatch(r"[-*_]{3,}", line):
            flush()
        elif heading:
            flush()
            level = min(len(heading[1]), 3)
            paragraph = document.add_heading(level=level)
            _add_text(paragraph, heading[2])
            if level == 1:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif bullet:
            flush()
            _add_text(document.add_paragraph(style="List Bullet"), bullet[1])
        elif numbered:
            # Keep the written number: Word would continue counting across separate lists
            flush()
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.6)
            _add_text(paragraph, line)
        else:
            buffer.append(line)
    flush()

    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output
