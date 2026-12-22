"""Agent Orchestrator: agent-to-agent communication, failure policy, caching, contract validation."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.agents.base_agent import BaseAgent
from app.agents.cache import AgentResultCache
from app.agents.ml_agent import MLAgent, MLInput
from app.exceptions import AnalysisError
from app.ml.catalog import load_role_catalog
from app.ml.role_model import RoleModel
from app.models.analysis import DocumentInfo
from app.models.career import CareerNarrative
from app.models.candidate import CVParsingResult
from app.models.ml import MLAnalysis
from tests.fixtures import FakeAIService
from tests.test_analysis import AGENT_NAMES, build_orchestrator

DOCUMENT = DocumentInfo(filename="cv.pdf", file_type="pdf", size_bytes=1, page_count=1, character_count=1)


def _statuses(result_or_error: object) -> dict[str, str]:
    statuses = getattr(result_or_error, "agent_statuses")
    return {s.agent: s.status for s in statuses}


def test_agents_receive_outputs_of_previous_agents(sample_cv_text: str, sample_job_description: str) -> None:
    received: list[MLInput] = []

    class SpyMLAgent(MLAgent):
        async def execute(self, agent_input: MLInput) -> MLAnalysis:
            received.append(agent_input)
            return await super().execute(agent_input)

    ai = FakeAIService()
    orchestrator = build_orchestrator(ai, ml_agent=SpyMLAgent(RoleModel.train(load_role_catalog())))
    result = asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description, DOCUMENT))

    ml_input = received[0]
    assert ml_input.candidate == result.candidate  # Agent 1 -> Agent 4
    assert ml_input.job == result.job  # Agent 2 -> Agent 4
    assert ml_input.match == result.match  # Agent 3 -> Agent 4
    assert ml_input.cv_text == sample_cv_text
    assert result.ml_analysis is not None and result.ml_analysis.agreement is not None
    # Agent 4 -> Agent 5: ML role predictions become suitable roles.
    assert result.career_report is not None
    assert result.career_report.suitable_roles[0].title == result.ml_analysis.role_predictions[0].title
    # Agent 1/2/3/5 statuses in order, all completed.
    assert list(_statuses(result)) == AGENT_NAMES
    assert set(_statuses(result).values()) == {"completed"}


def test_ml_failure_does_not_fail_analysis(sample_cv_text: str, sample_job_description: str) -> None:
    class BrokenML(MLAgent):
        async def execute(self, agent_input: MLInput) -> MLAnalysis:
            raise RuntimeError("boom")

    orchestrator = build_orchestrator(FakeAIService(), ml_agent=BrokenML(RoleModel.train(load_role_catalog())))
    result = asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description, DOCUMENT))

    statuses = _statuses(result)
    assert statuses["Machine Learning Agent"] == "failed"
    assert statuses["Career Development Agent"] == "completed"  # still runs, without ML input
    assert result.ml_analysis is None
    assert result.career_report is not None and result.career_report.suitable_roles == []
    assert result.report is not None and "Machine learning analysis" in result.report.sections_missing
    assert result.match.overall_match_score == 68.2


def test_career_ai_failure_falls_back(sample_cv_text: str, sample_job_description: str) -> None:
    from app.exceptions import AIRateLimitError

    ai = FakeAIService()
    ai.responses[CareerNarrative] = AIRateLimitError()
    result = asyncio.run(build_orchestrator(ai).analyze(sample_cv_text, sample_job_description, DOCUMENT))
    assert _statuses(result)["Career Development Agent"] == "completed"
    assert result.career_report is not None and result.career_report.narrative_source == "rule_based"


def test_contract_violation_is_reported(sample_cv_text: str, sample_job_description: str) -> None:
    class WrongOutputAgent(BaseAgent[str, CVParsingResult]):
        name = "CV Parsing Agent"
        description = "broken"
        input_type = str
        output_type = CVParsingResult

        async def execute(self, agent_input: str) -> CVParsingResult:
            return "not a model"  # type: ignore[return-value]

    orchestrator = build_orchestrator(FakeAIService(), cv_agent=WrongOutputAgent())
    with pytest.raises(AnalysisError) as info:
        asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description, DOCUMENT))
    assert info.value.code == "agent_contract_violation"
    assert info.value.status_code == 500
    assert _statuses(info.value)["CV Parsing Agent"] == "failed"
    assert _statuses(info.value)["Export System Agent"] == "skipped"


def test_cache_prevents_repeated_llm_calls(sample_cv_text: str, sample_job_description: str) -> None:
    ai = FakeAIService()
    cache = AgentResultCache(ttl_seconds=60, max_entries=10)
    orchestrator = build_orchestrator(ai)
    orchestrator.cache = cache

    first = asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description, DOCUMENT))
    calls_after_first = len(ai.calls)
    second = asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description, DOCUMENT))

    new_agents = [call["agent"] for call in ai.calls[calls_after_first:]]
    assert "CV Parsing Agent" not in new_agents and "Job Description Analysis Agent" not in new_agents
    assert cache.hits == 2
    assert second.candidate == first.candidate
    assert "cached" in next(s.message for s in second.agent_statuses if s.agent == "CV Parsing Agent")

    # A different job description is a cache miss for Agent 2 only.
    calls_before_third = len(ai.calls)
    asyncio.run(orchestrator.analyze(sample_cv_text, sample_job_description + " Also Rust.", DOCUMENT))
    third_agents = [call["agent"] for call in ai.calls[calls_before_third:]]
    assert "Job Description Analysis Agent" in third_agents
    assert "CV Parsing Agent" not in third_agents


def test_cache_expiry_and_eviction() -> None:
    cache = AgentResultCache(ttl_seconds=60, max_entries=1)
    a, b = DOCUMENT, DOCUMENT.model_copy(update={"filename": "b.pdf"})
    cache.set("a", a)
    cache.set("b", b)
    assert cache.get("a", DocumentInfo) is None  # evicted (LRU, max 1)
    assert cache.get("b", DocumentInfo) == b
    disabled = AgentResultCache(ttl_seconds=0, max_entries=10)
    disabled.set("a", a)
    assert disabled.get("a", DocumentInfo) is None


def test_ml_model_endpoint(client: TestClient) -> None:
    response = client.get("/api/ml/model")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "trained"
    assert body["evaluation"]["selected_k"] >= 2
    assert body["limitations"]
