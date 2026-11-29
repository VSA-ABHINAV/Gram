"""Gram LLM package — provider interface, Ollama client, Fix and Refine services.

Owner: AGENT 3 — LLM. UI code never imports ollama_provider directly
(PLAN.md §16 rule 5); it depends on LLMProvider from gram.llm.base.
"""

from __future__ import annotations

from gram.llm.base import (
    LLMChunk,
    LLMConnectionError,
    LLMError,
    LLMInvalidResponseError,
    LLMModelNotFoundError,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    ProviderInfo,
    timer,
)

__all__ = [
    "LLMChunk",
    "LLMConnectionError",
    "LLMError",
    "LLMInvalidResponseError",
    "LLMModelNotFoundError",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "LLMTimeoutError",
    "ProviderInfo",
    "timer",
]
