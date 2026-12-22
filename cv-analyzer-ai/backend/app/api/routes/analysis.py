"""CV analysis endpoints.

* `POST /api/analysis`         - returns the complete AnalysisResult as JSON.
* `POST /api/analysis/stream`  - same input; streams NDJSON progress events so the
  UI can display live agent statuses, followed by a final `result` or `error` event.
* `POST /api/analysis/export`  - Export System Agent: renders a previously returned
  AnalysisResult (JSON body) as a downloadable PDF or DOCX report.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response, StreamingResponse

from app.agents.export_agent import ExportAgent, ExportInput
from app.agents.orchestrator import AnalysisOrchestrator
from app.config import Settings
from app.dependencies import SettingsDep, get_export_agent, get_orchestrator
from app.exceptions import AnalysisError, AppError, ContentTooLongError, EmptyJobDescriptionError
from app.models.analysis import AgentStatus, AnalysisResult, DocumentInfo, ErrorResponse
from app.models.report import ExportFormat
from app.services.document_parser import ParsedDocument
from app.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["analysis"])

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Missing or invalid file"},
    413: {"model": ErrorResponse, "description": "File too large"},
    415: {"model": ErrorResponse, "description": "Unsupported file type"},
    422: {"model": ErrorResponse, "description": "Empty CV, empty job description or unreadable document"},
    429: {"model": ErrorResponse, "description": "AI service rate limited"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
    502: {"model": ErrorResponse, "description": "AI service failure or invalid AI response"},
    503: {"model": ErrorResponse, "description": "AI service not configured"},
    504: {"model": ErrorResponse, "description": "Analysis timed out"},
}

MEDIA_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

CvFile = Annotated[UploadFile | None, File(description="CV document (.pdf or .docx, max 10 MB)")]
JobDescription = Annotated[str, Form(description="Job description as plain text")]


def validate_job_description(job_description: str, settings: Settings) -> str:
    text = job_description.strip()
    if not text:
        raise EmptyJobDescriptionError()
    if len(text) < settings.min_job_description_characters:
        raise EmptyJobDescriptionError(
            f"The job description is too short. Please paste at least {settings.min_job_description_characters} characters."
        )
    if len(text) > settings.max_job_description_characters:
        raise ContentTooLongError(
            f"The job description exceeds the maximum of {settings.max_job_description_characters:,} characters."
        )
    return text


def to_document_info(parsed: ParsedDocument) -> DocumentInfo:
    return DocumentInfo(
        filename=parsed.filename,
        file_type=parsed.file_type,
        size_bytes=parsed.size_bytes,
        page_count=parsed.page_count,
        character_count=len(parsed.text),
    )


@router.post(
    "/analysis",
    response_model=AnalysisResult,
    responses=ERROR_RESPONSES,
    summary="Analyze a CV against a job description",
)
async def analyze(
    settings: SettingsDep,
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    cv_file: CvFile = None,
    job_description: JobDescription = "",
) -> AnalysisResult:
    jd_text = validate_job_description(job_description, settings)
    parsed = await orchestrator.cv_agent.load_document(cv_file)
    return await orchestrator.analyze(parsed.text, jd_text, to_document_info(parsed))


def _event(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, default=str) + "\n").encode("utf-8")


def _statuses_payload(statuses: list[AgentStatus]) -> list[dict[str, Any]]:
    return [status.model_dump(mode="json") for status in statuses]


@router.post(
    "/analysis/stream",
    responses={
        200: {
            "content": {"application/x-ndjson": {}},
            "description": (
                "Newline-delimited JSON events: "
                '{"type":"status","agent_statuses":[...]}, then '
                '{"type":"result","result":AnalysisResult} or '
                '{"type":"error","error":{"code","message"},"agent_statuses":[...]}'
            ),
        },
        **ERROR_RESPONSES,
    },
    summary="Analyze a CV and stream live agent progress (NDJSON)",
)
async def analyze_stream(
    settings: SettingsDep,
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    cv_file: CvFile = None,
    job_description: JobDescription = "",
) -> StreamingResponse:
    # Input validation happens before streaming so it maps to regular HTTP error codes.
    jd_text = validate_job_description(job_description, settings)
    parsed = await orchestrator.cv_agent.load_document(cv_file)
    document = to_document_info(parsed)

    queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    async def publish(statuses: list[AgentStatus]) -> None:
        await queue.put(_event({"type": "status", "agent_statuses": _statuses_payload(statuses)}))

    async def run() -> None:
        try:
            result = await orchestrator.analyze(parsed.text, jd_text, document, on_status=publish)
            await queue.put(_event({"type": "result", "result": result.model_dump(mode="json")}))
        except AnalysisError as exc:
            await queue.put(
                _event(
                    {
                        "type": "error",
                        "status_code": exc.status_code,
                        "error": {"code": exc.code, "message": exc.message},
                        "agent_statuses": _statuses_payload(exc.agent_statuses),
                    }
                )
            )
        except AppError as exc:
            await queue.put(
                _event(
                    {"type": "error", "status_code": exc.status_code, "error": {"code": exc.code, "message": exc.message}}
                )
            )
        except Exception:
            logger.exception("stream_analysis_failed")
            generic = AppError()
            await queue.put(
                _event(
                    {"type": "error", "status_code": 500, "error": {"code": generic.code, "message": generic.message}}
                )
            )
        finally:
            await queue.put(None)

    async def event_stream() -> AsyncIterator[bytes]:
        yield _event({"type": "status", "agent_statuses": _statuses_payload(orchestrator.initial_statuses())})
        task = asyncio.create_task(run())
        try:
            while (item := await queue.get()) is not None:
                yield item
        finally:
            if not task.done():
                # Client disconnected: stop spending tokens on an analysis nobody will read.
                task.cancel()
                logger.info("stream_client_disconnected")

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/analysis/export",
    responses={
        200: {
            "content": {"application/pdf": {}, MEDIA_DOCX: {}},
            "description": "The report file, sent as an attachment.",
        },
        422: {"model": ErrorResponse, "description": "Invalid analysis payload or format"},
        500: {"model": ErrorResponse, "description": "Report generation failed"},
    },
    summary="Export an analysis result as a PDF or DOCX report",
)
async def export_report(
    export_agent: Annotated[ExportAgent, Depends(get_export_agent)],
    analysis: Annotated[AnalysisResult, Body(description="An AnalysisResult returned by /api/analysis")],
    format: Annotated[ExportFormat, Query(description="Report format: pdf or docx")] = "pdf",  # noqa: A002
) -> Response:
    report = await export_agent.run(ExportInput(analysis=analysis, format=format))
    return Response(
        content=report.content,
        media_type=report.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{report.filename}"',
            "Cache-Control": "no-store",
        },
    )
