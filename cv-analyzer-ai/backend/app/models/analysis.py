"""Matching, agent status and API response models."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.candidate import CandidateProfile, CVValidationReport
from app.models.career import CareerReport
from app.models.job import JobInsights, JobRequirements
from app.models.ml import MLAnalysis
from app.models.report import ReportManifest

AgentState = Literal["pending", "running", "completed", "failed", "skipped"]
ScoreKey = Literal["required_skills", "experience", "education", "certifications", "preferred_skills"]


class ScoreComponent(BaseModel):
    key: ScoreKey
    label: str
    weight: float = Field(description="Nominal weight in percent (all weights sum to 100).")
    applicable: bool = Field(description="False when the job does not define this criterion.")
    score: float = Field(ge=0, le=1, description="Criterion fulfilment ratio between 0 and 1.")
    effective_weight: float = Field(description="Weight after redistributing non-applicable criteria.")
    points: float = Field(description="Contribution to the overall score (effective_weight * score).")
    details: str


class ExperienceAnalysis(BaseModel):
    candidate_years: float | None
    required_years: float | None
    satisfied: bool
    summary: str


class EducationAnalysis(BaseModel):
    candidate_education: list[str]
    candidate_highest_level: str | None
    requirements: list[str]
    required_level: str | None
    has_requirement: bool
    satisfied: bool | None
    summary: str


class MatchNarrative(BaseModel):
    """AI-written explanation of the deterministic match result (Matching Agent output)."""

    summary: str = Field(description="Two to four sentence overview of the fit, consistent with the given score.")
    strengths: list[str] = Field(description="Candidate strengths relevant to this job, grounded in the data.")
    gaps: list[str] = Field(description="Gaps between the candidate and the job requirements.")
    recommendations: list[str] = Field(
        description="Actionable recommendations to improve the CV / fit, most important first."
    )


class MatchAnalysis(BaseModel):
    overall_match_score: float = Field(ge=0, le=100)
    matched_skills: list[str]
    missing_required_skills: list[str]
    matched_preferred_skills: list[str]
    missing_preferred_skills: list[str]
    experience_match: bool
    education_match: bool | None
    certification_match: bool | None
    matched_certifications: list[str]
    missing_certifications: list[str]
    experience_analysis: ExperienceAnalysis
    education_analysis: EducationAnalysis
    score_breakdown: list[ScoreComponent]
    summary: str
    strengths: list[str]
    gaps: list[str]
    recommendations: list[str]


class AgentStatus(BaseModel):
    agent: str
    status: AgentState
    message: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error: str | None = None


class DocumentInfo(BaseModel):
    filename: str
    file_type: Literal["pdf", "docx"]
    size_bytes: int
    page_count: int | None
    character_count: int


class AnalysisResult(BaseModel):
    candidate: CandidateProfile
    job: JobRequirements
    match: MatchAnalysis
    agent_statuses: list[AgentStatus]
    document: DocumentInfo
    model: str
    processing_time: float = Field(description="Total processing time in seconds.")
    # Added by the 6-agent upgrade. Optional so older clients/payloads stay valid, and so a
    # non-critical agent (ML, Career, Export) can fail without failing the whole analysis.
    cv_validation: CVValidationReport | None = None
    job_insights: JobInsights | None = None
    ml_analysis: MLAnalysis | None = None
    career_report: CareerReport | None = None
    report: ReportManifest | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    ai_configured: bool
    model: str


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
    agent_statuses: list[AgentStatus] | None = None
    request_id: str | None = None
