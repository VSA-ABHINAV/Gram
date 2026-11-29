"""LLM provider interface and error types for Gram.

Owner: AGENT 3 — LLM.

This module defines the abstract provider contract. UI code never imports
``gram.llm.ollama_provider`` directly (PLAN.md §16 rule 5); it depends on
``LLMProvider`` and the error types defined here.

Design notes:
  * Streaming is first-class: the provider yields ``LLMChunk`` objects so the
    UI can render text as it generates (PLAN.md §9: "Fix streams text").
  * All errors carry only non-user-text information — never the original
    prompt or the model's output (PLAN.md §11).
  * Timeouts map to ``LLMTimeoutError`` so callers can distinguish "slow"
    from "failed" and show a Cancel button (PLAN.md §12).
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Final, Iterator

#: Maximum characters sent to the model in one request. Inputs over this are
#: chunked by paragraph (PLAN.md §8).
MAX_INPUT_CHARS: Final[int] = 1200


# ──────────────────────────────────────────────────────────────────────
# Errors — never contain user text
# ──────────────────────────────────────────────────────────────────────


class LLMError(RuntimeError):
    """Base error for all LLM failures."""


class LLMConnectionError(LLMError):
    """Ollama is not reachable (not running, wrong port, refused connection)."""


class LLMModelNotFoundError(LLMError):
    """The requested model has not been pulled (``ollama pull <model>``)."""


class LLMTimeoutError(LLMError):
    """The request exceeded its timeout budget."""


class LLMEmptyOutputError(LLMError):
    """The model returned no text at all."""


class LLMInvalidResponseError(LLMError):
    """The model returned malformed or unexpected output."""


class LLMCancelledError(LLMError):
    """The request was cancelled by a newer hotkey trigger."""


# ──────────────────────────────────────────────────────────────────────
# Data types
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LLMChunk:
    """One piece of streamed model output."""

    text: str
    """Newly generated text since the last chunk (not cumulative)."""

    done: bool
    """True when this is the final chunk (stream complete or errored)."""

    elapsed_ms: float
    """Wall-clock time since the request started."""


@dataclass(frozen=True)
class LLMRequest:
    """A single LLM call."""

    model: str
    system_prompt: str
    user_text: str
    temperature: float
    num_ctx: int
    timeout_total_s: float
    timeout_first_token_s: float
    keep_alive_min: int
    stream: bool = True


@dataclass(frozen=True)
class LLMResponse:
    """Complete (non-streamed) LLM output."""

    text: str
    elapsed_ms: float


# ──────────────────────────────────────────────────────────────────────
# Provider interface
# ──────────────────────────────────────────────────────────────────────


class LLMProvider(ABC):
    """Abstract LLM provider. One implementation: Ollama."""

    @abstractmethod
    def chat(self, request: LLMRequest) -> LLMResponse:
        """Send a complete request and wait for the full response."""

    @abstractmethod
    def chat_stream(self, request: LLMRequest) -> Iterator[LLMChunk]:
        """Stream the response, yielding chunks as they arrive."""

    @abstractmethod
    def is_available(self) -> bool:
        """True if the provider can serve requests right now."""

    @abstractmethod
    def ensure_model(self, model: str) -> None:
        """Ensure ``model`` is pulled (no-op if already present)."""

    @abstractmethod
    def health_check(self, timeout_s: float = 5.0) -> bool:
        """Ping the provider; return True if it responds."""


@dataclass(frozen=True)
class ProviderInfo:
    """Static information about a provider implementation."""

    name: str
    backend: str  # e.g. "ollama http://localhost:11434"
    supports_streaming: bool
    supports_structured_output: bool


def timer() -> float:
    """Monotonic clock helper for measuring request latency."""
    return time.monotonic()
