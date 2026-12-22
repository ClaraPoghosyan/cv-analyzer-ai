"""Agent 5 - Career Development Agent: deterministic planning + AI narrative with fallback."""

import asyncio
import json

from app.agents.career_agent import CareerAgent, CareerInput
from app.agents.ml_agent import MLAgent, MLInput
from app.exceptions import AIServiceError
from app.ml.catalog import load_role_catalog
from app.ml.role_model import RoleModel
from app.models.career import CareerNarrative
from app.services.career_planner import RESOURCES_PATH, build_career_report
from app.services.job_insights import classify_job
from app.services.scoring import calculate_match
from tests.fixtures import FakeAIService, sample_candidate, sample_job, sample_narrative


def _career_input(sample_cv_text: str, sample_job_description: str, with_ml: bool = True) -> CareerInput:
    from app.models.analysis import MatchAnalysis

    candidate, job = sample_candidate(), sample_job()
    det = calculate_match(candidate, job)
    narrative = sample_narrative()
    match = MatchAnalysis(
        overall_match_score=det.overall_score,
        matched_skills=det.matched_skills,
        missing_required_skills=det.missing_required_skills,
        matched_preferred_skills=det.matched_preferred_skills,
        missing_preferred_skills=det.missing_preferred_skills,
        experience_match=det.experience.satisfied,
        education_match=det.education.satisfied,
        certification_match=det.certification_match,
        matched_certifications=det.matched_certifications,
        missing_certifications=det.missing_certifications,
        experience_analysis=det.experience,
        education_analysis=det.education,
        score_breakdown=det.components,
        **narrative.model_dump(),
    )
    ml = None
    if with_ml:
        ml = asyncio.run(
            MLAgent(RoleModel.train(load_role_catalog())).run(
                MLInput(cv_text=sample_cv_text, job_text=sample_job_description, candidate=candidate, job=job, match=match)
            )
        )
    return CareerInput(
        candidate=candidate,
        job=job,
        match=match,
        job_insights=classify_job(job, sample_job_description).insights,
        ml=ml,
    )


def test_gap_priorities_and_learning_path(sample_cv_text: str, sample_job_description: str) -> None:
    data = _career_input(sample_cv_text, sample_job_description)
    report = build_career_report(data.candidate, data.job, data.match, data.job_insights, data.ml)

    by_skill = {gap.skill: gap for gap in report.skill_gaps}
    assert by_skill["Kubernetes"].priority == "high" and by_skill["Kubernetes"].source == "required_skill"
    assert by_skill["AWS Certified Developer - Associate"].source == "certification"
    assert by_skill["Terraform"].priority == "medium"
    assert any(gap.source == "experience" for gap in report.skill_gaps)  # 4 of 5 years
    ranks = {"high": 0, "medium": 1, "low": 2}
    assert [ranks[g.priority] for g in report.skill_gaps] == sorted(ranks[g.priority] for g in report.skill_gaps)

    assert report.learning_path[0].phase == "immediate"
    kubernetes_step = next(step for step in report.learning_path if step.skill == "Kubernetes")
    assert any(r.url and "kubernetes.io" in r.url for r in kubernetes_step.resources)


def test_resources_never_invent_urls(sample_cv_text: str, sample_job_description: str) -> None:
    allowed = {
        item["url"]
        for entry in json.loads(RESOURCES_PATH.read_text(encoding="utf-8"))["skills"].values()
        for item in entry["resources"]
    }
    data = _career_input(sample_cv_text, sample_job_description)
    report = build_career_report(data.candidate, data.job, data.match, data.job_insights, data.ml)
    urls = {r.url for step in report.learning_path for r in step.resources if r.url}
    assert urls <= allowed


def test_certifications_exclude_held_ones(sample_cv_text: str, sample_job_description: str) -> None:
    data = _career_input(sample_cv_text, sample_job_description)
    report = build_career_report(data.candidate, data.job, data.match, data.job_insights, data.ml)
    names = [c.name for c in report.certifications]
    assert "AWS Certified Developer - Associate" in names
    assert "AWS Certified Cloud Practitioner" not in names  # the candidate already holds it


def test_suitable_roles_come_from_ml(sample_cv_text: str, sample_job_description: str) -> None:
    with_ml = _career_input(sample_cv_text, sample_job_description)
    without_ml = _career_input(sample_cv_text, sample_job_description, with_ml=False)
    assert build_career_report(with_ml.candidate, with_ml.job, with_ml.match, ml=with_ml.ml).suitable_roles
    assert build_career_report(without_ml.candidate, without_ml.job, without_ml.match).suitable_roles == []


def test_cv_improvements_include_quality_issues(sample_cv_text: str, sample_job_description: str) -> None:
    data = _career_input(sample_cv_text, sample_job_description)
    report = build_career_report(data.candidate, data.job, data.match)
    assert any("Northwind" in item.suggestion for item in report.cv_improvements)


def test_agent_uses_ai_narrative(sample_cv_text: str, sample_job_description: str) -> None:
    ai = FakeAIService()
    report = asyncio.run(CareerAgent(ai).run(_career_input(sample_cv_text, sample_job_description)))  # type: ignore[arg-type]
    assert report.narrative_source == "ai"
    assert report.summary.startswith("You are a solid backend engineer")
    prompt = ai.calls[0]["user_content"]
    assert "alex.morgan@example.com" not in prompt  # contact data is not sent
    assert "Kubernetes" in prompt


def test_agent_falls_back_when_ai_fails(sample_cv_text: str, sample_job_description: str) -> None:
    ai = FakeAIService()
    ai.responses[CareerNarrative] = AIServiceError()
    report = asyncio.run(CareerAgent(ai).run(_career_input(sample_cv_text, sample_job_description)))  # type: ignore[arg-type]
    assert report.narrative_source == "rule_based"
    assert "Kubernetes" in report.summary
    assert report.action_plan
