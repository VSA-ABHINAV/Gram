"""Post-processing safety net for Gram model output.

Owner: AGENT 4 — POSTPROCESS.

Copied verbatim from ``gram_model_eval.py`` (PLAN.md §17 lists it as already
done, and §16 rule 4 says "do not change the logic — only move it into its
own module"). No behavioural change was made: same dict, same function,
same case-preserving replacement.

The small models sometimes alter Indian English words they don't recognise
(e.g. ``preponed`` → ``pre-poned``) even when the system prompt says not to.
This map catches known bad substitutions and silently reverts them.
"""

from __future__ import annotations

import re
from typing import Final

#: Format: "wrong_form": "correct_form"
#: Add more entries here as new failures are discovered.
PROTECTED_WORDS: Final[dict[str, str]] = {
    "pre-poned": "preponed",
    "pre-pone": "prepone",
    "up-dation": "updation",
    "re-vert": "revert",
    "out-station": "outstation",
}


def postprocess(text: str) -> str:
    """Revert any model-introduced changes to protected Indian English words
    and strip any conversational filler/preamble."""
    # Strip conversational preamble from instruct models
    text = re.sub(
        r"^(?:Here is (?:the )?(?:corrected|proofread) (?:version|sentence|text):?\s*)+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^(?:Corrected (?:version|sentence|text):?\s*)+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )

    for wrong, correct in PROTECTED_WORDS.items():
        # Case-insensitive replace, preserving original case style
        pattern = re.compile(re.escape(wrong), re.IGNORECASE)

        def _replace(match: re.Match[str], correct: str = correct) -> str:
            # Match the capitalisation of the original match
            matched = match.group()
            if matched.istitle():
                return correct.capitalize()
            if matched.isupper():
                return correct.upper()
            return correct

        text = pattern.sub(_replace, text)
    return text.strip()
