"""Selection capture for Gram.

Owner: AGENT 1 - CAPTURE.

Algorithm (PLAN.md Section 5, steps 2-11):
  1. Record the foreground window, process, cursor and monitor.
  2. Wait for modifier keys to physically release.
  3. Snapshot every restorable clipboard format.
  4. Put a unique sentinel on the clipboard (history-excluded).
  5. Send Ctrl+C, or Ctrl+Insert in a terminal.
  6. Poll until the sentinel is replaced (max 400ms).
  7. Restore the original clipboard in a finally block, always.

The clipboard is restored even when capture fails, because the restore lives
in a finally block rather than on the success path.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Final

from gram import winutil

#: Clipboard poll budget from PLAN.md Section 5 step 8.
CAPTURE_TIMEOUT_MS: Final[int] = 400

#: Modifier release budget from PLAN.md Section 5 step 4.
MODIFIER_RELEASE_TIMEOUT_MS: Final[int] = 500

#: Some Electron/Chromium apps drop the first synthetic copy issued immediately
#: after a global hotkey. One retry after a short pause recovers them.
COPY_RETRY_DELAY_MS: Final[int] = 120

SENTINEL_PREFIX: Final[str] = "GRAM_SENTINEL_"


class CaptureStatus(str, Enum):
    """Outcome of a capture attempt."""

    OK = "ok"
    NO_SELECTION = "no_selection"
    CLIPBOARD_BUSY = "clipboard_busy"
    BLOCKLISTED = "blocklisted"


@dataclass(frozen=True)
class CaptureTarget:
    """Everything about the source window we need before touching it."""

    hwnd: int
    pid: int
    process_name: str
    window_title: str
    is_terminal: bool
    cursor: tuple[int, int]
    elevated: bool


@dataclass(frozen=True)
class CaptureResult:
    """Outcome of a capture attempt, including clipboard integrity."""

    status: CaptureStatus
    text: str
    target: CaptureTarget
    restore_ok: bool
    restore_failed_formats: tuple[str, ...]
    elapsed_ms: float
    retried: bool = False
    formats_after_copy: tuple[str, ...] = ()

    @property
    def char_count(self) -> int:
        """Number of characters captured."""
        return len(self.text)

    @property
    def is_rich_text(self) -> bool:
        """True if rich text formats (HTML, RTF) were copied alongside plain text."""
        rich_names = {"HTML Format", "Rich Text Format", "Rich Text Format Without Objects"}
        return any(fmt in rich_names for fmt in self.formats_after_copy)


def new_sentinel() -> str:
    """Return a sentinel that cannot collide with real clipboard content."""
    return f"{SENTINEL_PREFIX}{uuid.uuid4().hex}"


def resolve_target() -> CaptureTarget:
    """Describe the window that currently has focus."""
    hwnd = winutil.get_foreground_window()
    pid = winutil.get_window_pid(hwnd)
    process_name = winutil.get_process_name(pid)
    return CaptureTarget(
        hwnd=hwnd,
        pid=pid,
        process_name=process_name,
        window_title=winutil.get_window_title(hwnd),
        is_terminal=winutil.is_terminal(hwnd, process_name),
        cursor=winutil.get_cursor_pos(),
        elevated=winutil.is_process_elevated(pid),
    )


def capture_selection(
    target: CaptureTarget,
    *,
    timeout_ms: int = CAPTURE_TIMEOUT_MS,
    retry_on_empty: bool = True,
    retry_delay_ms: int = COPY_RETRY_DELAY_MS,
    blocklist: tuple[str, ...] | list[str] | None = None,
) -> CaptureResult:
    """Copy the current selection out of ``target`` and restore the clipboard.

    The clipboard is restored in a finally block, so a failure at any point
    still leaves the user's clipboard intact. If ``target`` matches ``blocklist``,
    capture is aborted immediately without modifying clipboard or sending input.
    """
    started = time.monotonic()

    def elapsed() -> float:
        return (time.monotonic() - started) * 1000

    # 1. Enforce blocklist (PLAN.md Section 10 & 14, M3)
    if blocklist:
        proc = (target.process_name or "").lower()
        if any(b.lower() in proc or proc in b.lower() for b in blocklist if b):
            return CaptureResult(
                status=CaptureStatus.BLOCKLISTED,
                text="",
                target=target,
                restore_ok=True,
                restore_failed_formats=(),
                elapsed_ms=elapsed(),
            )

    try:
        snapshot = winutil.ClipboardSnapshot.take()
    except winutil.ClipboardBusyError:
        # Nothing was mutated yet, so there is nothing to restore.
        return CaptureResult(
            status=CaptureStatus.CLIPBOARD_BUSY,
            text="",
            target=target,
            restore_ok=True,
            restore_failed_formats=(),
            elapsed_ms=elapsed(),
        )

    sentinel = new_sentinel()
    status = CaptureStatus.NO_SELECTION
    text = ""
    retried = False
    formats_after_copy: tuple[str, ...] = ()

    try:
        winutil.set_clipboard_text(sentinel, exclude_history=True)
        winutil.send_copy(target.is_terminal)
        captured = winutil.wait_for_clipboard_change(sentinel, timeout_ms)

        if captured is None and retry_on_empty:
            # The clipboard still holds our sentinel, so re-arming it cannot
            # destroy a capture that simply arrived late.
            retried = True
            time.sleep(retry_delay_ms / 1000)
            winutil.set_clipboard_text(sentinel, exclude_history=True)
            winutil.send_copy(target.is_terminal)
            captured = winutil.wait_for_clipboard_change(sentinel, timeout_ms)

        if captured is not None and captured.strip():
            text = captured
            status = CaptureStatus.OK
            try:
                formats_after_copy = winutil.clipboard_formats(retry_ms=0)
            except Exception:
                formats_after_copy = ()
        else:
            # Sample the clipboard before the finally block restores it, so a
            # failure report can distinguish "app copied nothing" from "app
            # copied something that was not text".
            try:
                formats_after_copy = winutil.clipboard_formats(retry_ms=0)
            except winutil.ClipboardBusyError:
                formats_after_copy = ("<clipboard busy>",)
    finally:
        restore_ok, failed_formats = snapshot.restore()

    return CaptureResult(
        status=status,
        text=text,
        target=target,
        restore_ok=restore_ok,
        restore_failed_formats=failed_formats,
        elapsed_ms=elapsed(),
        retried=retried,
        formats_after_copy=formats_after_copy,
    )
