"""Global hotkey registration for Gram.

Owner: AGENT 1 - CAPTURE (assigned by the main agent; PLAN.md Section 3
lists this module but Section 15's ownership table does not name an owner).

Uses RegisterHotKey, never a low-level keyboard hook: no admin rights, far
less antivirus friction (PLAN.md Section 11 and risk register).
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from typing import Callable, Final

from gram import winutil

#: Hotkey ids are per-thread, not global. Ids 1..2 are reserved for the two
#: modes described in PLAN.md Section 1.
HOTKEY_FIX_ID: Final[int] = 1
HOTKEY_REFINE_ID: Final[int] = 2

_VK_NAMES: Final[dict[int, str]] = {
    **{0x41 + i: chr(0x41 + i) for i in range(26)},
    **{0x30 + i: str(i) for i in range(10)},
    **{0x70 + i: f"F{i + 1}" for i in range(24)},
    winutil.VK_INSERT: "Insert",
    winutil.VK_DELETE: "Delete",
    winutil.VK_HOME: "Home",
    winutil.VK_END: "End",
    0x20: "Space",
    0x09: "Tab",
    0x0D: "Enter",
}


def vk_name(vk: int) -> str:
    """Return a display name for a virtual-key code."""
    return _VK_NAMES.get(vk, f"0x{vk:02X}")


def describe(modifiers: int, vk: int) -> str:
    """Return a human-readable chord label such as 'Ctrl+Alt+G'."""
    parts: list[str] = []
    if modifiers & winutil.MOD_CONTROL:
        parts.append("Ctrl")
    if modifiers & winutil.MOD_ALT:
        parts.append("Alt")
    if modifiers & winutil.MOD_SHIFT:
        parts.append("Shift")
    if modifiers & winutil.MOD_WIN:
        parts.append("Win")
    parts.append(vk_name(vk))
    return "+".join(parts)


def parse_chord(chord_str: str) -> tuple[int, int]:
    """Parse a human-readable chord like 'Ctrl+Alt+G' into (modifiers, vk)."""
    parts = [p.strip().upper() for p in chord_str.split("+") if p.strip()]
    modifiers = 0
    vk = 0
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            modifiers |= winutil.MOD_CONTROL
        elif part == "ALT":
            modifiers |= winutil.MOD_ALT
        elif part == "SHIFT":
            modifiers |= winutil.MOD_SHIFT
        elif part == "WIN":
            modifiers |= winutil.MOD_WIN
        elif len(part) == 1 and "A" <= part <= "Z":
            vk = ord(part)
        elif len(part) == 1 and "0" <= part <= "9":
            vk = ord(part)
        elif part.startswith("F") and part[1:].isdigit():
            f_num = int(part[1:])
            if 1 <= f_num <= 24:
                vk = 0x70 + (f_num - 1)
        elif part == "SPACE":
            vk = 0x20
        elif part == "ENTER":
            vk = 0x0D

    if vk == 0:
        vk = ord("G")
    if modifiers == 0:
        modifiers = winutil.MOD_CONTROL | winutil.MOD_ALT

    return modifiers, vk


def check_hotkey_available(modifiers: int, vk: int) -> tuple[bool, str]:
    """Test if a hotkey chord is currently available without conflicts.

    Returns (is_available, status_message).
    """
    test_id = 0x7FFF
    flags = modifiers | winutil.MOD_NOREPEAT
    if winutil.user32.RegisterHotKey(None, test_id, flags, vk):
        winutil.user32.UnregisterHotKey(None, test_id)
        return True, "Hotkey is available"
    error = ctypes.get_last_error()
    if error == winutil.ERROR_HOTKEY_ALREADY_REGISTERED:
        return False, "Conflict: Hotkey is already in use by another program"
    return False, f"Cannot register hotkey (error {error})"


@dataclass(frozen=True)
class Hotkey:
    """A single registered global hotkey."""

    id: int
    modifiers: int
    vk: int
    name: str

    @property
    def label(self) -> str:
        """Human-readable chord, e.g. 'Ctrl+Alt+G'."""
        return describe(self.modifiers, self.vk)


class HotkeyManager:
    """Registers hotkeys on the calling thread and pumps their messages.

    All methods must be called from the thread that will pump messages, because
    RegisterHotKey with a null window posts WM_HOTKEY to the calling thread's
    queue.
    """

    def __init__(self) -> None:
        self._registered: dict[int, Hotkey] = {}

    def register(self, hotkey: Hotkey) -> None:
        """Register ``hotkey``. Raises HotkeyConflictError if it is taken."""
        flags = hotkey.modifiers | winutil.MOD_NOREPEAT
        if not winutil.user32.RegisterHotKey(None, hotkey.id, flags, hotkey.vk):
            error = ctypes.get_last_error()
            if error == winutil.ERROR_HOTKEY_ALREADY_REGISTERED:
                raise winutil.HotkeyConflictError(
                    f"{hotkey.label} is already registered by another "
                    "application"
                )
            raise winutil.HotkeyRegistrationError(
                f"RegisterHotKey failed for {hotkey.label} "
                f"(GetLastError={error})"
            )
        self._registered[hotkey.id] = hotkey

    def unregister(self, hotkey_id: int) -> None:
        """Unregister one hotkey if it is registered."""
        if hotkey_id in self._registered:
            winutil.user32.UnregisterHotKey(None, hotkey_id)
            del self._registered[hotkey_id]

    def unregister_all(self) -> None:
        """Unregister every hotkey owned by this manager."""
        for hotkey_id in list(self._registered):
            self.unregister(hotkey_id)

    def reregister_all(self) -> None:
        """Unregister and re-register all hotkeys (e.g. after sleep/resume)."""
        current = list(self._registered.values())
        self.unregister_all()
        for hk in current:
            try:
                self.register(hk)
            except Exception:
                pass

    @property
    def registered(self) -> tuple[Hotkey, ...]:
        """Currently registered hotkeys."""
        return tuple(self._registered.values())

    def run(self, on_hotkey: Callable[[Hotkey], bool]) -> None:
        """Pump messages until ``on_hotkey`` returns False or a WM_QUIT arrives.

        PeekMessage with a short sleep is used instead of a blocking GetMessage
        so Python bytecode keeps running and Ctrl+C in the console is able to
        interrupt the loop.
        """
        message = winutil.MSG()
        while True:
            if winutil.user32.PeekMessageW(
                ctypes.byref(message), None, 0, 0, winutil.PM_REMOVE
            ):
                if message.message == winutil.WM_QUIT:
                    return
                if message.message == winutil.WM_POWERBROADCAST:
                    if message.wParam in (
                        winutil.PBT_APMRESUMEAUTOMATIC,
                        winutil.PBT_APMRESUMESUSPEND,
                    ):
                        self.reregister_all()
                if message.message == winutil.WM_HOTKEY:
                    hotkey = self._registered.get(int(message.wParam))
                    if hotkey is None:
                        continue
                    if not on_hotkey(hotkey):
                        return
            else:
                time.sleep(0.01)
