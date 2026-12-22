"""Agent 4 - Machine Learning Agent.

Adds a statistical, data-driven view next to the rule-based score of Agent 3:

    1. Text similarity  - TF-IDF + cosine similarity between the (PII-scrubbed) CV text and the
                          job description, with exact per-term contributions and the job terms
                          missing from the CV (`app.ml.similarity`).
    2. Role suggestions - cosine k-nearest-neighbours between the candidate profile and the
                          reference role catalog (`RoleModel.predict_roles`).
    3. Clustering       - assigns the candidate to a K-Means job-family cluster learned from the
                          catalog (`RoleModel.assign_cluster`).
    4. Cross-check      - compares the ML view with the rule-based score and flags disagreement.

No LLM is involved. The CPU-bound work runs in a worker thread so it never blocks the event loop.
"""

import asyncio
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from app.agents.base_agent import BaseAgent
from app.ml.role_model import RoleModel
from app.ml.similarity import compute_text_similarity
from app.models.analysis import MatchAnalysis
from app.models.candidate import CandidateProfile
from app.models.job import JobRequirements
from app.models.ml import MLAnalysis, ScoreAgreement, TextSimilarity
from app.services.scoring import candidate_skill_pool, dedupe

# Bands used to compare the two scores (rule-based 0-100 vs ML percentile 0-100).
HIGH_RULE_SCORE, LOW_RULE_SCORE = 70.0, 40.0
HIGH_PERCENTILE, LOW_PERCENTILE = 75.0, 40.0


class MLInput(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    cv_text: str
    job_text: str
    candidate: CandidateProfile
    job: JobRequirements
    match: MatchAnalysis | None = None


def candidate_document(candidate: CandidateProfile) -> str:
    """Profile text for role matching, built from structured fields only (no contact data)."""
    parts: list[str] = []
    if candidate.summary:
        parts.append(candidate.summary)
    parts.extend(exp.job_title for exp in candidate.experience if exp.job_title)
    parts.extend(exp.description for exp in candidate.experience if exp.description)
    parts.extend(project.description for project in candidate.projects if project.description)
    parts.append("Skills: " + ", ".join(dedupe(candidate_skill_pool(candidate))))
    parts.extend(candidate.certifications)
    return ". ".join(parts)


def _band(value: float, high: float, low: float) -> str:
    return "high" if value >= high else "low" if value < low else "medium"


def compare_scores(rule_score: float, similarity: TextSimilarity) -> ScoreAgreement:
    rule_band = _band(rule_score, HIGH_RULE_SCORE, LOW_RULE_SCORE)
    ml_band = _band(similarity.percentile_vs_reference_roles, HIGH_PERCENTILE, LOW_PERCENTILE)
    consistent = {rule_band, ml_band} != {"high", "low"}
    if consistent:
        note = f"The rule-based score ({rule_band}) and the ML text similarity ({ml_band}) broadly agree."
    elif rule_band == "high":
        note = (
            "The CV meets the listed requirements, but its wording differs from the job description. "
            "Mirroring the job's terminology may help with keyword-based screening."
        )
    else:
        note = (
            "The CV's vocabulary is close to the job description, but the structured requirements "
            "(skills, experience, education) are not met. Similar wording is not the same as fit."
        )
    return ScoreAgreement(
        rule_based_score=rule_score,
        ml_percentile=similarity.percentile_vs_reference_roles,
        consistent=consistent,
        note=note,
    )


class MLAgent(BaseAgent[MLInput, MLAnalysis]):
    name: ClassVar[str] = "Machine Learning Agent"
    description: ClassVar[str] = "Computing ML similarity, role clusters and suggestions..."
    input_type: ClassVar[type] = MLInput
    output_type: ClassVar[type[MLAnalysis]] = MLAnalysis

    def __init__(self, role_model: RoleModel) -> None:
        super().__init__(ai_service=None)
        self.role_model = role_model

    async def execute(self, agent_input: MLInput) -> MLAnalysis:
        return await asyncio.to_thread(self._analyze, agent_input)

    def _analyze(self, data: MLInput) -> MLAnalysis:
        warnings: list[str] = []
        similarity = compute_text_similarity(data.cv_text, data.job_text, self.role_model.catalog.documents())
        if similarity.cosine_similarity == 0:
            warnings.append(
                "The CV and job description share no vocabulary after preprocessing "
                "(different language or very short text?); the similarity is not meaningful."
            )

        profile_text = candidate_document(data.candidate)
        roles = self.role_model.predict_roles(profile_text, candidate_skill_pool(data.candidate))
        cluster = self.role_model.assign_cluster(profile_text)
        if self.role_model.info.status == "insufficient_data":
            warnings.append("The clustering model was not trained because the reference data is insufficient.")
        elif cluster is None:
            warnings.append("The candidate profile has no terms in the model vocabulary; no cluster was assigned.")

        agreement = compare_scores(data.match.overall_match_score, similarity) if data.match else None
        self.logger.info(
            "ml_analysis_completed",
            extra={
                "agent": self.name,
                "cosine": similarity.cosine_similarity,
                "percentile": similarity.percentile_vs_reference_roles,
                "cluster": cluster.cluster_id if cluster else None,
            },
        )
        return MLAnalysis(
            text_similarity=similarity,
            role_predictions=roles,
            cluster=cluster,
            agreement=agreement,
            model=self.role_model.info,
            warnings=warnings,
        )
