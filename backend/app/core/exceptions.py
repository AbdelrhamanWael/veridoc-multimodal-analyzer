"""Application errors mapped to JSON responses by the handlers in main.py."""


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_failed"


class UnsupportedFile(AppError):
    status_code = 415
    code = "unsupported_file"


class FileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class ProcessingError(Exception):
    """Raised inside the pipeline; the message is stored on the document (never contains document text)."""
