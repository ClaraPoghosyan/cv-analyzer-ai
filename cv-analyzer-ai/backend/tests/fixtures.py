"""Test helpers: document builders and a fake AI service with canned (fictional) agent output."""

import io
from typing import Any, TypeVar

import docx
import pymupdf
from pydantic import BaseModel

from app.models.analysis import MatchNarrative
from app.models.career import CareerNarrative
from app.models.candidate import CandidateProfile, CVQualityIssue, Education, Experience, Project
from app.models.job import JobRequirements

T = TypeVar("T", bound=BaseModel)


def build_pdf(text: str) -> bytes:
    document = pymupdf.open()
    lines = text.splitlines()
    per_page = 50
    for start in range(0, max(len(lines), 1), per_page):
        page = document.new_page()
        page.insert_text((50, 60), "\n".join(lines[start : start + per_page]), fontsize=10)
    data = document.tobytes()
    document.close()
    return data


def build_docx(text: str) -> bytes:
    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Availability"
    table.rows[0].cells[1].text = "Immediate"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def sample_candidate() -> CandidateProfile:
    return CandidateProfile(
        full_name="Alex Morgan",
        email="alex.morgan@example.com",
        phone="+1 555 0100",
        location="Springfield, USA",
        summary="Backend engineer with 4 years of experience building REST APIs in Python.",
        skills=["Python", "SQL", "JavaScript", "FastAPI", "Django", "PostgreSQL", "Redis", "Git", "Docker",
                "GitHub Actions", "REST API"],
        programming_languages=["Python", "SQL", "JavaScript"],
        frameworks=["FastAPI", "Django", "Flask"],
        databases=["PostgreSQL", "Redis"],
        tools=["Git", "Docker", "GitHub Actions", "Linux", "pytest"],
        experience=[
            Experience(
                job_title="Software Engineer",
                company="Brightleaf Analytics",
                start_date="2022-03",
                end_date=None,
                is_current=True,
                duration_years=2.5,
                achievements=["Reduced API response time by 35%"],
                technologies=["FastAPI", "Redis", "Docker"],
            ),
            Experience(
                job_title="Junior Python Developer",
                company="Northwind Digital",
                start_date="2020-01",
                end_date="2022-02",
                duration_years=2.1,
                technologies=["Django", "PostgreSQL"],
            ),
        ],
        total_experience_years=4.0,
        education=[
            Education(degree="BSc Computer Science", degree_level="bachelor", institution="State University")
        ],
        certifications=["AWS Certified Cloud Practitioner"],
        languages=["English", "Spanish"],
        projects=[Project(name="Open Recipes API", technologies=["FastAPI", "PostgreSQL"])],
        achievements=["Reduced API response time by 35%"],
        cv_quality_issues=[
            CVQualityIssue(
                category="descriptions",
                severity="medium",
                description="The Northwind Digital role lists duties without outcomes.",
                suggestion="Add measurable results to the Northwind Digital bullet points.",
            )
        ],
    )


def sample_job() -> JobRequirements:
    return JobRequirements(
        job_title="Senior Python Backend Engineer",
        company="Lakeside Software Co.",
        seniority="senior",
        required_skills=["Python", "FastAPI", "SQL", "PostgreSQL", "Docker", "Kubernetes", "AWS", "Git", "CI/CD"],
        preferred_skills=["Terraform", "Kafka", "Redis"],
        required_experience_years=5,
        education_requirements=["Bachelor's degree in Computer Science or a related field"],
        minimum_education_level="bachelor",
        certifications=["AWS Certified Developer - Associate"],
        responsibilities=["Design and maintain REST APIs"],
        languages=["English"],
        technologies=["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "AWS"],
        soft_skills=["Communication", "Mentoring"],
    )


def sample_career_narrative() -> CareerNarrative:
    return CareerNarrative(
        summary="You are a solid backend engineer; closing the Kubernetes and AWS gaps is the main step.",
        action_plan=["Learn Kubernetes basics", "Prepare for the AWS Certified Developer - Associate exam"],
    )


def sample_narrative() -> MatchNarrative:
    return MatchNarrative(
        summary="Strong Python backend profile with a few infrastructure gaps.",
        strengths=["Production FastAPI experience"],
        gaps=["No Kubernetes experience listed"],
        recommendations=["Highlight AWS-related work", "Gain hands-on Kubernetes experience"],
    )


class FakeAIService:
    """Stands in for AIService; returns canned output keyed by the requested model type."""

    model = "fake-model"

    def __init__(self, responses: dict[type[BaseModel], BaseModel | Exception] | None = None) -> None:
        self.responses: dict[type[BaseModel], BaseModel | Exception] = responses or {
            CandidateProfile: sample_candidate(),
            JobRequirements: sample_job(),
            MatchNarrative: sample_narrative(),
            CareerNarrative: sample_career_narrative(),
        }
        self.calls: list[dict[str, Any]] = []

    async def generate_structured(
        self, *, agent_name: str, system_prompt: str, user_content: str, output_model: type[T], max_tokens: int | None = None
    ) -> T:
        self.calls.append({"agent": agent_name, "system_prompt": system_prompt, "user_content": user_content})
        response = self.responses[output_model]
        if isinstance(response, Exception):
            raise response
        assert isinstance(response, output_model)
        return response

    async def close(self) -> None:
        return None
