"""Role model: K-Means clustering of the reference role catalog + nearest-neighbour role suggestions.

Training pipeline (unsupervised - no labels are used to fit anything):

    role documents --TF-IDF (unigrams)--> sparse vectors (~400 dims)
                   --TruncatedSVD (LSA)--> dense "topic" vectors (one dim per expected family)
                   --L2 normalise-------> unit vectors
                   --K-Means, k = 2..12-> clusters; k chosen by the best silhouette score

Why LSA first: K-Means on raw sparse TF-IDF measured a silhouette of only ~0.1 on this
catalog (high-dimensional sparse vectors are almost equidistant). LSA merges co-occurring
terms ("kubernetes", "helm", "docker") into shared topics, which made the clusters far
more coherent (silhouette ~0.7, see `docs/MULTI_AGENT_SYSTEM.md`).

Evaluation (computed at training time, never hard-coded):
    * silhouette coefficient per k (internal quality, -1..1);
    * Adjusted Rand Index and purity against the catalog's hand-assigned families
      (external check: do unsupervised clusters rediscover the job families?).

Prediction:
    * role suggestions = cosine k-nearest-neighbours between the candidate and every role,
      in TF-IDF space (directly interpretable through shared terms/skills);
    * cluster assignment = nearest K-Means centroid in LSA space.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import normalize

from app.ml.catalog import RoleCatalog
from app.ml.preprocessing import build_vectorizer
from app.models.ml import ClusterAssignment, ClusterEvaluation, KCandidate, MLModelInfo, RolePrediction
from app.services.scoring import SkillIndex
from app.utils.logger import get_logger

logger = get_logger(__name__)

MODEL_FORMAT_VERSION = 1
MODEL_FILENAME = "role_model.joblib"
MIN_DOCUMENTS = 8
MIN_FAMILIES = 2
MAX_K = 12
RANDOM_STATE = 42

ALGORITHMS = [
    "TF-IDF vectorisation (scikit-learn TfidfVectorizer, sublinear TF, smoothed IDF)",
    "Cosine similarity (CV vs job description; candidate vs reference roles = k-nearest neighbours)",
    "Latent Semantic Analysis (TruncatedSVD) for dimensionality reduction",
    "K-Means clustering with k selected by silhouette score",
]
DATA_SOURCE = (
    "Curated reference catalog of IT role profiles (app/ml/data/role_catalog.json), written for this project. "
    "It is not real hiring data and contains no hiring outcomes."
)
LIMITATIONS = [
    "No labelled hiring outcomes exist in this project, so no supervised model (and no accuracy score) is possible.",
    "The reference catalog is small and hand-written; cluster quality reflects that catalog, not the labour market.",
    "TF-IDF captures shared vocabulary, not meaning: synonyms not covered by the alias table are not matched.",
    "Similarity percentiles compare a long job description with short role profiles; treat them as relative signals.",
]


@dataclass
class RoleModel:
    catalog: RoleCatalog
    vectorizer: TfidfVectorizer
    role_matrix: Any  # sparse TF-IDF matrix of the roles, rows L2-normalised
    svd: TruncatedSVD | None
    kmeans: KMeans | None
    cluster_labels: dict[int, str]
    cluster_terms: dict[int, list[str]]
    info: MLModelInfo

    # ------------------------------------------------------------------ training
    @classmethod
    def train(cls, catalog: RoleCatalog) -> "RoleModel":
        documents = catalog.documents()
        families = [role.family for role in catalog.roles]
        vectorizer = build_vectorizer(ngram_range=(1, 1))
        role_matrix = vectorizer.fit_transform(documents).tocsr()
        n_docs, n_families = len(documents), len(set(families))
        trained_at = datetime.now(UTC)

        def info(status: str, evaluation: ClusterEvaluation | None) -> MLModelInfo:
            return MLModelInfo(
                status=status,  # type: ignore[arg-type]
                algorithms=ALGORITHMS,
                data_source=DATA_SOURCE,
                n_documents=n_docs,
                n_families=n_families,
                vocabulary_size=len(vectorizer.vocabulary_),
                trained_at=trained_at,
                sklearn_version=sklearn.__version__,
                evaluation=evaluation,
                limitations=LIMITATIONS,
            )

        if n_docs < MIN_DOCUMENTS or n_families < MIN_FAMILIES:
            logger.warning("ml_insufficient_data", extra={"documents": n_docs, "families": n_families})
            return cls(catalog, vectorizer, role_matrix, None, None, {}, {}, info("insufficient_data", None))

        n_components = max(2, min(n_families, n_docs - 1, role_matrix.shape[1] - 1))
        svd = TruncatedSVD(n_components=n_components, random_state=RANDOM_STATE)
        reduced = normalize(svd.fit_transform(role_matrix))

        candidates: list[tuple[KCandidate, KMeans]] = []
        for k in range(2, min(MAX_K, n_docs - 1) + 1):
            kmeans = KMeans(n_clusters=k, n_init=10, random_state=RANDOM_STATE).fit(reduced)
            if len(set(kmeans.labels_)) < 2:
                continue
            silhouette = float(silhouette_score(reduced, kmeans.labels_, metric="cosine"))
            candidates.append(
                (KCandidate(k=k, silhouette=round(silhouette, 4), inertia=round(float(kmeans.inertia_), 4)), kmeans)
            )
        best_candidate, best_kmeans = max(candidates, key=lambda item: item[0].silhouette)
        labels = best_kmeans.labels_

        cluster_labels: dict[int, str] = {}
        majority_hits = 0
        for cluster in sorted(set(labels)):
            members = [families[i] for i in range(n_docs) if labels[i] == cluster]
            family, count = Counter(members).most_common(1)[0]
            cluster_labels[int(cluster)] = family
            majority_hits += count

        # Centroid terms: map the LSA centroid back to term space through the SVD components.
        terms = vectorizer.get_feature_names_out()
        term_space_centroids = best_kmeans.cluster_centers_ @ svd.components_
        cluster_terms = {
            int(c): [str(terms[i]) for i in np.argsort(-term_space_centroids[c])[:6]] for c in cluster_labels
        }

        evaluation = ClusterEvaluation(
            selected_k=best_candidate.k,
            silhouette=best_candidate.silhouette,
            adjusted_rand_index=round(float(adjusted_rand_score(families, labels)), 4),
            purity=round(majority_hits / n_docs, 4),
            k_candidates=[candidate for candidate, _ in candidates],
            cluster_sizes={int(c): int((labels == c).sum()) for c in cluster_labels},
        )
        logger.info(
            "ml_model_trained",
            extra={
                "documents": n_docs,
                "k": evaluation.selected_k,
                "silhouette": evaluation.silhouette,
                "ari": evaluation.adjusted_rand_index,
            },
        )
        return cls(
            catalog, vectorizer, role_matrix, svd, best_kmeans, cluster_labels, cluster_terms, info("trained", evaluation)
        )

    # ---------------------------------------------------------------- prediction
    def predict_roles(self, candidate_document: str, candidate_skills: list[str], top_k: int = 5) -> list[RolePrediction]:
        vector = self.vectorizer.transform([candidate_document])
        similarities = (self.role_matrix @ vector.T).toarray().ravel()
        skill_index = SkillIndex.build(candidate_skills)
        predictions: list[RolePrediction] = []
        for i in np.argsort(-similarities)[:top_k]:
            role = self.catalog.roles[i]
            shared = [skill for skill in role.skills if skill_index.contains(skill)]
            predictions.append(
                RolePrediction(
                    role_id=role.id,
                    title=role.title,
                    family=role.family,
                    similarity=round(float(np.clip(similarities[i], 0, 1)), 4),
                    shared_skills=shared,
                    skills_to_learn=[skill for skill in role.skills if skill not in shared],
                )
            )
        return predictions

    def assign_cluster(self, candidate_document: str) -> ClusterAssignment | None:
        if self.kmeans is None or self.svd is None:
            return None
        vector = self.vectorizer.transform([candidate_document])
        if vector.nnz == 0:
            return None
        reduced = normalize(self.svd.transform(vector))
        cluster = int(self.kmeans.predict(reduced)[0])
        centroid = normalize(self.kmeans.cluster_centers_[cluster].reshape(1, -1))
        labels = self.kmeans.labels_
        return ClusterAssignment(
            cluster_id=cluster,
            label=self.cluster_labels[cluster],
            top_terms=self.cluster_terms[cluster],
            member_roles=[self.catalog.roles[i].title for i in range(len(labels)) if labels[i] == cluster],
            centroid_similarity=round(float((reduced @ centroid.T)[0, 0]), 4),
        )

    # --------------------------------------------------------------- persistence
    def save(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / MODEL_FILENAME
        joblib.dump(
            {
                "format": MODEL_FORMAT_VERSION,
                "sklearn_version": sklearn.__version__,
                "catalog_sha256": self.catalog.sha256,
                "vectorizer": self.vectorizer,
                "role_matrix": self.role_matrix,
                "svd": self.svd,
                "kmeans": self.kmeans,
                "cluster_labels": self.cluster_labels,
                "cluster_terms": self.cluster_terms,
                "info": self.info.model_dump(mode="json"),
            },
            path,
        )
        return path

    @classmethod
    def load(cls, directory: Path, catalog: RoleCatalog) -> "RoleModel | None":
        """Load a saved model; returns None if missing or stale (different catalog/sklearn/format).

        joblib uses pickle: only load files this application wrote itself, never user uploads.
        """
        path = directory / MODEL_FILENAME
        if not path.is_file():
            return None
        try:
            bundle = joblib.load(path)
        except Exception as exc:  # corrupted or incompatible file: retrain instead of failing
            logger.warning("ml_model_load_failed", extra={"error_type": type(exc).__name__})
            return None
        if (
            bundle.get("format") != MODEL_FORMAT_VERSION
            or bundle.get("sklearn_version") != sklearn.__version__
            or bundle.get("catalog_sha256") != catalog.sha256
        ):
            logger.info("ml_model_stale")
            return None
        return cls(
            catalog=catalog,
            vectorizer=bundle["vectorizer"],
            role_matrix=bundle["role_matrix"],
            svd=bundle["svd"],
            kmeans=bundle["kmeans"],
            cluster_labels=bundle["cluster_labels"],
            cluster_terms=bundle["cluster_terms"],
            info=MLModelInfo.model_validate(bundle["info"]),
        )


def load_or_train(directory: Path, catalog: RoleCatalog) -> RoleModel:
    model = RoleModel.load(directory, catalog)
    if model is not None:
        logger.info("ml_model_loaded", extra={"path": str(directory / MODEL_FILENAME)})
        return model
    model = RoleModel.train(catalog)
    try:
        model.save(directory)
    except OSError as exc:  # e.g. read-only container filesystem: keep the in-memory model
        logger.warning("ml_model_save_failed", extra={"error_type": type(exc).__name__})
    return model
