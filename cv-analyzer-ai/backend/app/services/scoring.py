"""Deterministic, reproducible CV/job match scoring.

Scoring model
-------------
Each criterion yields a fulfilment ratio between 0 and 1:

| Criterion         | Weight | Ratio                                                         |
|-------------------|--------|---------------------------------------------------------------|
| Required skills   | 50 %   | matched required skills / total required skills               |
| Experience        | 20 %   | min(candidate years / required years, 1)                      |
| Education         | 10 %   | 1 if level met, 0.5 if lower degree present, 0 if none        |
| Certifications    | 10 %   | matched required certifications / total required certs        |
| Preferred skills  | 10 %   | matched preferred skills / total preferred skills             |

A criterion the job does not define (e.g. no certifications requested) is
"not applicable": its weight is redistributed proportionally over the
applicable criteria so the candidate is neither rewarded nor penalised for it.

    overall = sum(weight_i * ratio_i for applicable i) / sum(weight_i for applicable i) * 100

The same structured inputs always produce the same score.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.models.analysis import EducationAnalysis, ExperienceAnalysis, ScoreComponent, ScoreKey
from app.models.candidate import CandidateProfile, DegreeLevel
from app.models.job import JobRequirements

WEIGHTS: dict[ScoreKey, float] = {
    "required_skills": 50.0,
    "experience": 20.0,
    "education": 10.0,
    "certifications": 10.0,
    "preferred_skills": 10.0,
}

LABELS: dict[ScoreKey, str] = {
    "required_skills": "Required skills",
    "experience": "Experience",
    "education": "Education",
    "certifications": "Certifications",
    "preferred_skills": "Preferred skills",
}

DEGREE_RANK: dict[DegreeLevel, int] = {
    "none": 0,
    "other": 1,
    "high_school": 1,
    "associate": 2,
    "bachelor": 3,
    "master": 4,
    "doctorate": 5,
}

DEGREE_LABEL: dict[DegreeLevel, str] = {
    "none": "None",
    "other": "Other",
    "high_school": "High school",
    "associate": "Associate degree",
    "bachelor": "Bachelor's degree",
    "master": "Master's degree",
    "doctorate": "Doctorate",
}

# Canonical spellings for common technology aliases (after normalisation).
ALIASES: dict[str, str] = {
    "js": "javascript",
    "ecmascript": "javascript",
    "ts": "typescript",
    "node": "nodejs",
    "node js": "nodejs",
    "reactjs": "react",
    "react js": "react",
    "vuejs": "vue",
    "vue js": "vue",
    "angularjs": "angular",
    "angular js": "angular",
    "nextjs": "next",
    "next js": "next",
    "postgres": "postgresql",
    "postgre sql": "postgresql",
    "mongo": "mongodb",
    "ms sql": "sql server",
    "mssql": "sql server",
    "microsoft sql server": "sql server",
    "k8s": "kubernetes",
    "amazon web services": "aws",
    "google cloud platform": "gcp",
    "google cloud": "gcp",
    "microsoft azure": "azure",
    "golang": "go",
    "c sharp": "c#",
    "csharp": "c#",
    "dotnet": "net",
    "net core": "net",
    "asp net core": "asp net",
    "restful api": "rest api",
    "restful apis": "rest api",
    "rest apis": "rest api",
    "restful services": "rest api",
    "restful web services": "rest api",
    "rest": "rest api",
    "restful": "rest api",
    "ci cd": "ci/cd",
    "continuous integration": "ci/cd",
    "gitlab ci": "gitlab ci/cd",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "nlp": "natural language processing",
    "sklearn": "scikit learn",
    "py": "python",
    "tf": "tensorflow",
    "unit testing": "unit tests",
}

# A candidate skill (key) that implies another skill (values).
IMPLIES: dict[str, tuple[str, ...]] = {
    "postgresql": ("sql",),
    "mysql": ("sql",),
    "sql server": ("sql",),
    "sqlite": ("sql",),
    "oracle database": ("sql",),
    "mariadb": ("sql",),
    "typescript": ("javascript",),
    "django": ("python",),
    "flask": ("python",),
    "fastapi": ("python",),
    "spring boot": ("java",),
    "github actions": ("ci/cd",),
    "gitlab ci/cd": ("ci/cd",),
    "jenkins": ("ci/cd",),
    "eks": ("aws", "kubernetes"),
    "aws lambda": ("aws",),
}


def normalize_skill(value: str) -> str:
    text = value.lower().strip()
    text = text.replace("&", " and ")
    text = re.sub(r"\(.*?\)", " ", text)  # drop parentheticals, e.g. "Python (advanced)"
    text = re.sub(r"\.js\b", "js", text)  # "node.js" -> "nodejs"
    text = re.sub(r"[^a-z0-9+#/ ]+", " ", text)
    text = re.sub(r"\s*/\s*", "/", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+\d+(\.\d+)*(\s*\+)?$", "", text)  # trailing versions: "python 3", "java 17+"
    return ALIASES.get(text, text)


def _variants(normalized: str) -> set[str]:
    variants = {normalized}
    if len(normalized) > 3 and normalized.endswith("s") and not normalized.endswith("ss"):
        variants.add(normalized[:-1])
    return variants


@dataclass(frozen=True)
class SkillIndex:
    """Candidate skills indexed for exact, alias, implied and whole-phrase containment matching."""

    exact: frozenset[str]
    phrases: tuple[str, ...]

    @classmethod
    def build(cls, skills: Iterable[str]) -> "SkillIndex":
        exact: set[str] = set()
        phrases: list[str] = []
        for skill in skills:
            if not skill or not skill.strip():
                continue
            normalized = normalize_skill(skill)
            if not normalized:
                continue
            phrases.append(normalized)
            exact |= _variants(normalized)
            for implied in IMPLIES.get(normalized, ()):
                exact |= _variants(implied)
        return cls(frozenset(exact), tuple(phrases))

    def contains(self, requirement: str) -> bool:
        normalized = normalize_skill(requirement)
        if not normalized:
            return False
        if _variants(normalized) & self.exact:
            return True
        # Whole-phrase containment: requirement "AWS" matches candidate "AWS Lambda",
        # but "Java" does not match "JavaScript".
        pattern = re.compile(rf"(^|[ /]){re.escape(normalized)}($|[ /])")
        return any(pattern.search(phrase) for phrase in self.phrases)


def candidate_skill_pool(candidate: CandidateProfile) -> list[str]:
    pool: list[str] = [
        *candidate.skills,
        *candidate.programming_languages,
        *candidate.frameworks,
        *candidate.databases,
        *candidate.tools,
    ]
    for experience in candidate.experience:
        pool.extend(experience.technologies)
    for project in candidate.projects:
        pool.extend(project.technologies)
    return pool


def dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        key = normalize_skill(cleaned)
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def split_matches(requirements: Iterable[str], index: SkillIndex) -> tuple[list[str], list[str]]:
    matched: list[str] = []
    missing: list[str] = []
    for requirement in dedupe(requirements):
        (matched if index.contains(requirement) else missing).append(requirement)
    return matched, missing


_DEGREE_KEYWORDS: tuple[tuple[DegreeLevel, tuple[str, ...]], ...] = (
    ("doctorate", ("phd", "ph.d", "doctor", "doctorate", "dphil")),
    ("master", ("master", "msc", "m.sc", "m.s.", "mba", "meng", "m.eng", "ma ")),
    ("bachelor", ("bachelor", "bsc", "b.sc", "b.s.", "beng", "b.eng", "ba ", "b.a.", "undergraduate", "licence")),
    ("associate", ("associate",)),
    ("high_school", ("high school", "secondary", "a-level", "baccalaureate", "ged")),
)


def infer_degree_level(text: str | None) -> DegreeLevel | None:
    if not text:
        return None
    lowered = f"{text.lower()} "
    for level, keywords in _DEGREE_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return level
    return None


@dataclass(frozen=True)
class DeterministicMatch:
    overall_score: float
    components: list[ScoreComponent]
    matched_skills: list[str]
    missing_required_skills: list[str]
    matched_preferred_skills: list[str]
    missing_preferred_skills: list[str]
    matched_certifications: list[str]
    missing_certifications: list[str]
    experience: ExperienceAnalysis
    education: EducationAnalysis
    certification_match: bool | None


def _ratio(matched: int, total: int) -> float:
    return matched / total if total else 0.0


def _experience(candidate: CandidateProfile, job: JobRequirements) -> tuple[ExperienceAnalysis, bool, float]:
    candidate_years = candidate.total_experience_years
    required_years = job.required_experience_years
    if required_years is None:
        summary = "The job does not state a minimum experience requirement."
        return ExperienceAnalysis(
            candidate_years=candidate_years, required_years=None, satisfied=True, summary=summary
        ), False, 0.0
    if required_years <= 0:
        ratio = 1.0
    elif candidate_years is None:
        ratio = 0.0
    else:
        ratio = min(candidate_years / required_years, 1.0)
    satisfied = ratio >= 1.0
    if candidate_years is None:
        summary = f"The job requires {required_years:g}+ years, but the CV does not show measurable experience."
    elif satisfied:
        summary = f"{candidate_years:g} years of experience meets the {required_years:g}+ year requirement."
    else:
        summary = (
            f"{candidate_years:g} years of experience is {required_years - candidate_years:g} "
            f"year(s) short of the {required_years:g}+ year requirement."
        )
    return ExperienceAnalysis(
        candidate_years=candidate_years, required_years=required_years, satisfied=satisfied, summary=summary
    ), True, ratio


def _education(candidate: CandidateProfile, job: JobRequirements) -> tuple[EducationAnalysis, bool, float]:
    candidate_levels: list[DegreeLevel] = []
    descriptions: list[str] = []
    for entry in candidate.education:
        level = entry.degree_level or infer_degree_level(entry.degree)
        if level:
            candidate_levels.append(level)
        text = ", ".join(part for part in (entry.degree, entry.field_of_study, entry.institution) if part)
        if text:
            descriptions.append(text)

    highest = max(candidate_levels, key=lambda lvl: DEGREE_RANK[lvl]) if candidate_levels else None
    required_level = job.minimum_education_level
    if required_level is None:
        inferred = [lvl for lvl in (infer_degree_level(req) for req in job.education_requirements) if lvl]
        required_level = min(inferred, key=lambda lvl: DEGREE_RANK[lvl]) if inferred else None
    if required_level == "none":
        required_level = None

    has_requirement = required_level is not None or bool(job.education_requirements)
    highest_label = DEGREE_LABEL[highest] if highest else None
    required_label = DEGREE_LABEL[required_level] if required_level else None

    if not has_requirement:
        return EducationAnalysis(
            candidate_education=descriptions,
            candidate_highest_level=highest_label,
            requirements=[],
            required_level=None,
            has_requirement=False,
            satisfied=None,
            summary="The job does not state an education requirement.",
        ), False, 0.0

    has_any_education = bool(candidate.education)
    if required_level is None:
        # A requirement exists but no degree level could be determined: any listed education satisfies it.
        ratio = 1.0 if has_any_education else 0.0
    elif highest is not None and DEGREE_RANK[highest] >= DEGREE_RANK[required_level]:
        ratio = 1.0
    elif has_any_education:
        ratio = 0.5
    else:
        ratio = 0.0

    satisfied = ratio >= 1.0
    if satisfied:
        summary = "The candidate's education meets the stated requirement."
    elif has_any_education:
        summary = f"The job asks for {required_label or 'a specific degree'}; the candidate's highest level is {highest_label or 'unclear'}."
    else:
        summary = "The job states an education requirement, but no education is listed in the CV."
    return EducationAnalysis(
        candidate_education=descriptions,
        candidate_highest_level=highest_label,
        requirements=job.education_requirements,
        required_level=required_label,
        has_requirement=True,
        satisfied=satisfied,
        summary=summary,
    ), True, ratio


def calculate_match(candidate: CandidateProfile, job: JobRequirements) -> DeterministicMatch:
    skill_index = SkillIndex.build(candidate_skill_pool(candidate))
    matched_required, missing_required = split_matches(job.required_skills, skill_index)
    matched_preferred, missing_preferred = split_matches(job.preferred_skills, skill_index)

    cert_index = SkillIndex.build(candidate.certifications)
    matched_certs, missing_certs = split_matches(job.certifications, cert_index)

    experience, exp_applicable, exp_ratio = _experience(candidate, job)
    education, edu_applicable, edu_ratio = _education(candidate, job)

    required_total = len(matched_required) + len(missing_required)
    preferred_total = len(matched_preferred) + len(missing_preferred)
    cert_total = len(matched_certs) + len(missing_certs)

    raw: dict[ScoreKey, tuple[bool, float, str]] = {
        "required_skills": (
            required_total > 0,
            _ratio(len(matched_required), required_total),
            f"{len(matched_required)} of {required_total} required skills found."
            if required_total
            else "No required skills listed.",
        ),
        "experience": (exp_applicable, exp_ratio, experience.summary),
        "education": (edu_applicable, edu_ratio, education.summary),
        "certifications": (
            cert_total > 0,
            _ratio(len(matched_certs), cert_total),
            f"{len(matched_certs)} of {cert_total} required certifications found."
            if cert_total
            else "No certifications required.",
        ),
        "preferred_skills": (
            preferred_total > 0,
            _ratio(len(matched_preferred), preferred_total),
            f"{len(matched_preferred)} of {preferred_total} preferred skills found."
            if preferred_total
            else "No preferred skills listed.",
        ),
    }

    applicable_weight = sum(WEIGHTS[key] for key, (applicable, _, _) in raw.items() if applicable)
    components: list[ScoreComponent] = []
    total = 0.0
    for key, (applicable, ratio, details) in raw.items():
        effective = WEIGHTS[key] / applicable_weight * 100 if applicable and applicable_weight else 0.0
        points = effective * ratio
        total += points
        components.append(
            ScoreComponent(
                key=key,
                label=LABELS[key],
                weight=WEIGHTS[key],
                applicable=applicable,
                score=round(ratio, 4),
                effective_weight=round(effective, 2),
                points=round(points, 2),
                details=details,
            )
        )

    return DeterministicMatch(
        overall_score=round(total, 1),
        components=components,
        matched_skills=matched_required,
        missing_required_skills=missing_required,
        matched_preferred_skills=matched_preferred,
        missing_preferred_skills=missing_preferred,
        matched_certifications=matched_certs,
        missing_certifications=missing_certs,
        experience=experience,
        education=education,
        certification_match=(len(missing_certs) == 0) if cert_total else None,
    )
