import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

# Tests must never call the real API or depend on a developer's local .env.
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["FRONTEND_URL"] = "http://localhost:4200"
# Trained ML artifacts go to a throwaway directory, never into the source tree.
os.environ["ML_MODEL_DIR"] = tempfile.mkdtemp(prefix="cv-analyzer-ml-")

from fastapi.testclient import TestClient  # noqa: E402

from app.dependencies import get_ai_service  # noqa: E402
from app.main import app  # noqa: E402
from tests.fixtures import FakeAIService, build_docx, build_pdf  # noqa: E402

DATA_DIR = Path(__file__).parent / "data"


@pytest.fixture(scope="session")
def sample_cv_text() -> str:
    return (DATA_DIR / "sample_cv.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def sample_job_description() -> str:
    return (DATA_DIR / "sample_job_description.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def sample_pdf(sample_cv_text: str) -> bytes:
    return build_pdf(sample_cv_text)


@pytest.fixture(scope="session")
def sample_docx(sample_cv_text: str) -> bytes:
    return build_docx(sample_cv_text)


@pytest.fixture
def fake_ai() -> FakeAIService:
    return FakeAIService()


@pytest.fixture
def client(fake_ai: FakeAIService) -> Iterator[TestClient]:
    app.dependency_overrides[get_ai_service] = lambda: fake_ai
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
