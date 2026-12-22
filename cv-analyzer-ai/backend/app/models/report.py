"""Export System Agent (Agent 6) data contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ExportFormat = Literal["pdf", "docx"]


class ReportManifest(BaseModel):
    """Produced during the analysis: which sections a downloadable report will contain."""

    sections_included: list[str]
    sections_missing: list[str] = Field(description="Sections left out because an optional agent produced no data.")
    available_formats: list[ExportFormat]
    generated_at: datetime


class ExportedReport(BaseModel):
    filename: str
    media_type: str
    content: bytes
    size_bytes: int
