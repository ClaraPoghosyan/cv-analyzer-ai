import asyncio
import io

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.exceptions import (
    ContentTooLongError,
    DocumentParsingError,
    EmptyDocumentError,
    FileTooLargeError,
    InvalidFileError,
    MissingFileError,
    UnsupportedFileTypeError,
)
from app.services.document_parser import DocumentParser, normalize_text
from tests.fixtures import build_pdf

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_upload(data: bytes, filename: str, content_type: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(data), filename=filename, headers=Headers({"content-type": content_type}))


def parse(data: bytes, filename: str, content_type: str, **limits: int):
    parser = DocumentParser(
        max_size_bytes=limits.get("max_size_bytes", 10 * 1024 * 1024),
        max_characters=limits.get("max_characters", 60_000),
    )
    return asyncio.run(parser.parse(make_upload(data, filename, content_type)))


def test_parses_pdf(sample_pdf: bytes) -> None:
    result = parse(sample_pdf, "cv.pdf", PDF_MIME)

    assert result.file_type == "pdf"
    assert result.page_count == 1
    assert "Alex Morgan" in result.text
    assert "FastAPI" in result.text
    assert result.size_bytes == len(sample_pdf)


def test_parses_docx_including_tables(sample_docx: bytes) -> None:
    result = parse(sample_docx, "cv.docx", DOCX_MIME)

    assert result.file_type == "docx"
    assert result.page_count is None
    assert "alex.morgan@example.com" in result.text
    assert "Availability | Immediate" in result.text


def test_accepts_generic_mime_type_when_signature_matches(sample_pdf: bytes) -> None:
    result = parse(sample_pdf, "CV.PDF", "application/octet-stream")

    assert result.file_type == "pdf"


def test_rejects_unsupported_extension() -> None:
    with pytest.raises(UnsupportedFileTypeError):
        parse(b"hello", "cv.txt", "text/plain")


def test_rejects_mismatched_mime_type(sample_pdf: bytes) -> None:
    with pytest.raises(UnsupportedFileTypeError):
        parse(sample_pdf, "cv.pdf", "image/png")


def test_rejects_file_with_fake_extension() -> None:
    with pytest.raises(InvalidFileError):
        parse(b"this is not really a pdf file" * 10, "cv.pdf", PDF_MIME)


def test_rejects_fake_docx() -> None:
    with pytest.raises(InvalidFileError):
        parse(b"PK\x03\x04garbage", "cv.docx", DOCX_MIME)


def test_rejects_empty_file() -> None:
    with pytest.raises(InvalidFileError):
        parse(b"", "cv.pdf", PDF_MIME)


def test_rejects_too_large_file(sample_pdf: bytes) -> None:
    with pytest.raises(FileTooLargeError):
        parse(sample_pdf, "cv.pdf", PDF_MIME, max_size_bytes=100)


def test_rejects_pdf_without_text() -> None:
    with pytest.raises(EmptyDocumentError):
        parse(build_pdf(""), "cv.pdf", PDF_MIME)


def test_rejects_corrupted_pdf() -> None:
    with pytest.raises(DocumentParsingError):
        parse(b"%PDF-1.7\n" + b"\x00garbage" * 100, "cv.pdf", PDF_MIME)


def test_rejects_too_long_text(sample_pdf: bytes) -> None:
    with pytest.raises(ContentTooLongError):
        parse(sample_pdf, "cv.pdf", PDF_MIME, max_characters=100)


def test_rejects_missing_file() -> None:
    parser = DocumentParser(max_size_bytes=1024, max_characters=1000)
    with pytest.raises(MissingFileError):
        asyncio.run(parser.parse(None))


def test_normalize_text_collapses_whitespace() -> None:
    assert normalize_text("a  \t b\r\n\r\n\r\n\r\nc\x00") == "a b\n\nc"
