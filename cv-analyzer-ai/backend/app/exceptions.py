"""Domain exceptions.

Every exception carries an HTTP status code, a stable machine-readable `code`
and a user-safe `message`. Internal details never reach the client.
"""

from app.models.analysis import AgentStatus


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"
    default_message: str = "An unexpected error occurred. Please try again later."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


# --- Input / document errors ------------------------------------------------


class MissingFileError(AppError):
    status_code = 400
    code = "missing_file"
    default_message = "Please upload a CV file (PDF or DOCX)."


class InvalidFileError(AppError):
    status_code = 400
    code = "invalid_file"
    default_message = "The uploaded file is invalid or corrupted."


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "unsupported_file_type"
    default_message = "Unsupported file type. Please upload a PDF or DOCX file."


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"
    default_message = "The uploaded file is too large."


class EmptyDocumentError(AppError):
    status_code = 422
    code = "empty_cv"
    default_message = (
        "No readable text was found in the CV. If it is a scanned document, please upload a text-based PDF or DOCX."
    )


class DocumentParsingError(AppError):
    status_code = 422
    code = "document_parsing_error"
    default_message = "The CV could not be read. Please make sure the file is a valid PDF or DOCX document."


class ContentTooLongError(AppError):
    status_code = 422
    code = "content_too_long"
    default_message = "The provided content is too long."


class EmptyJobDescriptionError(AppError):
    status_code = 422
    code = "empty_job_description"
    default_message = "Please provide a job description."


# --- AI errors ----------------------------------------------------------------


class AIServiceError(AppError):
    status_code = 502
    code = "ai_service_error"
    default_message = "The AI service failed to process the request. Please try again."


class AIConfigurationError(AIServiceError):
    status_code = 503
    code = "ai_not_configured"
    default_message = "The AI service is not configured correctly. Please contact the administrator."


class AIRateLimitError(AIServiceError):
    status_code = 429
    code = "ai_rate_limited"
    default_message = "The AI service is currently busy. Please wait a moment and try again."


class AITimeoutError(AIServiceError):
    status_code = 504
    code = "ai_timeout"
    default_message = "The analysis took too long to complete. Please try again."


class AIInvalidResponseError(AIServiceError):
    status_code = 502
    code = "ai_invalid_response"
    default_message = "The AI service returned an invalid response. Please try again."


class AIRefusalError(AIServiceError):
    status_code = 422
    code = "ai_refused"
    default_message = "The AI service declined to process this content."


# --- Orchestration --------------------------------------------------------------


class AgentContractError(AppError):
    """An agent received or produced data that violates its declared contract (a programming error)."""

    status_code = 500
    code = "agent_contract_violation"
    default_message = "An internal processing step produced invalid data. Please try again later."


class ExportError(AppError):
    status_code = 500
    code = "export_failed"
    default_message = "The report could not be generated. Please try again."



class AnalysisError(AppError):
    """Raised by the orchestrator when an agent fails; carries agent statuses for the UI."""

    def __init__(self, cause: AppError, agent_statuses: list[AgentStatus]) -> None:
        super().__init__(cause.message)
        self.cause = cause
        self.status_code = cause.status_code
        self.code = cause.code
        self.agent_statuses = agent_statuses
