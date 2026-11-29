"""Main popup window for Gram.

Frameless, rounded corners, always-on-top popup that displays:
- Fix mode: inline diff (green added, red/struck removed), collapsible 'Why',
  non-activating window behavior (source app retains focus).
- Refine mode: editable prompt text box, framework badges, placeholder alerts.
- Positioned near cursor, clamped inside active monitor work area.
- Full keyboard control: Enter to Replace, Ctrl+Shift+C to Copy, Ctrl+R to Retry, Esc to Dismiss.

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

import ctypes
from typing import Final

from PyQt6.QtCore import QEvent, QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QKeyEvent, QMouseEvent, QResizeEvent
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gram.ui import theme
from gram.ui.diff_view import DiffWidget




class GramPopup(QWidget):
    """Floating popup window for Fix and Refine results."""

    replace_requested = pyqtSignal(str)
    copy_requested = pyqtSignal(str)
    retry_requested = pyqtSignal()
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = "fix"  # "fix" or "refine"
        self._original_text = ""
        self._corrected_text = ""
        self._refined_result: dict | None = None
        self._drag_pos: QPoint | None = None
        self._drag_targets: tuple[QWidget, ...] = ()
        self._setup_window()
        self._setup_ui()
        self.apply_theme()

    def _setup_window(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(440)
        self.setMaximumWidth(540)

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)

        self.central_widget = QWidget()
        self.central_widget.setObjectName("CentralWidget")
        central_layout = QVBoxLayout(self.central_widget)
        central_layout.setContentsMargins(16, 14, 16, 14)
        central_layout.setSpacing(10)

        # 1. Header Bar (Draggable)
        self.header_widget = QWidget()
        self.header_widget.setObjectName("HeaderWidget")
        self.header_widget.setCursor(Qt.CursorShape.SizeAllCursor)
        self.header_widget.setToolTip("Click and drag to move window")

        header_layout = QHBoxLayout(self.header_widget)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self.drag_handle = QLabel("⋮⋮")
        self.drag_handle.setObjectName("DragHandle")
        self.drag_handle.setCursor(Qt.CursorShape.SizeAllCursor)
        self.drag_handle.setToolTip("Click and drag to move window")
        header_layout.addWidget(self.drag_handle)

        self.badge_mode = QLabel("Fix")
        self.badge_mode.setObjectName("BadgeFix")
        header_layout.addWidget(self.badge_mode)

        self.badge_framework = QLabel("CO-STAR")
        self.badge_framework.setObjectName("BadgeRefine")
        self.badge_framework.setVisible(False)
        header_layout.addWidget(self.badge_framework)

        self.label_stage = QLabel("")
        self.label_stage.setObjectName("StageLabel")
        header_layout.addWidget(self.label_stage)

        header_layout.addStretch()

        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("BtnClose")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setToolTip("Close popup (Esc)")
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.clicked.connect(self.dismiss)
        header_layout.addWidget(self.btn_close)

        central_layout.addWidget(self.header_widget)

        # 2. Manual Input Box (visible only if trigger had no selection)
        self.manual_container = QWidget()
        self.manual_container.setVisible(False)
        manual_layout = QVBoxLayout(self.manual_container)
        manual_layout.setContentsMargins(0, 0, 0, 0)
        manual_layout.setSpacing(6)

        manual_label = QLabel("Manual Input:")
        manual_label.setStyleSheet("font-size: 11px; opacity: 0.8;")
        manual_layout.addWidget(manual_label)

        self.manual_input = QTextEdit()
        self.manual_input.setPlaceholderText("Type or paste text here (Ctrl+V)...")
        self.manual_input.setMaximumHeight(80)
        manual_layout.addWidget(self.manual_input)

        btn_row = QHBoxLayout()
        self.btn_manual_run = QPushButton("Fix Input")
        self.btn_manual_run.setObjectName("BtnPrimary")
        self.btn_manual_run.clicked.connect(self._on_manual_submit)
        btn_row.addWidget(self.btn_manual_run)

        self.btn_manual_paste = QPushButton("Paste from Clipboard")
        self.btn_manual_paste.clicked.connect(self._on_manual_paste)
        btn_row.addWidget(self.btn_manual_paste)

        manual_layout.addLayout(btn_row)

        central_layout.addWidget(self.manual_container)

        # 3. Content Area: Diff Widget (Fix mode)
        self.diff_view = DiffWidget()
        central_layout.addWidget(self.diff_view)

        # 4. Content Area: Prompt Editor (Refine mode)
        self.refine_container = QWidget()
        self.refine_container.setVisible(False)
        refine_layout = QVBoxLayout(self.refine_container)
        refine_layout.setContentsMargins(0, 0, 0, 0)
        refine_layout.setSpacing(6)

        self.prompt_editor = QTextEdit()
        self.prompt_editor.setObjectName("PromptEditor")
        self.prompt_editor.setMinimumHeight(120)
        self.prompt_editor.setMaximumHeight(260)
        refine_layout.addWidget(self.prompt_editor)

        self.placeholder_alert = QLabel("")
        self.placeholder_alert.setWordWrap(True)
        self.placeholder_alert.setStyleSheet(
            "background-color: rgba(250, 179, 135, 0.15); color: #fab387; "
            "border: 1px solid rgba(250, 179, 135, 0.3); border-radius: 4px; padding: 4px 8px; font-size: 11px;"
        )
        self.placeholder_alert.setVisible(False)
        refine_layout.addWidget(self.placeholder_alert)

        central_layout.addWidget(self.refine_container)

        # 5. Footer / Actions
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(0, 4, 0, 0)
        footer_layout.setSpacing(8)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 11px; opacity: 0.7;")
        footer_layout.addWidget(self.status_label)

        footer_layout.addStretch()

        self.btn_dismiss = QPushButton("Dismiss")
        self.btn_dismiss.setObjectName("BtnDismiss")
        self.btn_dismiss.setToolTip("Dismiss popup without replacing (Esc)")
        self.btn_dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dismiss.clicked.connect(self.dismiss)
        footer_layout.addWidget(self.btn_dismiss)

        self.btn_retry = QPushButton("Retry")
        self.btn_retry.setToolTip("Retry generation (Ctrl+R)")
        self.btn_retry.clicked.connect(self._on_retry_clicked)
        footer_layout.addWidget(self.btn_retry)

        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setToolTip("Copy to clipboard (Ctrl+Shift+C)")
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        footer_layout.addWidget(self.btn_copy)

        self.btn_replace = QPushButton("Replace ↵")
        self.btn_replace.setObjectName("BtnPrimary")
        self.btn_replace.setToolTip("Replace in app (Enter)")
        self.btn_replace.clicked.connect(self._on_replace_clicked)
        footer_layout.addWidget(self.btn_replace)

        central_layout.addLayout(footer_layout)

        # Drop shadow effect
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setColor(QColor(0, 0, 0, 110))
        shadow.setOffset(0, 4)
        self.central_widget.setGraphicsEffect(shadow)

        main_layout.addWidget(self.central_widget)

        # Enable dragging from any non-interactive portion of popup
        self._drag_targets = (
            self,
            self.central_widget,
            self.header_widget,
            self.drag_handle,
            self.badge_mode,
            self.badge_framework,
            self.label_stage,
        )
        for target in self._drag_targets:
            target.installEventFilter(self)

    def apply_theme(self) -> None:
        """Apply the system theme stylesheet."""
        current_theme = theme.get_current_theme()
        self.setStyleSheet(theme.generate_stylesheet(current_theme))

    def set_mode(self, mode: str) -> None:
        """Configure popup for 'fix' or 'refine' mode."""
        self._mode = mode
        if mode == "fix":
            self.badge_mode.setText("Fix")
            self.badge_mode.setObjectName("BadgeFix")
            self.badge_framework.setVisible(False)
            self.diff_view.setVisible(True)
            self.refine_container.setVisible(False)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        else:
            self.badge_mode.setText("Refine")
            self.badge_mode.setObjectName("BadgeRefine")
            self.badge_framework.setVisible(True)
            self.diff_view.setVisible(False)
            self.refine_container.setVisible(True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def show_for_fix(
        self,
        original_text: str,
        cursor_x: int,
        cursor_y: int,
        manual_mode: bool = False,
    ) -> None:
        """Display the popup for Fix mode."""
        self.set_mode("fix")
        self._original_text = original_text
        self._corrected_text = ""
        self.label_stage.setText("Checking grammar...")
        self.status_label.setText("")

        if manual_mode:
            self.manual_container.setVisible(True)
            self.manual_input.setText(original_text)
            self.diff_view.setVisible(False)
            self.position_near_cursor(cursor_x, cursor_y)
            self.show()
            self.activateWindow()
            self.manual_input.setFocus()
        else:
            self.manual_container.setVisible(False)
            self.diff_view.setVisible(True)
            self.diff_view.set_streaming_text("Analyzing and correcting...")
            self.position_near_cursor(cursor_x, cursor_y)
            self.show()

    def _on_manual_paste(self) -> None:
        try:
            from gram import winutil
            text = winutil.read_clipboard_text(retry_ms=50)
            if text:
                self.manual_input.setPlainText(text)
                self.manual_input.setFocus()
        except Exception:
            pass

    def show_for_refine(
        self,
        original_text: str,
        cursor_x: int,
        cursor_y: int,
    ) -> None:
        """Display the popup for Refine mode."""
        self.set_mode("refine")
        self._original_text = original_text
        self.label_stage.setText("Understanding request...")
        self.badge_framework.setText("...")
        self.prompt_editor.setPlainText("Analyzing prompt structure...")
        self.placeholder_alert.setVisible(False)
        self.manual_container.setVisible(False)

        self.position_near_cursor(cursor_x, cursor_y)
        self.show()
        self.activateWindow()
        self.prompt_editor.setFocus()

    def update_fix_stream(self, chunk: str) -> None:
        """Update live streamed tokens."""
        self._corrected_text += chunk
        self.diff_view.set_streaming_text(self._corrected_text)

    def set_fix_result(self, corrected: str) -> None:
        """Set finalized Fix result and render full diff."""
        self._corrected_text = corrected
        self.label_stage.setText("")
        self.diff_view.set_diff(self._original_text, corrected)

        if self._original_text.strip() == corrected.strip():
            self.btn_replace.setEnabled(True)
            self.btn_replace.setText("No Changes (Dismiss ↵)")
            self.btn_replace.setToolTip("Click or press Enter/Esc to dismiss")
            self.label_stage.setText("No changes needed")
        else:
            self.btn_replace.setEnabled(True)
            self.btn_replace.setText("Replace ↵")
            self.btn_replace.setToolTip("Replace in app (Enter)")
        self._reclamp_to_screen()

    def update_refine_stage(self, stage_text: str) -> None:
        """Update refine progress label."""
        self.label_stage.setText(stage_text)

    def set_refine_result(self, result: dict) -> None:
        """Set finalized Refine result."""
        self._refined_result = result
        self.label_stage.setText("")
        framework_name = result.get("framework_name", "Prompt")
        self.badge_framework.setText(framework_name.upper())

        prompt = result.get("prompt", "")
        self.prompt_editor.setPlainText(prompt)

        # Check for placeholders
        if "[PLACEHOLDER]" in prompt:
            self.placeholder_alert.setText(
                "Notice: [PLACEHOLDER] slots detected. Fill them in above before pasting if needed."
            )
            self.placeholder_alert.setVisible(True)
        else:
            self.placeholder_alert.setVisible(False)

        self.btn_replace.setEnabled(True)
        self.btn_replace.setText("Replace ↵")
        self._reclamp_to_screen()

    def show_error(self, message: str) -> None:
        """Display error status."""
        self.label_stage.setText("Failed")
        self.status_label.setText(f"⚠️ {message}")
        if self._mode == "fix":
            self.diff_view.set_streaming_text(f"Error: {message}")
        else:
            self.prompt_editor.setPlainText(f"Error: {message}")

    def _reclamp_to_screen(self) -> None:
        """Ensure window remains fully visible inside the screen boundary when resized."""
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        geo = self.geometry()
        x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()

        changed = False
        if x + w > avail.right() - 16:
            x = max(avail.left() + 16, avail.right() - 16 - w)
            changed = True
        if x < avail.left() + 16:
            x = avail.left() + 16
            changed = True

        if y + h > avail.bottom() - 16:
            y = max(avail.top() + 16, avail.bottom() - 16 - h)
            changed = True
        if y < avail.top() + 16:
            y = avail.top() + 16
            changed = True

        if changed:
            self.move(x, y)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reclamp_to_screen()

    def position_near_cursor(self, cursor_x: int, cursor_y: int) -> None:
        """Position and clamp popup inside active monitor available geometry."""
        point = QPoint(cursor_x, cursor_y)
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        if not screen:
            return

        avail = screen.availableGeometry()
        self.adjustSize()
        w = max(self.width(), 520)
        h = max(self.height(), 340)

        # Position slightly below and right of cursor
        x = cursor_x + 12
        y = cursor_y + 16

        # Flip to left if placing to the right would overflow monitor work area
        if x + w > avail.right() - 16:
            x = cursor_x - w - 12

        # Flip above if placing below would overflow monitor work area
        if y + h > avail.bottom() - 16:
            y = cursor_y - h - 16

        # Hard clamp to guarantee popup is never clipped off-screen
        x = max(avail.left() + 16, min(x, avail.right() - w - 16))
        y = max(avail.top() + 16, min(y, avail.bottom() - h - 16))

        self.setGeometry(x, y, w, h)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        """Track mouse clicks on header or container to allow window repositioning."""
        if hasattr(self, "_drag_targets") and watched in self._drag_targets:
            if event.type() == QEvent.Type.MouseButtonPress:
                mouse_event: QMouseEvent = event  # type: ignore[assignment]
                if mouse_event.button() == Qt.MouseButton.LeftButton:
                    self._drag_pos = mouse_event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    return False
            elif event.type() == QEvent.Type.MouseMove:
                mouse_event = event  # type: ignore[assignment]
                if self._drag_pos is not None and (mouse_event.buttons() & Qt.MouseButton.LeftButton):
                    self.move(mouse_event.globalPosition().toPoint() - self._drag_pos)
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_pos = None
                return False
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def _on_manual_submit(self) -> None:
        text = self.manual_input.toPlainText().strip()
        if text:
            self._original_text = text
            self.manual_container.setVisible(False)
            self.diff_view.setVisible(True)
            self.retry_requested.emit()

    def _on_replace_clicked(self) -> None:
        if self._mode == "fix" and self._original_text.strip() == self._corrected_text.strip():
            self.dismiss()
            return

        target_text = (
            self.prompt_editor.toPlainText()
            if self._mode == "refine"
            else self._corrected_text
        )
        if target_text:
            self.hide()
            self.replace_requested.emit(target_text)
            self.close()

    def _on_copy_clicked(self) -> None:
        target_text = (
            self.prompt_editor.toPlainText()
            if self._mode == "refine"
            else self._corrected_text
        )
        if target_text:
            self.copy_requested.emit(target_text)

    def _on_retry_clicked(self) -> None:
        self.retry_requested.emit()

    def dismiss(self) -> None:
        """Close popup without replacing."""
        self.dismissed.emit()
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Global keyboard shortcut handling within the popup."""
        key = event.key()
        modifiers = event.modifiers()

        if key == Qt.Key.Key_Escape:
            self.dismiss()
            return

        # Ctrl+Shift+C -> Copy
        if (
            key == Qt.Key.Key_C
            and (modifiers & Qt.KeyboardModifier.ControlModifier)
            and (modifiers & Qt.KeyboardModifier.ShiftModifier)
        ):
            self._on_copy_clicked()
            return

        # Ctrl+R -> Retry
        if key == Qt.Key.Key_R and (modifiers & Qt.KeyboardModifier.ControlModifier):
            self._on_retry_clicked()
            return

        # Enter -> Replace (if not typing in multiline text or with Ctrl modifier)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._mode == "fix" or (modifiers & Qt.KeyboardModifier.ControlModifier):
                if self.btn_replace.isEnabled():
                    self._on_replace_clicked()
                    return

        super().keyPressEvent(event)
