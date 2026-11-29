"""Unit tests for Milestone M2 logic (Diffing, Themes, Workers, Geometry).

Tests run headless without requiring interactive GUI display.
"""

from __future__ import annotations

import pytest

from gram import diffing
from gram.ui import theme
from gram.workers import FixWorker, RefineWorker


def test_tokenize_preserves_exact_text():
    sample = "He don't know nothing about this topic, right?"
    tokens = diffing.tokenize(sample)
    assert "".join(tokens) == sample
    assert diffing.tokenize("") == []


def test_compute_word_diff_identical():
    text = "Everything is already correct."
    ops = diffing.compute_word_diff(text, text)
    assert len(ops) == 1
    assert ops[0].tag == "equal"
    assert ops[0].old_text == text
    assert ops[0].new_text == text


def test_compute_word_diff_modifications():
    orig = "He don't know nothing."
    corr = "He does not know anything."
    ops = diffing.compute_word_diff(orig, corr)

    assert any(op.tag == "replace" for op in ops)
    # The reconstructed strings match inputs
    reconstructed_orig = "".join(op.old_text for op in ops)
    reconstructed_corr = "".join(op.new_text for op in ops)
    assert reconstructed_orig == orig
    assert reconstructed_corr == corr


def test_summarize_changes():
    orig = "He don't know nothing about this topic."
    corr = "He does not know anything about this topic."
    ops = diffing.compute_word_diff(orig, corr)
    changes = diffing.summarize_changes(ops)

    assert len(changes) > 0
    assert any("don't" in c or "nothing" in c for c in changes)


def test_render_html_diff_escapes_html():
    orig = "Use <script>alert('xss')</script> here."
    corr = "Use <b>safe code</b> here."
    ops = diffing.compute_word_diff(orig, corr)
    html_out = diffing.render_html_diff(ops, dark_mode=True)

    # Must NOT contain raw unescaped HTML/script tags
    assert "<script>" not in html_out
    assert "<b>" not in html_out
    assert "&lt;" in html_out
    assert "&gt;" in html_out
    assert "alert" in html_out


def test_theme_generation():
    dark_colors = theme.DARK_THEME
    light_colors = theme.LIGHT_THEME
    assert dark_colors.is_dark is True
    assert light_colors.is_dark is False

    dark_qss = theme.generate_stylesheet(dark_colors)
    light_qss = theme.generate_stylesheet(light_colors)
    assert "QWidget#CentralWidget" in dark_qss
    assert "QWidget#CentralWidget" in light_qss
    assert dark_colors.bg_window in dark_qss
    assert light_colors.bg_window in light_qss


def test_worker_cancellation():
    fix_worker = FixWorker("Some test text")
    assert fix_worker._cancelled is False
    fix_worker.cancel()
    assert fix_worker._cancelled is True

    refine_worker = RefineWorker("Some test text")
    assert refine_worker._cancelled is False
    refine_worker.cancel()
    assert refine_worker._cancelled is True


def test_refine_service_init_compatibility():
    from gram.llm.base import LLMProvider
    from gram.llm.refine_service import RefineService

    class DummyProvider(LLMProvider):
        def chat(self, request): pass
        def chat_stream(self, request): pass
        def is_available(self): return True
        def ensure_model(self, model): pass
        def health_check(self, timeout_s=5.0): return True
        def provider_info(self): pass

    dummy = DummyProvider()
    # Test both keyword argument shapes:
    service1 = RefineService(dummy, system_prompt="prompt")
    service2 = RefineService(dummy, classify_system_prompt="prompt", slots_system_prompt="prompt")
    assert service1._classify_system_prompt == "prompt"
    assert service2._classify_system_prompt == "prompt"


def test_popup_no_changes_dismissal(qapp: object):
    from gram.ui.popup import GramPopup

    popup = GramPopup()
    popup.show_for_fix("He is good.", 100, 100)
    popup.set_fix_result("He is good.")
    assert popup.btn_replace.isEnabled() is True
    assert "No Changes" in popup.btn_replace.text()

    dismissed = []
    popup.dismissed.connect(lambda: dismissed.append(True))
    popup._on_replace_clicked()
    assert len(dismissed) == 1
    popup.close()


def test_popup_close_and_dismiss_buttons(qapp: object):
    from gram.ui.popup import GramPopup

    popup = GramPopup()
    popup.show_for_fix("Original error text", 200, 200)

    # Both header close button and footer dismiss button exist
    assert hasattr(popup, "btn_close")
    assert hasattr(popup, "btn_dismiss")
    assert popup.btn_dismiss.text() == "Dismiss"

    dismissed = []
    popup.dismissed.connect(lambda: dismissed.append(True))

    popup.btn_dismiss.click()
    assert len(dismissed) == 1

    popup.show_for_fix("Another test", 200, 200)
    popup.btn_close.click()
    assert len(dismissed) == 2
    popup.close()


def test_popup_dragging_repositions_window(qapp: object):
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from gram.ui.popup import GramPopup

    popup = GramPopup()
    popup.setGeometry(100, 100, 500, 300)
    initial_pos = popup.pos()

    # Simulate left mouse press at global (120, 120) -> relative (20, 20) inside popup
    press_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(20, 20),
        QPointF(120, 120),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    popup.mousePressEvent(press_event)
    assert popup._drag_pos is not None

    # Simulate moving mouse by +50px, +30px to global (170, 150)
    move_event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(70, 50),
        QPointF(170, 150),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    popup.mouseMoveEvent(move_event)
    assert popup.pos().x() == initial_pos.x() + 50
    assert popup.pos().y() == initial_pos.y() + 30

    # Simulate mouse release
    release_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(70, 50),
        QPointF(170, 150),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    popup.mouseReleaseEvent(release_event)
    assert popup._drag_pos is None
    popup.close()


def test_popup_screen_clamping(qapp: object):
    from PyQt6.QtGui import QGuiApplication
    from gram.ui.popup import GramPopup

    screen = QGuiApplication.primaryScreen()
    if not screen:
        return
    avail = screen.availableGeometry()

    popup = GramPopup()
    # Attempt to place near the bottom-right corner of the monitor
    popup.position_near_cursor(avail.right() - 5, avail.bottom() - 5)

    geo = popup.geometry()
    # Must be completely inside the available geometry with padding
    assert geo.right() <= avail.right()
    assert geo.bottom() <= avail.bottom()
    assert geo.left() >= avail.left()
    assert geo.top() >= avail.top()

    # Expanding window dimensions triggers reclamp inside bounds
    popup.setGeometry(avail.right() - 100, avail.bottom() - 100, 500, 400)
    popup._reclamp_to_screen()
    new_geo = popup.geometry()
    assert new_geo.right() <= avail.right()
    assert new_geo.bottom() <= avail.bottom()
    popup.close()


