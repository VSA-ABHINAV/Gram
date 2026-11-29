"""Notification toast overlay for Gram.

Displays non-intrusive floating toasts for events like:
- "Copied to clipboard"
- "App is on blocklist"
- "Run Gram as administrator for this app"
- "Ollama not running — start Ollama first"

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QWidget,
)

from gram.ui import theme


class Toast(QWidget):
    """Floating notification toast widget."""

    _active_toasts: list[Toast] = []

    def __init__(
        self,
        message: str,
        *,
        duration_ms: int = 2500,
        is_error: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._duration_ms = duration_ms
        self._is_error = is_error
        self._message = message
        self._setup_ui()
        self._position_toast()

    def _setup_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)

        card = QFrame()
        is_dark = theme.is_system_dark_mode()
        bg_color = "#311822" if self._is_error else ("#1e1e2e" if is_dark else "#ffffff")
        border_color = "#f38ba8" if self._is_error else ("#45475a" if is_dark else "#dee2e6")
        text_color = "#f38ba8" if self._is_error else ("#cdd6f4" if is_dark else "#212529")

        card.setStyleSheet(
            f"QFrame {{"
            f"  background-color: {bg_color};"
            f"  border: 1px solid {border_color};"
            f"  border-radius: 8px;"
            f"}}"
        )

        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(14, 8, 14, 8)
        card_layout.setSpacing(8)

        icon_label = QLabel("⚠️" if self._is_error else "ℹ️")
        icon_label.setStyleSheet("font-size: 14px;")
        card_layout.addWidget(icon_label)

        text_label = QLabel(self._message)
        text_label.setStyleSheet(
            f"color: {text_color}; font-family: 'Segoe UI', sans-serif; font-size: 12px; font-weight: 500;"
        )
        card_layout.addWidget(text_label)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setColor(QColor(0, 0, 0, 80))
        shadow.setOffset(0, 4)
        card.setGraphicsEffect(shadow)

        main_layout.addWidget(card)

        # Self-destruct timer
        QTimer.singleShot(self._duration_ms, self.close)

    def _position_toast(self) -> None:
        """Position toast at the bottom right of the primary screen work area."""
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return

        geo = screen.availableGeometry()
        self.adjustSize()
        x = geo.right() - self.width() - 20
        y = geo.bottom() - self.height() - 24
        self.move(x, y)

    @classmethod
    def show_toast(
        cls, message: str, duration_ms: int = 2500, is_error: bool = False
    ) -> Toast:
        """Convenience factory method to show and track toast."""
        toast = cls(message, duration_ms=duration_ms, is_error=is_error)
        cls._active_toasts.append(toast)
        toast.show()
        toast.destroyed.connect(lambda: cls._active_toasts.remove(toast) if toast in cls._active_toasts else None)
        return toast
