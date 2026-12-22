"""Candidate-side models produced by the CV Analyzer Agent."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DegreeLevel = Literal["none", "high_school", "associate", "bachelor", "master", "doctorate", "other"]

CVIssueCategory = Literal[
    "contact_information",
    "skills",
    "descriptions",
    "achievements",
    "job_titles",
    "dates",
    "formatting",
    "structure",
    "other",
]

IssueSeverity = Literal["low", "medium", "high"]


class Experience(BaseModel):
    model_config = ConfigDict(extra="ignore")

    job_title: str | None = Field(default=None, description="Job title exactly as written in the CV.")
    company: str | None = Field(default=None, description="Employer name.")
    location: str | None = None
    start_date: str | None = Field(default=None, description="Start date as written, e.g. '2021-03' or 'Mar 2021'.")
    end_date: str | None = Field(default=None, description="End date as written, or null when ongoing/unknown.")
    is_current: bool = Field(default=False, description="True if this is the current position.")
    duration_years: float | None = Field(
        default=None, description="Duration of this role in years, computed from the dates; null if dates are missing."
    )
    description: str | None = Field(default=None, description="Short summary of responsibilities.")
    achievements: list[str] = Field(default_factory=list, description="Concrete achievements stated for this role.")
    technologies: list[str] = Field(default_factory=list, description="Technologies used in this role.")


class Education(BaseModel):
    model_config = ConfigDict(extra="ignore")

    degree: str | None = Field(default=None, description="Degree name as written, e.g. 'BSc Computer Science'.")
    degree_level: DegreeLevel | None = Field(default=None, description="Normalized level of the degree.")
    field_of_study: str | None = None
    institution: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    grade: str | None = None


class Project(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    description: str | None = None
    technologies: list[str] = Field(default_factory=list)
    url: str | None = None


class CVQualityIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    category: CVIssueCategory
    severity: IssueSeverity
    description: str = Field(description="What is wrong, referring only to the CV content.")
    suggestion: str = Field(description="Concrete, actionable fix.")


class CandidateProfile(BaseModel):
    """Structured representation of a CV."""

    model_config = ConfigDict(extra="ignore")

    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    summary: str | None = Field(default=None, description="Professional summary, from the CV or condensed from it.")
    skills: list[str] = Field(
        default_factory=list,
        description="All hard skills, using canonical names (e.g. 'JavaScript', 'PostgreSQL', 'REST API', 'CI/CD').",
    )
    programming_languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    soft_skills: list[str] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    total_experience_years: float | None = Field(
        default=None,
        description="Total professional experience in years, merging overlapping periods; null if not determinable.",
    )
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list, description="Spoken languages, with level if stated.")
    projects: list[Project] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list, description="Notable achievements across the CV.")
    cv_quality_issues: list[CVQualityIssue] = Field(default_factory=list)


# --- CV Parsing Agent output (Agent 1) ------------------------------------------

CVSection = Literal["contact", "summary", "skills", "experience", "education", "certifications", "languages"]


class CVValidationReport(BaseModel):
    """Deterministic checks the CV Parsing Agent runs on the AI-extracted profile.

    Not part of the LLM output schema: it is computed in Python after extraction.
    """

    completeness_score: float = Field(ge=0, le=100, description="Weighted share of standard CV sections present.")
    present_sections: list[CVSection]
    missing_sections: list[CVSection]
    corrections: list[str] = Field(description="Automatic fixes applied to the extracted data.")
    warnings: list[str] = Field(description="Problems found that could not be fixed automatically.")
    computed_experience_years: float | None = Field(
        description="Experience recomputed from parseable role dates (overlaps merged); null if not computable."
    )


class CVParsingResult(BaseModel):
    profile: CandidateProfile
    validation: CVValidationReport
