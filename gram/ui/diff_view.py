"""Diff visualization widget for Gram's Fix popup.

Renders word-level additions (green) and removals (red strikethrough) with
a collapsible 'Why' summary section explaining specific edits.

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

from typing import Final

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gram import diffing
from gram.ui import theme


class DiffWidget(QWidget):
    """Widget displaying inline word-level diffs and an optional collapsible Why panel."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._is_dark = theme.is_system_dark_mode()
        self._ops: list[diffing.DiffOp] = []
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # 1. Main Diff View (QTextBrowser)
        self.browser = QTextBrowser()
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(False)
        self.browser.setMinimumHeight(90)
        self.browser.setMaximumHeight(260)
        self.browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.browser)

        # 2. Collapsible Why Section
        self.why_toggle_btn = QPushButton("▶ Why (0 changes)")
        self.why_toggle_btn.setStyleSheet(
            "QPushButton { text-align: left; background: transparent; border: none; font-size: 11px; padding: 2px 4px; }"
        )
        self.why_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.why_toggle_btn.clicked.connect(self._toggle_why_panel)
        layout.addWidget(self.why_toggle_btn)

        self.why_container = QFrame()
        self.why_container.setVisible(False)
        self.why_container.setStyleSheet(
            "QFrame { border-left: 2px solid #89b4fa; padding-left: 8px; margin-left: 4px; }"
        )
        why_layout = QVBoxLayout(self.why_container)
        why_layout.setContentsMargins(4, 2, 4, 4)
        why_layout.setSpacing(2)

        self.why_label = QLabel()
        self.why_label.setWordWrap(True)
        self.why_label.setStyleSheet("font-size: 11px; opacity: 0.85;")
        why_layout.addWidget(self.why_label)

        layout.addWidget(self.why_container)

    def _toggle_why_panel(self) -> None:
        visible = not self.why_container.isVisible()
        self.why_container.setVisible(visible)
        arrow = "▼" if visible else "▶"
        count = len(self._ops)
        self.why_toggle_btn.setText(f"{arrow} Why ({len(diffing.summarize_changes(self._ops))} change(s))")

    def set_streaming_text(self, text: str) -> None:
        """Display raw streamed text during LLM generation before diffing."""
        self.why_toggle_btn.setVisible(False)
        self.why_container.setVisible(False)
        escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        self.browser.setHtml(
            f'<div style="font-family: \'Segoe UI\', sans-serif; font-size: 13px; line-height: 1.4;">'
            f'{escaped}'
            f'</div>'
        )

    def set_diff(self, original: str, corrected: str, is_dark: bool | None = None) -> None:
        """Compute and display word-level diff and populate Why panel."""
        if is_dark is None:
            is_dark = theme.is_system_dark_mode()
        self._is_dark = is_dark

        if original.strip() == corrected.strip():
            self.browser.setHtml(
                '<div style="font-family: \'Segoe UI\', sans-serif; font-size: 13px; color: #a6e3a1; padding: 4px;">'
                '✓ No changes needed — text is already grammatically clean.'
                '</div>'
            )
            self.why_toggle_btn.setVisible(False)
            self.why_container.setVisible(False)
            self._ops = []
            return

        self._ops = diffing.compute_word_diff(original, corrected)
        html_content = diffing.render_html_diff(self._ops, dark_mode=self._is_dark)
        self.browser.setHtml(html_content)

        changes = diffing.summarize_changes(self._ops)
        if changes:
            self.why_toggle_btn.setVisible(True)
            self.why_toggle_btn.setText(f"▶ Why ({len(changes)} change(s))")
            self.why_label.setText("\n".join(f"• {c}" for c in changes))
        else:
            self.why_toggle_btn.setVisible(False)
            self.why_container.setVisible(False)
