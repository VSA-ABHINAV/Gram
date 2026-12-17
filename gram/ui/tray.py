"""System tray icon and menu for Gram.

Provides status indication, manual triggers, pause/resume toggling, and clean shutdown.

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QMenu, QMessageBox, QSystemTrayIcon, QWidget

from gram import __version__


def create_tray_icon(state: str = "active") -> QIcon:
    """Dynamically generate a crisp tray icon with multiple DPI sizes.

    State: 'active' (blue/accent), 'paused' (dim gray), 'error' (red dot).
    """
    icon = QIcon()
    for size in (16, 24, 32, 48):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Background rounded rect
        if state == "active":
            bg_color = QColor("#89b4fa")
            text_color = QColor("#11111b")
        elif state == "paused":
            bg_color = QColor("#6c7086")
            text_color = QColor("#181825")
        else:  # error
            bg_color = QColor("#f38ba8")
            text_color = QColor("#11111b")

        radius = max(3, size // 5)
        painter.setBrush(bg_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(1, 1, size - 2, size - 2, radius, radius)

        # Letter "G"
        font_size = max(8, int(size * 0.55))
        painter.setPen(text_color)
        font = QFont("Segoe UI", font_size, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "G")

        # If error state, draw extra red indicator dot
        if state == "error":
            painter.setBrush(QColor("#e01b24"))
            dot_size = max(4, size // 4)
            painter.drawEllipse(size - dot_size - 1, 1, dot_size, dot_size)

        painter.end()
        icon.addPixmap(pixmap)

    return icon


class GramTrayIcon(QSystemTrayIcon):
    """System tray icon with context menu and action signals."""

    trigger_fix_requested = pyqtSignal()
    trigger_refine_requested = pyqtSignal()
    trigger_manual_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    history_requested = pyqtSignal()
    pause_toggled = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._paused = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setIcon(create_tray_icon("active"))
        self.setToolTip("Gram — Grammar Correction & Prompt Refinement")

        menu = QMenu()

        self.action_fix = QAction("Fix Selection (Ctrl+Alt+G)", menu)
        self.action_fix.triggered.connect(self.trigger_fix_requested.emit)
        menu.addAction(self.action_fix)

        self.action_refine = QAction("Refine Selection (Ctrl+Alt+P)", menu)
        self.action_refine.triggered.connect(self.trigger_refine_requested.emit)
        menu.addAction(self.action_refine)

        self.action_manual = QAction("Fix Now (Manual Mode)...", menu)
        self.action_manual.triggered.connect(self.trigger_manual_requested.emit)
        menu.addAction(self.action_manual)

        menu.addSeparator()

        self.action_pause = QAction("Pause Hotkeys", menu)
        self.action_pause.setCheckable(True)
        self.action_pause.toggled.connect(self._on_pause_toggled)
        menu.addAction(self.action_pause)

        menu.addSeparator()

        self.action_history = QAction("History...", menu)
        self.action_history.triggered.connect(self.history_requested.emit)
        menu.addAction(self.action_history)

        self.action_settings = QAction("Settings...", menu)
        self.action_settings.triggered.connect(self.settings_requested.emit)
        menu.addAction(self.action_settings)

        menu.addSeparator()

        self.action_about = QAction("About Gram", menu)
        self.action_about.triggered.connect(self._show_about)
        menu.addAction(self.action_about)

        self.action_quit = QAction("Quit Gram", menu)
        self.action_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(self.action_quit)

        self.setContextMenu(menu)

    def set_state(self, state: str) -> None:
        """Update icon state: 'active', 'paused', 'error'."""
        self.setIcon(create_tray_icon(state))

    def _on_pause_toggled(self, checked: bool) -> None:
        self._paused = checked
        if checked:
            self.action_pause.setText("Resume Hotkeys")
            self.set_state("paused")
        else:
            self.action_pause.setText("Pause Hotkeys")
            self.set_state("active")
        self.pause_toggled.emit(checked)

    def _show_about(self) -> None:
        QMessageBox.information(
            None,
            "About Gram",
            f"Gram v{__version__}\n\n"
            "Desktop grammar correction and prompt refinement for Windows.\n"
            "Privacy-first: local LLM inference only (Ollama).\n\n"
            "Hotkeys:\n"
            "• Ctrl+Alt+G: Fix Selection\n"
            "• Ctrl+Alt+P: Refine Selection\n",
        )
