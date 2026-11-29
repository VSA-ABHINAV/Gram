"""Unit tests for Milestone M3: Settings, Storage, History, Blocklist, and Wizard.

Tests:
1. gram.config: Pydantic validation, localhost-only URL constraint, file load/save.
2. gram.history: SQLite schema, add_entry, get_entries, clear_history, get_history_count.
3. gram.capture: Blocklist enforcement skipping capture and returning CaptureStatus.BLOCKLISTED.
4. gram.hotkeys: Chord parsing, describe, identical chord rejection.
5. gram.ui dialogs: SettingsDialog, WizardDialog, HistoryDialog logic.
"""

from __future__ import annotations

import pathlib
import pytest
from pydantic import ValidationError

from gram import capture, config as cfg, history, hotkeys


# ────────────────────────────────────────────────────────────────────────
# 1. Config tests
# ────────────────────────────────────────────────────────────────────────


def test_config_defaults() -> None:
    config = cfg.GramConfig()
    assert config.fix_hotkey == "Ctrl+Alt+G"
    assert config.refine_hotkey == "Ctrl+Alt+P"
    assert config.fix_model == "gram-fix"
    assert config.refine_model == "gram-fix"
    assert config.english_variant == "Indian English"
    assert config.history_enabled is False
    assert config.start_with_windows is False
    assert "keepass.exe" in [b.lower() for b in config.blocklisted_apps]
    assert config.first_run_completed is False


def test_config_localhost_enforcement() -> None:
    """Gram must strictly reject non-localhost Ollama URLs for privacy."""
    cfg.GramConfig(ollama_url="http://localhost:11434")
    cfg.GramConfig(ollama_url="http://127.0.0.1:11434")
    cfg.GramConfig(ollama_url="http://localhost:8000")

    # Remote / external URLs must raise ValidationError
    with pytest.raises(ValidationError):
        cfg.GramConfig(ollama_url="http://192.168.1.100:11434")

    with pytest.raises(ValidationError):
        cfg.GramConfig(ollama_url="https://api.ollama.ai")

    with pytest.raises(ValidationError):
        cfg.GramConfig(ollama_url="http://external-server.com:11434")


def test_config_save_and_load(tmp_path: pathlib.Path) -> None:
    config_file = tmp_path / "config.json"
    initial = cfg.GramConfig(
        fix_hotkey="Ctrl+Alt+F",
        english_variant="UK English",
        history_enabled=True,
    )
    cfg.save_config(initial, config_file)
    assert config_file.exists()

    loaded = cfg.load_config(config_file)
    assert loaded.fix_hotkey == "Ctrl+Alt+F"
    assert loaded.english_variant == "UK English"
    assert loaded.history_enabled is True
    assert loaded.fix_model == "gram-fix"


def test_config_load_corrupted_fallback(tmp_path: pathlib.Path) -> None:
    """A corrupted JSON file should fall back to default GramConfig gracefully."""
    config_file = tmp_path / "corrupted.json"
    config_file.write_text("{invalid json", encoding="utf-8")

    loaded = cfg.load_config(config_file)
    assert loaded.fix_hotkey == "Ctrl+Alt+G"
    assert loaded.english_variant == "Indian English"


# ────────────────────────────────────────────────────────────────────────
# 2. History SQLite tests
# ────────────────────────────────────────────────────────────────────────


def test_history_crud(tmp_path: pathlib.Path) -> None:
    db_file = tmp_path / "test_history.db"

    # Initially empty
    assert history.get_history_count(db_path=db_file) == 0
    assert history.get_entries(db_path=db_file) == []

    # Insert entry
    history.add_entry(
        mode="fix",
        original_text="He go to school yesterday.",
        result_text="He went to school yesterday.",
        process_name="notepad.exe",
        char_count=26,
        elapsed_ms=450.5,
        db_path=db_file,
    )

    assert history.get_history_count(db_path=db_file) == 1
    entries = history.get_entries(db_path=db_file)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.mode == "fix"
    assert entry.original_text == "He go to school yesterday."
    assert entry.result_text == "He went to school yesterday."
    assert entry.process_name == "notepad.exe"
    assert entry.char_count == 26
    assert entry.elapsed_ms == 450.5
    assert len(entry.formatted_time) > 10

    # Insert second entry
    history.add_entry(
        mode="refine",
        original_text="write a blog about AI",
        result_text="# AI Overview\n...",
        process_name="code.exe",
        char_count=21,
        elapsed_ms=750.0,
        db_path=db_file,
    )
    assert history.get_history_count(db_path=db_file) == 2

    # Query with limit
    latest = history.get_entries(limit=1, db_path=db_file)
    assert len(latest) == 1
    assert latest[0].mode == "refine"

    # Clear history
    history.clear_history(db_path=db_file)
    assert history.get_history_count(db_path=db_file) == 0
    assert history.get_entries(db_path=db_file) == []


# ────────────────────────────────────────────────────────────────────────
# 3. Capture Blocklist enforcement
# ────────────────────────────────────────────────────────────────────────


def test_capture_blocklist_enforcement() -> None:
    target_blocked = capture.CaptureTarget(
        hwnd=12345,
        pid=100,
        process_name="KeePass.exe",
        window_title="KeePass Password Safe",
        is_terminal=False,
        cursor=(100, 100),
        elevated=False,
    )

    blocklist = ["keepass.exe", "bitwarden.exe", "1password.exe"]
    res = capture.capture_selection(target_blocked, blocklist=blocklist)
    assert res.status == capture.CaptureStatus.BLOCKLISTED
    assert res.text == ""
    assert res.restore_ok is True


def test_capture_blocklist_case_insensitive() -> None:
    target_blocked = capture.CaptureTarget(
        hwnd=12345,
        pid=100,
        process_name="BITWARDEN.EXE",
        window_title="Bitwarden",
        is_terminal=False,
        cursor=(100, 100),
        elevated=False,
    )

    blocklist = ["bitwarden.exe"]
    res = capture.capture_selection(target_blocked, blocklist=blocklist)
    assert res.status == capture.CaptureStatus.BLOCKLISTED


# ────────────────────────────────────────────────────────────────────────
# 4. Hotkey parsing and validation
# ────────────────────────────────────────────────────────────────────────


def test_parse_chord_standard() -> None:
    from gram import winutil

    mod, vk = hotkeys.parse_chord("Ctrl+Alt+G")
    assert mod & winutil.MOD_CONTROL
    assert mod & winutil.MOD_ALT
    assert vk == ord("G")

    mod2, vk2 = hotkeys.parse_chord("Ctrl+Shift+P")
    assert mod2 & winutil.MOD_CONTROL
    assert mod2 & winutil.MOD_SHIFT
    assert vk2 == ord("P")


def test_describe_chord() -> None:
    from gram import winutil

    label = hotkeys.describe(winutil.MOD_CONTROL | winutil.MOD_ALT, ord("G"))
    assert label == "Ctrl+Alt+G"

    label2 = hotkeys.describe(winutil.MOD_CONTROL | winutil.MOD_SHIFT, ord("F"))
    assert label2 == "Ctrl+Shift+F"


# ────────────────────────────────────────────────────────────────────────
# 5. UI Components instantiation & logic
# ────────────────────────────────────────────────────────────────────────


def test_settings_dialog_instantiation(qapp: object, tmp_path: pathlib.Path) -> None:
    from gram.ui.settings_dialog import SettingsDialog

    test_cfg = cfg.GramConfig(fix_hotkey="Ctrl+Alt+G", refine_hotkey="Ctrl+Alt+P")
    dialog = SettingsDialog(current_config=test_cfg, db_path=tmp_path / "test.db")
    assert dialog.input_fix_hotkey.text() == "Ctrl+Alt+G"
    assert dialog.input_refine_hotkey.text() == "Ctrl+Alt+P"
    assert dialog.combo_english_variant.currentText() == "Indian English"
    dialog.close()


def test_wizard_dialog_steps(qapp: object) -> None:
    from gram.ui.wizard import WizardDialog

    test_cfg = cfg.GramConfig()
    wizard = WizardDialog(current_config=test_cfg)
    assert wizard.stack.currentIndex() == 0
    assert wizard.lbl_step_indicator.text().startswith("Step 1")

    # Step forward to 2
    wizard._go_next()
    assert wizard.stack.currentIndex() == 1
    assert "Step 2" in wizard.lbl_step_indicator.text()

    # Step back to 1
    wizard._go_back()
    assert wizard.stack.currentIndex() == 0

    wizard.close()


def test_history_dialog_view(qapp: object, tmp_path: pathlib.Path) -> None:
    from gram.ui.history_view import HistoryDialog

    db_file = tmp_path / "test_hist_view.db"
    history.add_entry(
        mode="fix",
        original_text="Their going to win.",
        result_text="They're going to win.",
        process_name="notepad.exe",
        char_count=19,
        elapsed_ms=300.0,
        db_path=db_file,
    )

    dialog = HistoryDialog(db_path=db_file)
    assert dialog.table.rowCount() == 1
    assert dialog.lbl_count.text() == "1 records"
    dialog.close()
