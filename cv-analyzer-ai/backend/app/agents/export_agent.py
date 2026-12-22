"""Agent 6 - Export System Agent.

Two responsibilities:

* `prepare(analysis)`  - runs at the end of every analysis (orchestrator step 6): consolidates the
  outputs of Agents 1-5 into the report structure and returns a ReportManifest (which sections a
  download will contain, which are missing because an optional agent failed). Cheap: no charts.
* `run(ExportInput)`   - runs on demand (`POST /api/analysis/export`): builds the full report with
  charts and renders it to PDF (reportlab) or DOCX (python-docx), then re-opens the generated file
  to verify it is readable before returning it.

The export is stateless: the client sends back the AnalysisResult it already has, so a download
never re-runs the AI agents.
"""

import asyncio
import io
import re
import unicodedata
from typing import ClassVar

import docx
import pymupdf
from pydantic import BaseModel

from app.agents.base_agent import BaseAgent
from app.exceptions import AppError, ExportError
from app.export.docx_renderer import render_docx
from app.export.pdf_renderer import render_pdf
from app.export.report_builder import build_report
from app.models.analysis import AnalysisResult
from app.models.report import ExportedReport, ExportFormat, ReportManifest

MEDIA_TYPES: dict[ExportFormat, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ExportInput(BaseModel):
    analysis: AnalysisResult
    format: ExportFormat


def report_filename(analysis: AnalysisResult, fmt: ExportFormat) -> str:
    name = analysis.candidate.full_name or "candidate"
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "candidate"
    return f"cv-analysis-{slug[:40]}.{fmt}"


def verify_file(content: bytes, fmt: ExportFormat) -> None:
    """Re-open the generated file with an independent reader; raise if it is unreadable."""
    if fmt == "pdf":
        if not content.startswith(b"%PDF-"):
            raise ExportError("The generated PDF is invalid.")
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            if pdf.page_count < 1 or not pdf[0].get_text().strip():
                raise ExportError("The generated PDF has no readable content.")
    else:
        document = docx.Document(io.BytesIO(content))
        if not any(p.text.strip() for p in document.paragraphs):
            raise ExportError("The generated DOCX has no readable content.")


class ExportAgent(BaseAgent[ExportInput, ExportedReport]):
    name: ClassVar[str] = "Export System Agent"
    description: ClassVar[str] = "Assembling the downloadable report..."
    input_type: ClassVar[type] = ExportInput
    output_type: ClassVar[type[ExportedReport]] = ExportedReport

    def __init__(self) -> None:
        super().__init__(ai_service=None)

    def prepare(self, analysis: AnalysisResult) -> ReportManifest:
        report = build_report(analysis, include_charts=False)
        return ReportManifest(
            sections_included=[s.title for s in report.sections if s.title not in report.missing_sections],
            sections_missing=report.missing_sections,
            available_formats=["pdf", "docx"],
            generated_at=report.generated_at,
        )

    async def execute(self, agent_input: ExportInput) -> ExportedReport:
        return await asyncio.to_thread(self._render, agent_input)

    def _render(self, agent_input: ExportInput) -> ExportedReport:
        fmt = agent_input.format
        try:
            report = build_report(agent_input.analysis)
            content = render_pdf(report) if fmt == "pdf" else render_docx(report)
            verify_file(content, fmt)
        except AppError:
            raise
        except Exception as exc:
            self.logger.exception("export_render_failed", extra={"agent": self.name, "format": fmt})
            raise ExportError() from exc
        self.logger.info("report_exported", extra={"agent": self.name, "format": fmt, "size_bytes": len(content)})
        return ExportedReport(
            filename=report_filename(agent_input.analysis, fmt),
            media_type=MEDIA_TYPES[fmt],
            content=content,
            size_bytes=len(content),
        )
