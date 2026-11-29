"""Ollama HTTP provider for Gram.

Owner: AGENT 3 — LLM.

Implements ``LLMProvider`` against ``localhost:11434`` using the official
``ollama`` Python client. The client itself uses httpx under the hood; we
pass timeout configuration through its kwargs.

Privacy rules enforced here (PLAN.md §11):
  * Only ``localhost`` Ollama URLs are accepted.
  * No user text appears in exception messages or logs.
  * Thinking mode is disabled (``think=False``) so reasoning text never
    leaks into output.
"""

from __future__ import annotations

from typing import Iterator

import httpx
import ollama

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
    timer,
)


def _map_ollama_error(exc: Exception) -> LLMError:
    """Convert an ollama client exception into a Gram LLM error.

    Only non-user-text information is preserved.
    """
    if isinstance(exc, ollama.ResponseError):
        status = getattr(exc, "status_code", 0)
        if status == 404:
            return LLMModelNotFoundError(
                f"model not found on Ollama server (status {status})"
            )
        if status in (408, 504):
            return LLMTimeoutError(
                f"Ollama request timed out (status {status})"
            )
        return LLMError(
            f"Ollama server error (status {status})"
        )
    if isinstance(exc, ollama.RequestError):
        return LLMConnectionError(
            "cannot connect to Ollama server"
        )
    if isinstance(exc, httpx.TimeoutException):
        return LLMTimeoutError(
            "Ollama request timed out"
        )
    if isinstance(exc, httpx.ConnectError):
        return LLMConnectionError(
            "cannot connect to Ollama server"
        )
    return LLMError(
        f"unexpected Ollama client error: {type(exc).__name__}"
    )


class OllamaProvider(LLMProvider):
    """Ollama-backed LLM provider."""

    def __init__(
        self,
        host: str = "http://localhost:11434",
        timeout_total_s: float = 60.0,
        timeout_first_token_s: float = 20.0,
    ) -> None:
        """Connect to Ollama at ``host``.

        Raises ``LLMConnectionError`` if the host is not ``localhost``
        (PLAN.md §11: refuse non-localhost URLs unless confirmed).
        """
        if not host.startswith(("http://localhost", "http://127.0.0.1")):
            raise LLMConnectionError(
                "Gram only connects to local Ollama instances"
            )
        self._host = host
        self._timeout_total = timeout_total_s
        self._timeout_first_token = timeout_first_token_s
        self._client = ollama.Client(
            host=host,
            timeout=httpx.Timeout(
                timeout_total_s,
                connect=timeout_first_token_s,
            ),
        )

    # ────────────────────────────────────────────────────────────
    # LLMProvider interface
    # ────────────────────────────────────────────────────────────

    def chat(self, request: LLMRequest) -> LLMResponse:
        """Send a complete request and wait for the full response."""
        start = timer()
        try:
            response = self._client.chat(
                model=request.model,
                messages=[
                    {"role": "system", "content": request.system_prompt},
                    {"role": "user", "content": request.user_text},
                ],
                stream=False,
                think=False,
                options={
                    "temperature": request.temperature,
                    "num_ctx": request.num_ctx,
                },
                keep_alive=f"{request.keep_alive_min}m",
            )
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise _map_ollama_error(exc) from exc

        elapsed_ms = (timer() - start) * 1000
        text = _extract_text(response)
        if not text.strip():
            raise LLMEmptyOutputError(
                "model returned empty output"
            )
        return LLMResponse(text=text, elapsed_ms=elapsed_ms)

    def chat_stream(
        self, request: LLMRequest
    ) -> Iterator[LLMChunk]:
        """Stream the response, yielding chunks as they arrive."""
        start = timer()
        try:
            stream = self._client.chat(
                model=request.model,
                messages=[
                    {"role": "system", "content": request.system_prompt},
                    {"role": "user", "content": request.user_text},
                ],
                stream=True,
                think=False,
                options={
                    "temperature": request.temperature,
                    "num_ctx": request.num_ctx,
                },
                keep_alive=f"{request.keep_alive_min}m",
            )
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise _map_ollama_error(exc) from exc

        try:
            for chunk in stream:
                elapsed_ms = (timer() - start) * 1000
                text = _extract_text(chunk)
                yield LLMChunk(text=text, done=False, elapsed_ms=elapsed_ms)
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise _map_ollama_error(exc) from exc
        finally:
            # Signal stream end with a final empty chunk so consumers can
            # distinguish "stream finished" from "stream errored".
            elapsed_ms = (timer() - start) * 1000
            yield LLMChunk(text="", done=True, elapsed_ms=elapsed_ms)

    def is_available(self) -> bool:
        """True if the provider can serve requests right now."""
        try:
            self.health_check(timeout_s=3.0)
            return True
        except LLMError:
            return False

    def ensure_model(self, model: str) -> None:
        """Ensure ``model`` is pulled (no-op if already present)."""
        try:
            # ``ollama.Client.list`` returns models with .models entries
            # each having a .model attribute like "gram-fix:latest".
            listed = self._client.list()
            available = {
                m.model.split(":")[0]
                for m in getattr(listed, "models", [])
                if getattr(m, "model", None)
            }
            if model.split(":")[0] in available:
                return
        except Exception:  # noqa: BLE001 - fall through to pull
            pass
        try:
            # Pull is a streaming operation; consume it to completion.
            for _ in self._client.pull(model=model, stream=True):
                pass
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise _map_ollama_error(exc) from exc

    def health_check(self, timeout_s: float = 5.0) -> bool:
        """Ping the provider; return True if it responds."""
        try:
            self._client.list()
            return True
        except Exception:
            return False

    def prewarm(self, model: str = "gram-fix", keep_alive_min: int = 30) -> bool:
        """Pre-load model into VRAM so first trigger is fast (PLAN.md Section 8)."""
        try:
            self._client.chat(
                model=model,
                messages=[{"role": "user", "content": "ping"}],
                keep_alive=f"{keep_alive_min}m",
                options={"num_predict": 1},
            )
            return True
        except Exception:
            return False

    def provider_info(self) -> object:
        """Static information about this provider."""
        from gram.llm.base import ProviderInfo

        return ProviderInfo(
            name="ollama",
            backend=self._host,
            supports_streaming=True,
            supports_structured_output=True,
        )


def _extract_text(response: object) -> str:
    """Extract text content from an ollama ChatResponse or chunk."""
    message = getattr(response, "message", None)
    if message is None:
        return ""
    content = getattr(message, "content", "")
    return content if isinstance(content, str) else ""
