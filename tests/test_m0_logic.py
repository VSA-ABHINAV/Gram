"""Unit tests for the M0 capture path.

Win32 is mocked: these tests must never touch the real clipboard, because a
test that mutates the user's clipboard to prove clipboard safety is not a test
of clipboard safety.

Run: python -m pytest tests -q
"""

from __future__ import annotations

import time

import pytest

from gram import capture, hotkeys, winutil


# ──────────────────────────────────────────────────────────────────────
# Fakes
# ──────────────────────────────────────────────────────────────────────


class FakeSnapshot:
    """Stands in for winutil.ClipboardSnapshot."""

    instances: list["FakeSnapshot"] = []
    restore_ok: bool = True

    def __init__(self) -> None:
        self.restored = False
        self.restore_calls = 0

    @classmethod
    def take(cls, retry_ms: int = 100) -> "FakeSnapshot":
        snapshot = cls()
        cls.instances.append(snapshot)
        return snapshot

    def restore(self, retry_ms: int = 100) -> tuple[bool, tuple[str, ...]]:
        self.restored = True
        self.restore_calls += 1
        if self.restore_ok:
            return True, ()
        return False, ("CF_DIB",)


@pytest.fixture(autouse=True)
def _reset_fakes() -> None:
    FakeSnapshot.instances = []
    FakeSnapshot.restore_ok = True


@pytest.fixture
def target() -> capture.CaptureTarget:
    return capture.CaptureTarget(
        hwnd=0x1234,
        pid=4321,
        process_name="notepad.exe",
        window_title="Untitled - Notepad",
        is_terminal=False,
        cursor=(100, 200),
        elevated=False,
    )


def _patch_clipboard(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Replace every clipboard-touching call with a recorder."""
    calls: dict[str, object] = {"written": [], "copied": 0}

    def fake_set_text(text: str, *, exclude_history: bool = True, retry_ms: int = 100) -> None:
        calls["written"].append(text)  # type: ignore[union-attr]

    def fake_send_copy(is_terminal: bool) -> None:
        calls["copied"] = int(calls["copied"]) + 1  # type: ignore[arg-type]

    monkeypatch.setattr(winutil, "ClipboardSnapshot", FakeSnapshot)
    monkeypatch.setattr(winutil, "set_clipboard_text", fake_set_text)
    monkeypatch.setattr(winutil, "send_copy", fake_send_copy)
    return calls


# ──────────────────────────────────────────────────────────────────────
# Hotkey labels
# ──────────────────────────────────────────────────────────────────────


def test_hotkey_label_matches_plan_default() -> None:
    hotkey = hotkeys.Hotkey(
        id=1,
        modifiers=winutil.MOD_CONTROL | winutil.MOD_ALT,
        vk=ord("G"),
        name="Fix",
    )
    assert hotkey.label == "Ctrl+Alt+G"


def test_describe_orders_modifiers_canonically() -> None:
    mods = winutil.MOD_WIN | winutil.MOD_SHIFT | winutil.MOD_ALT | winutil.MOD_CONTROL
    assert hotkeys.describe(mods, ord("P")) == "Ctrl+Alt+Shift+Win+P"


# ──────────────────────────────────────────────────────────────────────
# Sentinel
# ──────────────────────────────────────────────────────────────────────


def test_sentinel_is_prefixed_and_unique() -> None:
    sentinels = {capture.new_sentinel() for _ in range(1000)}
    assert len(sentinels) == 1000
    assert all(s.startswith(capture.SENTINEL_PREFIX) for s in sentinels)


# ──────────────────────────────────────────────────────────────────────
# Clipboard format filtering
# ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "fmt",
    [
        winutil.win32con.CF_UNICODETEXT,
        winutil.win32con.CF_TEXT,
        winutil.win32con.CF_DSPTEXT,
        # CF_DIB is a memory block (BITMAPINFO + bits), not a GDI handle,
        # so it round-trips through SetClipboardData like any other bytes.
        winutil.win32con.CF_DIB,
        0xC000,  # a registered application format, e.g. HTML Format
    ],
)
def test_text_formats_are_restorable(fmt: int) -> None:
    assert winutil.is_restorable_format(fmt) is True


@pytest.mark.parametrize(
    "fmt",
    [
        winutil.win32con.CF_BITMAP,
        winutil.win32con.CF_ENHMETAFILE,
        winutil.win32con.CF_PALETTE,
        winutil.win32con.CF_HDROP,
        winutil.win32con.CF_OWNERDISPLAY,
        0x0300,  # CF_GDIOBJFIRST
    ],
)
def test_handle_formats_are_not_restorable(fmt: int) -> None:
    assert winutil.is_restorable_format(fmt) is False


# ──────────────────────────────────────────────────────────────────────
# Terminal detection
# ──────────────────────────────────────────────────────────────────────


def test_terminal_detected_by_window_class(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(winutil, "get_window_class_name", lambda hwnd: "ConsoleWindowClass")
    assert winutil.is_terminal(0x1, "explorer.exe") is True


def test_windows_terminal_detected_by_class(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        winutil, "get_window_class_name", lambda hwnd: "CASCADIA_HOSTING_WINDOW_CLASS"
    )
    assert winutil.is_terminal(0x1, "somehost.exe") is True


@pytest.mark.parametrize(
    "process_name",
    ["cmd.exe", "powershell.exe", "windowsterminal.exe", "pwsh.exe"],
)
def test_terminal_detected_by_process_name(
    monkeypatch: pytest.MonkeyPatch, process_name: str
) -> None:
    monkeypatch.setattr(winutil, "get_window_class_name", lambda hwnd: "Notepad")
    assert winutil.is_terminal(0x1, process_name) is True


def test_regular_app_is_not_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(winutil, "get_window_class_name", lambda hwnd: "Chrome_WidgetWin_1")
    assert winutil.is_terminal(0x1, "chrome.exe") is False


def test_copy_uses_ctrl_insert_in_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[tuple[int, ...], int]] = []
    monkeypatch.setattr(
        winutil, "send_key_combo", lambda mods, vk: sent.append((mods, vk))
    )
    winutil.send_copy(is_terminal_window=True)
    assert sent == [((winutil.VK_LCONTROL,), winutil.VK_INSERT)]


def test_copy_uses_ctrl_c_in_normal_app(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[tuple[int, ...], int]] = []
    monkeypatch.setattr(
        winutil, "send_key_combo", lambda mods, vk: sent.append((mods, vk))
    )
    winutil.send_copy(is_terminal_window=False)
    assert sent == [((winutil.VK_LCONTROL,), winutil.VK_C)]


def test_paste_uses_shift_insert_in_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[tuple[int, ...], int]] = []
    monkeypatch.setattr(
        winutil, "send_key_combo", lambda mods, vk: sent.append((mods, vk))
    )
    winutil.send_paste(is_terminal_window=True)
    assert sent == [((winutil.VK_LSHIFT,), winutil.VK_INSERT)]


# ──────────────────────────────────────────────────────────────────────
# Modifier waiting
# ──────────────────────────────────────────────────────────────────────


def test_ctrl_is_not_treated_as_chord_corrupting() -> None:
    """Ctrl must not block the wait: our own chord already holds Ctrl down."""
    assert winutil.VK_CONTROL not in winutil._CHORD_CORRUPTING_VKS
    assert winutil.VK_LCONTROL not in winutil._CHORD_CORRUPTING_VKS
    assert winutil.VK_RCONTROL not in winutil._CHORD_CORRUPTING_VKS


def test_alt_shift_win_are_chord_corrupting() -> None:
    for vk in (
        winutil.VK_MENU,
        winutil.VK_LMENU,
        winutil.VK_RMENU,
        winutil.VK_SHIFT,
        winutil.VK_LWIN,
        winutil.VK_RWIN,
    ):
        assert vk in winutil._CHORD_CORRUPTING_VKS


def test_wait_returns_immediately_when_nothing_corrupting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(winutil, "chord_corrupting_down", lambda: ())
    started = time.monotonic()
    remaining = winutil.wait_for_modifiers_released(500)
    assert remaining == ()
    assert (time.monotonic() - started) < 0.1


def test_wait_reports_modifier_still_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(winutil, "chord_corrupting_down", lambda: ("Alt",))
    started = time.monotonic()
    remaining = winutil.wait_for_modifiers_released(60)
    assert remaining == ("Alt",)
    assert (time.monotonic() - started) >= 0.05


# ──────────────────────────────────────────────────────────────────────
# Scan codes
# ──────────────────────────────────────────────────────────────────────


def test_key_event_carries_a_scan_code() -> None:
    """Chromium/Electron apps identify keys by scan code, so it must be set."""
    event = winutil._key_event(winutil.VK_C, keyup=False)
    assert event.union.ki.wVk == winutil.VK_C
    assert event.union.ki.wScan != 0


def test_insert_is_marked_extended() -> None:
    event = winutil._key_event(winutil.VK_INSERT, keyup=False)
    assert event.union.ki.dwFlags & winutil.KEYEVENTF_EXTENDEDKEY


# ──────────────────────────────────────────────────────────────────────
# capture_selection invariants
# ──────────────────────────────────────────────────────────────────────


def test_capture_returns_text_and_restores(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    _patch_clipboard(monkeypatch)
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: "hello"
    )

    result = capture.capture_selection(target)

    assert result.status is capture.CaptureStatus.OK
    assert result.text == "hello"
    assert result.char_count == 5
    assert result.restore_ok is True
    assert FakeSnapshot.instances[0].restore_calls == 1


def test_capture_reports_no_selection_and_still_restores(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    _patch_clipboard(monkeypatch)
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: None
    )
    monkeypatch.setattr(winutil, "clipboard_formats", lambda retry_ms=0: ("CF_UNICODETEXT",))

    result = capture.capture_selection(target, retry_delay_ms=1)

    assert result.status is capture.CaptureStatus.NO_SELECTION
    assert result.text == ""
    assert result.retried is True
    assert result.formats_after_copy == ("CF_UNICODETEXT",)
    assert FakeSnapshot.instances[0].restore_calls == 1


def test_whitespace_only_capture_is_no_selection(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    _patch_clipboard(monkeypatch)
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: "  \n\t "
    )

    result = capture.capture_selection(target)

    assert result.status is capture.CaptureStatus.NO_SELECTION


def test_clipboard_restored_even_if_send_copy_raises(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    """The core M0 invariant: an exception must not leave the clipboard altered."""
    _patch_clipboard(monkeypatch)

    def boom(is_terminal: bool) -> None:
        raise winutil.InputInjectionError("SendInput rejected the events")

    monkeypatch.setattr(winutil, "send_copy", boom)

    with pytest.raises(winutil.InputInjectionError):
        capture.capture_selection(target)

    assert FakeSnapshot.instances[0].restored is True
    assert FakeSnapshot.instances[0].restore_calls == 1


def test_clipboard_restored_even_if_sentinel_write_raises(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    _patch_clipboard(monkeypatch)

    def boom(text: str, *, exclude_history: bool = True, retry_ms: int = 100) -> None:
        raise winutil.ClipboardBusyError("clipboard vanished")

    monkeypatch.setattr(winutil, "set_clipboard_text", boom)

    with pytest.raises(winutil.ClipboardBusyError):
        capture.capture_selection(target)

    assert FakeSnapshot.instances[0].restore_calls == 1


def test_busy_clipboard_reports_without_mutating(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    # Install the fake first: without this the real Win32 path would run and
    # the test would mutate the developer's actual clipboard.
    _patch_clipboard(monkeypatch)

    def boom(retry_ms: int = 100) -> FakeSnapshot:
        raise winutil.ClipboardBusyError("held by another process")

    monkeypatch.setattr(
        FakeSnapshot, "take", classmethod(lambda cls, retry_ms=100: boom(retry_ms))
    )

    result = capture.capture_selection(target)

    assert result.status is capture.CaptureStatus.CLIPBOARD_BUSY
    assert result.restore_ok is True
    assert FakeSnapshot.instances == []


def test_partial_restore_is_reported_not_hidden(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    _patch_clipboard(monkeypatch)
    FakeSnapshot.restore_ok = False
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: "text"
    )

    result = capture.capture_selection(target)

    assert result.restore_ok is False
    assert result.restore_failed_formats == ("CF_DIB",)


def test_terminal_target_uses_terminal_copy(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    calls = _patch_clipboard(monkeypatch)
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: "x"
    )
    terminal_target = capture.CaptureTarget(
        hwnd=target.hwnd,
        pid=target.pid,
        process_name="powershell.exe",
        window_title="Windows PowerShell",
        is_terminal=True,
        cursor=target.cursor,
        elevated=False,
    )

    capture.capture_selection(terminal_target)

    assert calls["copied"] == 1


def test_capture_retries_once_when_first_copy_is_dropped(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    """Electron apps sometimes ignore the first synthetic copy after a hotkey."""
    calls = _patch_clipboard(monkeypatch)
    responses = iter([None, "recovered text"])

    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: next(responses)
    )

    result = capture.capture_selection(target, retry_delay_ms=1)

    assert result.status is capture.CaptureStatus.OK
    assert result.text == "recovered text"
    assert result.retried is True
    assert calls["copied"] == 2


def test_capture_does_not_retry_when_first_copy_works(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    calls = _patch_clipboard(monkeypatch)
    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: "fine"
    )

    result = capture.capture_selection(target)

    assert result.retried is False
    assert calls["copied"] == 1


def test_retry_does_not_clobber_a_late_capture(
    monkeypatch: pytest.MonkeyPatch, target: capture.CaptureTarget
) -> None:
    """A retry re-arms the sentinel; it must not destroy text already captured."""
    _patch_clipboard(monkeypatch)
    responses = iter(["late but valid", "should not be reached"])

    monkeypatch.setattr(
        winutil, "wait_for_clipboard_change", lambda sentinel, timeout_ms: next(responses)
    )

    result = capture.capture_selection(target, retry_delay_ms=1)

    assert result.status is capture.CaptureStatus.OK
    assert result.text == "late but valid"
    assert result.retried is False
