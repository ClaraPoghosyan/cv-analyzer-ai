"""Agent 6 - Export System Agent: consolidation, PDF/DOCX generation, verification, endpoint."""

import asyncio
import io

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.agents.export_agent import ExportAgent, ExportInput, report_filename
from app.models.analysis import AnalysisResult
from tests.test_analysis import post_analysis


@pytest.fixture
def analysis(client: TestClient, sample_pdf: bytes, sample_job_description: str) -> AnalysisResult:
    response = post_analysis(client, sample_pdf, sample_job_description)
    assert response.status_code == 200, response.text
    return AnalysisResult.model_validate(response.json())


def _pdf_text(content: bytes) -> str:
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        return "\n".join(page.get_text() for page in pdf)


def test_pdf_contains_all_sections_and_charts(analysis: AnalysisResult) -> None:
    report = asyncio.run(ExportAgent().run(ExportInput(analysis=analysis, format="pdf")))
    assert report.media_type == "application/pdf"
    assert report.content.startswith(b"%PDF-")
    text = _pdf_text(report.content)
    for expected in (
        "Senior Python Backend Engineer",
        "Alex Morgan",
        "Overall match score: 68.2",
        "Match score breakdown",
        "Machine learning analysis",
        "Career development plan",
        "Strengths and weaknesses",
        "Agent pipeline",
        "Kubernetes",
    ):
        assert expected in text, expected
    with pymupdf.open(stream=report.content, filetype="pdf") as pdf:
        assert sum(len(page.get_images()) for page in pdf) == 3  # score, skills, role charts


def test_docx_contains_tables_and_charts(analysis: AnalysisResult) -> None:
    report = asyncio.run(ExportAgent().run(ExportInput(analysis=analysis, format="docx")))
    document = docx.Document(io.BytesIO(report.content))
    headings = [p.text for p in document.paragraphs if p.style.name.startswith("Heading")]
    assert "Machine learning analysis" in headings and "Career development plan" in headings
    assert len(document.tables) >= 8
    assert len(document.inline_shapes) == 3
    all_text = "\n".join(p.text for p in document.paragraphs) + "\n".join(
        cell.text for table in document.tables for row in table.rows for cell in row.cells
    )
    assert "Alex Morgan" in all_text and "68.2" in all_text


def test_export_handles_missing_optional_sections(analysis: AnalysisResult) -> None:
    partial = analysis.model_copy(update={"ml_analysis": None, "career_report": None, "cv_validation": None, "job_insights": None})
    agent = ExportAgent()
    manifest = agent.prepare(partial)
    assert manifest.sections_missing == ["Machine learning analysis", "Career development plan"]
    for fmt in ("pdf", "docx"):
        report = asyncio.run(agent.run(ExportInput(analysis=partial, format=fmt)))  # type: ignore[arg-type]
        assert report.size_bytes > 1000
    assert "Not available" in _pdf_text(asyncio.run(agent.run(ExportInput(analysis=partial, format="pdf"))).content)


def test_export_handles_unicode_and_markup(analysis: AnalysisResult) -> None:
    candidate = analysis.candidate.model_copy(update={"full_name": "Արամ Петров <b>&</b>"})
    tricky = analysis.model_copy(update={"candidate": candidate})
    pdf = asyncio.run(ExportAgent().run(ExportInput(analysis=tricky, format="pdf")))
    text = _pdf_text(pdf.content)
    assert "Արամ Петров <b>&</b>" in text  # rendered literally with a Unicode font, not as markup
    docx_report = asyncio.run(ExportAgent().run(ExportInput(analysis=tricky, format="docx")))
    assert docx_report.size_bytes > 0
    # Non-ASCII letters are dropped from the header-safe filename; markup characters become dashes.
    assert report_filename(tricky, "pdf") == "cv-analysis-b-b.pdf"


def test_filename_is_safe(analysis: AnalysisResult) -> None:
    assert report_filename(analysis, "docx") == "cv-analysis-alex-morgan.docx"
    nameless = analysis.model_copy(update={"candidate": analysis.candidate.model_copy(update={"full_name": None})})
    assert report_filename(nameless, "pdf") == "cv-analysis-candidate.pdf"


@pytest.mark.parametrize(("fmt", "media_type"), [("pdf", "application/pdf"), ("docx", "officedocument")])
def test_export_endpoint(client: TestClient, analysis: AnalysisResult, fmt: str, media_type: str) -> None:
    response = client.post(f"/api/analysis/export?format={fmt}", json=analysis.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    assert media_type in response.headers["content-type"]
    assert response.headers["content-disposition"] == f'attachment; filename="cv-analysis-alex-morgan.{fmt}"'
    assert len(response.content) > 1000


def test_export_endpoint_validates_input(client: TestClient, analysis: AnalysisResult) -> None:
    assert client.post("/api/analysis/export?format=xlsx", json=analysis.model_dump(mode="json")).status_code == 422
    assert client.post("/api/analysis/export?format=pdf", json={"candidate": {}}).status_code == 422


def test_export_endpoint_accepts_legacy_payload(client: TestClient, analysis: AnalysisResult) -> None:
    """A result produced before the 6-agent upgrade (no new fields) can still be exported."""
    legacy = analysis.model_dump(mode="json", exclude={"cv_validation", "job_insights", "ml_analysis", "career_report", "report"})
    response = client.post("/api/analysis/export?format=pdf", json=legacy)
    assert response.status_code == 200
