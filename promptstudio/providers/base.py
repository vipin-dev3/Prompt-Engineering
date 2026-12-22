"""Provider abstraction, request/response models, and retry helpers."""

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, Optional

from pydantic import BaseModel, Field


class ProviderError(Exception):
    """Base error raised by a ModelProvider."""


class ProviderConfigError(ProviderError):
    """Raised when required provider configuration (e.g., API key) is missing."""


class RateLimitError(ProviderError):
    """Raised when a provider rejects a request due to rate limiting."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request exceeds the configured timeout."""


class ProviderMalformedOutputError(ProviderError):
    """Raised when a provider returns an empty or malformed response."""


class UsageStats(BaseModel):
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    thinking_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    estimated_cost_usd: Optional[float] = None


class ModelRequest(BaseModel):
    model_id: str
    system_prompt: str = ""
    user_prompt: str
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(default=None, ge=1, le=65536)
    thinking_level: Optional[str] = None
    response_schema: Optional[Dict[str, Any]] = None
    timeout_s: float = Field(default=60.0, gt=0.0)


class ModelResponse(BaseModel):
    provider: str
    model_id: str
    text: str
    thinking_text: str = ""
    usage: UsageStats
    latency_ms: float
    finish_reason: Optional[str] = None
    is_fake: bool = False


class StreamChunk(BaseModel):
    delta_text: str = ""
    delta_thinking: str = ""
    done: bool = False
    response: Optional[ModelResponse] = None


class ModelProvider(ABC):
    provider_name: str
    is_fake: bool = False

    @abstractmethod
    async def generate(self, request: ModelRequest) -> ModelResponse:
        """Execute a non-streaming completion."""

    @abstractmethod
    async def stream(self, request: ModelRequest) -> AsyncIterator[StreamChunk]:
        """Yield incremental chunks and a final chunk containing ModelResponse."""

    @abstractmethod
    async def count_tokens(
        self,
        model_id: str,
        system_prompt: str,
        user_prompt: str,
    ) -> Optional[int]:
        """Return pre-flight input token count if supported by the provider."""
