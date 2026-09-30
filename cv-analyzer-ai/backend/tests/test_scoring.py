import pytest

from app.models.candidate import CandidateProfile, Education
from app.models.job import JobRequirements
from app.services.scoring import SkillIndex, calculate_match, infer_degree_level, normalize_skill
from tests.fixtures import sample_candidate, sample_job


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Node.js", "nodejs"),
        ("JS", "javascript"),
        ("Postgres", "postgresql"),
        ("RESTful APIs", "rest api"),
        ("Python 3", "python"),
        ("Python (advanced)", "python"),
        ("C#", "c#"),
        ("CI / CD", "ci/cd"),
        ("K8s", "kubernetes"),
    ],
)
def test_normalize_skill(raw: str, expected: str) -> None:
    assert normalize_skill(raw) == expected


def test_skill_index_matching_rules() -> None:
    index = SkillIndex.build(["JavaScript", "AWS Lambda", "PostgreSQL", "GitHub Actions", "Docker containers"])

    assert index.contains("JS")
    assert index.contains("AWS")  # whole-phrase containment
    assert index.contains("SQL")  # implied by PostgreSQL
    assert index.contains("CI/CD")  # implied by GitHub Actions
    assert index.contains("docker")
    assert not index.contains("Java")  # must not match JavaScript
    assert not index.contains("Kubernetes")


def test_sample_match_score_is_calculated_from_weights() -> None:
    result = calculate_match(sample_candidate(), sample_job())

    # required 7/9 * 50 + experience 4/5 * 20 + education 10 + certifications 0 + preferred 1/3 * 10
    assert result.overall_score == pytest.approx(68.2, abs=0.05)
    assert result.missing_required_skills == ["Kubernetes", "AWS"]
    assert "CI/CD" in result.matched_skills
    assert result.matched_preferred_skills == ["Redis"]
    assert result.experience.satisfied is False
    assert result.education.satisfied is True
    assert result.certification_match is False
    assert sum(component.points for component in result.components) == pytest.approx(result.overall_score, abs=0.05)


def test_score_is_reproducible() -> None:
    first = calculate_match(sample_candidate(), sample_job())
    second = calculate_match(sample_candidate(), sample_job())

    assert first == second


def test_non_applicable_criteria_are_redistributed() -> None:
    candidate = CandidateProfile(skills=["Python", "SQL"])
    job = JobRequirements(required_skills=["Python", "SQL"])

    result = calculate_match(candidate, job)

    assert result.overall_score == 100.0
    required = next(c for c in result.components if c.key == "required_skills")
    assert required.effective_weight == 100.0
    assert result.education.has_requirement is False
    assert result.education.satisfied is None
    assert result.certification_match is None
    assert result.experience.satisfied is True


def test_lower_degree_gets_partial_education_credit() -> None:
    candidate = CandidateProfile(education=[Education(degree="BSc Physics", degree_level="bachelor")])
    job = JobRequirements(minimum_education_level="master", education_requirements=["MSc in Physics"])

    result = calculate_match(candidate, job)

    education = next(c for c in result.components if c.key == "education")
    assert education.score == 0.5
    assert result.education.satisfied is False


def test_missing_candidate_experience_scores_zero() -> None:
    result = calculate_match(CandidateProfile(skills=["Go"]), JobRequirements(required_skills=["Go"], required_experience_years=3))

    experience = next(c for c in result.components if c.key == "experience")
    assert experience.score == 0
    assert result.experience.satisfied is False


def test_empty_job_yields_zero_score() -> None:
    result = calculate_match(CandidateProfile(skills=["Python"]), JobRequirements())

    assert result.overall_score == 0.0
    assert all(not component.applicable for component in result.components)


@pytest.mark.parametrize(
    ("text", "level"),
    [("PhD in Chemistry", "doctorate"), ("MSc Data Science", "master"), ("Bachelor of Arts", "bachelor"), ("", None)],
)
def test_infer_degree_level(text: str, level: str | None) -> None:
    assert infer_degree_level(text) == level
