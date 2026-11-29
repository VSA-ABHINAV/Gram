"""Fix-mode LLM service for Gram.

Owner: AGENT 3 — LLM.

Pipeline: user text → Ollama (gram-fix, temperature 0.1) → postprocess()
→ validated corrected output. Streaming supported; cancellation supported
via the caller abandoning the chunk iterator (PLAN.md §12:
"Two hotkey triggers in quick succession - cancel old request, start new").

Settings from PLAN.md §8:
  Model: gram-fix | Temperature: 0.1 | num_ctx: 1024 | Thinking: Off
  keep_alive: 30 min | Timeout: 60s total / 20s first token | Streaming: Yes
"""

from __future__ import annotations

from typing import Iterator

from gram import postprocess
from gram.llm.base import (
    LLMChunk,
    LLMProvider,
    LLMRequest,
    LLMResponse,
)

#: Fix-mode generation settings (PLAN.md Section 8).
FIX_TEMPERATURE: float = 0.1
FIX_NUM_CTX: int = 1024
FIX_TIMEOUT_TOTAL_S: float = 60.0
FIX_TIMEOUT_FIRST_TOKEN_S: float = 20.0
FIX_KEEP_ALIVE_MIN: int = 30


class FixService:
    """Builds fix requests, streams responses, postprocesses output."""

    def __init__(self, provider: LLMProvider, system_prompt: str) -> None:
        self._provider = provider
        self._system_prompt = system_prompt

    # ────────────────────────────────────────────────────────────
    # Request building
    # ────────────────────────────────────────────────────────────

    def build_request(self, text: str) -> LLMRequest:
        """Create an ``LLMRequest`` for fixing ``text``."""
        user_message = f"Input to correct:\n{text}"
        return LLMRequest(
            model="gram-fix",
            system_prompt=self._system_prompt,
            user_text=user_message,
            temperature=FIX_TEMPERATURE,
            num_ctx=FIX_NUM_CTX,
            timeout_total_s=FIX_TIMEOUT_TOTAL_S,
            timeout_first_token_s=FIX_TIMEOUT_FIRST_TOKEN_S,
            keep_alive_min=FIX_KEEP_ALIVE_MIN,
            stream=True,
        )

    # ────────────────────────────────────────────────────────────
    # Execute
    # ────────────────────────────────────────────────────────────

    def fix(self, text: str) -> LLMResponse:
        """Fix ``text`` and return the complete post-processed result."""
        request = self.build_request(text)
        response = self._provider.chat(request)
        corrected = postprocess.postprocess(response.text)
        return LLMResponse(
            text=corrected,
            elapsed_ms=response.elapsed_ms,
        )

    def fix_stream(self, text: str) -> Iterator[LLMChunk]:
        """Stream fixed text for ``text``.

        Each chunk carries raw streamed text; postprocess() is applied to
        the accumulated result only when the stream completes. Callers can
        abandon the iterator to cancel (a new hotkey trigger).
        """
        request = self.build_request(text)
        buffer: list[str] = []
        for chunk in self._provider.chat_stream(request):
            if chunk.done:
                full = postprocess.postprocess("".join(buffer))
                yield LLMChunk(
                    text=full,
                    done=True,
                    elapsed_ms=chunk.elapsed_ms,
                )
                return
            buffer.append(chunk.text)
            yield LLMChunk(
                text=chunk.text,
                done=False,
                elapsed_ms=chunk.elapsed_ms,
            )
