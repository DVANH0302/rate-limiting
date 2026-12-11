"""Data transfer models."""

from pydantic import BaseModel


class RateLimitResponse(BaseModel):
    """Whether a request may continue, and if not, how many seconds to wait."""

    allowed: bool
    retry_after: int | None = None
