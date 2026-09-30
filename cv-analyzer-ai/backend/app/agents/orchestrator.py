"""Coordinates the three agents and assembles the final AnalysisResult.

Execution plan:
    1. (done by the API layer) parse the CV document
    2. CV Analyzer Agent  ─┐  run concurrently - they are independent
    3. Job Analyzer Agent ─┘
    4. Matching Agent      - starts only after both 2 and 3 succeed
    5. Final Report        - assemble AnalysisResult
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TypeVar

from app.agents.cv_analyzer_agent import CVAnalyzerAgent
from app.agents.job_analyzer_agent import JobAnalyzerAgent
from app.agents.matching_agent import MatchingAgent, MatchingInput
from app.exceptions import AITimeoutError, AnalysisError, AppError
from app.models.analysis import AgentState, AgentStatus, AnalysisResult, DocumentInfo
from app.models.candidate import CandidateProfile
from app.models.job import JobRequirements
from app.utils.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

StatusCallback = Callable[[list[AgentStatus]], Awaitable[None]]

FINAL_REPORT = "Final Report"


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

    async def skip_pending(self, reason: str) -> None:
        for name, status in self._statuses.items():
            if status.status == "pending":
                await self.update(name, "skipped", reason)


class AnalysisOrchestrator:
    def __init__(
        self,
        cv_agent: CVAnalyzerAgent,
        job_agent: JobAnalyzerAgent,
        matching_agent: MatchingAgent,
        timeout_seconds: float,
        model_name: str,
    ) -> None:
        self.cv_agent = cv_agent
        self.job_agent = job_agent
        self.matching_agent = matching_agent
        self.timeout_seconds = timeout_seconds
        self.model_name = model_name

    def initial_statuses(self) -> list[AgentStatus]:
        return self._new_tracker(None).snapshot

    def _new_tracker(self, callback: StatusCallback | None) -> StatusTracker:
        return StatusTracker(
            [
                (self.cv_agent.name, self.cv_agent.description),
                (self.job_agent.name, self.job_agent.description),
                (self.matching_agent.name, self.matching_agent.description),
                (FINAL_REPORT, "Generating final report..."),
            ],
            callback,
        )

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
        except AnalysisError:
            raise

        logger.info(
            "analysis_completed",
            extra={"duration_ms": self._elapsed_ms(started), "score": result.match.overall_match_score},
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
        candidate_result, job_result = await asyncio.gather(
            self._run_step(tracker, self.cv_agent.name, self.cv_agent.run(cv_text), "Candidate profile extracted."),
            self._run_step(tracker, self.job_agent.name, self.job_agent.run(job_description), "Job requirements analyzed."),
            return_exceptions=True,
        )
        for outcome in (candidate_result, job_result):
            if isinstance(outcome, BaseException):
                await tracker.skip_pending("Skipped because a previous agent failed.")
                raise AnalysisError(self._to_app_error(outcome), tracker.snapshot) from outcome
        assert isinstance(candidate_result, CandidateProfile)
        assert isinstance(job_result, JobRequirements)

        try:
            match = await self._run_step(
                tracker,
                self.matching_agent.name,
                self.matching_agent.run(MatchingInput(candidate=candidate_result, job=job_result)),
                "Match analysis completed.",
            )
        except Exception as exc:
            await tracker.skip_pending("Skipped because a previous agent failed.")
            raise AnalysisError(self._to_app_error(exc), tracker.snapshot) from exc

        await tracker.update(FINAL_REPORT, "running")
        await tracker.update(FINAL_REPORT, "completed", "Report ready.")
        return AnalysisResult(
            candidate=candidate_result,
            job=job_result,
            match=match,
            agent_statuses=tracker.snapshot,
            document=document,
            model=self.model_name,
            processing_time=round(time.perf_counter() - started, 2),
        )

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
