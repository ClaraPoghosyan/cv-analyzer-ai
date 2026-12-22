"""Machine Learning Agent (Agent 4) data contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ModelStatus = Literal["trained", "insufficient_data"]


class TermContribution(BaseModel):
    term: str
    contribution: float = Field(description="Share of the cosine similarity this term contributes (cv_weight * jd_weight).")
    cv_weight: float
    jd_weight: float


class TermWeight(BaseModel):
    term: str
    weight: float = Field(description="TF-IDF weight of the term in the job description vector.")


class TextSimilarity(BaseModel):
    """TF-IDF + cosine similarity between the CV text and the job description text."""

    cosine_similarity: float = Field(ge=0, le=1)
    percentile_vs_reference_roles: float = Field(
        ge=0,
        le=100,
        description=(
            "Share of reference role profiles the CV is LESS similar to than to this job. "
            "Puts the raw cosine value in context; 90 means the job is closer to the CV than 90% of reference roles."
        ),
    )
    top_shared_terms: list[TermContribution] = Field(description="Terms that contribute most to the similarity.")
    missing_job_terms: list[TermWeight] = Field(
        description="Highest-weighted job description terms that do not appear in the CV at all."
    )
    vocabulary_size: int
    corpus_documents: int = Field(description="Documents used to fit the IDF statistics (reference roles + CV + job).")


class RolePrediction(BaseModel):
    role_id: str
    title: str
    family: str
    similarity: float = Field(ge=0, le=1, description="Cosine similarity between the candidate profile and the role.")
    shared_skills: list[str]
    skills_to_learn: list[str]


class ClusterAssignment(BaseModel):
    cluster_id: int
    label: str = Field(description="Most common role family among reference roles in this cluster.")
    top_terms: list[str] = Field(description="Highest-weighted terms of the cluster centroid.")
    member_roles: list[str]
    centroid_similarity: float = Field(description="Cosine similarity between the candidate and the cluster centroid.")


class KCandidate(BaseModel):
    k: int
    silhouette: float
    inertia: float


class ClusterEvaluation(BaseModel):
    selected_k: int
    silhouette: float = Field(description="Mean silhouette coefficient (cosine) for the selected k; range -1..1.")
    adjusted_rand_index: float = Field(
        description="Agreement between the unsupervised clusters and the catalog's hand-assigned role families."
    )
    purity: float = Field(ge=0, le=1, description="Share of roles whose cluster's majority family matches their own.")
    k_candidates: list[KCandidate]
    cluster_sizes: dict[int, int]


class MLModelInfo(BaseModel):
    status: ModelStatus
    algorithms: list[str]
    data_source: str
    n_documents: int
    n_families: int
    vocabulary_size: int
    trained_at: datetime | None
    sklearn_version: str
    evaluation: ClusterEvaluation | None
    limitations: list[str]


class ScoreAgreement(BaseModel):
    """Cross-check between the rule-based match score (Agent 3) and the ML similarity (Agent 4)."""

    rule_based_score: float
    ml_percentile: float
    consistent: bool
    note: str


class MLAnalysis(BaseModel):
    text_similarity: TextSimilarity
    role_predictions: list[RolePrediction]
    cluster: ClusterAssignment | None = Field(description="Null when the clustering model has insufficient data.")
    agreement: ScoreAgreement | None
    model: MLModelInfo
    warnings: list[str]
