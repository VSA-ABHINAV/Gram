"""Background worker threads for Gram's LLM generation.

Executes Fix and Refine pipelines on background QThreads off the Qt GUI thread.
Provides streaming chunk signals, stage transitions, error propagation, and
cancellation flags (PLAN.md Section 12: 'Two hotkey triggers in quick succession -
cancel old request, start new').

Owner: M2 — Workers & Async.
"""

from __future__ import annotations

import pathlib
from typing import Final

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from gram import config as cfg
from gram.llm.base import (
    LLMConnectionError,
    LLMEmptyOutputError,
    LLMError,
    LLMModelNotFoundError,
    LLMTimeoutError,
)
from gram.llm.fix_service import FixService
from gram.llm.ollama_provider import OllamaProvider
from gram.llm.refine_service import RefineService

def _get_prompts_dir() -> pathlib.Path:
    p1 = pathlib.Path(__file__).parent / "llm" / "prompts"
    if p1.exists():
        return p1
    import sys
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        p2 = pathlib.Path(sys._MEIPASS) / "gram" / "llm" / "prompts"
        if p2.exists():
            return p2
        p3 = pathlib.Path(sys._MEIPASS) / "prompts"
        if p3.exists():
            return p3
    return pathlib.Path("gram/llm/prompts")


def _read_prompt(filename: str) -> str:
    path = _get_prompts_dir() / filename
    return path.read_text(encoding="utf-8")


class FixWorker(QThread):
    """Worker thread running Fix streaming pipeline."""

    chunk_received = pyqtSignal(str)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self,
        text: str,
        config: cfg.GramConfig | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._config = config
        self._cancelled = False

    def cancel(self) -> None:
        """Signal the worker to discard results and stop processing."""
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled or not self._text.strip():
            return

        try:
            host = self._config.ollama_url if self._config else "http://localhost:11434"
            timeout = self._config.request_timeout_s if self._config else 60.0
            provider = OllamaProvider(host=host, timeout_total_s=timeout)
            system_prompt = _read_prompt("fix_system.md")
            service = FixService(provider=provider, system_prompt=system_prompt)

            full_result = ""
            for chunk in service.fix_stream(self._text):
                if self._cancelled:
                    return

                if chunk.done:
                    full_result = chunk.text
                    break
                else:
                    self.chunk_received.emit(chunk.text)

            if not self._cancelled:
                self.finished.emit(full_result)

        except LLMConnectionError:
            if not self._cancelled:
                self.failed.emit("Ollama is not running. Please start Ollama first.")
        except LLMModelNotFoundError:
            if not self._cancelled:
                model_name = self._config.fix_model if self._config else "gram-fix"
                self.failed.emit(f"Model '{model_name}' not found on Ollama server. Run: 'ollama run {model_name}'")
        except LLMEmptyOutputError:
            if not self._cancelled:
                self.failed.emit("Model returned empty output. Click Retry.")
        except LLMTimeoutError:
            if not self._cancelled:
                self.failed.emit("Ollama request timed out. Please try again.")
        except LLMError as exc:
            if not self._cancelled:
                self.failed.emit(f"Gram error: {exc}")
        except Exception as exc:
            if not self._cancelled:
                self.failed.emit(f"Unexpected error: {exc}")


class RefineWorker(QThread):
    """Worker thread running Refine slot-filling pipeline."""

    stage_changed = pyqtSignal(str)
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(
        self,
        text: str,
        config: cfg.GramConfig | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._config = config
        self._cancelled = False

    def cancel(self) -> None:
        """Signal the worker to discard results and stop processing."""
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled or not self._text.strip():
            return

        try:
            host = self._config.ollama_url if self._config else "http://localhost:11434"
            timeout = self._config.request_timeout_s if self._config else 60.0
            model = self._config.refine_model if self._config else "gram-fix"
            provider = OllamaProvider(host=host, timeout_total_s=timeout)
            refine_system = _read_prompt("refine_system.md")
            service = RefineService(
                provider=provider,
                classify_system_prompt=refine_system,
                slots_system_prompt=refine_system,
                model=model,
            )

            if self._cancelled:
                return

            self.stage_changed.emit("Structuring prompt...")
            result = service.refine(self._text)

            if not self._cancelled:
                self.finished.emit(result)

        except LLMConnectionError:
            if not self._cancelled:
                self.failed.emit("Ollama is not running. Please start Ollama first.")
        except LLMModelNotFoundError:
            if not self._cancelled:
                model_name = self._config.fix_model if self._config else "gram-fix"
                self.failed.emit(f"Model '{model_name}' not found on Ollama server. Run: 'ollama run {model_name}'")
        except LLMEmptyOutputError:
            if not self._cancelled:
                self.failed.emit("Model returned empty output. Click Retry.")
        except LLMTimeoutError:
            if not self._cancelled:
                self.failed.emit("Ollama request timed out. Please try again.")
        except LLMError as exc:
            if not self._cancelled:
                self.failed.emit(f"Refine error: {exc}")
        except Exception as exc:
            if not self._cancelled:
                self.failed.emit(f"Unexpected error: {exc}")
