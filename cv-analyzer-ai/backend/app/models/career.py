"""Recommendation and Career Development Agent (Agent 5) data contracts."""

from typing import Literal

from pydantic import BaseModel, Field

Priority = Literal["high", "medium", "low"]
GapSource = Literal["required_skill", "preferred_skill", "certification", "experience", "education", "ml_keyword"]
Phase = Literal["immediate", "short_term", "long_term"]


class SkillGap(BaseModel):
    skill: str
    priority: Priority
    source: GapSource
    reason: str


class LearningResource(BaseModel):
    title: str
    kind: Literal["documentation", "course", "certification", "practice"]
    url: str | None = None


class LearningStep(BaseModel):
    order: int
    skill: str
    phase: Phase
    action: str
    resources: list[LearningResource]


class CertificationSuggestion(BaseModel):
    name: str
    reason: str


class CVImprovement(BaseModel):
    area: str
    suggestion: str
    priority: Priority


class RoleSuggestion(BaseModel):
    title: str
    family: str
    similarity: float
    rationale: str
    skills_to_learn: list[str]


class CareerNarrative(BaseModel):
    """LLM-written part of the career report (grounded in the computed facts)."""

    summary: str = Field(description="Three to five sentence personalised career assessment.")
    action_plan: list[str] = Field(description="Four to seven concrete next steps, most impactful first.")


class CareerReport(BaseModel):
    skill_gaps: list[SkillGap]
    learning_path: list[LearningStep]
    certifications: list[CertificationSuggestion]
    cv_improvements: list[CVImprovement]
    suitable_roles: list[RoleSuggestion]
    summary: str
    action_plan: list[str]
    narrative_source: Literal["ai", "rule_based"] = Field(
        description="'ai' if Claude wrote summary/action_plan; 'rule_based' if the deterministic fallback was used."
    )
