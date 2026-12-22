import asyncio
import json

from fastapi.testclient import TestClient

from app.agents import (
    AnalysisOrchestrator,
    CareerAgent,
    CVParsingAgent,
    ExportAgent,
    JobAnalysisAgent,
    MatchingAgent,
    MLAgent,
)
from app.ml.catalog import load_role_catalog
from app.ml.role_model import RoleModel
from app.exceptions import AIInvalidResponseError, AITimeoutError, AnalysisError
from app.models.analysis import DocumentInfo
from app.models.candidate import CandidateProfile
from app.models.job import JobRequirements
from tests.fixtures import FakeAIService

PDF_MIME = "application/pdf"

AGENT_NAMES = [
    "CV Parsing Agent",
    "Job Description Analysis Agent",
    "Matching and Evaluation Agent",
    "Machine Learning Agent",
    "Career Development Agent",
    "Export System Agent",
]


def post_analysis(client: TestClient, pdf: bytes, job_description: str, path: str = "/api/analysis"):
    return client.post(
        path,
        files={"cv_file": ("cv.pdf", pdf, PDF_MIME)},
        data={"job_description": job_description},
    )


def test_analysis_returns_full_result(
    client: TestClient, fake_ai: FakeAIService, sample_pdf: bytes, sample_job_description: str
) -> None:
    response = post_analysis(client, sample_pdf, sample_job_description)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) >= {"candidate", "job", "match", "agent_statuses", "processing_time", "document", "model"}
    assert body["match"]["overall_match_score"] == 68.2
    assert body["match"]["missing_required_skills"] == ["Kubernetes", "AWS"]
    assert body["match"]["recommendations"]
    assert body["document"] == {
        "filename": "cv.pdf",
        "file_type": "pdf",
        "size_bytes": len(sample_pdf),
        "page_count": 1,
        "character_count": body["document"]["character_count"],
    }
    assert [s["agent"] for s in body["agent_statuses"]] == AGENT_NAMES
    assert all(s["status"] == "completed" for s in body["agent_statuses"])
    # The four LLM-backed agents each use their own system prompt; ML and Export use no LLM.
    assert len({call["system_prompt"] for call in fake_ai.calls}) == 4
    assert {call["agent"] for call in fake_ai.calls} == {AGENT_NAMES[0], AGENT_NAMES[1], AGENT_NAMES[2], AGENT_NAMES[4]}
    # New agent outputs are present.
    assert body["cv_validation"]["completeness_score"] == 100
    assert body["job_insights"]["requirements"]
    assert body["ml_analysis"]["model"]["status"] == "trained"
    assert body["career_report"]["narrative_source"] == "ai"
    assert body["report"]["available_formats"] == ["pdf", "docx"]
    assert body["report"]["sections_missing"] == []
    # Contact details are not forwarded to the matching agent.
    matching_call = next(call for call in fake_ai.calls if call["agent"] == "Matching and Evaluation Agent")
    assert "alex.morgan@example.com" not in matching_call["user_content"]


def test_analysis_accepts_docx(client: TestClient, sample_docx: bytes, sample_job_description: str) -> None:
    response = client.post(
        "/api/analysis",
        files={
            "cv_file": (
                "cv.docx",
                sample_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"job_description": sample_job_description},
    )

    assert response.status_code == 200, response.text
    assert response.json()["document"]["file_type"] == "docx"


def test_analysis_requires_file(client: TestClient, sample_job_description: str) -> None:
    response = client.post("/api/analysis", data={"job_description": sample_job_description})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "missing_file"


def test_analysis_rejects_empty_job_description(client: TestClient, sample_pdf: bytes) -> None:
    response = post_analysis(client, sample_pdf, "   ")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_job_description"


def test_analysis_rejects_unsupported_file(client: TestClient, sample_job_description: str) -> None:
    response = client.post(
        "/api/analysis",
        files={"cv_file": ("cv.png", b"\x89PNG....", "image/png")},
        data={"job_description": sample_job_description},
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_analysis_maps_ai_failures_and_reports_agent_statuses(
    client: TestClient, fake_ai: FakeAIService, sample_pdf: bytes, sample_job_description: str
) -> None:
    fake_ai.responses[JobRequirements] = AIInvalidResponseError()

    response = post_analysis(client, sample_pdf, sample_job_description)

    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "ai_invalid_response"
    statuses = {s["agent"]: s["status"] for s in body["agent_statuses"]}
    assert statuses == {
        "CV Parsing Agent": "completed",
        "Job Description Analysis Agent": "failed",
        "Matching and Evaluation Agent": "skipped",
        "Machine Learning Agent": "skipped",
        "Career Development Agent": "skipped",
        "Export System Agent": "skipped",
    }


def test_analysis_without_api_key_returns_503(client: TestClient, sample_pdf: bytes, sample_job_description: str) -> None:
    from app.dependencies import get_ai_service
    from app.main import app
    from app.config import get_settings
    from app.services.ai_service import AIService

    app.dependency_overrides[get_ai_service] = lambda: AIService(get_settings())

    response = post_analysis(client, sample_pdf, sample_job_description)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_not_configured"
    assert "sk-" not in response.text


def test_stream_endpoint_emits_progress_then_result(
    client: TestClient, sample_pdf: bytes, sample_job_description: str
) -> None:
    response = post_analysis(client, sample_pdf, sample_job_description, path="/api/analysis/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    assert events[0]["type"] == "status"
    assert all(s["status"] == "pending" for s in events[0]["agent_statuses"])
    assert any(
        e["type"] == "status" and any(s["status"] == "running" for s in e["agent_statuses"]) for e in events
    )
    assert events[-1]["type"] == "result"
    assert events[-1]["result"]["match"]["overall_match_score"] == 68.2


def test_stream_endpoint_emits_error_event(
    client: TestClient, fake_ai: FakeAIService, sample_pdf: bytes, sample_job_description: str
) -> None:
    fake_ai.responses[CandidateProfile] = AITimeoutError()

    response = post_analysis(client, sample_pdf, sample_job_description, path="/api/analysis/stream")

    last = json.loads(response.text.strip().splitlines()[-1])
    assert last["type"] == "error"
    assert last["status_code"] == 504
    assert last["error"]["code"] == "ai_timeout"


def test_stream_endpoint_validates_before_streaming(client: TestClient, sample_pdf: bytes) -> None:
    response = post_analysis(client, sample_pdf, "", path="/api/analysis/stream")

    assert response.status_code == 422


def test_orchestrator_times_out() -> None:
    class SlowAI(FakeAIService):
        async def generate_structured(self, **kwargs):  # type: ignore[override]
            await asyncio.sleep(5)
            return await super().generate_structured(**kwargs)

    ai = SlowAI()
    orchestrator = build_orchestrator(ai, timeout_seconds=0.05)
    document = DocumentInfo(filename="cv.pdf", file_type="pdf", size_bytes=1, page_count=1, character_count=1)

    try:
        asyncio.run(orchestrator.analyze("cv", "job", document))
    except AnalysisError as exc:
        assert exc.status_code == 504
        states = [s.status for s in exc.agent_statuses]
        assert states == ["failed", "failed", "skipped", "skipped", "skipped", "skipped"]
    else:
        raise AssertionError("expected a timeout")


def build_orchestrator(ai: FakeAIService, timeout_seconds: float = 30, **overrides: object) -> AnalysisOrchestrator:
    agents: dict[str, object] = {
        "cv_agent": CVParsingAgent(ai),  # type: ignore[arg-type]
        "job_agent": JobAnalysisAgent(ai),  # type: ignore[arg-type]
        "matching_agent": MatchingAgent(ai),  # type: ignore[arg-type]
        "ml_agent": MLAgent(RoleModel.train(load_role_catalog())),
        "career_agent": CareerAgent(ai),  # type: ignore[arg-type]
        "export_agent": ExportAgent(),
    }
    agents.update(overrides)
    return AnalysisOrchestrator(**agents, timeout_seconds=timeout_seconds, model_name="fake")  # type: ignore[arg-type]
