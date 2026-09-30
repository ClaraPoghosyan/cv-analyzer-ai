"""CV document validation and text extraction (PDF via PyMuPDF, DOCX via python-docx)."""

import asyncio
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

import docx
import pymupdf
from fastapi import UploadFile

from app.config import get_settings
from app.exceptions import (
    ContentTooLongError,
    DocumentParsingError,
    EmptyDocumentError,
    FileTooLargeError,
    InvalidFileError,
    MissingFileError,
    UnsupportedFileTypeError,
)
from app.utils.logger import get_logger

logger = get_logger(__name__)

FileType = Literal["pdf", "docx"]

ALLOWED_EXTENSIONS: dict[str, FileType] = {".pdf": "pdf", ".docx": "docx"}

ALLOWED_MIME_TYPES: dict[FileType, set[str]] = {
    "pdf": {"application/pdf", "application/x-pdf"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
}
# Some browsers/OSes send a generic type; the file signature check below is authoritative.
GENERIC_MIME_TYPES = {"", "application/octet-stream", "binary/octet-stream"}

MIN_TEXT_CHARACTERS = 50
_READ_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class ParsedDocument:
    filename: str
    file_type: FileType
    size_bytes: int
    text: str
    page_count: int | None


class DocumentParser:
    def __init__(self, max_size_bytes: int, max_characters: int) -> None:
        self.max_size_bytes = max_size_bytes
        self.max_characters = max_characters

    async def parse(self, file: UploadFile | None) -> ParsedDocument:
        if file is None or not file.filename:
            raise MissingFileError()

        filename = PurePath(file.filename).name
        file_type = self._validate_extension(filename)
        self._validate_mime_type(file.content_type, file_type)

        data = await self._read_limited(file)
        if not data:
            raise InvalidFileError("The uploaded file is empty.")
        self._validate_signature(data, file_type)

        if file_type == "pdf":
            text, page_count = await asyncio.to_thread(self._extract_pdf, data)
        else:
            text, page_count = await asyncio.to_thread(self._extract_docx, data), None

        text = normalize_text(text)
        if len(re.sub(r"\s", "", text)) < MIN_TEXT_CHARACTERS:
            raise EmptyDocumentError()
        if len(text) > self.max_characters:
            raise ContentTooLongError(
                f"The CV contains {len(text):,} characters; the maximum supported is {self.max_characters:,}."
            )

        logger.info(
            "document_parsed",
            extra={"file_type": file_type, "size_bytes": len(data), "page_count": page_count, "characters": len(text)},
        )
        return ParsedDocument(
            filename=filename, file_type=file_type, size_bytes=len(data), text=text, page_count=page_count
        )

    @staticmethod
    def _validate_extension(filename: str) -> FileType:
        extension = PurePath(filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise UnsupportedFileTypeError(
                f"Unsupported file type '{extension or 'unknown'}'. Only .pdf and .docx files are accepted."
            )
        return ALLOWED_EXTENSIONS[extension]

    @staticmethod
    def _validate_mime_type(content_type: str | None, file_type: FileType) -> None:
        mime = (content_type or "").split(";")[0].strip().lower()
        if mime in GENERIC_MIME_TYPES or mime in ALLOWED_MIME_TYPES[file_type]:
            return
        raise UnsupportedFileTypeError(
            f"The file content type '{mime}' does not match a {file_type.upper()} document."
        )

    async def _read_limited(self, file: UploadFile) -> bytes:
        buffer = bytearray()
        while chunk := await file.read(_READ_CHUNK_SIZE):
            buffer.extend(chunk)
            if len(buffer) > self.max_size_bytes:
                limit_mb = self.max_size_bytes / (1024 * 1024)
                raise FileTooLargeError(f"The file exceeds the maximum allowed size of {limit_mb:g} MB.")
        return bytes(buffer)

    @staticmethod
    def _validate_signature(data: bytes, file_type: FileType) -> None:
        if file_type == "pdf":
            if not data[:1024].lstrip().startswith(b"%PDF-"):
                raise InvalidFileError("The file does not appear to be a valid PDF document.")
            return
        if not data.startswith(b"PK\x03\x04"):
            raise InvalidFileError("The file does not appear to be a valid DOCX document.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise InvalidFileError("The file does not appear to be a valid DOCX document.")
        except zipfile.BadZipFile as exc:
            raise InvalidFileError("The DOCX file is corrupted.") from exc

    @staticmethod
    def _extract_pdf(data: bytes) -> tuple[str, int]:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise DocumentParsingError("Password-protected PDF files are not supported.")
                pages = [page.get_text("text") for page in document]
                return "\n\n".join(pages), document.page_count
        except DocumentParsingError:
            raise
        except Exception as exc:
            logger.warning("pdf_parsing_failed", extra={"error_type": type(exc).__name__})
            raise DocumentParsingError("The PDF file could not be read. It may be corrupted.") from exc

    @staticmethod
    def _extract_docx(data: bytes) -> str:
        try:
            document = docx.Document(io.BytesIO(data))
        except Exception as exc:
            logger.warning("docx_parsing_failed", extra={"error_type": type(exc).__name__})
            raise DocumentParsingError("The DOCX file could not be read. It may be corrupted.") from exc

        parts: list[str] = []
        for section in document.sections:
            parts.extend(p.text for p in section.header.paragraphs if p.text.strip())
        parts.extend(p.text for p in document.paragraphs)
        for table in document.tables:
            for row in table.rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = cell.text.strip()
                    # Merged cells are repeated by python-docx; keep one copy.
                    if value and (not cells or cells[-1] != value):
                        cells.append(value)
                if cells:
                    parts.append(" | ".join(cells))
        for section in document.sections:
            parts.extend(p.text for p in section.footer.paragraphs if p.text.strip())
        return "\n".join(parts)


def normalize_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t ]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


async def extract_text(file: UploadFile) -> str:
    """Validate an uploaded CV and return its plain text using the configured limits."""
    settings = get_settings()
    parser = DocumentParser(settings.max_upload_size_bytes, settings.max_cv_characters)
    return (await parser.parse(file)).text
