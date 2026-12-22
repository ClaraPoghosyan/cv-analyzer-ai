"""Agent 1 - CV Parsing Agent: document stage, AI extraction hand-off and deterministic validation."""

import asyncio
import io
from datetime import date

import pytest
from starlette.datastructures import Headers, UploadFile

from app.agents.cv_parsing_agent import CVParsingAgent
from app.exceptions import AgentContractError, UnsupportedFileTypeError
from app.models.candidate import CandidateProfile, CVParsingResult, Experience
from app.services.cv_validation import merged_years, parse_cv_date, validate_candidate_profile
from tests.fixtures import FakeAIService, sample_candidate

TODAY = date(2026, 12, 1)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2021-03", date(2021, 3, 1)),
        ("03/2021", date(2021, 3, 1)),
        ("March 2021", date(2021, 3, 1)),
        ("Mar. 2021", date(2021, 3, 1)),
        ("2019", date(2019, 1, 1)),
        ("Present", TODAY),
        ("someday", None),
        ("13/2021", None),
        ("", None),
    ],
)
def test_parse_cv_date(raw: str, expected: date | None) -> None:
    assert parse_cv_date(raw, TODAY) == expected


def test_merged_years_counts_overlap_once() -> None:
    intervals = [(date(2020, 1, 1), date(2022, 1, 1)), (date(2021, 1, 1), date(2023, 1, 1))]
    assert merged_years(intervals) == 3.0


def test_validation_repairs_profile() -> None:
    profile = CandidateProfile(
        email="not-an-email",
        phone="+1 555 0100",
        skills=["Python", "python", "Docker"],
        programming_languages=["Go"],
        experience=[
            Experience(job_title="Dev", start_date="2020-01", end_date="2022-01", duration_years=None),
            Experience(job_title="Senior Dev", start_date="2021-06", is_current=True, duration_years=-3),
        ],
        total_experience_years=None,
    )

    result = validate_candidate_profile(profile, today=TODAY)

    assert result.profile.email is None
    assert any("email" in w for w in result.validation.warnings)
    assert result.profile.skills == ["Python", "Docker", "Go"]
    assert result.profile.experience[0].duration_years == 2.0
    assert result.profile.experience[1].duration_years is not None  # negative discarded, recomputed
    assert result.profile.total_experience_years == result.validation.computed_experience_years == 6.9
    assert any("Computed total experience" in c for c in result.validation.corrections)
    assert "education" in result.validation.missing_sections


def test_validation_warns_on_inconsistent_experience() -> None:
    profile = CandidateProfile(
        experience=[Experience(start_date="2010-01", end_date="2020-01")], total_experience_years=2.0
    )
    result = validate_candidate_profile(profile, today=TODAY)
    assert result.profile.total_experience_years == 2.0
    assert any("differs from" in w for w in result.validation.warnings)


def test_completeness_of_full_profile() -> None:
    result = validate_candidate_profile(sample_candidate(), today=TODAY)
    assert result.validation.completeness_score == 100
    assert result.validation.missing_sections == []


def test_empty_profile_has_zero_completeness() -> None:
    result = validate_candidate_profile(CandidateProfile(), today=TODAY)
    assert result.validation.completeness_score == 0
    assert {"contact", "skills", "experience"} <= set(result.validation.missing_sections)


def test_agent_runs_extraction_then_validation() -> None:
    ai = FakeAIService()
    agent = CVParsingAgent(ai)  # type: ignore[arg-type]

    result = asyncio.run(agent.run("Alex Morgan - Backend engineer CV text"))

    assert isinstance(result, CVParsingResult)
    assert ai.calls[0]["agent"] == "CV Parsing Agent"
    assert "<cv_text>" in ai.calls[0]["user_content"]
    # Categorised skills missing from the main list were merged in by validation.
    assert "Flask" in result.profile.skills


def test_agent_rejects_empty_input() -> None:
    with pytest.raises(AgentContractError):
        asyncio.run(CVParsingAgent(FakeAIService()).run("   "))  # type: ignore[arg-type]


def test_agent_document_stage(sample_pdf: bytes) -> None:
    agent = CVParsingAgent(FakeAIService())  # type: ignore[arg-type]
    upload = UploadFile(io.BytesIO(sample_pdf), filename="cv.pdf", headers=Headers({"content-type": "application/pdf"}))
    parsed = asyncio.run(agent.load_document(upload))
    assert parsed.file_type == "pdf"
    assert "Alex Morgan" in parsed.text

    bad = UploadFile(io.BytesIO(b"x"), filename="cv.txt", headers=Headers({"content-type": "text/plain"}))
    with pytest.raises(UnsupportedFileTypeError):
        asyncio.run(agent.load_document(bad))
