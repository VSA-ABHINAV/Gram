"""Main entry point for Gram desktop application.

Connects:
- Single-instance mutex protection.
- Background global hotkey listening thread (Ctrl+Alt+G for Fix, Ctrl+Alt+P for Refine).
- In-place selection capture and clipboard restoration (Agent 1 & 2).
- Threaded LLM inference via FixWorker and RefineWorker with streaming (Agent 3).
- Non-activating frameless diff popup for Fix mode and activating popup for Refine mode.
- System tray icon with status, pause toggle, and manual trigger.
- Background Ollama pre-warming for fast first inference.

Owner: M2 — Main Application.
"""

from __future__ import annotations

import ctypes
import os
import signal
import sys
import threading
import time
from typing import Final

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication

from gram import capture, config as cfg, history, hotkeys, inject, winutil
from gram.llm.ollama_provider import OllamaProvider
from gram.ui.history_view import HistoryDialog
from gram.ui.popup import GramPopup
from gram.ui.settings_dialog import SettingsDialog
from gram.ui.toast import Toast
from gram.ui.tray import GramTrayIcon
from gram.ui.wizard import WizardDialog
from gram.workers import FixWorker, RefineWorker

MUTEX_NAME: Final[str] = "Local\\Gram_SingleInstance_Mutex"
MAX_INPUT_CHARS: Final[int] = 3000


class HotkeyBridge(QObject):
    """Bridge for emitting hotkey triggers across thread boundaries to Qt."""

    triggered = pyqtSignal(object, object, str)  # target, result, mode ("fix" or "refine")


class GramController(QObject):
    """Main application coordinator managing workers, popups, tray, and injection."""

    def __init__(self, bridge: HotkeyBridge, config: cfg.GramConfig) -> None:
        super().__init__()
        self._bridge = bridge
        self.config = config
        self._bridge.triggered.connect(self._on_hotkey_triggered)

        self._active_worker: FixWorker | RefineWorker | None = None
        self._current_target: capture.CaptureTarget | None = None
        self._current_char_count: int = 0
        self._paused: bool = False
        self._listener_thread: threading.Thread | None = None
        self._listener_thread_id: list[int] = []

        self.popup = GramPopup()
        self.popup.replace_requested.connect(self._on_replace_requested)
        self.popup.copy_requested.connect(self._on_copy_requested)
        self.popup.retry_requested.connect(self._on_retry_requested)
        self.popup.dismissed.connect(self._on_popup_dismissed)

        self.tray = GramTrayIcon()
        self.tray.trigger_fix_requested.connect(lambda: self.trigger_manual(mode="fix"))
        self.tray.trigger_refine_requested.connect(lambda: self.trigger_manual(mode="refine"))
        self.tray.trigger_manual_requested.connect(lambda: self.trigger_manual(mode="fix"))
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.history_requested.connect(self.open_history)
        self.tray.pause_toggled.connect(self._on_pause_toggled)
        self.tray.quit_requested.connect(self.quit_app)
        self.tray.show()

    def start_hotkey_listener(self) -> None:
        """Start or restart the hotkey listener thread with current config."""
        self.stop_hotkey_listener()
        thread_ready = threading.Event()
        self._listener_thread_id = []
        self._listener_thread = threading.Thread(
            target=run_hotkey_listener,
            args=(self._bridge, self.config, thread_ready, self._listener_thread_id),
            daemon=True,
        )
        self._listener_thread.start()
        thread_ready.wait(timeout=2.0)

    def stop_hotkey_listener(self) -> None:
        """Post WM_QUIT to listener thread and join."""
        if self._listener_thread_id:
            try:
                winutil.user32.PostThreadMessageW(self._listener_thread_id[0], winutil.WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._listener_thread and self._listener_thread.is_alive():
            self._listener_thread.join(timeout=1.0)
            self._listener_thread = None
        self._listener_thread_id = []

    def open_settings(self) -> None:
        """Open settings dialog."""
        dialog = SettingsDialog(self.config)
        dialog.config_saved.connect(self._on_config_updated)
        dialog.exec()

    def _on_config_updated(self, new_cfg: cfg.GramConfig) -> None:
        hotkeys_changed = (
            new_cfg.fix_hotkey != self.config.fix_hotkey or
            new_cfg.refine_hotkey != self.config.refine_hotkey or
            new_cfg.blocklisted_apps != self.config.blocklisted_apps
        )
        self.config = new_cfg
        if hotkeys_changed:
            self.start_hotkey_listener()
        Toast.show_toast("Settings saved successfully")

    def open_history(self) -> None:
        """Open local transformation history viewer."""
        dialog = HistoryDialog()
        dialog.exec()

    def _on_pause_toggled(self, paused: bool) -> None:
        self._paused = paused

    def trigger_manual(self, mode: str = "fix") -> None:
        """Open popup in manual input mode."""
        cursor_pos = winutil.get_cursor_pos()
        self._current_target = None
        self._current_char_count = 0
        if mode == "fix":
            self.popup.show_for_fix("", cursor_pos[0], cursor_pos[1], manual_mode=True)
        else:
            self.popup.show_for_refine("", cursor_pos[0], cursor_pos[1])

    def _on_hotkey_triggered(
        self,
        target: capture.CaptureTarget,
        result: capture.CaptureResult,
        mode: str,
    ) -> None:
        if self._paused:
            return

        self._current_target = target
        self._current_char_count = result.char_count
        cursor_x, cursor_y = target.cursor

        # Handle capture errors
        if not result.restore_ok:
            Toast.show_toast(
                "Critical: Clipboard restore failed. Injection aborted.",
                is_error=True,
            )
            return

        if result.status == capture.CaptureStatus.BLOCKLISTED:
            Toast.show_toast("App is on blocklist — capture skipped")
            return

        if result.status == capture.CaptureStatus.NO_SELECTION:
            Toast.show_toast("No text selected — opening manual mode")
            if mode == "fix":
                self.popup.show_for_fix("", cursor_x, cursor_y, manual_mode=True)
            else:
                self.popup.show_for_refine("", cursor_x, cursor_y)
            return

        text = result.text.strip()
        if not text:
            Toast.show_toast("Captured text was empty")
            return

        if len(text) > MAX_INPUT_CHARS:
            Toast.show_toast(
                f"Input exceeds {MAX_INPUT_CHARS} characters; processing first {MAX_INPUT_CHARS}."
            )
            text = text[:MAX_INPUT_CHARS]

        if result.is_rich_text:
            Toast.show_toast("Rich text detected: Replace will paste as plain text", duration_ms=3000)

        # Cancel any previous active worker
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self._active_worker.wait(200)

        # Launch UI and Worker based on mode
        if mode == "fix":
            self.popup.show_for_fix(text, cursor_x, cursor_y, manual_mode=False)
            worker = FixWorker(text, config=self.config)
            worker.chunk_received.connect(self.popup.update_fix_stream)
            worker.finished.connect(self.popup.set_fix_result)
            worker.failed.connect(self.popup.show_error)
            worker.start()
            self._active_worker = worker

        elif mode == "refine":
            self.popup.show_for_refine(text, cursor_x, cursor_y)
            worker = RefineWorker(text, config=self.config)
            worker.stage_changed.connect(self.popup.update_refine_stage)
            worker.finished.connect(self.popup.set_refine_result)
            worker.failed.connect(self.popup.show_error)
            worker.start()
            self._active_worker = worker

    def _on_replace_requested(self, replacement_text: str) -> None:
        """Inject replacement text into target window."""
        if not self._current_target:
            # Fallback if opened manually: copy to clipboard
            winutil.set_clipboard_text(replacement_text, exclude_history=False)
            Toast.show_toast("Copied replacement to clipboard")
            return

        if self._current_target.hwnd:
            winutil.focus_window(self._current_target.hwnd)
            time.sleep(0.05)

        inj = inject.inject_replacement(
            self._current_target,
            replacement_text,
            chars_to_replace=self._current_char_count,
        )

        if inj.pasted:
            print(f"[{time.strftime('%H:%M:%S')}] Replaced text in {self._current_target.process_name} ({inj.elapsed_ms:.0f}ms).")
            if self.config.history_enabled:
                try:
                    history.add_entry(
                        mode=self.popup._mode,
                        original_text=self.popup._original_text,
                        result_text=replacement_text,
                        process_name=self._current_target.process_name or "",
                        char_count=self._current_char_count,
                        elapsed_ms=inj.elapsed_ms,
                    )
                except Exception:
                    pass
        else:
            print(f"[{time.strftime('%H:%M:%S')}] Replacement status: {inj.status.value} ({inj.error_message})")

        if inj.status == inject.InjectionStatus.WINDOW_CHANGED:
            Toast.show_toast("Window changed: copied replacement to clipboard instead")
        elif inj.status == inject.InjectionStatus.ELEVATED:
            Toast.show_toast(
                "Target window is elevated: run Gram as administrator to paste here",
                is_error=True,
            )
        elif inj.status == inject.InjectionStatus.RESTORE_FAILED:
            Toast.show_toast("Clipboard restore failed after paste", is_error=True)
        elif not inj.pasted:
            Toast.show_toast(f"Replace failed: {inj.error_message}", is_error=True)

    def _on_copy_requested(self, text: str) -> None:
        try:
            winutil.set_clipboard_text(text, exclude_history=False)
            Toast.show_toast("Copied to clipboard")
        except Exception as exc:
            Toast.show_toast(f"Copy failed: {exc}", is_error=True)

    def _on_retry_requested(self) -> None:
        original = self.popup._original_text
        if not original:
            return

        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self._active_worker.wait(200)

        cursor_x, cursor_y = (
            self._current_target.cursor if self._current_target else winutil.get_cursor_pos()
        )

        if self.popup._mode == "fix":
            self.popup.show_for_fix(original, cursor_x, cursor_y, manual_mode=False)
            worker = FixWorker(original, config=self.config)
            worker.chunk_received.connect(self.popup.update_fix_stream)
            worker.finished.connect(self.popup.set_fix_result)
            worker.failed.connect(self.popup.show_error)
            worker.start()
            self._active_worker = worker
        else:
            self.popup.show_for_refine(original, cursor_x, cursor_y)
            worker = RefineWorker(original, config=self.config)
            worker.stage_changed.connect(self.popup.update_refine_stage)
            worker.finished.connect(self.popup.set_refine_result)
            worker.failed.connect(self.popup.show_error)
            worker.start()
            self._active_worker = worker

    def _on_popup_dismissed(self) -> None:
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()

    def quit_app(self) -> None:
        """Gracefully shut down workers, hotkeys, and app."""
        try:
            if self._active_worker and self._active_worker.isRunning():
                self._active_worker.cancel()
                self._active_worker.wait(200)
            self.stop_hotkey_listener()
        except Exception:
            pass
        QApplication.instance().quit()


def prewarm_ollama(config: cfg.GramConfig | None = None) -> None:
    """Pre-warm model in background thread so first trigger is instantaneous."""
    try:
        url = config.ollama_url if config else "http://localhost:11434"
        model = config.fix_model if config else "gram-fix"
        keep_alive = config.keep_model_loaded_min if config else 30
        provider = OllamaProvider(host=url)
        provider.prewarm(model, keep_alive_min=keep_alive)
    except Exception:
        pass


def run_hotkey_listener(
    bridge: HotkeyBridge,
    config: cfg.GramConfig,
    thread_ready: threading.Event,
    out_thread_id: list[int],
) -> None:
    """Background thread that registers global hotkeys and pumps Win32 messages."""
    out_thread_id.append(winutil.kernel32.GetCurrentThreadId())
    manager = hotkeys.HotkeyManager()

    fix_mod, fix_vk = hotkeys.parse_chord(config.fix_hotkey)
    fix_hk = hotkeys.Hotkey(
        id=hotkeys.HOTKEY_FIX_ID,
        modifiers=fix_mod,
        vk=fix_vk,
        name="Fix Selection",
    )

    refine_mod, refine_vk = hotkeys.parse_chord(config.refine_hotkey)
    refine_hk = hotkeys.Hotkey(
        id=hotkeys.HOTKEY_REFINE_ID,
        modifiers=refine_mod,
        vk=refine_vk,
        name="Refine Selection",
    )

    reg_success = 0
    try:
        manager.register(fix_hk)
        reg_success += 1
        print(f"[Gram] Registered Fix hotkey: {fix_hk.label}")
    except Exception as exc:
        print(f"[Gram] Warning: could not register {fix_hk.label}: {exc}", file=sys.stderr)

    try:
        manager.register(refine_hk)
        reg_success += 1
        print(f"[Gram] Registered Refine hotkey: {refine_hk.label}")
    except Exception as exc:
        print(f"[Gram] Warning: could not register {refine_hk.label}: {exc}", file=sys.stderr)
        # Try fallback chord Ctrl+Alt+R for Refine if Ctrl+Alt+P was in conflict
        try:
            refine_fallback = hotkeys.Hotkey(
                id=hotkeys.HOTKEY_REFINE_ID,
                modifiers=winutil.MOD_CONTROL | winutil.MOD_ALT,
                vk=ord("R"),
                name="Refine Selection (Fallback)",
            )
            manager.register(refine_fallback)
            reg_success += 1
            print(f"[Gram] Registered Refine fallback hotkey: {refine_fallback.label}")
        except Exception:
            pass

    thread_ready.set()

    if reg_success == 0:
        print("[Gram] Error: No hotkeys could be registered.", file=sys.stderr)
        return

    def on_hotkey(pressed: hotkeys.Hotkey) -> bool:
        mode = "fix" if pressed.id == hotkeys.HOTKEY_FIX_ID else "refine"
        print(f"\n[{time.strftime('%H:%M:%S')}] {pressed.name} ({pressed.label}) triggered")
        target = capture.resolve_target()
        print(f"  Target: {target.process_name or 'unknown'} (hwnd=0x{target.hwnd:X}, terminal={target.is_terminal})")
        winutil.wait_for_modifiers_released(capture.MODIFIER_RELEASE_TIMEOUT_MS)
        result = capture.capture_selection(target, blocklist=config.blocklisted_apps)
        if result.status == capture.CaptureStatus.OK:
            preview = result.text.strip().replace("\n", " ")
            if len(preview) > 50:
                preview = preview[:47] + "..."
            print(f"  Captured {result.char_count} chars: \"{preview}\"")
        else:
            print(f"  Capture status: {result.status.value}")
        bridge.triggered.emit(target, result, mode)
        return True

    try:
        manager.run(on_hotkey)
    finally:
        manager.unregister_all()


def check_single_instance() -> ctypes.c_void_p | None:
    """Return mutex handle if unique instance; None if already running."""
    ERROR_ALREADY_EXISTS = 183
    mutex = winutil.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if winutil.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        for title in ("Gram Settings", "Gram Transformation History", "Welcome to Gram — Setup Wizard"):
            hwnd = winutil.user32.FindWindowW(None, title)
            if hwnd:
                winutil.user32.SetForegroundWindow(hwnd)
                break
        return None
    return mutex


def main() -> int:
    # 1. Single instance guard
    mutex = check_single_instance()
    if not mutex:
        print("[Gram] Another instance is already running.", file=sys.stderr)
        return 1

    # 2. DPI Awareness
    winutil.set_dpi_awareness()

    # 3. Qt Application initialization
    app = QApplication(sys.argv)
    app.setApplicationName("Gram")
    app.setQuitOnLastWindowClosed(False)

    import pathlib
    from PyQt6.QtGui import QIcon
    from gram.ui.tray import create_tray_icon

    icon_path = pathlib.Path(__file__).parent / "assets" / "icon.ico"
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_ico = pathlib.Path(sys._MEIPASS) / "assets" / "icon.ico"
        if bundle_ico.exists():
            icon_path = bundle_ico

    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    else:
        app.setWindowIcon(create_tray_icon("active"))

    # 4. Load configuration & First-run Wizard check (PLAN.md Section 9 & 14)
    config = cfg.load_config()
    if not config.first_run_completed:
        wizard = WizardDialog(config)
        if wizard.exec() == 1:
            config = wizard.config
        else:
            config = config.model_copy(update={"first_run_completed": True})
            cfg.save_config(config)

    # 5. Bridge & Controller
    bridge = HotkeyBridge()
    controller = GramController(bridge, config)

    # 6. Ollama startup health check (PLAN.md line 605)
    provider = OllamaProvider(host=config.ollama_url)
    ollama_ok = provider.health_check(timeout_s=3.0)
    if not ollama_ok:
        controller.tray.set_state("error")
        Toast.show_toast("Ollama not running — start Ollama first", is_error=True)
        print(f"[Gram] Warning: Ollama not running at {config.ollama_url}")
    else:
        controller.tray.set_state("active")

    # 7. Background Ollama Pre-warming
    threading.Thread(target=prewarm_ollama, args=(config,), daemon=True).start()

    # 8. Start Background Hotkey Listener Thread
    controller.start_hotkey_listener()

    # Toast startup notification
    Toast.show_toast("Gram is running in system tray (check ^ menu if hidden)")
    try:
        controller.tray.showMessage(
            "Gram is Running",
            f"Gram is active in your taskbar system tray.\nHotkeys: {config.fix_hotkey} (Fix) / {config.refine_hotkey} (Refine)",
        )
    except Exception:
        pass

    # Enable clean Ctrl+C terminal shutdown
    def _handle_sigint(*args):
        print("\n[Gram] Interrupted by user (Ctrl+C). Exiting...")
        controller.quit_app()

    signal.signal(signal.SIGINT, _handle_sigint)

    # Periodic timer to allow Python signal handler to wake up from Qt event loop
    sig_timer = QTimer()
    sig_timer.timeout.connect(lambda: None)
    sig_timer.start(250)

    try:
        exit_code = app.exec()
    except KeyboardInterrupt:
        print("\n[Gram] Interrupted by user (Ctrl+C).")
        exit_code = 0

    # Ensure hotkey listener is shut down
    controller.stop_hotkey_listener()

    print("[Gram] Stopped. Bye.")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
