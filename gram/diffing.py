"""Word-level diffing and visual comparison for Gram.

Computes word-level diffs using standard difflib, formats HTML with inline
highlights (green for added, red strikethrough for removed), and generates
a concise summary of changes for the 'Why' collapsible panel.

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

import difflib
import html
import re
from dataclasses import dataclass
from typing import Final, Sequence


@dataclass(frozen=True)
class DiffOp:
    """A single diff operation between original and revised text."""

    tag: str  # "equal", "replace", "delete", "insert"
    old_text: str
    new_text: str


_TOKEN_PATTERN: Final[re.Pattern[str]] = re.compile(r"\w+|[^\w\s]+|\s+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Tokenize text into words, punctuation, and whitespace tokens.

    Preserves exact formatting such that ``"".join(tokenize(text)) == text``.
    """
    if not text:
        return []
    return _TOKEN_PATTERN.findall(text)


def compute_word_diff(original: str, corrected: str) -> list[DiffOp]:
    """Compute word-level differences between ``original`` and ``corrected``.

    Returns a list of DiffOp items covering all parts of both strings.
    """
    if original == corrected:
        return [DiffOp(tag="equal", old_text=original, new_text=corrected)]

    old_tokens = tokenize(original)
    new_tokens = tokenize(corrected)

    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens)
    ops: list[DiffOp] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        old_slice = "".join(old_tokens[i1:i2])
        new_slice = "".join(new_tokens[j1:j2])

        if tag == "equal":
            ops.append(DiffOp(tag="equal", old_text=old_slice, new_text=new_slice))
        elif tag == "replace":
            ops.append(DiffOp(tag="replace", old_text=old_slice, new_text=new_slice))
        elif tag == "delete":
            ops.append(DiffOp(tag="delete", old_text=old_slice, new_text=""))
        elif tag == "insert":
            ops.append(DiffOp(tag="insert", old_text="", new_text=new_slice))

    return ops


def summarize_changes(ops: Sequence[DiffOp], max_items: int = 5) -> list[str]:
    """Generate concise human-readable bullet points explaining what changed.

    Filters out pure whitespace differences and summarizes word substitutions.
    """
    changes: list[str] = []

    for op in ops:
        if op.tag == "equal":
            continue

        old_stripped = op.old_text.strip()
        new_stripped = op.new_text.strip()

        # Ignore pure whitespace shifts
        if not old_stripped and not new_stripped:
            continue

        if op.tag == "replace":
            if old_stripped and new_stripped:
                old_disp = f"'{old_stripped}'" if len(old_stripped) <= 30 else f"'{old_stripped[:27]}...'"
                new_disp = f"'{new_stripped}'" if len(new_stripped) <= 30 else f"'{new_stripped[:27]}...'"
                changes.append(f"Changed {old_disp} → {new_disp}")
            elif old_stripped and not new_stripped:
                changes.append(f"Removed '{old_stripped}'")
            elif not old_stripped and new_stripped:
                changes.append(f"Added '{new_stripped}'")
        elif op.tag == "delete":
            if old_stripped:
                old_disp = f"'{old_stripped}'" if len(old_stripped) <= 30 else f"'{old_stripped[:27]}...'"
                changes.append(f"Removed {old_disp}")
        elif op.tag == "insert":
            if new_stripped:
                new_disp = f"'{new_stripped}'" if len(new_stripped) <= 30 else f"'{new_stripped[:27]}...'"
                changes.append(f"Added {new_disp}")

    if not changes:
        return ["No major wording changes."]

    if len(changes) > max_items:
        remaining = len(changes) - max_items
        return changes[:max_items] + [f"...and {remaining} more minor edit(s)"]

    return changes


def render_html_diff(ops: Sequence[DiffOp], dark_mode: bool = True) -> str:
    """Render diff operations as safe, styled HTML with inline additions/removals.

    All user text is strictly HTML-escaped to prevent injection or broken tags.
    """
    if dark_mode:
        add_style = "background-color: #1a4428; color: #a6e3a1; border-radius: 3px; padding: 1px 3px;"
        del_style = "background-color: #4a1f28; color: #f38ba8; text-decoration: line-through; border-radius: 3px; padding: 1px 3px;"
    else:
        add_style = "background-color: #d4edda; color: #155724; border-radius: 3px; padding: 1px 3px;"
        del_style = "background-color: #f8d7da; color: #721c24; text-decoration: line-through; border-radius: 3px; padding: 1px 3px;"

    parts: list[str] = []

    for op in ops:
        if op.tag == "equal":
            escaped = html.escape(op.new_text).replace("\n", "<br>")
            parts.append(escaped)
        elif op.tag == "replace":
            if op.old_text:
                esc_old = html.escape(op.old_text).replace("\n", "<br>")
                parts.append(f'<span style="{del_style}">{esc_old}</span>')
            if op.new_text:
                esc_new = html.escape(op.new_text).replace("\n", "<br>")
                parts.append(f'<span style="{add_style}">{esc_new}</span>')
        elif op.tag == "delete":
            esc_old = html.escape(op.old_text).replace("\n", "<br>")
            parts.append(f'<span style="{del_style}">{esc_old}</span>')
        elif op.tag == "insert":
            esc_new = html.escape(op.new_text).replace("\n", "<br>")
            parts.append(f'<span style="{add_style}">{esc_new}</span>')

    body = "".join(parts)
    return (
        f'<div style="font-family: \'Segoe UI\', sans-serif; font-size: 14px; line-height: 1.5;">'
        f'{body}'
        f'</div>'
    )
