"""FastAPI dependency providers (overridable in tests via `app.dependency_overrides`)."""

from typing import Annotated

from fastapi import Depends, Request

from app.agents.cache import AgentResultCache
from app.agents.career_agent import CareerAgent
from app.agents.cv_parsing_agent import CVParsingAgent
from app.agents.export_agent import ExportAgent
from app.agents.job_analysis_agent import JobAnalysisAgent
from app.agents.matching_agent import MatchingAgent
from app.agents.ml_agent import MLAgent
from app.agents.orchestrator import AnalysisOrchestrator
from app.config import Settings, get_settings
from app.ml.role_model import RoleModel
from app.services.ai_service import AIService
from app.services.document_parser import DocumentParser

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_ai_service(request: Request) -> AIService:
    ai_service: AIService = request.app.state.ai_service
    return ai_service


def get_role_model(request: Request) -> RoleModel:
    role_model: RoleModel = request.app.state.role_model
    return role_model


def get_agent_cache(request: Request) -> AgentResultCache | None:
    return getattr(request.app.state, "agent_cache", None)


def get_document_parser(settings: SettingsDep) -> DocumentParser:
    return DocumentParser(
        max_size_bytes=settings.max_upload_size_bytes,
        max_characters=settings.max_cv_characters,
    )


def get_export_agent() -> ExportAgent:
    return ExportAgent()


def get_orchestrator(
    settings: SettingsDep,
    ai_service: Annotated[AIService, Depends(get_ai_service)],
    role_model: Annotated[RoleModel, Depends(get_role_model)],
    parser: Annotated[DocumentParser, Depends(get_document_parser)],
    cache: Annotated[AgentResultCache | None, Depends(get_agent_cache)],
) -> AnalysisOrchestrator:
    return AnalysisOrchestrator(
        cv_agent=CVParsingAgent(ai_service, document_parser=parser),
        job_agent=JobAnalysisAgent(ai_service),
        matching_agent=MatchingAgent(ai_service),
        ml_agent=MLAgent(role_model),
        career_agent=CareerAgent(ai_service),
        export_agent=ExportAgent(),
        timeout_seconds=settings.analysis_timeout_seconds,
        model_name=ai_service.model,
        cache=cache,
    )
