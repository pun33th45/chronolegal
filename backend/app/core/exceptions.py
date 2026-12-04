import uuid

from fastapi import HTTPException, status


class AppException(Exception):
    def __init__(self, message: str, status_code: int = 500) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class NotFoundError(AppException):
    def __init__(self, resource: str, identifier: str | int | uuid.UUID) -> None:
        super().__init__(f"{resource} with id={identifier} not found", status_code=404)


class AuthenticationError(AppException):
    def __init__(self, message: str = "Authentication failed") -> None:
        super().__init__(message, status_code=401)


class AuthorizationError(AppException):
    def __init__(self, message: str = "Insufficient permissions") -> None:
        super().__init__(message, status_code=403)


class ValidationError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class RateLimitError(AppException):
    def __init__(self, message: str = "Rate limit exceeded") -> None:
        super().__init__(message, status_code=429)


class LLMError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(f"LLM error: {message}", status_code=503)


class LLMRateLimitedError(AppException):
    """The LLM provider refused the request for rate (e.g. Groq's free tier,
    8,000 tokens per minute). Returned as a 429 with a message the UI shows,
    instead of an unhandled 500 (which also loses the CORS headers, so the
    browser only reports a network error).

    ``retry_after`` is the provider's suggested wait in seconds when it gave
    one (Groq: the Retry-After header, or "try again in 17.05s" in the
    message), else None. Callers that retry internally use it; the API
    message is unchanged."""

    def __init__(self, retry_after: float | None = None) -> None:
        self.retry_after = retry_after
        super().__init__(
            "The AI model is busy right now (its rate limit was reached). "
            "Please wait about a minute and try again.",
            status_code=429,
        )


class EmbeddingError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(f"Embedding error: {message}", status_code=503)


class VectorDBError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(f"Vector DB error: {message}", status_code=503)


class InsufficientContextError(AppException):
    def __init__(self) -> None:
        super().__init__(
            "The uploaded legal corpus does not contain sufficient "
            "evidence to answer this question.",
            status_code=422,
        )


# HTTP shortcuts
credentials_exception = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)
