"""Deterministic validation and repair of an AI-extracted CandidateProfile (used by Agent 1).

The LLM is good at reading messy CVs but can return duplicates, malformed contact data or
inconsistent numbers. These checks run in plain Python after extraction, so the data passed
to the other agents is clean and the user can see exactly what was corrected.
"""

import re
from collections.abc import Iterable
from datetime import date

from app.models.candidate import CandidateProfile, CVParsingResult, CVSection, CVValidationReport, Experience
from app.services.scoring import dedupe

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

# Weights reflect how much a recruiter relies on each section; they sum to 100.
SECTION_WEIGHTS: dict[CVSection, float] = {
    "contact": 20,
    "skills": 25,
    "experience": 25,
    "education": 15,
    "summary": 5,
    "languages": 5,
    "certifications": 5,
}
CRITICAL_SECTIONS: tuple[CVSection, ...] = ("contact", "skills", "experience")

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_ONGOING = {"present", "current", "now", "today", "ongoing", "to date"}
MAX_PLAUSIBLE_YEARS = 60.0
EXPERIENCE_TOLERANCE_YEARS = 1.0


def parse_cv_date(value: str | None, today: date) -> date | None:
    """Parse the date formats commonly found in CVs; returns None when unparseable."""
    if not value:
        return None
    text = value.strip().lower().rstrip(".")
    if text in _ONGOING:
        return today
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})(?:[-/.]\d{1,2})?", text):
        year, month = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"(\d{1,2})[-/.](\d{4})", text):
        month, year = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"([a-z]{3,})\.?,?\s+(\d{4})", text):
        month, year = _MONTHS.get(m[1][:3], 0), int(m[2])
    elif m := re.fullmatch(r"(\d{4})", text):
        month, year = 1, int(m[1])
    else:
        return None
    if not 1 <= month <= 12 or not 1950 <= year <= today.year + 1:
        return None
    return date(year, month, 1)


def role_interval(experience: Experience, today: date) -> tuple[date, date] | None:
    start = parse_cv_date(experience.start_date, today)
    end = today if experience.is_current else parse_cv_date(experience.end_date, today)
    if start is None or end is None or end < start:
        return None
    return start, min(end, today)


def merged_years(intervals: Iterable[tuple[date, date]]) -> float:
    """Total length of the union of the intervals in years (overlapping jobs counted once)."""
    total_days = 0
    current_start: date | None = None
    current_end: date | None = None
    for start, end in sorted(intervals):
        if current_end is None or start > current_end:
            if current_start is not None and current_end is not None:
                total_days += (current_end - current_start).days
            current_start, current_end = start, end
        elif end > current_end:
            current_end = end
    if current_start is not None and current_end is not None:
        total_days += (current_end - current_start).days
    return round(total_days / 365.25, 1)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _dedupe_ci(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            result.append(cleaned)
    return result


def present_sections(profile: CandidateProfile) -> list[CVSection]:
    checks: dict[CVSection, bool] = {
        "contact": bool(profile.email or profile.phone),
        "summary": bool(profile.summary),
        "skills": bool(profile.skills),
        "experience": bool(profile.experience),
        "education": bool(profile.education),
        "certifications": bool(profile.certifications),
        "languages": bool(profile.languages),
    }
    return [section for section in SECTION_WEIGHTS if checks[section]]


def validate_candidate_profile(profile: CandidateProfile, today: date | None = None) -> CVParsingResult:
    today = today or date.today()
    data = profile.model_copy(deep=True)
    corrections: list[str] = []
    warnings: list[str] = []

    # --- Contact data ---------------------------------------------------------------
    for field in ("full_name", "email", "phone", "location", "linkedin_url", "summary"):
        setattr(data, field, _clean(getattr(data, field)))
    if data.email and not EMAIL_RE.match(data.email):
        warnings.append("The extracted email address is not valid and was discarded.")
        data.email = None
    if data.phone and len(re.sub(r"\D", "", data.phone)) < 6:
        warnings.append("The extracted phone number is too short to be valid and was discarded.")
        data.phone = None
    if data.linkedin_url and "linkedin." not in data.linkedin_url.lower():
        warnings.append("The extracted LinkedIn URL does not point to linkedin.com and was discarded.")
        data.linkedin_url = None

    # --- Skills: every categorised skill must also be in `skills`, without duplicates ----
    categorised = [*data.programming_languages, *data.frameworks, *data.databases, *data.tools]
    original_unique = dedupe(data.skills)
    merged = dedupe([*data.skills, *categorised])
    if len(original_unique) < len(data.skills):
        corrections.append(f"Removed {len(data.skills) - len(original_unique)} duplicate skill(s).")
    if len(merged) > len(original_unique):
        corrections.append(
            f"Added {len(merged) - len(original_unique)} categorised skill(s) missing from the main skill list."
        )
    data.skills = merged
    for field in ("programming_languages", "frameworks", "databases", "tools"):
        setattr(data, field, dedupe(getattr(data, field)))
    for field in ("soft_skills", "certifications", "languages", "achievements"):
        setattr(data, field, _dedupe_ci(getattr(data, field)))

    # --- Experience: per-role durations and total years --------------------------------
    intervals: list[tuple[date, date]] = []
    for experience in data.experience:
        interval = role_interval(experience, today)
        if interval:
            intervals.append(interval)
        if experience.duration_years is not None and experience.duration_years < 0:
            experience.duration_years = None
            corrections.append(f"Discarded a negative duration for '{experience.job_title or 'a role'}'.")
        if experience.duration_years is None and interval:
            experience.duration_years = merged_years([interval])
            corrections.append(f"Computed the duration of '{experience.job_title or 'a role'}' from its dates.")

    computed_total = merged_years(intervals) if intervals else None
    if data.total_experience_years is not None and not 0 <= data.total_experience_years <= MAX_PLAUSIBLE_YEARS:
        warnings.append("The extracted total experience was implausible and was discarded.")
        data.total_experience_years = None
    if data.total_experience_years is None and computed_total is not None:
        data.total_experience_years = computed_total
        corrections.append(f"Computed total experience ({computed_total:g} years) from role dates.")
    elif (
        data.total_experience_years is not None
        and computed_total is not None
        and abs(data.total_experience_years - computed_total) > EXPERIENCE_TOLERANCE_YEARS
    ):
        warnings.append(
            f"Extracted total experience ({data.total_experience_years:g} years) differs from the "
            f"{computed_total:g} years computed from role dates; please check the dates in the CV."
        )
    if data.experience and not intervals:
        warnings.append("No role has parseable start and end dates, so experience could not be verified.")

    # --- Completeness ---------------------------------------------------------------------
    present = present_sections(data)
    missing = [section for section in SECTION_WEIGHTS if section not in present]
    for section in missing:
        if section in CRITICAL_SECTIONS:
            warnings.append(f"The CV has no {section} section; downstream matching will be less reliable.")
    completeness = sum(SECTION_WEIGHTS[section] for section in present)

    return CVParsingResult(
        profile=data,
        validation=CVValidationReport(
            completeness_score=completeness,
            present_sections=present,
            missing_sections=missing,
            corrections=corrections,
            warnings=warnings,
            computed_experience_years=computed_total,
        ),
    )
