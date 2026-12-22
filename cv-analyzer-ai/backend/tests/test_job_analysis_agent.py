"""Agent 2 - Job Description Analysis Agent: AI extraction + importance classification."""

import asyncio

from app.agents.job_analysis_agent import JobAnalysisAgent
from app.models.job import JobAnalysisResult, JobRequirements
from app.services.job_insights import classify_job, count_mentions
from tests.fixtures import FakeAIService, sample_job


def test_count_mentions_whole_words_and_aliases() -> None:
    text = "We use Postgres daily. PostgreSQL experience required. Java, not JavaScript."
    assert count_mentions("PostgreSQL", text) == 2  # "Postgres" alias + exact
    assert count_mentions("Java", text) == 1  # does not match inside "JavaScript"


def test_classification_rules(sample_job_description: str) -> None:
    result = classify_job(sample_job(), sample_job_description)
    by_name = {item.name: item for item in result.insights.requirements}

    assert by_name["Python"].importance == "critical"  # in the job title
    assert by_name["Kubernetes"].importance == "high"
    assert by_name["Terraform"].importance == "medium" and by_name["Terraform"].source == "preferred"
    assert by_name["AWS Certified Developer - Associate"].category == "certification"
    assert by_name["5+ years of experience"].importance == "high"
    assert by_name["Communication"].category == "soft_skill"
    # Sorted most important first.
    ranks = ["critical", "high", "medium", "low"]
    order = [ranks.index(item.importance) for item in result.insights.requirements]
    assert order == sorted(order)
    assert sum(result.insights.importance_counts.values()) == len(result.insights.requirements)


def test_skill_in_both_lists_stays_required_only() -> None:
    job = JobRequirements(required_skills=["Docker", "docker"], preferred_skills=["Docker", "Kafka"])
    result = classify_job(job, "Docker and Kafka")
    assert result.requirements.required_skills == ["Docker"]
    assert result.requirements.preferred_skills == ["Kafka"]
    assert result.insights.corrections


def test_mentioned_only_technology_is_low_and_mandatory_education_critical() -> None:
    job = JobRequirements(
        required_skills=["Go"],
        technologies=["Go", "gRPC"],
        education_requirements=["MSc in Computer Science"],
        education_mandatory=True,
    )
    result = classify_job(job, "Go services using gRPC.")
    by_name = {item.name: item for item in result.insights.requirements}
    assert by_name["gRPC"].importance == "low" and by_name["gRPC"].source == "mentioned"
    assert by_name["MSc in Computer Science"].importance == "critical"


def test_agent_output(sample_job_description: str) -> None:
    ai = FakeAIService()
    result = asyncio.run(JobAnalysisAgent(ai).run(sample_job_description))  # type: ignore[arg-type]
    assert isinstance(result, JobAnalysisResult)
    assert ai.calls[0]["agent"] == "Job Description Analysis Agent"
    assert result.insights.requirements
