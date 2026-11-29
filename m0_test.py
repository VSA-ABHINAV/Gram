"""Gram M0 feasibility spike - console only, no UI, no LLM.

Run:
    cd D:\\Gram
    python m0_test.py

Press Ctrl+Alt+G in any app with text selected. The script captures the
selection, prints it, and pastes GRAM_TEST_OK in its place. Press Ctrl+C in
this console to stop.

Owner: main agent (spike driver). Imports AGENT 1's modules only.
Gate: PLAN.md Section 14, M0.
"""

from __future__ import annotations

import sys
import time
from typing import Final

from gram import capture, hotkeys, inject, winutil

#: The fixed replacement string required by the M0 gate.
REPLACEMENT: Final[str] = "GRAM_TEST_OK"

#: The exact sentence the owner types in each app (PLAN.md Section 14, M0).
TEST_SENTENCE: Final[str] = "He don't know nothing about this topic."

#: Exit code used when clipboard integrity is compromised.
EXIT_CLIPBOARD_BROKEN: Final[int] = 2


class RunState:
    """Tracks whether a critical failure ended the run."""

    def __init__(self, diag: bool = False) -> None:
        self.clipboard_broken = False
        self.diag = diag


def handle_trigger(hotkey: hotkeys.Hotkey, state: RunState) -> bool:
    """Handle one hotkey press. Returns False if the loop must stop."""
    print()
    print(f"[{time.strftime('%H:%M:%S')}] {hotkey.label} pressed")

    target = capture.resolve_target()
    if not target.hwnd:
        print("  ! no foreground window - press the hotkey from an app window")
        return True

    print(
        f"  target: {target.process_name or 'unknown'} "
        f"hwnd=0x{target.hwnd:X} "
        f"terminal={target.is_terminal} "
        f"elevated={target.elevated}"
    )
    print(f"  title : {target.window_title[:60]}")

    held = winutil.modifiers_down()
    print(f"  modifiers held at trigger: {', '.join(held) if held else 'none'}")

    blocking = winutil.wait_for_modifiers_released(
        capture.MODIFIER_RELEASE_TIMEOUT_MS
    )
    if blocking:
        print(
            f"  ! chord-corrupting modifiers still held after 500ms: "
            f"{', '.join(blocking)}"
        )
        print(
            "FAIL-MODIFIERS-HELD: release Ctrl/Alt/Shift/Win before "
            "pressing the hotkey, then try again"
        )
        return True

    result = capture.capture_selection(target)

    if state.diag:
        if result.formats_after_copy:
            print(
                "  [diag] clipboard formats the app left behind: "
                f"{', '.join(result.formats_after_copy)}"
            )
        else:
            print("  [diag] clipboard formats after copy: <captured cleanly>")
        print(f"  [diag] retried={result.retried} elapsed={result.elapsed_ms:.0f}ms")

    if result.status is capture.CaptureStatus.CLIPBOARD_BUSY:
        print("  ! clipboard was held by another process")
        print("FAIL-NO-SELECTION: nothing was selected")
        return True

    if not result.restore_ok:
        print("FAIL-RESTORE: clipboard restore failed (critical)")
        print(f"  unrestorable formats: {', '.join(result.restore_failed_formats)}")
        print()
        print("Stopping: clipboard integrity is non-negotiable (PLAN.md M0 gate).")
        state.clipboard_broken = True
        return False

    if result.status is capture.CaptureStatus.NO_SELECTION:
        print("NO SELECTION DETECTED")
        if target.elevated:
            print("  hint: target is elevated - run Gram as administrator")
        print("FAIL-NO-SELECTION: nothing was selected")
        return True

    print(f"CAPTURED: {result.text}")

    inj = inject.inject_replacement(
        target,
        REPLACEMENT,
        chars_to_replace=result.char_count,
    )

    if not inj.pasted:
        if inj.status == inject.InjectionStatus.WINDOW_CHANGED:
            print("FAIL-WINDOW-CHANGED: foreground window changed before paste")
        elif inj.status == inject.InjectionStatus.ELEVATED:
            print("FAIL-ELEVATED: target window is elevated; run Gram as administrator")
        elif inj.status == inject.InjectionStatus.RESTORE_FAILED:
            print(f"FAIL-RESTORE: clipboard restore failed: {', '.join(inj.restore_failed_formats)}")
            state.clipboard_broken = True
            return False
        else:
            print(f"FAIL-PASTE: {inj.error_message or 'paste did not work'}")
        return True

    print(f"PASS: captured {result.char_count} chars, pasted replacement")
    print(f"  capture took {result.elapsed_ms:.0f}ms, injection took {inj.elapsed_ms:.0f}ms")
    return True


def main() -> int:
    """Register the hotkey and pump messages until the user stops us."""
    diag = "--diag" in sys.argv[1:]
    dpi_mode = winutil.set_dpi_awareness()

    print("=" * 66)
    print("  GRAM - M0 FEASIBILITY SPIKE")
    print("=" * 66)
    print(f"  Python     : {sys.version.split()[0]}")
    print(f"  DPI mode   : {dpi_mode}")
    print(f"  Test text  : {TEST_SENTENCE}")
    print(f"  Replacement: {REPLACEMENT}")
    print()
    print("  In each app: type the test sentence, select it all, then")
    print("  press Ctrl+Alt+G. Watch this console, then check the app.")
    print("  Press Ctrl+C here to stop.")
    if diag:
        print("  Diagnostic mode ON: clipboard formats will be dumped.")
    print()

    manager = hotkeys.HotkeyManager()
    hotkey = hotkeys.Hotkey(
        id=hotkeys.HOTKEY_FIX_ID,
        modifiers=winutil.MOD_CONTROL | winutil.MOD_ALT,
        vk=ord("G"),
        name="M0 Fix",
    )

    try:
        manager.register(hotkey)
    except winutil.HotkeyConflictError as exc:
        print(f"  ! {exc}")
        print("  Close the other app using this chord, or pick another one.")
        return 1
    except winutil.HotkeyRegistrationError as exc:
        print(f"  ! hotkey registration failed: {exc}")
        return 1

    print(f"Hotkey registered. Ready.  ({hotkey.label})")
    print()

    state = RunState(diag=diag)

    def on_hotkey(pressed: hotkeys.Hotkey) -> bool:
        return handle_trigger(pressed, state)

    try:
        manager.run(on_hotkey)
    except KeyboardInterrupt:
        print()
        print("Stopped by user.")
    finally:
        manager.unregister_all()
        print("Hotkey unregistered. Bye.")

    return EXIT_CLIPBOARD_BROKEN if state.clipboard_broken else 0


if __name__ == "__main__":
    sys.exit(main())
