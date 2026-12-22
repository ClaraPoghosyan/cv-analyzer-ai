"""Consolidates the outputs of all agents into a renderer-neutral ReportDocument.

The PDF and DOCX renderers only know how to draw the generic blocks defined here
(paragraph, bullet list, key/value list, table, chart). Building the content once and
rendering it twice guarantees that both formats contain exactly the same information.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.export import charts
from app.models.analysis import AnalysisResult

_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(value: object) -> str:
    """Text safe for both XML-based formats (PDF markup and DOCX)."""
    if value is None:
        return ""
    return _INVALID_XML_CHARS.sub("", str(value)).strip()


@dataclass
class Paragraph:
    text: str
    muted: bool = False
    bold: bool = False  # used as an inline sub-heading


@dataclass
class BulletList:
    items: list[str]


@dataclass
class KeyValues:
    pairs: list[tuple[str, str]]


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]
    widths: list[float] | None = None  # relative column widths


@dataclass
class Chart:
    png: bytes
    caption: str


Block = Paragraph | BulletList | KeyValues | Table | Chart


@dataclass
class Section:
    title: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class ReportDocument:
    title: str
    subtitle: str
    generated_at: datetime
    score: float
    sections: list[Section]
    missing_sections: list[str]


def _years(value: float | None) -> str:
    return "Not specified" if value is None else f"{value:g} years"


def _list(values: list[str], empty: str = "None") -> str:
    return ", ".join(clean(v) for v in values if clean(v)) or empty


def build_report(result: AnalysisResult, include_charts: bool = True) -> ReportDocument:
    candidate, job, match = result.candidate, result.job, result.match
    ml, career = result.ml_analysis, result.career_report
    sections: list[Section] = []
    missing: list[str] = []

    # 1. Overview ----------------------------------------------------------------------
    overview = Section("Overview")
    pairs = [
        ("Candidate", clean(candidate.full_name) or "Not specified"),
        ("Target position", clean(job.job_title) or "Not specified"),
        ("Company", clean(job.company) or "Not specified"),
        ("Overall match score", f"{match.overall_match_score:.1f} / 100 (rule-based, weighted)"),
    ]
    if ml is not None:
        pairs.append(
            (
                "ML text similarity",
                f"{ml.text_similarity.cosine_similarity:.3f} cosine; closer than "
                f"{ml.text_similarity.percentile_vs_reference_roles:.0f}% of reference roles",
            )
        )
    pairs += [
        ("Analysed document", f"{clean(result.document.filename)} ({result.document.file_type.upper()})"),
        ("AI model", clean(result.model)),
        ("Processing time", f"{result.processing_time:.1f} s"),
    ]
    overview.blocks += [KeyValues(pairs), Paragraph(clean(match.summary))]
    sections.append(overview)

    # 2. Score breakdown ---------------------------------------------------------------
    breakdown = Section("Match score breakdown")
    if include_charts and (png := charts.score_breakdown_chart(match.score_breakdown)):
        breakdown.blocks.append(Chart(png, "Points achieved per criterion versus points available."))
    breakdown.blocks.append(
        Table(
            ["Criterion", "Weight", "Fulfilment", "Points", "Details"],
            [
                [
                    c.label,
                    f"{c.effective_weight:.1f}%" if c.applicable else "n/a",
                    f"{c.score:.0%}" if c.applicable else "n/a",
                    f"{c.points:.1f}" if c.applicable else "n/a",
                    clean(c.details),
                ]
                for c in match.score_breakdown
            ],
            widths=[1.3, 0.8, 0.9, 0.7, 3.0],
        )
    )
    breakdown.blocks.append(
        Paragraph("Criteria the job does not define are excluded and their weight is redistributed.", muted=True)
    )
    sections.append(breakdown)

    # 3. Skills --------------------------------------------------------------------------
    skills = Section("Skills comparison")
    if include_charts and (png := charts.skills_chart(match)):
        skills.blocks.append(Chart(png, "Required and preferred skills found in / missing from the CV."))
    skills.blocks.append(
        KeyValues(
            [
                ("Matched required", _list(match.matched_skills)),
                ("Missing required", _list(match.missing_required_skills)),
                ("Matched preferred", _list(match.matched_preferred_skills)),
                ("Missing preferred", _list(match.missing_preferred_skills)),
                ("Experience", clean(match.experience_analysis.summary)),
                ("Education", clean(match.education_analysis.summary)),
            ]
        )
    )
    sections.append(skills)

    # 4. Strengths / weaknesses ----------------------------------------------------------
    sw = Section("Strengths and weaknesses")
    sw.blocks.append(Paragraph("Strengths", bold=True))
    sw.blocks.append(BulletList([clean(s) for s in match.strengths] or ["No specific strengths identified."]))
    sw.blocks.append(Paragraph("Weaknesses and gaps", bold=True))
    sw.blocks.append(BulletList([clean(g) for g in match.gaps] or ["No significant gaps found."]))
    sw.blocks.append(Paragraph("Recommendations", bold=True))
    sw.blocks.append(BulletList([clean(r) for r in match.recommendations] or ["No recommendations."]))
    sections.append(sw)

    # 5. Machine learning ----------------------------------------------------------------
    ml_section = Section("Machine learning analysis")
    if ml is None:
        missing.append(ml_section.title)
        ml_section.blocks.append(Paragraph("Not available: the Machine Learning Agent produced no result.", muted=True))
    else:
        ts = ml.text_similarity
        ml_pairs = [
            ("TF-IDF cosine similarity", f"{ts.cosine_similarity:.3f} (0 = no shared vocabulary, 1 = identical)"),
            ("Percentile vs reference roles", f"{ts.percentile_vs_reference_roles:.0f}%"),
            ("Corpus / vocabulary", f"{ts.corpus_documents} documents, {ts.vocabulary_size} terms"),
        ]
        if ml.cluster:
            ml_pairs.append(
                ("Job-family cluster", f"{clean(ml.cluster.label)} (top terms: {_list(ml.cluster.top_terms)})")
            )
        if ml.model.evaluation:
            ev = ml.model.evaluation
            ml_pairs.append(
                (
                    "Clustering evaluation",
                    f"k = {ev.selected_k}, silhouette = {ev.silhouette:.3f}, "
                    f"ARI vs families = {ev.adjusted_rand_index:.3f}, purity = {ev.purity:.3f}",
                )
            )
        ml_pairs.append(("Model status", ml.model.status.replace("_", " ")))
        ml_section.blocks.append(KeyValues(ml_pairs))
        if ml.agreement:
            ml_section.blocks.append(Paragraph(f"Cross-check with the rule-based score: {clean(ml.agreement.note)}"))
        if include_charts and (png := charts.role_similarity_chart(ml.role_predictions)):
            ml_section.blocks.append(Chart(png, "Closest reference roles (k-nearest neighbours, cosine similarity)."))
        if ts.top_shared_terms:
            ml_section.blocks.append(
                Table(
                    ["Shared term", "Contribution", "Share of similarity"],
                    [
                        [
                            clean(t.term),
                            f"{t.contribution:.4f}",
                            f"{t.contribution / ts.cosine_similarity:.1%}" if ts.cosine_similarity else "-",
                        ]
                        for t in ts.top_shared_terms
                    ],
                    widths=[2, 1, 1],
                )
            )
        if ts.missing_job_terms:
            ml_section.blocks.append(
                Paragraph(f"Distinctive job terms missing from the CV: {_list([t.term for t in ts.missing_job_terms])}.")
            )
        if ml.warnings:
            ml_section.blocks.append(BulletList([clean(w) for w in ml.warnings]))
        ml_section.blocks.append(Paragraph("Limitations: " + " ".join(ml.model.limitations), muted=True))
    sections.append(ml_section)

    # 6. Career development --------------------------------------------------------------
    career_section = Section("Career development plan")
    if career is None:
        missing.append(career_section.title)
        career_section.blocks.append(
            Paragraph("Not available: the Career Development Agent produced no result.", muted=True)
        )
    else:
        career_section.blocks.append(Paragraph(clean(career.summary)))
        career_section.blocks.append(Paragraph("Action plan", bold=True))
        career_section.blocks.append(BulletList([clean(step) for step in career.action_plan]))
        if career.skill_gaps:
            career_section.blocks.append(
                Table(
                    ["Gap", "Priority", "Source", "Reason"],
                    [
                        [clean(g.skill), g.priority, g.source.replace("_", " "), clean(g.reason)]
                        for g in career.skill_gaps
                    ],
                    widths=[1.5, 0.8, 1.1, 3.0],
                )
            )
        if career.learning_path:
            career_section.blocks.append(
                Table(
                    ["#", "Skill", "When", "Action and resources"],
                    [
                        [
                            str(step.order),
                            clean(step.skill),
                            step.phase.replace("_", " "),
                            clean(step.action)
                            + " Resources: "
                            + "; ".join(clean(r.title) + (f" ({r.url})" if r.url else "") for r in step.resources),
                        ]
                        for step in career.learning_path
                    ],
                    widths=[0.3, 1.2, 0.9, 4.0],
                )
            )
        if career.certifications:
            career_section.blocks.append(Paragraph("Suggested certifications", bold=True))
            career_section.blocks.append(
                BulletList([f"{clean(c.name)} - {clean(c.reason)}" for c in career.certifications])
            )
        if career.suitable_roles:
            career_section.blocks.append(
                Table(
                    ["Suitable role", "Family", "Similarity", "Rationale"],
                    [
                        [clean(r.title), clean(r.family), f"{r.similarity:.2f}", clean(r.rationale)]
                        for r in career.suitable_roles
                    ],
                    widths=[1.6, 1.4, 0.8, 3.0],
                )
            )
        if career.cv_improvements:
            career_section.blocks.append(
                Table(
                    ["CV area", "Priority", "Suggestion"],
                    [[clean(i.area), i.priority, clean(i.suggestion)] for i in career.cv_improvements],
                    widths=[1.3, 0.8, 4.3],
                )
            )
        source = "Claude" if career.narrative_source == "ai" else "the rule-based fallback"
        career_section.blocks.append(Paragraph(f"Summary and action plan written by {source}.", muted=True))
    sections.append(career_section)

    # 7. Candidate profile ---------------------------------------------------------------
    profile = Section("Candidate profile")
    profile.blocks.append(
        KeyValues(
            [
                ("Email", clean(candidate.email) or "Missing"),
                ("Phone", clean(candidate.phone) or "Missing"),
                ("Location", clean(candidate.location) or "Missing"),
                ("Total experience", _years(candidate.total_experience_years)),
                ("Skills", _list(candidate.skills)),
                ("Certifications", _list(candidate.certifications)),
                ("Languages", _list(candidate.languages)),
                ("Education", _list(match.education_analysis.candidate_education)),
            ]
        )
    )
    if candidate.experience:
        profile.blocks.append(
            Table(
                ["Role", "Company", "Period", "Years"],
                [
                    [
                        clean(e.job_title) or "-",
                        clean(e.company) or "-",
                        f"{clean(e.start_date) or '?'} - {'Present' if e.is_current else clean(e.end_date) or '?'}",
                        f"{e.duration_years:g}" if e.duration_years is not None else "-",
                    ]
                    for e in candidate.experience
                ],
                widths=[2, 2, 1.6, 0.6],
            )
        )
    if result.cv_validation:
        v = result.cv_validation
        profile.blocks.append(
            Paragraph(f"Data completeness: {v.completeness_score:.0f}% (missing: {_list(v.missing_sections)}).")
        )
        notes = [f"Corrected: {clean(c)}" for c in v.corrections] + [f"Warning: {clean(w)}" for w in v.warnings]
        if notes:
            profile.blocks.append(BulletList(notes))
    if candidate.cv_quality_issues:
        profile.blocks.append(
            Table(
                ["CV issue", "Severity", "Suggestion"],
                [[clean(i.description), i.severity, clean(i.suggestion)] for i in candidate.cv_quality_issues],
                widths=[2.8, 0.8, 2.8],
            )
        )
    sections.append(profile)

    # 8. Job requirements ----------------------------------------------------------------
    job_section = Section("Job requirements")
    job_section.blocks.append(
        KeyValues(
            [
                ("Seniority", clean(job.seniority) or "Not specified"),
                ("Required experience", _years(job.required_experience_years)),
                ("Education", _list(job.education_requirements, "Not specified")),
            ]
        )
    )
    if result.job_insights and result.job_insights.requirements:
        job_section.blocks.append(
            Table(
                ["Requirement", "Type", "Importance", "Mentions"],
                [
                    [clean(r.name), r.category.replace("_", " "), r.importance, str(r.mentions)]
                    for r in result.job_insights.requirements
                ],
                widths=[2.6, 1.4, 1.0, 0.8],
            )
        )
    else:
        job_section.blocks.append(
            KeyValues([("Required skills", _list(job.required_skills)), ("Preferred skills", _list(job.preferred_skills))])
        )
    sections.append(job_section)

    # 9. Agent pipeline ------------------------------------------------------------------
    pipeline = Section("Agent pipeline")
    pipeline.blocks.append(
        Table(
            ["Agent", "Status", "Duration"],
            [
                [s.agent, s.status, f"{s.duration_ms / 1000:.1f} s" if s.duration_ms is not None else "-"]
                for s in result.agent_statuses
            ],
            widths=[3, 1, 1],
        )
    )
    sections.append(pipeline)

    title = clean(job.job_title) or "Job match report"
    subtitle = f"CV analysis for {clean(candidate.full_name) or 'the candidate'}"
    return ReportDocument(
        title=title,
        subtitle=subtitle,
        generated_at=datetime.now(UTC),
        score=match.overall_match_score,
        sections=sections,
        missing_sections=missing,
    )
