"""Agent 4 - Machine Learning Agent: preprocessing, similarity, training, evaluation, persistence, prediction."""

import asyncio
import json
from pathlib import Path

import pytest
import sklearn

from app.agents.ml_agent import MLAgent, MLInput, candidate_document, compare_scores
from app.ml.catalog import load_role_catalog, parse_catalog
from app.ml.preprocessing import clean_text
from app.ml.role_model import MODEL_FILENAME, RoleModel, load_or_train
from app.ml.similarity import compute_text_similarity
from app.models.ml import MLAnalysis
from tests.fixtures import sample_candidate, sample_job


@pytest.fixture(scope="module")
def role_model() -> RoleModel:
    return RoleModel.train(load_role_catalog())


# --- Preprocessing ---------------------------------------------------------------------


def test_clean_text_removes_pii_and_protects_tech_names() -> None:
    text = "Contact: jane@mail.com, +1 555 010 0200, www.jane.dev. Skills: C++, C#, Node.js, CI/CD, k8s, Postgres (2021)"
    cleaned = clean_text(text)
    assert "jane" not in cleaned and "555" not in cleaned
    for token in ("cplusplus", "csharp", "nodejs", "cicd", "kubernetes", "postgresql"):
        assert token in cleaned.split()


# --- Similarity --------------------------------------------------------------------------


def test_contributions_sum_to_cosine() -> None:
    reference = load_role_catalog().documents()
    result = compute_text_similarity(
        "Python FastAPI developer with Docker", "Python FastAPI Docker Kubernetes role", reference, top_n=1000
    )
    total = sum(term.contribution for term in result.top_shared_terms)
    assert total == pytest.approx(result.cosine_similarity, abs=1e-3)
    assert {"kubernetes"} <= {t.term for t in result.missing_job_terms}


def test_identical_and_disjoint_documents() -> None:
    reference = load_role_catalog().documents()
    same = compute_text_similarity("python django postgresql", "python django postgresql", reference)
    disjoint = compute_text_similarity("python django postgresql", "swift xcode swiftui", reference)
    assert same.cosine_similarity == pytest.approx(1.0, abs=1e-3)
    assert disjoint.cosine_similarity == 0.0
    assert 0 <= disjoint.percentile_vs_reference_roles <= 100


def test_related_job_scores_higher_than_unrelated(sample_cv_text: str, sample_job_description: str) -> None:
    reference = load_role_catalog().documents()
    related = compute_text_similarity(sample_cv_text, sample_job_description, reference)
    unrelated = compute_text_similarity(
        sample_cv_text, "iOS developer: Swift, SwiftUI, Xcode, Core Data, App Store releases.", reference
    )
    assert related.cosine_similarity > unrelated.cosine_similarity
    assert related.percentile_vs_reference_roles > unrelated.percentile_vs_reference_roles


# --- Training & evaluation -----------------------------------------------------------


def test_training_produces_valid_evaluation(role_model: RoleModel) -> None:
    info = role_model.info
    assert info.status == "trained"
    assert info.n_documents == 32 and info.n_families == 8
    ev = info.evaluation
    assert ev is not None
    assert -1 <= ev.silhouette <= 1
    assert -1 <= ev.adjusted_rand_index <= 1
    assert 0 <= ev.purity <= 1
    # k is the candidate with the best silhouette, and cluster sizes cover every document.
    assert ev.silhouette == max(c.silhouette for c in ev.k_candidates)
    assert sum(ev.cluster_sizes.values()) == info.n_documents
    assert info.sklearn_version == sklearn.__version__


def test_training_is_reproducible(role_model: RoleModel) -> None:
    again = RoleModel.train(load_role_catalog())
    assert again.info.evaluation == role_model.info.evaluation


def test_insufficient_data_is_handled() -> None:
    raw = json.dumps(
        {
            "roles": [
                {"id": f"r{i}", "title": f"Role {i}", "family": "Only", "description": "python developer", "skills": ["Python"]}
                for i in range(3)
            ]
        }
    ).encode()
    model = RoleModel.train(parse_catalog(raw))
    assert model.info.status == "insufficient_data"
    assert model.info.evaluation is None
    assert model.assign_cluster("python developer") is None
    assert model.predict_roles("python developer", ["Python"], top_k=2)  # k-NN still works


def test_save_load_roundtrip_and_staleness(tmp_path: Path, role_model: RoleModel) -> None:
    catalog = load_role_catalog()
    role_model.save(tmp_path)
    loaded = RoleModel.load(tmp_path, catalog)
    assert loaded is not None
    assert loaded.info.evaluation == role_model.info.evaluation
    doc = candidate_document(sample_candidate())
    assert loaded.predict_roles(doc, ["Python"]) == role_model.predict_roles(doc, ["Python"])

    changed = parse_catalog(catalog_bytes := (Path("app/ml/data/role_catalog.json").read_bytes() + b" "))
    assert changed.sha256 != catalog.sha256 and catalog_bytes
    assert RoleModel.load(tmp_path, changed) is None  # different catalog -> stale -> retrain


def test_load_or_train_recovers_from_corrupt_file(tmp_path: Path) -> None:
    (tmp_path / MODEL_FILENAME).write_bytes(b"not a model")
    model = load_or_train(tmp_path, load_role_catalog())
    assert model.info.status == "trained"
    assert RoleModel.load(tmp_path, load_role_catalog()) is not None  # rewritten


# --- Prediction -----------------------------------------------------------------------


def test_backend_candidate_predictions(role_model: RoleModel) -> None:
    candidate = sample_candidate()
    roles = role_model.predict_roles(candidate_document(candidate), candidate.skills)
    assert roles[0].title == "Python Backend Developer"
    assert "FastAPI" in roles[0].shared_skills
    assert [r.similarity for r in roles] == sorted((r.similarity for r in roles), reverse=True)
    cluster = role_model.assign_cluster(candidate_document(candidate))
    assert cluster is not None and cluster.label == "Backend Development"


def test_candidate_document_excludes_contact_data() -> None:
    doc = candidate_document(sample_candidate())
    assert "alex.morgan@example.com" not in doc and "Alex Morgan" not in doc


def test_score_agreement_bands() -> None:
    reference = load_role_catalog().documents()
    low_ml = compute_text_similarity("python", "swift ios", reference)
    assert compare_scores(90, low_ml).consistent is False
    assert compare_scores(20, low_ml).consistent is True


def test_ml_agent_end_to_end(role_model: RoleModel, sample_cv_text: str, sample_job_description: str) -> None:
    result = asyncio.run(
        MLAgent(role_model).run(
            MLInput(cv_text=sample_cv_text, job_text=sample_job_description, candidate=sample_candidate(), job=sample_job())
        )
    )
    assert isinstance(result, MLAnalysis)
    assert result.text_similarity.cosine_similarity > 0
    assert result.cluster is not None
    assert result.agreement is None  # no match result supplied
    assert result.model.evaluation is not None
