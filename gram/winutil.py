"""Win32 helpers for Gram: windows, processes, clipboard, modifiers, input.

Owner: AGENT 1 - CAPTURE.

This module is deliberately free of UI and LLM imports so it can be used
from a console spike (M0) and from the PyQt6 app (M2+) unchanged.

Design rules enforced here (PLAN.md Section 16):
  * Every clipboard mutation happens between OpenClipboard/CloseClipboard
    inside a try/finally.
  * Clipboard writes set the Windows clipboard-history exclusion flags so
    captured text never enters clipboard history (PLAN.md Section 11).
  * Input is simulated with SendInput, never low-level hooks.
"""

from __future__ import annotations

import ctypes
import struct
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Final

import psutil
import pywintypes
import win32clipboard
import win32con
import win32gui
import win32process

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)


# ──────────────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────────────

VK_LSHIFT: Final[int] = 0xA0
VK_RSHIFT: Final[int] = 0xA1
VK_LCONTROL: Final[int] = 0xA2
VK_RCONTROL: Final[int] = 0xA3
VK_LMENU: Final[int] = 0xA4
VK_RMENU: Final[int] = 0xA5
VK_LWIN: Final[int] = 0x5B
VK_RWIN: Final[int] = 0x5C
VK_SHIFT: Final[int] = 0x10
VK_CONTROL: Final[int] = 0x11
VK_MENU: Final[int] = 0x12
VK_CAPITAL: Final[int] = 0x14
VK_BACK: Final[int] = 0x08
VK_C: Final[int] = 0x43
VK_V: Final[int] = 0x56
VK_INSERT: Final[int] = 0x2D
VK_DELETE: Final[int] = 0x2E
VK_HOME: Final[int] = 0x24
VK_END: Final[int] = 0x23
VK_PRIOR: Final[int] = 0x21
VK_NEXT: Final[int] = 0x22
VK_LEFT: Final[int] = 0x25
VK_UP: Final[int] = 0x26
VK_RIGHT: Final[int] = 0x27
VK_DOWN: Final[int] = 0x28
VK_DIVIDE: Final[int] = 0x6F
VK_NUMLOCK: Final[int] = 0x90
VK_SNAPSHOT: Final[int] = 0x2C

WM_HOTKEY: Final[int] = 0x0312
WM_QUIT: Final[int] = 0x0012
WM_POWERBROADCAST: Final[int] = 0x0218
PBT_APMRESUMEAUTOMATIC: Final[int] = 0x0012
PBT_APMRESUMESUSPEND: Final[int] = 0x0007
PM_REMOVE: Final[int] = 0x0001

MOD_ALT: Final[int] = 0x0001
MOD_CONTROL: Final[int] = 0x0002
MOD_SHIFT: Final[int] = 0x0004
MOD_WIN: Final[int] = 0x0008
MOD_NOREPEAT: Final[int] = 0x4000

ERROR_HOTKEY_ALREADY_REGISTERED: Final[int] = 1409

KEYEVENTF_KEYUP: Final[int] = 0x0002
KEYEVENTF_EXTENDEDKEY: Final[int] = 0x0001
INPUT_KEYBOARD: Final[int] = 1

#: Keys that must be sent with the extended-key flag to behave correctly.
_EXTENDED_VKS: Final[frozenset[int]] = frozenset(
    {
        VK_INSERT,
        VK_DELETE,
        VK_HOME,
        VK_END,
        VK_PRIOR,
        VK_NEXT,
        VK_LEFT,
        VK_UP,
        VK_RIGHT,
        VK_DOWN,
        VK_RCONTROL,
        VK_RMENU,
        VK_DIVIDE,
        VK_NUMLOCK,
        VK_SNAPSHOT,
    }
)

#: Modifier virtual keys with display names, polled before simulating input.
_MODIFIER_VK_NAMES: Final[tuple[tuple[int, str], ...]] = (
    (VK_SHIFT, "Shift"),
    (VK_LSHIFT, "LShift"),
    (VK_RSHIFT, "RShift"),
    (VK_CONTROL, "Ctrl"),
    (VK_LCONTROL, "LCtrl"),
    (VK_RCONTROL, "RCtrl"),
    (VK_MENU, "Alt"),
    (VK_LMENU, "LAlt"),
    (VK_RMENU, "RAlt"),
    (VK_LWIN, "LWin"),
    (VK_RWIN, "RWin"),
)

#: Modifiers that must be up before we simulate input, because they change the
#: meaning of the chord (Ctrl+Shift+C, Ctrl+Alt+C, Win+C are all different).
#: Ctrl is deliberately excluded: the chord we send already contains Ctrl, so a
#: still-held Ctrl produces exactly the intended keystroke rather than a
#: corrupted one. Including it made every capture wait the full 500ms.
_CHORD_CORRUPTING_VKS: Final[frozenset[int]] = frozenset(
    {
        VK_SHIFT,
        VK_LSHIFT,
        VK_RSHIFT,
        VK_MENU,
        VK_LMENU,
        VK_RMENU,
        VK_LWIN,
        VK_RWIN,
    }
)

#: Process names that host a terminal. PLAN.md Section 12 requires Ctrl+Insert
#: rather than Ctrl+C in these, because Ctrl+C kills the foreground process.
#: The three names named in the plan come first; the rest are the same hazard
#: under different binaries (PowerShell 7, Windows Terminal launcher, the
#: console host itself) and are included so the guard cannot be bypassed by
#: launching the terminal a slightly different way.
TERMINAL_PROCESS_NAMES: Final[frozenset[str]] = frozenset(
    {
        "cmd.exe",
        "powershell.exe",
        "windowsterminal.exe",
        "pwsh.exe",
        "wt.exe",
        "conhost.exe",
        "openconsole.exe",
    }
)

#: Terminal windows are also identified by window class, because for a classic
#: console window GetForegroundWindow often returns a window owned by
#: conhost.exe rather than by powershell.exe. Class detection is the reliable
#: signal; process-name detection is the backstop.
TERMINAL_WINDOW_CLASSES: Final[frozenset[str]] = frozenset(
    {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"}
)

#: Clipboard formats that hold GDI handles or owner-drawn content. Their raw
#: bytes cannot be restored with SetClipboardData, so they are recorded as
#: "not restorable" instead of being silently corrupted (PLAN.md Section 12:
#: "Non-text clipboard before trigger - preserve and restore").
_GDI_HANDLE_FORMATS: Final[frozenset[int]] = frozenset(
    {
        win32con.CF_BITMAP,
        win32con.CF_METAFILEPICT,
        win32con.CF_PALETTE,
        win32con.CF_ENHMETAFILE,
        win32con.CF_DSPBITMAP,
        win32con.CF_DSPMETAFILEPICT,
        win32con.CF_DSPENHMETAFILE,
        win32con.CF_OWNERDISPLAY,
        0x0E,  # CF_PRIVATE - not exposed by pywin32
    }
)

_CF_GDIOBJFIRST: Final[int] = 0x0300
_CF_GDIOBJLAST: Final[int] = 0x03FF

_STANDARD_FORMAT_NAMES: Final[dict[int, str]] = {
    1: "CF_TEXT",
    2: "CF_BITMAP",
    3: "CF_METAFILEPICT",
    4: "CF_SYLK",
    5: "CF_DIF",
    6: "CF_TIFF",
    7: "CF_OEMTEXT",
    8: "CF_DIB",
    9: "CF_PALETTE",
    10: "CF_PENDATA",
    11: "CF_RIFF",
    12: "CF_WAVE",
    13: "CF_UNICODETEXT",
    14: "CF_ENHMETAFILE",
    15: "CF_HDROP",
    16: "CF_LOCALE",
    17: "CF_DIBV5",
    0x80: "CF_OWNERDISPLAY",
    0x81: "CF_DSPTEXT",
    0x82: "CF_DSPBITMAP",
    0x83: "CF_DSPMETAFILEPICT",
    0x8E: "CF_DSPENHMETAFILE",
}


# ──────────────────────────────────────────────────────────────────────
# Errors
# ──────────────────────────────────────────────────────────────────────


class WinUtilError(RuntimeError):
    """Base error for this module."""


class ClipboardBusyError(WinUtilError):
    """Another process held the clipboard open past the retry window."""


class HotkeyRegistrationError(WinUtilError):
    """RegisterHotKey failed."""


class HotkeyConflictError(HotkeyRegistrationError):
    """The hotkey is already owned by another application."""


class InputInjectionError(WinUtilError):
    """SendInput did not accept every event."""


# ──────────────────────────────────────────────────────────────────────
# SendInput plumbing
# ──────────────────────────────────────────────────────────────────────

ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUTUNION),
    ]


user32.SendInput.argtypes = [
    wintypes.UINT,
    ctypes.POINTER(INPUT),
    ctypes.c_int,
]
user32.SendInput.restype = wintypes.UINT

user32.RegisterHotKey.argtypes = [
    wintypes.HWND,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.UINT,
]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT

# Handles are pointer-sized. Without an explicit restype ctypes assumes a
# 32-bit int and silently truncates HWND/HMONITOR values on 64-bit Windows,
# which would make every window comparison fail for the wrong reason.
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
user32.SetProcessDPIAware.argtypes = []
user32.SetProcessDPIAware.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
advapi32.OpenProcessToken.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
advapi32.GetTokenInformation.restype = wintypes.BOOL


class MSG(wintypes.MSG):
    """Alias of wintypes.MSG.

    PeekMessageW's declared argtype is POINTER(wintypes.MSG); passing any other
    struct type raises ctypes.ArgumentError, so we reuse the canonical one
    rather than defining a look-alike.
    """

def _verify_input_struct_size() -> None:
    """Fail loudly if the INPUT layout is wrong for this interpreter.

    A wrong layout makes SendInput silently deliver garbage key events, which
    would look exactly like "paste did not work" and send us chasing the wrong
    bug during the M0 gate.
    """
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    actual = ctypes.sizeof(INPUT)
    if actual != expected:
        raise WinUtilError(
            f"INPUT struct is {actual} bytes, expected {expected} for this "
            f"architecture ({ctypes.sizeof(ctypes.c_void_p) * 8}-bit). "
            "SendInput would misbehave - refusing to continue."
        )


_verify_input_struct_size()


MAPVK_VK_TO_VSC: Final[int] = 0


def _scan_code(vk: int) -> int:
    """Hardware scan code for ``vk``, or 0 if Windows cannot map it."""
    return int(user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)) & 0xFF


def _key_event(vk: int, *, keyup: bool) -> INPUT:
    flags = KEYEVENTF_KEYUP if keyup else 0
    if vk in _EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    event = INPUT()
    event.type = INPUT_KEYBOARD
    # wScan is populated as well as wVk on purpose. Chromium-derived apps
    # (Chrome, Brave, Electron/VS Code) derive the physical key from the scan
    # code; with wScan=0 they can receive a keystroke they cannot identify and
    # silently ignore the copy.
    event.union.ki = KEYBDINPUT(
        wVk=vk,
        wScan=_scan_code(vk),
        dwFlags=flags,
        time=0,
        dwExtraInfo=0,
    )
    return event


def _send_inputs(events: list[INPUT]) -> None:
    if not events:
        return
    array = (INPUT * len(events))(*events)
    sent = user32.SendInput(len(events), array, ctypes.sizeof(INPUT))
    if sent != len(events):
        raise InputInjectionError(
            f"SendInput accepted {sent}/{len(events)} events "
            f"(GetLastError={ctypes.get_last_error()})"
        )


def send_key_combo(modifiers: tuple[int, ...], vk: int, *, hold_ms: int = 35) -> None:
    """Press ``vk`` while holding ``modifiers``, then release everything.

    Modifiers go down slightly before ``vk``, and ``vk`` is held for
    ``hold_ms`` before release. Chromium/Electron apps (Chrome, VS Code) can
    miss a modifier+key chord whose events share a single SendInput batch with
    zero elapsed time, which looks like "paste silently did nothing".
    """
    press_vks: list[int] = []
    for mod in modifiers:
        if mod in (VK_LCONTROL, VK_RCONTROL) and VK_CONTROL not in press_vks:
            press_vks.append(VK_CONTROL)
        elif mod in (VK_LSHIFT, VK_RSHIFT) and VK_SHIFT not in press_vks:
            press_vks.append(VK_SHIFT)
        elif mod in (VK_LMENU, VK_RMENU) and VK_MENU not in press_vks:
            press_vks.append(VK_MENU)
        press_vks.append(mod)

    if press_vks:
        mod_press = [_key_event(modifier, keyup=False) for modifier in press_vks]
        _send_inputs(mod_press)
        time.sleep(0.015)

    _send_inputs([_key_event(vk, keyup=False)])
    if hold_ms > 0:
        time.sleep(hold_ms / 1000)

    release: list[INPUT] = [_key_event(vk, keyup=True)]
    for modifier in reversed(press_vks):
        release.append(_key_event(modifier, keyup=True))
    _send_inputs(release)


def send_backspaces(count: int) -> None:
    """Send ``count`` Backspace keystrokes to erase text (e.g. in a terminal)."""
    if count <= 0:
        return
    events: list[INPUT] = []
    for _ in range(count):
        events.append(_key_event(VK_BACK, keyup=False))
        events.append(_key_event(VK_BACK, keyup=True))
    _send_inputs(events)


def release_all_modifiers() -> None:
    """Send KEYUP for Alt, Shift, and Win to ensure simulated chords are not corrupted."""
    events: list[INPUT] = [
        _key_event(vk, keyup=True)
        for vk in (VK_LMENU, VK_RMENU, VK_MENU, VK_LSHIFT, VK_RSHIFT, VK_SHIFT, VK_LWIN, VK_RWIN)
    ]
    _send_inputs(events)


# ──────────────────────────────────────────────────────────────────────
# DPI / process / window info
# ──────────────────────────────────────────────────────────────────────


def set_dpi_awareness() -> str:
    """Opt into per-monitor DPI awareness. Must run before any window exists.

    Returns a short label describing the level actually achieved, so callers
    can log it rather than assuming.
    """
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    try:
        if user32.SetProcessDPIAware():
            return "system"
    except (AttributeError, OSError):
        pass
    return "none"


def get_foreground_window() -> int:
    """Return the HWND of the foreground window, or 0 if there is none."""
    return int(user32.GetForegroundWindow() or 0)


def get_window_pid(hwnd: int) -> int:
    """Return the process id that owns ``hwnd`` (0 on failure)."""
    try:
        _thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
        return int(pid)
    except pywintypes.error:
        return 0


def get_process_name(pid: int) -> str:
    """Return the executable name for ``pid`` in lower case ("" on failure)."""
    if pid <= 0:
        return ""
    try:
        return psutil.Process(pid).name().lower()
    except (psutil.Error, OSError):
        return ""


def get_window_title(hwnd: int) -> str:
    """Return the window title, or "" if it cannot be read."""
    try:
        return win32gui.GetWindowText(hwnd) or ""
    except pywintypes.error:
        return ""


def get_window_class_name(hwnd: int) -> str:
    """Return the window class name, or "" if it cannot be read."""
    try:
        return win32gui.GetClassName(hwnd) or ""
    except pywintypes.error:
        return ""


def get_cursor_pos() -> tuple[int, int]:
    """Return the cursor position in physical screen pixels."""
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return int(point.x), int(point.y)


def get_monitor_work_area(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) of the work area for ``hwnd``'s monitor."""
    MONITOR_DEFAULTTONEAREST = 2
    monitor = user32.MonitorFromWindow(hwnd or None, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return (0, 0, 0, 0)
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return (0, 0, 0, 0)
    rect = info.rcWork
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def is_terminal(hwnd: int, process_name: str = "") -> bool:
    """True if ``hwnd`` is a terminal window that needs Ctrl+Insert.

    Checks the window class first (authoritative for classic consoles and
    Windows Terminal), then falls back to the process name.
    """
    if get_window_class_name(hwnd) in TERMINAL_WINDOW_CLASSES:
        return True
    name = process_name or get_process_name(get_window_pid(hwnd))
    return name.lower() in TERMINAL_PROCESS_NAMES


def is_process_elevated(pid: int) -> bool:
    """True if ``pid`` runs with an elevated token.

    Used only to improve diagnostics: Windows blocks simulated input from a
    non-elevated process into an elevated window (PLAN.md Section 12).
    """
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TokenElevation = 20

    if pid <= 0:
        return False
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            return False
        try:
            elevation = wintypes.DWORD()
            returned = wintypes.DWORD()
            ok = advapi32.GetTokenInformation(
                token,
                TokenElevation,
                ctypes.byref(elevation),
                ctypes.sizeof(elevation),
                ctypes.byref(returned),
            )
            return bool(ok) and bool(elevation.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(handle)


# ──────────────────────────────────────────────────────────────────────
# Modifier waiting
# ──────────────────────────────────────────────────────────────────────


def modifiers_down() -> tuple[str, ...]:
    """Names of every modifier key currently held, for diagnostics."""
    return tuple(
        name
        for vk, name in _MODIFIER_VK_NAMES
        if user32.GetAsyncKeyState(vk) & 0x8000
    )


def chord_corrupting_down() -> tuple[str, ...]:
    """Names of held modifiers that would change the meaning of our keystroke."""
    return tuple(
        name
        for vk, name in _MODIFIER_VK_NAMES
        if vk in _CHORD_CORRUPTING_VKS and user32.GetAsyncKeyState(vk) & 0x8000
    )


def is_modifier_down() -> bool:
    """True if any modifier key is currently held down."""
    return bool(modifiers_down())


def wait_for_modifiers_released(timeout_ms: int = 500) -> tuple[str, ...]:
    """Wait until no chord-corrupting modifier is held.

    Returns the names still held when the timeout expired; an empty tuple means
    the chord is safe to send. Ctrl is not treated as corrupting because the
    keystrokes we simulate already hold Ctrl down (see _CHORD_CORRUPTING_VKS).
    """
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        if not chord_corrupting_down():
            return ()
        time.sleep(0.01)
    return chord_corrupting_down()


# ──────────────────────────────────────────────────────────────────────
# Clipboard
# ──────────────────────────────────────────────────────────────────────


def open_clipboard(retry_ms: int = 100) -> None:
    """Open the clipboard, retrying for up to ``retry_ms`` milliseconds.

    PLAN.md Section 12: "Clipboard held by another process - retry open for
    100ms before failing."
    """
    deadline = time.monotonic() + retry_ms / 1000
    while True:
        try:
            win32clipboard.OpenClipboard(None)
            return
        except pywintypes.error:
            if time.monotonic() >= deadline:
                raise ClipboardBusyError(
                    f"clipboard still held open after {retry_ms}ms"
                )
            time.sleep(0.01)


def close_clipboard() -> None:
    """Close the clipboard, swallowing errors during interpreter shutdown."""
    try:
        win32clipboard.CloseClipboard()
    except pywintypes.error:
        pass


def _format_name(fmt: int) -> str:
    """Human-readable clipboard format name for logs and reports."""
    try:
        name = win32clipboard.GetClipboardFormatName(fmt)
        if name:
            return name
    except pywintypes.error:
        pass
    return _STANDARD_FORMAT_NAMES.get(fmt, f"0x{fmt:04X}")


def is_restorable_format(fmt: int) -> bool:
    """True if this clipboard format can be saved and restored as raw data.

    GDI-handle formats, owner-drawn content and CF_HDROP cannot be round
    tripped through SetClipboardData. They are reported as unrestorable rather
    than being written back as garbage.
    """
    if fmt in _GDI_HANDLE_FORMATS:
        return False
    if _CF_GDIOBJFIRST <= fmt <= _CF_GDIOBJLAST:
        return False
    if fmt == win32con.CF_HDROP:
        return False
    return True


def _set_history_exclusion_flags() -> None:
    """Tell Windows not to put this clipboard content in history or the cloud.

    Must be called with the clipboard already open and emptied. Failures are
    non-fatal: older Windows builds do not know these formats.
    """
    for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
        try:
            fmt = win32clipboard.RegisterClipboardFormat(name)
            win32clipboard.SetClipboardData(fmt, struct.pack("<I", 0))
        except pywintypes.error:
            continue


def set_clipboard_text(
    text: str,
    *,
    exclude_history: bool = True,
    retry_ms: int = 100,
) -> None:
    """Replace the clipboard with ``text``. Caller must not hold it open."""
    open_clipboard(retry_ms)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        if exclude_history:
            _set_history_exclusion_flags()
    finally:
        close_clipboard()


def read_clipboard_text(retry_ms: int = 100) -> str | None:
    """Read plain text from the clipboard, or None if there is none.

    Tries CF_UNICODETEXT first, then CF_TEXT for legacy apps.
    """
    open_clipboard(retry_ms)
    try:
        for fmt in (win32con.CF_UNICODETEXT, win32con.CF_TEXT):
            if not win32clipboard.IsClipboardFormatAvailable(fmt):
                continue
            try:
                value = win32clipboard.GetClipboardData(fmt)
            except (pywintypes.error, TypeError):
                continue
            if isinstance(value, bytes):
                return value.decode("utf-8", errors="replace")
            if isinstance(value, str):
                return value
        return None
    finally:
        close_clipboard()


def clipboard_formats(retry_ms: int = 100) -> tuple[str, ...]:
    """Names of every clipboard format currently present (diagnostics only)."""
    open_clipboard(retry_ms)
    try:
        names: list[str] = []
        fmt = 0
        while True:
            fmt = win32clipboard.EnumClipboardFormats(fmt)
            if fmt == 0:
                break
            names.append(_format_name(fmt))
        return tuple(names)
    finally:
        close_clipboard()


@dataclass(frozen=True)
class ClipboardSnapshot:
    """A best-effort copy of every restorable clipboard format.

    ``unrestorable`` lists formats that were present but could not be saved
    (images, file lists). ``restore()`` reports them so callers can tell the
    user that a partial restore happened instead of claiming success.
    """

    formats: tuple[tuple[int, object], ...]
    unrestorable: tuple[int, ...]

    @classmethod
    def take(cls, retry_ms: int = 100) -> "ClipboardSnapshot":
        """Snapshot the clipboard. Raises ClipboardBusyError if it is locked."""
        open_clipboard(retry_ms)
        try:
            saved: list[tuple[int, object]] = []
            skipped: list[int] = []
            fmt = 0
            while True:
                fmt = win32clipboard.EnumClipboardFormats(fmt)
                if fmt == 0:
                    break
                if not is_restorable_format(fmt):
                    skipped.append(fmt)
                    continue
                try:
                    saved.append((fmt, win32clipboard.GetClipboardData(fmt)))
                except (pywintypes.error, TypeError):
                    skipped.append(fmt)
            return cls(tuple(saved), tuple(skipped))
        finally:
            close_clipboard()

    def restore(self, retry_ms: int = 100) -> tuple[bool, tuple[str, ...]]:
        """Write the snapshot back.

        Returns (fully_restored, failed_format_names). A False first element
        means the clipboard is not exactly as it was and the user must be told.
        """
        failed: list[str] = [_format_name(fmt) for fmt in self.unrestorable]
        open_clipboard(retry_ms)
        try:
            win32clipboard.EmptyClipboard()
            for fmt, value in self.formats:
                try:
                    win32clipboard.SetClipboardData(fmt, value)
                except (pywintypes.error, TypeError):
                    failed.append(_format_name(fmt))
        finally:
            close_clipboard()
        return (not failed, tuple(failed))


def wait_for_clipboard_change(sentinel: str, timeout_ms: int = 400) -> str | None:
    """Poll until the clipboard stops holding ``sentinel``.

    Returns the new text, or None if the sentinel survived ``timeout_ms``
    (which means the copy keystroke produced no selection).
    """
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        try:
            current = read_clipboard_text(retry_ms=0)
        except ClipboardBusyError:
            current = None
        if current is not None and current != sentinel:
            return current
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.01)


# ──────────────────────────────────────────────────────────────────────
# Copy / paste keystrokes
# ──────────────────────────────────────────────────────────────────────


def send_copy(is_terminal_window: bool) -> None:
    """Send Ctrl+C, or Ctrl+Insert in a terminal.

    Ctrl+C in a console sends an interrupt that kills the foreground process,
    so terminals get Ctrl+Insert (PLAN.md Section 12).
    """
    release_all_modifiers()
    time.sleep(0.01)
    if is_terminal_window:
        send_key_combo((VK_LCONTROL,), VK_INSERT)
    else:
        send_key_combo((VK_LCONTROL,), VK_C)


def send_paste(is_terminal_window: bool) -> None:
    """Send Ctrl+V, or Shift+Insert in a terminal."""
    release_all_modifiers()
    time.sleep(0.01)
    if is_terminal_window:
        send_key_combo((VK_LSHIFT,), VK_INSERT)
    else:
        send_key_combo((VK_LCONTROL,), VK_V)


def focus_window(hwnd: int, timeout_ms: int = 300) -> bool:
    """Try to bring ``hwnd`` to the foreground with thread input attachment.

    Windows restricts SetForegroundWindow from background or non-activating
    windows (UIPI foreground lock). Attaching thread input and polling ensures
    the target window genuinely receives foreground status before paste.
    """
    if not hwnd:
        return False
    if get_foreground_window() == hwnd:
        return True

    fore_hwnd = get_foreground_window()
    fore_thread = user32.GetWindowThreadProcessId(fore_hwnd, None) if fore_hwnd else 0
    cur_thread = kernel32.GetCurrentThreadId()

    try:
        if fore_thread and fore_thread != cur_thread:
            user32.AttachThreadInput(cur_thread, fore_thread, True)
            user32.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(cur_thread, fore_thread, False)
        else:
            user32.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass

    deadline = time.monotonic() + (timeout_ms / 1000)
    while time.monotonic() < deadline:
        if get_foreground_window() == hwnd:
            return True
        time.sleep(0.015)

    return get_foreground_window() == hwnd
