"""Agent Orchestrator: coordinates the six agents and assembles the final AnalysisResult.

Execution plan (a dependency graph; each arrow is a typed Pydantic hand-off):

    CV text ──► [1] CV Parsing Agent ─────────┐  (1) and (2) run concurrently - independent
    JD text ──► [2] Job Description Analysis ─┤
                                              ▼
                [3] Matching and Evaluation Agent        needs 1 + 2
                                              ▼
                [4] Machine Learning Agent               needs 1 + 2 (+ texts, + score of 3)
                                              ▼
                [5] Career Development Agent             needs 1 + 2 + 3 + 4
                                              ▼
                [6] Export System Agent (prepare)        needs everything; downloads run on demand

Failure policy:
    * Agents 1-3 are CRITICAL: without a profile, requirements and a match there is no
      meaningful result, so a failure stops the pipeline (remaining steps -> "skipped") and
      raises AnalysisError carrying every agent's status.
    * Agents 4-6 are OPTIONAL: a failure is recorded as "failed" in the status list, the
      corresponding result field stays null, and the analysis still completes.

Other responsibilities: live status publishing (for the NDJSON stream), an overall timeout,
per-agent logging (via BaseAgent), contract validation (via BaseAgent) and result caching for
the LLM extraction agents (AgentResultCache).
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TypeVar

from pydantic import BaseModel

from app.agents.base_agent import BaseAgent
from app.agents.cache import AgentResultCache
from app.agents.career_agent import CareerAgent, CareerInput
from app.agents.cv_parsing_agent import CVParsingAgent
from app.agents.export_agent import ExportAgent
from app.agents.job_analysis_agent import JobAnalysisAgent
from app.agents.matching_agent import MatchingAgent, MatchingInput
from app.agents.ml_agent import MLAgent, MLInput
from app.exceptions import AITimeoutError, AnalysisError, AppError
from app.models.analysis import AgentState, AgentStatus, AnalysisResult, DocumentInfo
from app.models.candidate import CVParsingResult
from app.models.job import JobAnalysisResult
from app.utils.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)

StatusCallback = Callable[[list[AgentStatus]], Awaitable[None]]

SKIPPED_AFTER_FAILURE = "Skipped because a previous agent failed."


class StatusTracker:
    """Keeps the ordered list of agent statuses and publishes every change."""

    def __init__(self, steps: list[tuple[str, str]], callback: StatusCallback | None) -> None:
        self._statuses: dict[str, AgentStatus] = {
            name: AgentStatus(agent=name, status="pending", message=message) for name, message in steps
        }
        self._callback = callback

    @property
    def snapshot(self) -> list[AgentStatus]:
        return [status.model_copy() for status in self._statuses.values()]

    async def update(self, name: str, state: AgentState, message: str | None = None, error: str | None = None) -> None:
        current = self._statuses[name]
        now = datetime.now(UTC)
        changes: dict[str, object] = {"status": state}
        if message is not None:
            changes["message"] = message
        if error is not None:
            changes["error"] = error
        if state == "running":
            changes["started_at"] = now
        if state in ("completed", "failed") and current.started_at is not None:
            changes["completed_at"] = now
            changes["duration_ms"] = int((now - current.started_at).total_seconds() * 1000)
        self._statuses[name] = current.model_copy(update=changes)
        if self._callback is not None:
            await self._callback(self.snapshot)

    def state_of(self, name: str) -> AgentState:
        return self._statuses[name].status

    async def skip_pending(self, reason: str) -> None:
        for name, status in self._statuses.items():
            if status.status == "pending":
                await self.update(name, "skipped", reason)


class AnalysisOrchestrator:
    def __init__(
        self,
        *,
        cv_agent: CVParsingAgent,
        job_agent: JobAnalysisAgent,
        matching_agent: MatchingAgent,
        ml_agent: MLAgent,
        career_agent: CareerAgent,
        export_agent: ExportAgent,
        timeout_seconds: float,
        model_name: str,
        cache: AgentResultCache | None = None,
    ) -> None:
        self.cv_agent = cv_agent
        self.job_agent = job_agent
        self.matching_agent = matching_agent
        self.ml_agent = ml_agent
        self.career_agent = career_agent
        self.export_agent = export_agent
        self.timeout_seconds = timeout_seconds
        self.model_name = model_name
        self.cache = cache

    @property
    def agents(self) -> list[BaseAgent[Any, Any]]:
        """The six agents in execution order."""
        return [self.cv_agent, self.job_agent, self.matching_agent, self.ml_agent, self.career_agent, self.export_agent]

    def initial_statuses(self) -> list[AgentStatus]:
        return self._new_tracker(None).snapshot

    def _new_tracker(self, callback: StatusCallback | None) -> StatusTracker:
        return StatusTracker([(agent.name, agent.description) for agent in self.agents], callback)

    async def analyze(
        self,
        cv_text: str,
        job_description: str,
        document: DocumentInfo,
        on_status: StatusCallback | None = None,
    ) -> AnalysisResult:
        started = time.perf_counter()
        tracker = self._new_tracker(on_status)
        logger.info("analysis_started", extra={"cv_characters": len(cv_text), "jd_characters": len(job_description)})

        try:
            async with asyncio.timeout(self.timeout_seconds):
                result = await self._run_pipeline(tracker, cv_text, job_description, document, started)
        except TimeoutError as exc:
            error = AITimeoutError()
            await self._fail_running(tracker, error)
            await tracker.skip_pending("Skipped because the analysis timed out.")
            logger.warning("analysis_timeout", extra={"duration_ms": self._elapsed_ms(started)})
            raise AnalysisError(error, tracker.snapshot) from exc

        logger.info(
            "analysis_completed",
            extra={
                "duration_ms": self._elapsed_ms(started),
                "score": result.match.overall_match_score,
                "failed_optional_agents": [s.agent for s in result.agent_statuses if s.status == "failed"],
            },
        )
        return result

    async def _run_pipeline(
        self,
        tracker: StatusTracker,
        cv_text: str,
        job_description: str,
        document: DocumentInfo,
        started: float,
    ) -> AnalysisResult:
        # Stage 1 - critical, concurrent.
        cv_outcome, job_outcome = await asyncio.gather(
            self._run_cached(tracker, self.cv_agent, cv_text, CVParsingResult, "Candidate profile extracted and validated."),
            self._run_cached(tracker, self.job_agent, job_description, JobAnalysisResult, "Job requirements analyzed."),
            return_exceptions=True,
        )
        for outcome in (cv_outcome, job_outcome):
            if isinstance(outcome, BaseException):
                await tracker.skip_pending(SKIPPED_AFTER_FAILURE)
                raise AnalysisError(self._to_app_error(outcome), tracker.snapshot) from outcome
        assert isinstance(cv_outcome, CVParsingResult)
        assert isinstance(job_outcome, JobAnalysisResult)
        candidate, job = cv_outcome.profile, job_outcome.requirements

        # Stage 2 - critical.
        try:
            match = await self._run_step(
                tracker,
                self.matching_agent.name,
                self.matching_agent.run(MatchingInput(candidate=candidate, job=job)),
                "Match analysis completed.",
            )
        except Exception as exc:
            await tracker.skip_pending(SKIPPED_AFTER_FAILURE)
            raise AnalysisError(self._to_app_error(exc), tracker.snapshot) from exc

        # Stage 3 - optional.
        ml = await self._run_optional(
            tracker,
            self.ml_agent,
            lambda: MLInput(cv_text=cv_text, job_text=job_description, candidate=candidate, job=job, match=match),
            "ML similarity and role clustering completed.",
        )

        # Stage 4 - optional.
        career = await self._run_optional(
            tracker,
            self.career_agent,
            lambda: CareerInput(
                candidate=candidate,
                job=job,
                match=match,
                job_insights=job_outcome.insights,
                ml=ml,
                validation=cv_outcome.validation,
            ),
            "Career development report generated.",
        )

        result = AnalysisResult(
            candidate=candidate,
            job=job,
            match=match,
            agent_statuses=tracker.snapshot,
            document=document,
            model=self.model_name,
            processing_time=0.0,
            cv_validation=cv_outcome.validation,
            job_insights=job_outcome.insights,
            ml_analysis=ml,
            career_report=career,
        )

        # Stage 5 - optional: consolidate everything for the downloadable reports.
        name = self.export_agent.name
        await tracker.update(name, "running")
        manifest = None
        try:
            manifest = await asyncio.to_thread(self.export_agent.prepare, result)
        except Exception as exc:
            logger.exception("optional_agent_failed", extra={"agent": name})
            await tracker.update(name, "failed", "Failed.", error=self._to_app_error(exc).message)
        else:
            await tracker.update(name, "completed", "Report ready for PDF and DOCX download.")

        return result.model_copy(
            update={
                "report": manifest,
                "agent_statuses": tracker.snapshot,
                "processing_time": round(time.perf_counter() - started, 2),
            }
        )

    async def _run_cached(
        self,
        tracker: StatusTracker,
        agent: BaseAgent[str, M],
        text: str,
        model: type[M],
        done_message: str,
    ) -> M:
        key = AgentResultCache.make_key(agent.name, agent.system_prompt, text) if self.cache is not None else ""
        if self.cache is not None and (cached := self.cache.get(key, model)) is not None:
            await tracker.update(agent.name, "running")
            await tracker.update(agent.name, "completed", f"{done_message} (cached result reused)")
            logger.info("agent_cache_hit", extra={"agent": agent.name})
            return cached
        result = await self._run_step(tracker, agent.name, agent.run(text), done_message)
        if self.cache is not None:
            self.cache.set(key, result)
        return result

    async def _run_optional(
        self,
        tracker: StatusTracker,
        agent: BaseAgent[Any, M],
        build_input: Callable[[], Any],
        done_message: str,
    ) -> M | None:
        """Run a non-critical agent; on failure record it and continue without its output."""
        try:
            return await self._run_step(tracker, agent.name, agent.run(build_input()), done_message)
        except Exception as exc:
            if not isinstance(exc, AppError):
                logger.exception("optional_agent_failed", extra={"agent": agent.name})
            else:
                logger.warning("optional_agent_failed", extra={"agent": agent.name, "error_code": exc.code})
            if tracker.state_of(agent.name) != "failed":  # e.g. building the input itself failed
                await tracker.update(agent.name, "failed", "Failed.", error=self._to_app_error(exc).message)
            return None

    @staticmethod
    async def _run_step(tracker: StatusTracker, name: str, work: Awaitable[T], done_message: str) -> T:
        await tracker.update(name, "running")
        try:
            result = await work
        except Exception as exc:
            await tracker.update(name, "failed", "Failed.", error=AnalysisOrchestrator._to_app_error(exc).message)
            raise
        await tracker.update(name, "completed", done_message)
        return result

    @staticmethod
    async def _fail_running(tracker: StatusTracker, error: AppError) -> None:
        for status in tracker.snapshot:
            if status.status == "running":
                await tracker.update(status.agent, "failed", "Timed out.", error=error.message)

    @staticmethod
    def _to_app_error(exc: BaseException) -> AppError:
        if isinstance(exc, AppError):
            return exc
        logger.error("unexpected_agent_error", extra={"error_type": type(exc).__name__})
        return AppError()

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)
