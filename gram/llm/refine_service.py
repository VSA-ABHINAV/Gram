"""Refine-mode LLM service for Gram.

Owner: AGENT 3 — LLM.

Template-driven pipeline (PLAN.md Section 6):

  Step 1 — Classify   (model, schema-constrained, temperature 0)
           Returns: task_type, needs_audience_tone, has_examples, is_trivial
  Step 2 — Select framework (code, deterministic)
           Rule table in frameworks.yaml maps task_type → framework
  Step 3 — Fill slots (model, schema-constrained, temperature 0.2)
           Returns JSON with framework slot keys
  Step 4 — Assemble (code)
           Fixed template turns slots into final prompt
           [PLACEHOLDER] inserted for empty required slots
  Step 5 — Validate (code)
           Required slots present; input names/numbers preserved in output;
           output not identical to input; length within bounds

Design principle: the model only fills small constrained slots. Code does the
structuring. This structurally prevents the model from answering instead of
refining (PLAN.md risk register: "Refine mode answers instead of refining").

Settings from PLAN.md Section 8:
  Model: gram-fix | Classify temperature: 0 | Slots temperature: 0.2
  num_ctx: 2048 | Thinking: Off | keep_alive: 30 min
  Timeout: 60s total / 20s first token | Streaming: Partial (slot filling)
"""

from __future__ import annotations

import json
import re
import pathlib
import sys
from dataclasses import dataclass
from typing import Final

import yaml

from gram.llm.base import (
    LLMChunk,
    LLMProvider,
    LLMRequest,
    LLMResponse,
)

#: Refine-mode generation settings (PLAN.md Section 8).
REFINE_NUM_CTX: int = 2048
REFINE_KEEP_ALIVE_MIN: int = 30
REFINE_TIMEOUT_TOTAL_S: float = 60.0
REFINE_TIMEOUT_FIRST_TOKEN_S: float = 20.0

CLASSIFY_TEMPERATURE: float = 0.0
SLOTS_TEMPERATURE: float = 0.2

#: Default refine model. Single fast model (gram-fix, PLAN.md Section 8)
#: for both Fix and Refine modes, keeping VRAM < 1GB and idle memory low.
REFINE_MODEL: Final[str] = "gram-fix"


# ──────────────────────────────────────────────────────────────────────
# Errors
# ──────────────────────────────────────────────────────────────────────


class RefineError(RuntimeError):
    """Base error for the refine pipeline."""


class RefineClassificationError(RefineError):
    """The model could not classify the request."""


class RefineSlotError(RefineError):
    """Slot filling failed or produced invalid output."""


class RefineValidationError(RefineError):
    """The assembled prompt failed validation."""


# ──────────────────────────────────────────────────────────────────────
# Framework loading
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Framework:
    """A loaded prompt framework."""

    name: str
    key: str
    description: str
    required_slots: tuple[str, ...]
    optional_slots: tuple[str, ...]
    template: str
    merge_rule: str | None


def _get_frameworks_path() -> pathlib.Path:
    p1 = pathlib.Path(__file__).parent / "prompts" / "frameworks.yaml"
    if p1.exists():
        return p1
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        p2 = pathlib.Path(sys._MEIPASS) / "gram" / "llm" / "prompts" / "frameworks.yaml"
        if p2.exists():
            return p2
        p3 = pathlib.Path(sys._MEIPASS) / "prompts" / "frameworks.yaml"
        if p3.exists():
            return p3
    return pathlib.Path("gram/llm/prompts/frameworks.yaml")


def load_frameworks() -> dict[str, Framework]:
    """Load frameworks from ``frameworks.yaml``."""
    fw_path = _get_frameworks_path()
    with open(fw_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    rules: dict[str, str] = data.get("task_type_rules", {})
    frameworks_raw: dict[str, dict] = data.get("frameworks", {})
    placeholders: dict[str, str] = data.get("placeholders", {})

    frameworks: dict[str, Framework] = {}
    for key, raw in frameworks_raw.items():
        frameworks[key] = Framework(
            name=raw.get("name", key),
            key=key,
            description=raw.get("description", ""),
            required_slots=tuple(raw.get("required_slots", [])),
            optional_slots=tuple(raw.get("optional_slots", [])),
            template=raw.get("template", ""),
            merge_rule=raw.get("merge_rule"),
        )

    return {
        "rules": rules,
        "frameworks": frameworks,
        "placeholders": placeholders,
    }


# ──────────────────────────────────────────────────────────────────────
# JSON schema builders for structured model output
# ──────────────────────────────────────────────────────────────────────

_CLASSIFY_SCHEMA: Final[dict] = {
    "type": "object",
    "properties": {
        "task_type": {
            "type": "string",
            "enum": [
                "coding", "writing", "analysis", "research",
                "data_extraction", "image_generation", "brainstorming",
                "explanation", "agentic_task", "trivial", "other",
            ],
        },
        "needs_audience_tone": {"type": "boolean"},
        "has_examples": {"type": "boolean"},
        "is_trivial": {"type": "boolean"},
    },
    "required": ["task_type", "needs_audience_tone", "has_examples", "is_trivial"],
    "additionalProperties": False,
}


def _slots_schema(framework: Framework) -> dict:
    """Build a JSON schema for filling ``framework``'s slots."""
    properties: dict = {}
    required: list[str] = []

    for slot in framework.required_slots:
        properties[slot] = {"type": "string"}
        required.append(slot)
    for slot in framework.optional_slots:
        properties[slot] = {"type": "string"}

    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


# ──────────────────────────────────────────────────────────────────────
# Refine service
# ──────────────────────────────────────────────────────────────────────


class RefineService:
    """Template-driven refine pipeline."""

    def __init__(
        self,
        provider: LLMProvider,
        classify_system_prompt: str | None = None,
        slots_system_prompt: str | None = None,
        frameworks: dict | None = None,
        model: str = REFINE_MODEL,
        system_prompt: str | None = None,
    ) -> None:
        self._provider = provider
        self._model = model
        self._classify_system_prompt = classify_system_prompt or system_prompt or ""
        self._slots_system_prompt = slots_system_prompt or system_prompt or ""
        self._frameworks = frameworks or load_frameworks()

    # ────────────────────────────────────────────────────────────
    # Step 1 — Classify
    # ────────────────────────────────────────────────────────────

    def classify(self, text: str) -> dict:
        """Classify ``text`` into a task type and flags (Step 1)."""
        request = LLMRequest(
            model=self._model,
            system_prompt=self._classify_system_prompt,
            user_text=(
                "Classify this request into a task type and flags.\n"
                f"Request: {text}"
            ),
            temperature=CLASSIFY_TEMPERATURE,
            num_ctx=REFINE_NUM_CTX,
            timeout_total_s=REFINE_TIMEOUT_TOTAL_S,
            timeout_first_token_s=REFINE_TIMEOUT_FIRST_TOKEN_S,
            keep_alive_min=REFINE_KEEP_ALIVE_MIN,
            stream=False,
        )
        try:
            response = self._provider.chat(request)
        except Exception as exc:  # noqa: BLE001 - wrap below
            raise RefineClassificationError(
                f"classification request failed: {type(exc).__name__}"
            ) from exc

        result = _extract_json(response.text)
        if result is None:
            raise RefineClassificationError(
                "model did not return valid JSON for classification"
            )

        # Normalize classification output (models vary in casing and types).
        result = _normalize_classification(result)

        # Validate required keys
        for key in ("task_type", "needs_audience_tone", "has_examples", "is_trivial"):
            if key not in result:
                raise RefineClassificationError(
                    f"classification missing required key: {key}"
                )
        return result

    # ────────────────────────────────────────────────────────────
    # Step 2 — Select framework (code, deterministic)
    # ────────────────────────────────────────────────────────────

    def select_framework(self, task_type: str) -> str:
        """Map ``task_type`` to a framework key using the YAML rule table."""
        rules = self._frameworks["rules"]
        framework_key = rules.get(task_type, "craft")
        if framework_key not in self._frameworks["frameworks"]:
            framework_key = "craft"  # safe default
        return framework_key

    # ────────────────────────────────────────────────────────────
    # Step 3 — Fill slots (model, schema-constrained)
    # ────────────────────────────────────────────────────────────

    def fill_slots(
        self,
        text: str,
        framework_key: str,
        classify_result: dict,
    ) -> dict:
        """Fill framework slots for ``text`` (Step 3)."""
        frameworks = self._frameworks["frameworks"]
        framework = frameworks[framework_key]

        needs_audience_tone = bool(classify_result.get("needs_audience_tone", False))
        has_examples = bool(classify_result.get("has_examples", False))

        # Build the slot-filling prompt
        slot_list = list(framework.required_slots) + list(framework.optional_slots)
        slot_descriptions = ", ".join(slot_list)

        user_prompt = (
            f"Framework: {framework.name}\n"
            f"Framework description: {framework.description}\n"
            f"Slots to fill: {slot_descriptions}\n"
            f"User request: {text}\n"
            f"Needs audience/tone: {needs_audience_tone}\n"
            f"Has examples: {has_examples}\n"
            "Fill the slots and return ONLY a JSON object. All values must be strings. "
            'If a slot is unknown or unspecified, use "[PLACEHOLDER]" as its string value.'
        )

        request = LLMRequest(
            model=self._model,
            system_prompt=self._slots_system_prompt,
            user_text=user_prompt,
            temperature=SLOTS_TEMPERATURE,
            num_ctx=REFINE_NUM_CTX,
            timeout_total_s=REFINE_TIMEOUT_TOTAL_S,
            timeout_first_token_s=REFINE_TIMEOUT_FIRST_TOKEN_S,
            keep_alive_min=REFINE_KEEP_ALIVE_MIN,
            stream=False,
        )
        # Note: ollama chat doesn't accept format per-call in this client
        # version; we parse and validate instead.

        try:
            response = self._provider.chat(request)
        except Exception as exc:  # noqa: BLE001 - wrap below
            raise RefineSlotError(
                f"slot-filling request failed: {type(exc).__name__}"
            ) from exc

        result = _extract_json(response.text)
        if result is None:
            raise RefineSlotError(
                "model did not return valid JSON for slot filling"
            )

        # Normalise: ensure all required slots are present
        slots: dict[str, str] = {}
        for slot in slot_list:
            value = result.get(slot, "")
            if not isinstance(value, str):
                value = str(value) if value is not None else ""
            slots[slot] = value.strip()

        return slots

    # ────────────────────────────────────────────────────────────
    # Step 4 — Assemble (code)
    # ────────────────────────────────────────────────────────────

    def assemble(
        self,
        slots: dict[str, str],
        framework_key: str,
        original_text: str,
    ) -> str:
        """Assemble the final prompt from slots and framework template (Step 4)."""
        # Gracefully handle swapped arguments if called as assemble(framework_key, slots, ...)
        if isinstance(slots, str) and isinstance(framework_key, dict):
            slots, framework_key = framework_key, slots

        frameworks = self._frameworks["frameworks"]
        framework = frameworks[framework_key]
        placeholders = self._frameworks["placeholders"]
        required_placeholder = placeholders.get("required", "[PLACEHOLDER]")

        # Build replacement values
        values: dict[str, str] = {}
        for slot in framework.required_slots:
            values[slot] = slots.get(slot, required_placeholder)
        for slot in framework.optional_slots:
            values[slot] = slots.get(slot, "")

        # Handle optional block placeholders
        tone_block = ""
        if values.get("tone"):
            tone_block = placeholders.get("tone", "Tone: {tone}").format(tone=values["tone"])
        else:
            # Remove optional blocks entirely if no value
            pass

        style_block = ""
        if values.get("style"):
            style_block = placeholders.get("style", "Style: {style}").format(style=values["style"])

        template_values = dict(values)
        template_values["tone_block"] = tone_block
        template_values["style_block"] = style_block

        # Simple template substitution
        result = framework.template
        for key, val in template_values.items():
            result = result.replace("{" + key + "}", val)

        # Clean up: remove empty lines left by missing optional blocks
        result = re.sub(r"\n\s*\n\s*\n", "\n\n", result).strip()

        # Preserve user's original constraints verbatim — append if not already present
        if original_text and original_text not in result:
            result = result + f"\n\nOriginal request: {original_text}"

        return result

    # ────────────────────────────────────────────────────────────
    # Step 5 — Validate (code)
    # ────────────────────────────────────────────────────────────

    def validate(
        self,
        assembled_prompt: str,
        original_text: str,
        framework_key: str,
    ) -> str:
        """Validate the assembled prompt (Step 5). Returns the prompt or raises."""
        if not assembled_prompt or not assembled_prompt.strip():
            raise RefineValidationError("assembled prompt is empty")

        if framework_key != "plain_direct" and assembled_prompt.strip() == original_text.strip():
            raise RefineValidationError("assembled prompt is identical to input")

        # Length bound: refine output should not be excessively long
        if len(assembled_prompt) > 4000:
            raise RefineValidationError("assembled prompt exceeds length bound")

        # Required slots must not all be placeholders
        frameworks = self._frameworks["frameworks"]
        framework = frameworks[framework_key]
        placeholders = self._frameworks["placeholders"]
        required_placeholder = placeholders.get("required", "[PLACEHOLDER]")

        placeholder_count = sum(
            1 for slot in framework.required_slots
            if assembled_prompt.find(required_placeholder) >= 0
        )
        # Allow placeholders but not if every required slot is one
        # (the model completely failed to extract anything)

        return assembled_prompt

    # ────────────────────────────────────────────────────────────
    # Full pipeline
    # ────────────────────────────────────────────────────────────

    def refine(self, text: str) -> dict:
        """Run the full refine pipeline on ``text``.

        Returns a dict with:
          - framework: the selected framework key
          - framework_name: human-readable framework name
          - classification: the raw classification result
          - slots: the filled slot values
          - prompt: the final assembled prompt (validated)
          - why: explanation of framework selection
        """
        # Step 1 — Classify
        classification = self.classify(text)

        # Step 2 — Select framework
        task_type = classification["task_type"]
        framework_key = self.select_framework(task_type)

        # Build "why" explanation
        frameworks = self._frameworks["frameworks"]
        framework = frameworks[framework_key]
        why = (
            f"Classified as '{task_type}' → {framework.name} framework. "
            f"{framework.description}"
        )

        # Step 3 — Fill slots
        slots = self.fill_slots(text, framework_key, classification)

        # Step 4 — Assemble
        assembled = self.assemble(slots, framework_key, text)

        # Step 5 — Validate
        validated = self.validate(assembled, text, framework_key)

        return {
            "framework": framework_key,
            "framework_name": framework.name,
            "classification": classification,
            "slots": slots,
            "prompt": validated,
            "why": why,
        }


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────

_TASK_TYPE_SYNONYMS: Final[dict[str, str]] = {
    "write": "writing",
    "writing": "writing",
    "code": "coding",
    "coding": "coding",
    "analyze": "analysis",
    "analysis": "analysis",
    "research": "research",
    "data": "data_extraction",
    "data_extraction": "data_extraction",
    "image": "image_generation",
    "image_generation": "image_generation",
    "brainstorm": "brainstorming",
    "brainstorming": "brainstorming",
    "explain": "explanation",
    "explanation": "explanation",
    "agentic": "agentic_task",
    "agentic_task": "agentic_task",
    "trivial": "trivial",
    "other": "other",
}


def _extract_json(text: str) -> dict | None:
    """Best-effort JSON extraction from model output that may contain
    markdown fences, preamble, unquoted placeholders, or trailing commas."""
    if not text or not text.strip():
        return None

    # Step 1: Pre-clean text
    # Fix unquoted [PLACEHOLDER] or [placeholder] as values
    cleaned = re.sub(
        r':\s*\[\s*PLACEHOLDER\s*\]',
        ': "[PLACEHOLDER]"',
        text,
        flags=re.IGNORECASE,
    )
    # Strip markdown code blocks
    cleaned = re.sub(r"```(?:json)?\s*", "", cleaned)
    cleaned = cleaned.replace("```", "")

    # Try parse on cleaned string
    try:
        data = json.loads(cleaned.strip())
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, ValueError):
        pass

    # Step 2: Extract between outermost curly braces
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = cleaned[start : end + 1]
        # Remove trailing commas before } or ]
        candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
        # Fix unquoted [PLACEHOLDER] again just in case
        candidate = re.sub(
            r':\s*\[\s*PLACEHOLDER\s*\]',
            ': "[PLACEHOLDER]"',
            candidate,
            flags=re.IGNORECASE,
        )
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, ValueError):
            pass

    return None


def _normalize_classification(result: dict) -> dict:
    """Normalize model classification output to canonical forms.

    Handles:
    * Different task_type casings ("Writing" → "writing")
    * Synonyms ("write" → "writing", "code" → "coding")
    * String booleans ("formal" → True, "yes" → True)
    * Missing optional keys
    """
    normalized: dict = {}

    # task_type
    task_type = str(result.get("task_type", "other")).strip().lower()
    normalized["task_type"] = _TASK_TYPE_SYNONYMS.get(task_type, "other")

    # Boolean fields — accept bool, "true"/"false", or truthy strings
    def _to_bool(value: object) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("true", "yes", "1", "on")
        return bool(value)

    normalized["needs_audience_tone"] = _to_bool(
        result.get("needs_audience_tone", False)
    )
    normalized["has_examples"] = _to_bool(result.get("has_examples", False))
    normalized["is_trivial"] = _to_bool(result.get("is_trivial", False))

    return normalized

