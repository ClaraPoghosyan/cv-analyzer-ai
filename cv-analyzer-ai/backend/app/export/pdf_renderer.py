"""Renders a ReportDocument to PDF with reportlab (platypus flowables)."""

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.export import report_builder as rb
from app.export.charts import FONT_BOLD, FONT_REGULAR

FONT, FONT_B = "DejaVuSans", "DejaVuSans-Bold"
ACCENT = colors.HexColor("#257de0")
INK = colors.HexColor("#191919")
MUTED = colors.HexColor("#666666")
HEADER_BG = colors.HexColor("#eaf2fc")
ZEBRA = colors.HexColor("#f7f7f7")
GRID = colors.HexColor("#d9d9d9")


def _register_fonts() -> None:
    # A Unicode TrueType font is required: the built-in Helvetica only covers Latin-1.
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_REGULAR)))
        pdfmetrics.registerFont(TTFont(FONT_B, str(FONT_BOLD)))


STYLES = {
    "title": ParagraphStyle("title", fontName=FONT_B, fontSize=20, leading=24, textColor=INK, spaceAfter=4),
    "subtitle": ParagraphStyle("subtitle", fontName=FONT, fontSize=11, leading=14, textColor=MUTED, spaceAfter=10),
    "score": ParagraphStyle("score", fontName=FONT_B, fontSize=14, leading=18, textColor=ACCENT, spaceAfter=12),
    "h2": ParagraphStyle("h2", fontName=FONT_B, fontSize=14, leading=18, textColor=ACCENT, spaceBefore=14, spaceAfter=6),
    "body": ParagraphStyle("body", fontName=FONT, fontSize=9.5, leading=13, textColor=INK, alignment=TA_LEFT, spaceAfter=5),
    "bold": ParagraphStyle("bold", fontName=FONT_B, fontSize=10, leading=13, textColor=INK, spaceBefore=4, spaceAfter=3),
    "muted": ParagraphStyle("muted", fontName=FONT, fontSize=8.5, leading=11, textColor=MUTED, spaceAfter=5),
    "cell": ParagraphStyle("cell", fontName=FONT, fontSize=8.5, leading=11, textColor=INK),
    "cell_b": ParagraphStyle("cell_b", fontName=FONT_B, fontSize=8.5, leading=11, textColor=INK),
}


def _p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(text), STYLES[style])


def _table(rows: list[list[str]], widths: list[float], header: bool) -> Table:
    data = [[_p(cell, "cell_b" if header and r == 0 else "cell") for cell in row] for r, row in enumerate(rows)]
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), HEADER_BG))
        style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(rows), 2)]
    table.setStyle(TableStyle(style))
    return table


def _block(block: rb.Block, width: float) -> list[object]:
    if isinstance(block, rb.Paragraph):
        return [_p(block.text, "muted" if block.muted else "bold" if block.bold else "body")]
    if isinstance(block, rb.BulletList):
        items = [ListItem(_p(item), leftIndent=12, value="circle") for item in block.items]
        return [ListFlowable(items, bulletType="bullet", start="•", leftIndent=12, bulletFontName=FONT, bulletFontSize=8)]
    if isinstance(block, rb.KeyValues):
        return [_table([[k, v] for k, v in block.pairs], [width * 0.28, width * 0.72], header=False), Spacer(1, 6)]
    if isinstance(block, rb.Table):
        ratios = block.widths or [1.0] * len(block.headers)
        widths = [width * r / sum(ratios) for r in ratios]
        return [_table([block.headers, *block.rows], widths, header=True), Spacer(1, 6)]
    if isinstance(block, rb.Chart):
        reader = ImageReader(io.BytesIO(block.png))
        img_w, img_h = reader.getSize()
        draw_w = width * 0.9
        image = Image(io.BytesIO(block.png), width=draw_w, height=draw_w * img_h / img_w)
        return [KeepTogether([image, _p(block.caption, "muted")])]
    raise TypeError(f"Unknown block type: {type(block).__name__}")


def render_pdf(document: rb.ReportDocument) -> bytes:
    _register_fonts()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title=document.title,
        author="CV Analyzer AI",
        subject=document.subtitle,
    )
    width = doc.width

    def footer(canvas: object, doc_: object) -> None:
        canvas.saveState()  # type: ignore[attr-defined]
        canvas.setFont(FONT, 8)  # type: ignore[attr-defined]
        canvas.setFillColor(MUTED)  # type: ignore[attr-defined]
        canvas.drawString(2 * cm, 1.1 * cm, f"CV Analyzer AI - generated {document.generated_at:%Y-%m-%d %H:%M} UTC")  # type: ignore[attr-defined]
        canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"Page {doc_.page}")  # type: ignore[attr-defined]
        canvas.restoreState()  # type: ignore[attr-defined]

    story: list[object] = [
        _p(document.title, "title"),
        _p(document.subtitle, "subtitle"),
        _p(f"Overall match score: {document.score:.1f} / 100", "score"),
    ]
    for section in document.sections:
        story.append(_p(section.title, "h2"))
        for block in section.blocks:
            story.extend(_block(block, width))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
