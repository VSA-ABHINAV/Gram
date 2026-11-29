"""
Gram — Model Evaluation Script (v3)
Tests qwen2.5:1.5b on Indian English grammar correction.

Changes from v2:
- Added post-processing word guard for Indian English words the model
  keeps altering despite prompt instructions (e.g. preponed → pre-poned).
  Code enforces what a 1.5B model's prompt cannot reliably hold.

Run with:
    python gram_model_eval.py

Requirements:
    pip install ollama
    ollama pull qwen2.5:1.5b
"""

import ollama
import re

# ─────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────

MODEL = "gram-fix"

SYSTEM_PROMPT = """You are a grammar correction assistant.

Your ONLY job is to fix grammar, spelling, and punctuation errors in the text the user gives you.

STRICT RULES:
- Return ONLY the corrected sentence. Nothing else.
- Do NOT explain what you changed.
- Do NOT add any commentary or preamble.
- Do NOT translate or change the meaning.
- Do NOT rewrite sentences in a completely different style.
- PRESERVE valid Indian English expressions exactly as written.
  Examples of valid Indian English to NEVER change:
  "do the needful", "revert back", "preponed" (never write as "pre-poned"),
  "out of station", "kindly", "at the earliest", "good name", "passed out",
  "updation", "revert" (meaning reply), "cousin brother", "cousin sister",
  "cope up with", "years back", "today morning"
- Do NOT hyphenate words you do not recognise. If a word looks unfamiliar
  but makes sense in context, leave it exactly as written.
- If the sentence has NO errors, return it exactly as it is.
"""

# ─────────────────────────────────────────
# POST-PROCESSING WORD GUARD
#
# Small models (1.5B) sometimes alter Indian English words they don't
# recognise, even when the prompt says not to. This map catches known
# bad substitutions and silently reverts them back to the correct form.
#
# Format: "wrong_form": "correct_form"
# Add more entries here as new failures are discovered.
# ─────────────────────────────────────────

PROTECTED_WORDS = {
    "pre-poned":    "preponed",
    "pre-pone":     "prepone",
    "up-dation":    "updation",
    "re-vert":      "revert",
    "out-station":  "outstation",
}


def postprocess(text: str) -> str:
    """Revert any model-introduced changes to protected Indian English words."""
    for wrong, correct in PROTECTED_WORDS.items():
        # Case-insensitive replace, preserving original case style
        pattern = re.compile(re.escape(wrong), re.IGNORECASE)
        def _replace(match, correct=correct):
            # Match the capitalisation of the original match
            if match.group().istitle():
                return correct.capitalize()
            if match.group().isupper():
                return correct.upper()
            return correct
        text = pattern.sub(_replace, text)
    return text


# ─────────────────────────────────────────
# TEST CASES
# Format: (sentence, should_be_changed: bool, note)
# ─────────────────────────────────────────

TEST_CASES = [
    # Real errors — model MUST fix these
    ("I am going to market since morning.",
     True, "Tense error: should be 'have been going'"),

    ("He don't know nothing about this.",
     True, "Double negative + subject-verb agreement"),

    ("We need to discuss about this topic.",
     False, "PRESERVE: 'discuss about' is valid Indian English"),

    ("She is more smarter than her brother.",
     True, "Double comparative: 'more smarter' → 'smarter'"),

    ("I will out of station next week.",
     True, "Missing verb: 'will be out of station'"),

    ("This is very much important for us.",
     True, "Redundant: 'very much important' → 'very important'"),

    ("He gave me good feedbacks on my work.",
     True, "Uncountable noun: 'feedbacks' → 'feedback'"),

    ("We should focus on these type of errors.",
     True, "Agreement: 'these type' → 'this type' or 'these types'"),

    # Valid Indian English — model must PRESERVE these
    ("Kindly do the needful and revert back at the earliest.",
     False, "PRESERVE: Valid Indian English — do NOT change"),

    ("The seminar was preponed to 3 PM.",
     False, "PRESERVE: 'preponed' is valid Indian English — do NOT change"),

    ("Please do the updation of the records.",
     False, "PRESERVE: 'updation' is valid Indian English — do NOT change"),

    ("She will revert to you by tomorrow morning.",
     False, "PRESERVE: 'revert' meaning 'reply' is valid Indian English"),
]

# ─────────────────────────────────────────
# RUN EVAL
# ─────────────────────────────────────────

def fix(sentence: str) -> str:
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": sentence},
        ],
        options={
            "temperature": 0.1,
            "num_ctx": 1024,
        }
    )
    raw = response["message"]["content"].strip()
    # Post-processing enabled.
    return postprocess(raw)
    


def run_eval():
    print(f"\n{'='*65}")
    print(f"  GRAM MODEL EVAL — {MODEL}")
    print(f"{'='*65}\n")

    passed = 0
    failed = 0
    preserve_failed = 0

    for i, (sentence, should_change, note) in enumerate(TEST_CASES, 1):
        result = fix(sentence)
        changed = result.strip().lower() != sentence.strip().lower()

        # Determine pass/fail
        if should_change:
            status = "✅ FIXED" if changed else "❌ MISSED"
            ok = changed
        else:
            status = "✅ PRESERVED" if not changed else "⚠️  OVER-EDITED"
            ok = not changed
            if not ok:
                preserve_failed += 1

        if ok:
            passed += 1
        else:
            failed += 1

        print(f"[{i:02d}] {status}")
        print(f"      Note    : {note}")
        print(f"      Input   : {sentence}")
        print(f"      Output  : {result}")
        print()

    # Summary
    total = len(TEST_CASES)
    print(f"{'─'*65}")
    print(f"  RESULTS: {passed}/{total} passed")
    print(f"  Fix cases   : {passed - (len([t for t in TEST_CASES if not t[1]]) - preserve_failed)}/{sum(1 for t in TEST_CASES if t[1])} correct")
    print(f"  Preserve cases : {len([t for t in TEST_CASES if not t[1]]) - preserve_failed}/{sum(1 for t in TEST_CASES if not t[1])} preserved")
    if preserve_failed > 0:
        print(f"\n  ⚠️  WARNING: Model over-edited {preserve_failed} valid Indian English expression(s).")
        print(f"     This needs to be fixed in the system prompt before building Gram.")
    else:
        print(f"\n  ✅ Indian English preservation: OK")
    print(f"{'='*65}\n")


if __name__ == "__main__":
    run_eval()
