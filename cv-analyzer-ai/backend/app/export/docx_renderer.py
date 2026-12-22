"""Renders a ReportDocument to DOCX with python-docx."""

import io

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.export import report_builder as rb

ACCENT = RGBColor(0x25, 0x7D, 0xE0)
MUTED = RGBColor(0x66, 0x66, 0x66)
CONTENT_WIDTH_CM = 17.0


def _shade(cell: object, hex_fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()  # type: ignore[attr-defined]
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), hex_fill)
    properties.append(shading)


def _add_page_number(paragraph: object) -> None:
    run = paragraph.add_run()  # type: ignore[attr-defined]
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            element = OxmlElement("w:fldChar")
            element.set(qn("w:fldCharType"), tag)
        else:
            element = OxmlElement("w:instrText")
            element.set(qn("xml:space"), "preserve")
            element.text = text
        run._r.append(element)


def _table(document: object, rows: list[list[str]], widths_cm: list[float], header: bool) -> None:
    table = document.add_table(rows=len(rows), cols=len(rows[0]))  # type: ignore[attr-defined]
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.width = Cm(widths_cm[c])
            paragraph = cell.paragraphs[0]
            run = paragraph.add_run(value)
            run.font.size = Pt(8.5)
            if (header and r == 0) or (not header and c == 0):
                run.bold = True
            if header and r == 0:
                _shade(cell, "EAF2FC")
            elif header and r % 2 == 0:
                _shade(cell, "F7F7F7")
    document.add_paragraph()  # type: ignore[attr-defined]


def _block(document: object, block: rb.Block) -> None:
    if isinstance(block, rb.Paragraph):
        paragraph = document.add_paragraph()  # type: ignore[attr-defined]
        run = paragraph.add_run(block.text)
        run.bold = block.bold
        if block.muted:
            run.font.size = Pt(8.5)
            run.font.color.rgb = MUTED
    elif isinstance(block, rb.BulletList):
        for item in block.items:
            document.add_paragraph(item, style="List Bullet")  # type: ignore[attr-defined]
    elif isinstance(block, rb.KeyValues):
        _table(document, [[k, v] for k, v in block.pairs], [4.8, CONTENT_WIDTH_CM - 4.8], header=False)
    elif isinstance(block, rb.Table):
        ratios = block.widths or [1.0] * len(block.headers)
        widths = [CONTENT_WIDTH_CM * r / sum(ratios) for r in ratios]
        _table(document, [block.headers, *block.rows], widths, header=True)
    elif isinstance(block, rb.Chart):
        document.add_picture(io.BytesIO(block.png), width=Cm(CONTENT_WIDTH_CM * 0.9))  # type: ignore[attr-defined]
        caption = document.add_paragraph()  # type: ignore[attr-defined]
        run = caption.add_run(block.caption)
        run.font.size = Pt(8.5)
        run.font.color.rgb = MUTED
    else:
        raise TypeError(f"Unknown block type: {type(block).__name__}")


def render_docx(report: rb.ReportDocument) -> bytes:
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)  # A4
    section.left_margin = section.right_margin = Cm(2.0)
    section.top_margin = section.bottom_margin = Cm(1.8)

    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    document.core_properties.title = report.title
    document.core_properties.subject = report.subtitle
    document.core_properties.author = "CV Analyzer AI"

    footer = section.footer.paragraphs[0]
    footer_run = footer.add_run(f"CV Analyzer AI - generated {report.generated_at:%Y-%m-%d %H:%M} UTC - page ")
    footer_run.font.size = Pt(8)
    _add_page_number(footer)

    document.add_heading(report.title, level=0)
    subtitle = document.add_paragraph()
    subtitle_run = subtitle.add_run(report.subtitle)
    subtitle_run.font.color.rgb = MUTED
    score = document.add_paragraph()
    score_run = score.add_run(f"Overall match score: {report.score:.1f} / 100")
    score_run.bold = True
    score_run.font.size = Pt(14)
    score_run.font.color.rgb = ACCENT

    for report_section in report.sections:
        document.add_heading(report_section.title, level=1)
        for block in report_section.blocks:
            _block(document, block)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
