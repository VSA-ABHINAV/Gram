"""Unit tests for M1 (LLM core, postprocessing, refine pipeline).

Tests run without needing Ollama or GPU by mocking the LLM provider.
"""

from __future__ import annotations

import pytest

from gram import postprocess
from gram.llm.base import (
    LLMChunk,
    LLMProvider,
    LLMRequest,
    LLMResponse,
)
from gram.llm.fix_service import FixService
from gram.llm.refine_service import (
    RefineService,
    RefineValidationError,
    _extract_json,
    _normalize_classification,
    load_frameworks,
)


class MockLLMProvider(LLMProvider):
    """A deterministic mock LLM provider for unit testing."""

    def __init__(self, responses: dict[str, str] | None = None) -> None:
        self.responses = responses or {}
        self.last_request: LLMRequest | None = None

    def is_available(self) -> bool:
        return True

    def chat(self, request: LLMRequest) -> LLMResponse:
        self.last_request = request
        text = self.responses.get(request.user_text, self.responses.get("default", ""))
        return LLMResponse(text=text, elapsed_ms=42.0)

    def chat_stream(self, request: LLMRequest):
        self.last_request = request
        text = self.responses.get(request.user_text, self.responses.get("default", ""))
        yield LLMChunk(text=text, done=False, elapsed_ms=20.0)
        yield LLMChunk(text="", done=True, elapsed_ms=42.0)

    def list_models(self) -> list[str]:
        return ["gram-fix", "qwen3.5:4b"]

    def ensure_model(self, model: str) -> None:
        pass

    def health_check(self, timeout_s: float = 5.0) -> bool:
        return True


# ──────────────────────────────────────────────────────────────────────
# Postprocess tests (AGENT 4)
# ──────────────────────────────────────────────────────────────────────


def test_postprocess_reverts_preponed():
    assert postprocess.postprocess("The meeting was pre-poned.") == "The meeting was preponed."
    assert postprocess.postprocess("The meeting was Pre-Poned.") == "The meeting was Preponed."
    assert postprocess.postprocess("PRE-PONED MEETING") == "PREPONED MEETING"


def test_postprocess_reverts_updation_and_revert():
    assert postprocess.postprocess("Please do the up-dation.") == "Please do the updation."
    assert postprocess.postprocess("Kindly re-vert back.") == "Kindly revert back."


def test_postprocess_leaves_clean_text_unchanged():
    text = "Kindly do the needful at the earliest."
    assert postprocess.postprocess(text) == text


# ──────────────────────────────────────────────────────────────────────
# JSON Extraction & Sanitization tests (AGENT 3)
# ──────────────────────────────────────────────────────────────────────


def test_extract_json_valid():
    res = _extract_json('{"key": "value"}')
    assert res == {"key": "value"}


def test_extract_json_with_markdown_fences():
    raw = '```json\n{"task_type": "coding", "needs_audience_tone": false}\n```'
    res = _extract_json(raw)
    assert res == {"task_type": "coding", "needs_audience_tone": False}


def test_extract_json_with_unquoted_placeholder():
    raw = '{\n  "context": [PLACEHOLDER],\n  "objective": "Fix bug",\n  "tone": [PLACEHOLDER]\n}'
    res = _extract_json(raw)
    assert res is not None
    assert res["context"] == "[PLACEHOLDER]"
    assert res["objective"] == "Fix bug"
    assert res["tone"] == "[PLACEHOLDER]"


def test_extract_json_with_trailing_comma():
    raw = '{\n  "role": "expert",\n  "action": "code",\n}'
    res = _extract_json(raw)
    assert res == {"role": "expert", "action": "code"}


def test_extract_json_empty_or_invalid():
    assert _extract_json("") is None
    assert _extract_json("not json at all") is None


# ──────────────────────────────────────────────────────────────────────
# Normalization tests
# ──────────────────────────────────────────────────────────────────────


def test_normalize_classification():
    res = _normalize_classification({
        "task_type": "Writing",
        "needs_audience_tone": "true",
        "has_examples": 1,
        "is_trivial": "no",
    })
    assert res["task_type"] == "writing"
    assert res["needs_audience_tone"] is True
    assert res["has_examples"] is True
    assert res["is_trivial"] is False


# ──────────────────────────────────────────────────────────────────────
# FixService tests
# ──────────────────────────────────────────────────────────────────────


def test_fix_service_basic():
    provider = MockLLMProvider({"default": "She is more pre-poned than him."})
    service = FixService(provider, "fix prompt")
    resp = service.fix("input text")
    assert resp.text == "She is more preponed than him."
    assert resp.elapsed_ms == 42.0


def test_fix_service_stream():
    provider = MockLLMProvider({"default": "Corrected sentence."})
    service = FixService(provider, "fix prompt")
    chunks = list(service.fix_stream("input text"))
    assert len(chunks) == 2
    assert chunks[0].text == "Corrected sentence."
    assert chunks[1].done is True


# ──────────────────────────────────────────────────────────────────────
# RefineService tests
# ──────────────────────────────────────────────────────────────────────


def test_refine_service_framework_selection():
    frameworks = load_frameworks()
    service = RefineService(MockLLMProvider(), "prompt", "prompt", frameworks=frameworks)
    assert service.select_framework("coding") == "craft"
    assert service.select_framework("writing") == "co-star"
    assert service.select_framework("image_generation") == "image_prompt"
    assert service.select_framework("trivial") == "plain_direct"
    assert service.select_framework("unknown_xyz") == "craft"


def test_refine_service_assemble_and_validate():
    frameworks = load_frameworks()
    service = RefineService(MockLLMProvider(), "prompt", "prompt", frameworks=frameworks)

    slots = {
        "context": "Building an API",
        "role": "Senior Engineer",
        "action": "Write fastapi endpoint",
        "format": "Python code",
        "tone": "Technical",
    }
    assembled = service.assemble(slots, "craft", "Write an endpoint")
    validated = service.validate(assembled, "Write an endpoint", "craft")
    assert "Building an API" in validated
    assert "Senior Engineer" in validated
    assert "Write fastapi endpoint" in validated


def test_refine_service_validate_plain_direct():
    frameworks = load_frameworks()
    service = RefineService(MockLLMProvider(), "prompt", "prompt", frameworks=frameworks)

    # plain_direct is allowed to match original text
    text = "Hello world"
    slots = {"request": text}
    assembled = service.assemble(slots, "plain_direct", text)
    validated = service.validate(assembled, text, "plain_direct")
    assert validated == text


def test_refine_service_validate_rejects_identical_for_other_frameworks():
    frameworks = load_frameworks()
    service = RefineService(MockLLMProvider(), "prompt", "prompt", frameworks=frameworks)

    text = "Identical text"
    with pytest.raises(RefineValidationError, match="identical to input"):
        service.validate(text, text, "craft")
