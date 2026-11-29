"""Text replacement injection for Gram.

Owner: AGENT 2 — INJECT.

Pastes replacement text into the target application window with:
- HWND verification: Ensures the target window is still in the foreground.
  If the user switched windows, degrades safely to a copy-only fallback
  (PLAN.md Section 12).
- Terminal awareness: When injecting into a terminal (PowerShell, cmd,
  Windows Terminal), replaces captured text cleanly by backspacing over the
  captured character count before pasting with Shift+Insert.
- Electron/VS Code resilience: Uses generous settle times (650ms) and
  ensures proper modifier chord hold times so synthetic Ctrl+V is not dropped.
- Clipboard integrity: Always snapshots and restores the user's real clipboard
  in try/finally blocks.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from enum import Enum
from typing import Final

from gram import capture, winutil

#: Settle delay for native GUI applications (Notepad, Word, etc.).
PASTE_SETTLE_MS_DEFAULT: Final[int] = 400

#: Settle delay for Electron/Chromium apps (VS Code, Chrome, Slack, etc.).
#: Electron's multi-process IPC takes longer to read the clipboard before
#: we restore the original content.
PASTE_SETTLE_MS_ELECTRON: Final[int] = 650

#: Settle delay for terminals.
PASTE_SETTLE_MS_TERMINAL: Final[int] = 400


class InjectionStatus(str, Enum):
    """Outcome of an injection attempt."""

    OK = "ok"
    WINDOW_CHANGED = "window_changed"
    ELEVATED = "elevated"
    CLIPBOARD_BUSY = "clipboard_busy"
    RESTORE_FAILED = "restore_failed"
    FAILED = "failed"


@dataclass(frozen=True)
class InjectionResult:
    """Detailed result of an injection attempt."""

    status: InjectionStatus
    pasted: bool
    copied_to_clipboard: bool
    restore_ok: bool
    restore_failed_formats: tuple[str, ...]
    elapsed_ms: float
    error_message: str = ""


def is_electron_app(process_name: str) -> bool:
    """Return True if ``process_name`` is a known Electron/Chromium editor."""
    lowered = (process_name or "").lower()
    return any(name in lowered for name in ("code", "electron", "slack", "discord", "atom"))


def inject_replacement(
    target: capture.CaptureTarget,
    replacement: str,
    *,
    chars_to_replace: int = 0,
    settle_ms: int | None = None,
) -> InjectionResult:
    """Inject ``replacement`` into ``target`` window, replacing ``chars_to_replace`` characters."""
    started = time.monotonic()

    def elapsed() -> float:
        return (time.monotonic() - started) * 1000

    # 1. HWND verification & refocusing
    current_hwnd = winutil.get_foreground_window()
    if current_hwnd != target.hwnd:
        if not winutil.focus_window(target.hwnd):
            # Degrade to copy-only fallback (PLAN.md Section 12)
            try:
                winutil.set_clipboard_text(replacement, exclude_history=False)
                return InjectionResult(
                    status=InjectionStatus.WINDOW_CHANGED,
                    pasted=False,
                    copied_to_clipboard=True,
                    restore_ok=True,
                    restore_failed_formats=(),
                    elapsed_ms=elapsed(),
                    error_message="Foreground window changed; copied replacement to clipboard instead.",
                )
            except Exception as exc:
                return InjectionResult(
                    status=InjectionStatus.FAILED,
                    pasted=False,
                    copied_to_clipboard=False,
                    restore_ok=True,
                    restore_failed_formats=(),
                    elapsed_ms=elapsed(),
                    error_message=f"Failed to copy to clipboard on window switch: {exc}",
                )
        if is_electron_app(target.process_name):
            time.sleep(0.05)

    # 2. Elevated check
    if target.elevated:
        if not winutil.is_process_elevated(os.getpid()):
            try:
                winutil.set_clipboard_text(replacement, exclude_history=False)
                return InjectionResult(
                    status=InjectionStatus.ELEVATED,
                    pasted=False,
                    copied_to_clipboard=True,
                    restore_ok=True,
                    restore_failed_formats=(),
                    elapsed_ms=elapsed(),
                    error_message="Target window is elevated. Run Gram as administrator to paste here.",
                )
            except Exception as exc:
                return InjectionResult(
                    status=InjectionStatus.FAILED,
                    pasted=False,
                    copied_to_clipboard=False,
                    restore_ok=True,
                    restore_failed_formats=(),
                    elapsed_ms=elapsed(),
                    error_message=f"Target is elevated: {exc}",
                )

    # 3. Wait for any held modifiers to physically release
    still_held = winutil.wait_for_modifiers_released(capture.MODIFIER_RELEASE_TIMEOUT_MS)
    if still_held:
        return InjectionResult(
            status=InjectionStatus.FAILED,
            pasted=False,
            copied_to_clipboard=False,
            restore_ok=True,
            restore_failed_formats=(),
            elapsed_ms=elapsed(),
            error_message=f"Modifiers still held before paste: {', '.join(still_held)}",
        )

    # 4. Take snapshot of existing clipboard
    try:
        pre_paste = winutil.ClipboardSnapshot.take()
    except winutil.ClipboardBusyError as exc:
        return InjectionResult(
            status=InjectionStatus.CLIPBOARD_BUSY,
            pasted=False,
            copied_to_clipboard=False,
            restore_ok=True,
            restore_failed_formats=(),
            elapsed_ms=elapsed(),
            error_message=f"Clipboard busy before paste: {exc}",
        )

    restore_ok = True
    restore_failed_formats: tuple[str, ...] = ()
    pasted = False

    # Determine settle delay
    if settle_ms is None:
        if target.is_terminal:
            settle_ms = PASTE_SETTLE_MS_TERMINAL
        elif is_electron_app(target.process_name):
            settle_ms = PASTE_SETTLE_MS_ELECTRON
        else:
            settle_ms = PASTE_SETTLE_MS_DEFAULT

    try:
        # Place replacement on clipboard with history exclusion
        winutil.set_clipboard_text(replacement, exclude_history=True)

        # 5. Inject keystrokes
        if target.is_terminal:
            # In terminals, copying clears the selection and leaves the caret at
            # the end of the line. Erase the captured text before pasting replacement.
            if chars_to_replace > 0:
                winutil.send_backspaces(chars_to_replace)
                time.sleep(0.02)
            winutil.send_paste(True)
        else:
            winutil.send_paste(False)

        pasted = True
        time.sleep(settle_ms / 1000)

    except Exception as exc:
        return InjectionResult(
            status=InjectionStatus.FAILED,
            pasted=False,
            copied_to_clipboard=False,
            restore_ok=True,
            restore_failed_formats=(),
            elapsed_ms=elapsed(),
            error_message=f"Keystroke injection failed: {exc}",
        )
    finally:
        # 6. Always restore original clipboard in finally block
        restore_ok, restore_failed_formats = pre_paste.restore()

    if not restore_ok:
        return InjectionResult(
            status=InjectionStatus.RESTORE_FAILED,
            pasted=pasted,
            copied_to_clipboard=False,
            restore_ok=False,
            restore_failed_formats=restore_failed_formats,
            elapsed_ms=elapsed(),
            error_message="Clipboard restore failed after paste.",
        )

    return InjectionResult(
        status=InjectionStatus.OK,
        pasted=pasted,
        copied_to_clipboard=False,
        restore_ok=True,
        restore_failed_formats=(),
        elapsed_ms=elapsed(),
    )
