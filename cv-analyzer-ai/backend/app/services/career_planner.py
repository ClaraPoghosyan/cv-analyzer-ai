"""Deterministic career-development planning (used by Agent 5).

Everything here is computed from the outputs of Agents 1-4; nothing is invented:

* skill gaps        <- missing required/preferred skills & certifications (Agent 3), job importance
                       (Agent 2), experience/education shortfalls (Agent 3), and missing job terms
                       that are known skills (Agent 4, TF-IDF);
* learning path     <- gaps ordered by priority + curated official resources (data/learning_resources.json);
* certifications    <- certifications the job asks for + those typical of the closest ML role;
* CV improvements   <- CV quality issues (Agent 1 AI review) + validation report (Agent 1 checks);
* suitable roles    <- nearest reference roles from the ML Agent.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.ml.catalog import load_role_catalog
from app.models.analysis import MatchAnalysis
from app.models.candidate import CandidateProfile, CVValidationReport
from app.models.career import (
    CareerReport,
    CertificationSuggestion,
    CVImprovement,
    GapSource,
    LearningResource,
    LearningStep,
    Phase,
    Priority,
    RoleSuggestion,
    SkillGap,
)
from app.models.job import JobInsights, JobRequirements
from app.models.ml import MLAnalysis
from app.services.scoring import SkillIndex, normalize_skill

RESOURCES_PATH = Path(__file__).resolve().parent.parent / "data" / "learning_resources.json"
PRIORITY_RANK: dict[Priority, int] = {"high": 0, "medium": 1, "low": 2}
PHASE_FOR_PRIORITY: dict[Priority, Phase] = {"high": "immediate", "medium": "short_term", "low": "long_term"}
MAX_LEARNING_STEPS = 8
MAX_CERTIFICATIONS = 5
MAX_ROLES = 4
MAX_ML_KEYWORD_GAPS = 3
CRITICAL_SECTIONS = {"contact", "skills", "experience"}


@dataclass(frozen=True)
class ResourceEntry:
    resources: tuple[LearningResource, ...]
    certifications: tuple[str, ...]


@lru_cache
def load_learning_resources(path: Path = RESOURCES_PATH) -> dict[str, ResourceEntry]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        key: ResourceEntry(
            resources=tuple(LearningResource(**item) for item in entry.get("resources", [])),
            certifications=tuple(entry.get("certifications", [])),
        )
        for key, entry in data["skills"].items()
    }


@lru_cache
def known_skill_keys() -> frozenset[str]:
    """Normalised names of every skill the system knows (catalog skills + resource map)."""
    keys = set(load_learning_resources())
    for role in load_role_catalog().roles:
        keys.update(normalize_skill(skill) for skill in role.skills)
    return frozenset(keys)


def resources_for(skill: str) -> list[LearningResource]:
    entry = load_learning_resources().get(normalize_skill(skill))
    resources = list(entry.resources) if entry else []
    if not resources:
        resources.append(LearningResource(title=f"Official {skill} documentation", kind="documentation"))
    resources.append(
        LearningResource(title=f"Build a small portfolio project that uses {skill} and link it in your CV", kind="practice")
    )
    return resources


def _importance_lookup(insights: JobInsights | None) -> dict[str, str]:
    if insights is None:
        return {}
    return {normalize_skill(item.name): item.reason for item in insights.requirements}


def identify_skill_gaps(
    job: JobRequirements,
    match: MatchAnalysis,
    insights: JobInsights | None,
    ml: MLAnalysis | None,
) -> list[SkillGap]:
    reasons = _importance_lookup(insights)
    critical = {
        normalize_skill(item.name)
        for item in (insights.requirements if insights else [])
        if item.importance == "critical"
    }
    gaps: list[SkillGap] = []
    seen: set[str] = set()

    def add(skill: str, priority: Priority, source: GapSource, reason: str) -> None:
        key = normalize_skill(skill)
        if key and key not in seen:
            seen.add(key)
            gaps.append(SkillGap(skill=skill, priority=priority, source=source, reason=reason))

    for skill in match.missing_required_skills:
        detail = reasons.get(normalize_skill(skill), "Listed as a required skill.")
        prefix = "Critical requirement" if normalize_skill(skill) in critical else "Required by the job"
        add(skill, "high", "required_skill", f"{prefix}: {detail}")
    for cert in match.missing_certifications:
        add(cert, "high", "certification", "Certification requested by the job.")
    experience = match.experience_analysis
    if not experience.satisfied and experience.required_years is not None:
        shortfall = experience.required_years - (experience.candidate_years or 0)
        add(
            f"{shortfall:g} more year(s) of relevant experience",
            "medium",
            "experience",
            experience.summary,
        )
    if match.education_match is False:
        add(
            match.education_analysis.required_level or "Required education",
            "medium",
            "education",
            match.education_analysis.summary,
        )
    for skill in match.missing_preferred_skills:
        add(skill, "medium", "preferred_skill", reasons.get(normalize_skill(skill), "Listed as nice to have."))

    if ml is not None:
        known = known_skill_keys()
        added = 0
        for term in ml.text_similarity.missing_job_terms:
            if added >= MAX_ML_KEYWORD_GAPS:
                break
            key = normalize_skill(term.term)
            if key in known and key not in seen:
                add(
                    term.term,
                    "low",
                    "ml_keyword",
                    f"Distinctive job-description term absent from the CV (TF-IDF weight {term.weight:.2f}).",
                )
                added += 1

    gaps.sort(key=lambda gap: PRIORITY_RANK[gap.priority])
    return gaps


def build_learning_path(gaps: list[SkillGap]) -> list[LearningStep]:
    steps: list[LearningStep] = []
    for gap in gaps:
        if gap.source in ("experience", "education"):
            continue
        if gap.source == "certification":
            action = f"Prepare for the '{gap.skill}' certification requested by the job."
            resources = [LearningResource(title=gap.skill, kind="certification")]
        elif gap.source == "required_skill":
            action = f"Build hands-on experience with {gap.skill}; it is required for this job."
            resources = resources_for(gap.skill)
        elif gap.source == "preferred_skill":
            action = f"Learn the fundamentals of {gap.skill}; it would strengthen your application."
            resources = resources_for(gap.skill)
        else:
            action = f"If you have experience with {gap.skill}, state it explicitly in your CV; otherwise learn the basics."
            resources = resources_for(gap.skill)
        steps.append(
            LearningStep(
                order=len(steps) + 1,
                skill=gap.skill,
                phase=PHASE_FOR_PRIORITY[gap.priority],
                action=action,
                resources=resources,
            )
        )
        if len(steps) >= MAX_LEARNING_STEPS:
            break
    return steps


def suggest_certifications(
    candidate: CandidateProfile,
    match: MatchAnalysis,
    gaps: list[SkillGap],
    ml: MLAnalysis | None,
) -> list[CertificationSuggestion]:
    held = SkillIndex.build(candidate.certifications)
    suggestions: list[CertificationSuggestion] = []
    seen: set[str] = set()

    def add(name: str, reason: str) -> None:
        if name.lower() not in seen and not held.contains(name):
            seen.add(name.lower())
            suggestions.append(CertificationSuggestion(name=name, reason=reason))

    for cert in match.missing_certifications:
        add(cert, "Requested by the job description.")
    resources = load_learning_resources()
    for gap in gaps:
        if gap.priority == "high" and gap.source == "required_skill":
            entry = resources.get(normalize_skill(gap.skill))
            for cert in entry.certifications[:1] if entry else ():
                add(cert, f"Validates {gap.skill}, a required skill you are missing.")
    if ml is not None and ml.role_predictions:
        top = ml.role_predictions[0]
        role = next((r for r in load_role_catalog().roles if r.id == top.role_id), None)
        for cert in role.certifications if role else ():
            add(cert, f"Common for {top.title}, the reference role closest to your profile.")
    return suggestions[:MAX_CERTIFICATIONS]


_CATEGORY_AREAS = {
    "contact_information": "Contact information",
    "skills": "Skills section",
    "descriptions": "Role descriptions",
    "achievements": "Achievements",
    "job_titles": "Job titles",
    "dates": "Dates",
    "formatting": "Formatting",
    "structure": "Structure",
    "other": "General",
}


def suggest_cv_improvements(
    candidate: CandidateProfile,
    validation: CVValidationReport | None,
    match: MatchAnalysis,
    ml: MLAnalysis | None,
) -> list[CVImprovement]:
    improvements = [
        CVImprovement(area=_CATEGORY_AREAS[issue.category], suggestion=issue.suggestion, priority=issue.severity)
        for issue in candidate.cv_quality_issues
    ]
    if validation is not None:
        for section in validation.missing_sections:
            priority: Priority = "high" if section in CRITICAL_SECTIONS else "low"
            improvements.append(
                CVImprovement(area=section.capitalize(), suggestion=f"Add a {section} section to your CV.", priority=priority)
            )
        for warning in validation.warnings:
            if "differs from" in warning or "parseable" in warning:
                improvements.append(CVImprovement(area="Dates", suggestion=warning, priority="medium"))
    if ml is not None and ml.agreement is not None and not ml.agreement.consistent and match.overall_match_score >= 70:
        improvements.append(CVImprovement(area="Keywords", suggestion=ml.agreement.note, priority="medium"))
    improvements.sort(key=lambda item: PRIORITY_RANK[item.priority])
    return improvements


def suggest_roles(ml: MLAnalysis | None) -> list[RoleSuggestion]:
    if ml is None:
        return []
    roles: list[RoleSuggestion] = []
    for prediction in ml.role_predictions[:MAX_ROLES]:
        total = len(prediction.shared_skills) + len(prediction.skills_to_learn)
        shared = ", ".join(prediction.shared_skills[:4]) or "none yet"
        roles.append(
            RoleSuggestion(
                title=prediction.title,
                family=prediction.family,
                similarity=prediction.similarity,
                rationale=(
                    f"{prediction.similarity:.0%} profile similarity; you already have "
                    f"{len(prediction.shared_skills)} of {total} typical skills ({shared})."
                ),
                skills_to_learn=prediction.skills_to_learn[:5],
            )
        )
    return roles


def rule_based_narrative(
    job: JobRequirements,
    match: MatchAnalysis,
    gaps: list[SkillGap],
    roles: list[RoleSuggestion],
    steps: list[LearningStep],
    improvements: list[CVImprovement],
) -> tuple[str, list[str]]:
    title = job.job_title or "this position"
    parts = [f"Your profile meets {match.overall_match_score:.0f}% of the weighted requirements for {title}."]
    high = [gap.skill for gap in gaps if gap.priority == "high"]
    if high:
        parts.append(f"The most important gaps to close are: {', '.join(high[:4])}.")
    else:
        parts.append("No high-priority gaps were found.")
    if roles:
        parts.append(f"Your profile is closest to the '{roles[0].title}' reference role ({roles[0].family}).")
    plan = [f"{step.action}" for step in steps[:4]]
    plan.extend(f"{item.area}: {item.suggestion}" for item in improvements[:2])
    if not plan:
        plan.append("Keep your CV up to date and tailor it to each application.")
    return " ".join(parts), plan


def build_career_report(
    candidate: CandidateProfile,
    job: JobRequirements,
    match: MatchAnalysis,
    insights: JobInsights | None = None,
    ml: MLAnalysis | None = None,
    validation: CVValidationReport | None = None,
) -> CareerReport:
    gaps = identify_skill_gaps(job, match, insights, ml)
    steps = build_learning_path(gaps)
    certifications = suggest_certifications(candidate, match, gaps, ml)
    improvements = suggest_cv_improvements(candidate, validation, match, ml)
    roles = suggest_roles(ml)
    summary, plan = rule_based_narrative(job, match, gaps, roles, steps, improvements)
    return CareerReport(
        skill_gaps=gaps,
        learning_path=steps,
        certifications=certifications,
        cv_improvements=improvements,
        suitable_roles=roles,
        summary=summary,
        action_plan=plan,
        narrative_source="rule_based",
    )
