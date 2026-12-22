"""Deterministic classification of job requirements by type and importance (used by Agent 2).

Importance rules (transparent and reproducible):

| Requirement                                  | Importance |
|----------------------------------------------|------------|
| Required skill mentioned 2+ times or in title | critical   |
| Required skill                               | high       |
| Mandatory education requirement              | critical   |
| Required certification / minimum experience  | high       |
| Preferred skill, non-mandatory education,    | medium     |
| spoken language, soft skill mentioned 2+     |            |
| Technology only mentioned, other soft skills | low        |
"""

import re
from collections import Counter

from app.models.job import (
    ClassifiedRequirement,
    JobAnalysisResult,
    JobInsights,
    JobRequirements,
    RequirementCategory,
    RequirementImportance,
)
from app.services.scoring import ALIASES, dedupe, normalize_skill

IMPORTANCE_RANK: dict[RequirementImportance, int] = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def count_mentions(term: str, text: str) -> int:
    """Whole-word, case-insensitive occurrences of a term or any of its known aliases."""
    lowered = text.lower()
    normalized = normalize_skill(term)
    spellings = {term.lower().strip()} | {alias for alias, canonical in ALIASES.items() if canonical == normalized}
    count = 0
    for spelling in spellings:
        if not spelling:
            continue
        pattern = rf"(?<![a-z0-9]){re.escape(spelling)}(?![a-z0-9])"
        count += len(re.findall(pattern, lowered))
    return count


def _in_title(term: str, title: str | None) -> bool:
    if not title:
        return False
    return count_mentions(term, title) > 0


def classify_job(job: JobRequirements, job_description: str) -> JobAnalysisResult:
    data = job.model_copy(deep=True)
    corrections: list[str] = []

    # A skill must not be both required and preferred; required wins.
    required = dedupe(data.required_skills)
    required_keys = {normalize_skill(skill) for skill in required}
    preferred_all = dedupe(data.preferred_skills)
    preferred = [skill for skill in preferred_all if normalize_skill(skill) not in required_keys]
    if len(required) < len(data.required_skills) or len(preferred_all) < len(data.preferred_skills):
        corrections.append("Removed duplicate skills from the requirement lists.")
    if len(preferred) < len(preferred_all):
        corrections.append(
            f"Removed {len(preferred_all) - len(preferred)} skill(s) listed as both required and preferred "
            "from the preferred list."
        )
    data.required_skills, data.preferred_skills = required, preferred

    items: list[ClassifiedRequirement] = []

    def add(
        name: str,
        category: RequirementCategory,
        importance: RequirementImportance,
        source: str,
        reason: str,
    ) -> None:
        items.append(
            ClassifiedRequirement(
                name=name,
                category=category,
                importance=importance,
                source=source,  # type: ignore[arg-type]
                mentions=count_mentions(name, job_description),
                reason=reason,
            )
        )

    for skill in required:
        mentions = count_mentions(skill, job_description)
        if _in_title(skill, data.job_title):
            add(skill, "technical_skill", "critical", "required", "Required and part of the job title.")
        elif mentions >= 2:
            add(skill, "technical_skill", "critical", "required", f"Required and mentioned {mentions} times.")
        else:
            add(skill, "technical_skill", "high", "required", "Listed as a required skill.")
    for skill in preferred:
        add(skill, "technical_skill", "medium", "preferred", "Listed as nice to have.")

    listed = required_keys | {normalize_skill(skill) for skill in preferred}
    for tech in dedupe(data.technologies):
        if normalize_skill(tech) not in listed:
            add(tech, "technical_skill", "low", "mentioned", "Mentioned in the description but not listed as a requirement.")

    for cert in dedupe(data.certifications):
        add(cert, "certification", "high", "required", "Certification requested by the job.")
    if data.required_experience_years is not None:
        add(
            f"{data.required_experience_years:g}+ years of experience",
            "experience",
            "high",
            "required",
            "Minimum experience stated in the job description.",
        )
    for requirement in data.education_requirements:
        if data.education_mandatory:
            add(requirement, "education", "critical", "required", "Education stated as mandatory.")
        else:
            add(requirement, "education", "medium", "preferred", "Education requested, but alternatives are accepted.")
    for language in dedupe(data.languages):
        add(language, "language", "medium", "required", "Spoken language required by the job.")
    for soft in dedupe(data.soft_skills):
        mentions = count_mentions(soft, job_description)
        if mentions >= 2:
            add(soft, "soft_skill", "medium", "mentioned", f"Soft skill mentioned {mentions} times.")
        else:
            add(soft, "soft_skill", "low", "mentioned", "Soft skill mentioned in the description.")

    items.sort(key=lambda item: IMPORTANCE_RANK[item.importance])
    importance_counts = Counter(item.importance for item in items)
    category_counts = Counter(item.category for item in items)
    return JobAnalysisResult(
        requirements=data,
        insights=JobInsights(
            requirements=items,
            importance_counts={level: importance_counts.get(level, 0) for level in IMPORTANCE_RANK},
            category_counts=dict(category_counts),
            corrections=corrections,
        ),
    )
