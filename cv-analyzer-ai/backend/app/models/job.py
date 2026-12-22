"""Job-side models produced by the Job Analyzer Agent."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.candidate import DegreeLevel

Seniority = Literal["intern", "junior", "mid", "senior", "lead", "principal", "manager", "director", "unspecified"]


class JobRequirements(BaseModel):
    """Structured representation of a job description."""

    model_config = ConfigDict(extra="ignore")

    job_title: str | None = None
    company: str | None = None
    location: str | None = None
    employment_type: str | None = Field(default=None, description="e.g. Full-time, Contract, Part-time.")
    seniority: Seniority | None = None
    required_skills: list[str] = Field(
        default_factory=list,
        description="Mandatory hard skills, using canonical names (e.g. 'JavaScript', 'PostgreSQL', 'REST API').",
    )
    preferred_skills: list[str] = Field(
        default_factory=list, description="Nice-to-have hard skills (plus, bonus, preferred, desirable)."
    )
    required_experience_years: float | None = Field(
        default=None, description="Minimum years of experience required; the lower bound for ranges; null if unstated."
    )
    education_requirements: list[str] = Field(default_factory=list, description="Education requirements as stated.")
    minimum_education_level: DegreeLevel | None = Field(
        default=None, description="Lowest acceptable degree level; null when no education requirement is stated."
    )
    education_mandatory: bool = Field(
        default=False, description="True only if an education requirement is stated as mandatory."
    )
    certifications: list[str] = Field(default_factory=list, description="Required certifications only.")
    responsibilities: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list, description="Spoken languages required.")
    technologies: list[str] = Field(default_factory=list, description="All technologies mentioned anywhere.")
    soft_skills: list[str] = Field(default_factory=list)


# --- Job Description Analysis Agent output (Agent 2) -----------------------------

RequirementCategory = Literal["technical_skill", "soft_skill", "certification", "education", "experience", "language"]
RequirementImportance = Literal["critical", "high", "medium", "low"]
RequirementSource = Literal["required", "preferred", "mentioned"]


class ClassifiedRequirement(BaseModel):
    name: str
    category: RequirementCategory
    importance: RequirementImportance
    source: RequirementSource = Field(description="Where the requirement came from in the extracted job profile.")
    mentions: int = Field(ge=0, description="How often the requirement is mentioned in the job description text.")
    reason: str = Field(description="Why this importance level was assigned.")


class JobInsights(BaseModel):
    """Requirements classified by importance and type (computed in Python, not by the LLM)."""

    requirements: list[ClassifiedRequirement]
    importance_counts: dict[RequirementImportance, int]
    category_counts: dict[RequirementCategory, int]
    corrections: list[str] = Field(description="Automatic fixes applied to the extracted requirements.")


class JobAnalysisResult(BaseModel):
    requirements: JobRequirements
    insights: JobInsights
