import pytest
from pydantic import ValidationError

from app.models.analysis import MatchNarrative
from app.models.candidate import CandidateProfile, CVQualityIssue
from app.models.job import JobRequirements
from app.services.ai_service import build_output_schema


def test_candidate_profile_defaults() -> None:
    profile = CandidateProfile()

    assert profile.full_name is None
    assert profile.skills == []
    assert profile.cv_quality_issues == []


def test_candidate_profile_parses_ai_json() -> None:
    payload = (
        '{"full_name": "Sam Rivera", "skills": ["Python"], "total_experience_years": 2.5,'
        ' "cv_quality_issues": [{"category": "dates", "severity": "low",'
        ' "description": "Missing end date", "suggestion": "Add the end date"}], "unexpected": 1}'
    )

    profile = CandidateProfile.model_validate_json(payload)

    assert profile.full_name == "Sam Rivera"
    assert profile.cv_quality_issues[0].category == "dates"


def test_quality_issue_rejects_unknown_severity() -> None:
    with pytest.raises(ValidationError):
        CVQualityIssue(category="dates", severity="critical", description="x", suggestion="y")  # type: ignore[arg-type]


def test_job_requirements_rejects_invalid_seniority() -> None:
    with pytest.raises(ValidationError):
        JobRequirements(seniority="wizard")  # type: ignore[arg-type]


@pytest.mark.parametrize("model", [CandidateProfile, JobRequirements, MatchNarrative])
def test_output_schema_is_strict(model: type) -> None:
    schema = build_output_schema(model)

    def check(node: object) -> None:
        if isinstance(node, dict):
            if "properties" in node:
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)

    check(schema)
    assert schema["type"] == "object"
