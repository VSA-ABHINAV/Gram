"""Unit tests for AGENT 2 (gram/inject.py).

Tests run without GUI or actual keyboard input by mocking Win32 layer.
"""

from __future__ import annotations

import pytest

from gram import capture, inject, winutil


class FakeSnapshot:
    def __init__(self, restored: bool = True, failed: tuple[str, ...] = ()) -> None:
        self.restored = restored
        self.failed = failed

    @classmethod
    def take(cls, retry_ms: int = 100) -> "FakeSnapshot":
        return cls()

    def restore(self, retry_ms: int = 100) -> tuple[bool, tuple[str, ...]]:
        return (self.restored, self.failed)


@pytest.fixture
def target() -> capture.CaptureTarget:
    return capture.CaptureTarget(
        hwnd=0x1234,
        pid=100,
        process_name="notepad.exe",
        window_title="Untitled - Notepad",
        is_terminal=False,
        cursor=(100, 100),
        elevated=False,
    )


@pytest.fixture
def terminal_target() -> capture.CaptureTarget:
    return capture.CaptureTarget(
        hwnd=0x5678,
        pid=200,
        process_name="windowsterminal.exe",
        window_title="Windows PowerShell",
        is_terminal=True,
        cursor=(200, 200),
        elevated=False,
    )


def test_is_electron_app():
    assert inject.is_electron_app("code.exe")
    assert inject.is_electron_app("Code.exe")
    assert inject.is_electron_app("slack.exe")
    assert not inject.is_electron_app("notepad.exe")
    assert not inject.is_electron_app("cmd.exe")


def test_inject_replacement_normal_app(monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget):
    sent_pastes: list[bool] = []
    clipboard_texts: list[str] = []

    monkeypatch.setattr(winutil, "get_foreground_window", lambda: target.hwnd)
    monkeypatch.setattr(winutil, "wait_for_modifiers_released", lambda timeout: ())
    monkeypatch.setattr(winutil, "ClipboardSnapshot", FakeSnapshot)
    monkeypatch.setattr(winutil, "set_clipboard_text", lambda text, exclude_history: clipboard_texts.append(text))
    monkeypatch.setattr(winutil, "send_paste", lambda is_terminal: sent_pastes.append(is_terminal))

    result = inject.inject_replacement(target, "REPLACEMENT_OK", settle_ms=0)

    assert result.status == inject.InjectionStatus.OK
    assert result.pasted is True
    assert clipboard_texts == ["REPLACEMENT_OK"]
    assert sent_pastes == [False]
    assert result.restore_ok is True


def test_inject_replacement_terminal_sends_backspaces(
    monkeypatch: pytest.MonkeyPatch, terminal_target: capture.CaptureTarget
):
    sent_pastes: list[bool] = []
    backspaces_sent: list[int] = []

    monkeypatch.setattr(winutil, "get_foreground_window", lambda: terminal_target.hwnd)
    monkeypatch.setattr(winutil, "wait_for_modifiers_released", lambda timeout: ())
    monkeypatch.setattr(winutil, "ClipboardSnapshot", FakeSnapshot)
    monkeypatch.setattr(winutil, "set_clipboard_text", lambda text, exclude_history: None)
    monkeypatch.setattr(winutil, "send_backspaces", lambda count: backspaces_sent.append(count))
    monkeypatch.setattr(winutil, "send_paste", lambda is_terminal: sent_pastes.append(is_terminal))

    result = inject.inject_replacement(
        terminal_target, "REPLACEMENT_OK", chars_to_replace=42, settle_ms=0
    )

    assert result.status == inject.InjectionStatus.OK
    assert result.pasted is True
    assert backspaces_sent == [42]
    assert sent_pastes == [True]


def test_inject_window_changed_degrades_to_copy_only(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
):
    clipboard_texts: list[str] = []

    # Foreground window is different (0x9999 != 0x1234) and focus fails
    monkeypatch.setattr(winutil, "get_foreground_window", lambda: 0x9999)
    monkeypatch.setattr(winutil, "focus_window", lambda hwnd: False)
    monkeypatch.setattr(winutil, "set_clipboard_text", lambda text, exclude_history: clipboard_texts.append(text))

    result = inject.inject_replacement(target, "REPLACEMENT_OK", settle_ms=0)

    assert result.status == inject.InjectionStatus.WINDOW_CHANGED
    assert result.pasted is False
    assert result.copied_to_clipboard is True
    assert clipboard_texts == ["REPLACEMENT_OK"]


def test_inject_clipboard_restored_even_on_paste_error(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
):
    restore_called = []

    class RestoringSnapshot:
        @classmethod
        def take(cls, retry_ms: int = 100):
            return cls()

        def restore(self, retry_ms: int = 100):
            restore_called.append(True)
            return (True, ())

    monkeypatch.setattr(winutil, "get_foreground_window", lambda: target.hwnd)
    monkeypatch.setattr(winutil, "wait_for_modifiers_released", lambda timeout: ())
    monkeypatch.setattr(winutil, "ClipboardSnapshot", RestoringSnapshot)
    monkeypatch.setattr(winutil, "set_clipboard_text", lambda text, exclude_history: None)

    def boom(is_terminal: bool):
        raise winutil.InputInjectionError("SendInput rejected events")

    monkeypatch.setattr(winutil, "send_paste", boom)

    result = inject.inject_replacement(target, "REPLACEMENT_OK", settle_ms=0)

    assert result.status == inject.InjectionStatus.FAILED
    assert result.pasted is False
    assert restore_called == [True]
    assert result.restore_ok is True


def test_inject_elevated_target_degrades_when_gram_not_elevated(
    monkeypatch: pytest.MonkeyPatch,
):
    elevated_target = capture.CaptureTarget(
        hwnd=0x7777,
        pid=500,
        process_name="cmd.exe",
        window_title="Administrator: Command Prompt",
        is_terminal=True,
        cursor=(50, 50),
        elevated=True,
    )
    clipboard_texts: list[str] = []

    monkeypatch.setattr(winutil, "get_foreground_window", lambda: elevated_target.hwnd)
    monkeypatch.setattr(winutil, "is_process_elevated", lambda pid: False)
    monkeypatch.setattr(winutil, "set_clipboard_text", lambda text, exclude_history: clipboard_texts.append(text))

    result = inject.inject_replacement(elevated_target, "ELEVATED_PASTE", settle_ms=0)

    assert result.status == inject.InjectionStatus.ELEVATED
    assert result.pasted is False
    assert result.copied_to_clipboard is True
    assert clipboard_texts == ["ELEVATED_PASTE"]

