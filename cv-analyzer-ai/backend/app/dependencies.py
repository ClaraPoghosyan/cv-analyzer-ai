"""FastAPI dependency providers (overridable in tests via `app.dependency_overrides`)."""

from typing import Annotated

from fastapi import Depends, Request

from app.agents.cv_analyzer_agent import CVAnalyzerAgent
from app.agents.job_analyzer_agent import JobAnalyzerAgent
from app.agents.matching_agent import MatchingAgent
from app.agents.orchestrator import AnalysisOrchestrator
from app.config import Settings, get_settings
from app.services.ai_service import AIService
from app.services.document_parser import DocumentParser

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_ai_service(request: Request) -> AIService:
    ai_service: AIService = request.app.state.ai_service
    return ai_service


def get_document_parser(settings: SettingsDep) -> DocumentParser:
    return DocumentParser(
        max_size_bytes=settings.max_upload_size_bytes,
        max_characters=settings.max_cv_characters,
    )


def get_orchestrator(
    settings: SettingsDep,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
) -> AnalysisOrchestrator:
    return AnalysisOrchestrator(
        cv_agent=CVAnalyzerAgent(ai_service),
        job_agent=JobAnalyzerAgent(ai_service),
        matching_agent=MatchingAgent(ai_service),
        timeout_seconds=settings.analysis_timeout_seconds,
        model_name=ai_service.model,
    )
