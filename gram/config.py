"""Persistent configuration management for Gram using Pydantic.

Storage: %APPDATA%\\Gram\\config.json (PLAN.md Section 10).
No secrets stored. Enforces local-only Ollama URLs for privacy (Section 11).

Owner: M3 — Settings & Storage.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import winreg
from typing import Final, Literal

from pydantic import BaseModel, Field, field_validator

APP_NAME: Final[str] = "Gram"
RUN_REG_KEY: Final[str] = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_app_data_dir() -> pathlib.Path:
    """Return %APPDATA%\\Gram directory, creating it if needed."""
    appdata = os.environ.get("GRAM_APPDATA") or os.environ.get("APPDATA")
    if not appdata:
        appdata = str(pathlib.Path.home() / "AppData" / "Roaming")
    path = pathlib.Path(appdata) / APP_NAME
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return path


def get_config_path() -> pathlib.Path:
    """Return path to config.json."""
    return get_app_data_dir() / "config.json"


class GramConfig(BaseModel):
    """Gram application settings."""

    # Hotkeys
    fix_hotkey: str = Field(default="Ctrl+Alt+G", description="Hotkey chord for Fix mode")
    refine_hotkey: str = Field(default="Ctrl+Alt+P", description="Hotkey chord for Refine mode")

    # Models & generation
    fix_model: str = Field(default="gram-fix", description="Ollama model for Fix mode")
    refine_model: str = Field(default="gram-fix", description="Ollama model for Refine mode")
    fix_strictness: Literal["Light", "Standard", "Polished"] = Field(
        default="Standard", description="Strictness level of grammar correction"
    )
    english_variant: Literal["Indian English", "UK English", "US English"] = Field(
        default="Indian English", description="Preserved English dialect"
    )
    refine_framework: str = Field(default="Auto", description="Framework for Refine mode")
    refine_output_format: Literal["Markdown", "XML", "Plain"] = Field(
        default="Markdown", description="Output format for Refine prompts"
    )

    # Limits & Guards
    max_input_chars: int = Field(default=3000, ge=100, le=20000, description="Max input character limit")
    blocklisted_apps: list[str] = Field(
        default_factory=lambda: [
            "keepass.exe",
            "bitwarden.exe",
            "1password.exe",
            "mstsc.exe",
            "credentialui.exe",
            "lastpass.exe",
        ],
        description="Process names where hotkey capture is strictly forbidden",
    )

    # Features
    passive_clipboard_watch: bool = Field(default=False, description="Passive clipboard monitoring (always off)")
    history_enabled: bool = Field(default=False, description="Local SQLite history tracking")
    start_with_windows: bool = Field(default=False, description="Launch on Windows startup")

    # Ollama Connection
    ollama_url: str = Field(default="http://localhost:11434", description="Ollama server URL")
    keep_model_loaded_min: int = Field(default=30, ge=1, le=1440, description="keep_alive duration in minutes")
    request_timeout_s: float = Field(default=60.0, ge=5.0, le=300.0, description="Total request timeout in seconds")
    num_ctx_fix: int = Field(default=1024, ge=512, le=8192, description="Context window size for Fix mode")
    num_ctx_refine: int = Field(default=2048, ge=512, le=16384, description="Context window size for Refine mode")

    # Wizard state
    first_run_completed: bool = Field(default=False, description="True once first-run wizard has completed")

    @field_validator("ollama_url")
    @classmethod
    def validate_ollama_localhost(cls, url: str) -> str:
        """Enforce localhost only for privacy (PLAN.md Section 11)."""
        clean = url.strip().lower()
        if not (clean.startswith("http://localhost") or clean.startswith("http://127.0.0.1")):
            raise ValueError(
                "Gram refuses non-localhost Ollama URLs for privacy and security. "
                "The URL must begin with 'http://localhost' or 'http://127.0.0.1'."
            )
        return url.strip().rstrip("/")


def load_config(path: pathlib.Path | None = None) -> GramConfig:
    """Load config from disk; returns default if missing or invalid."""
    config_file = path or get_config_path()
    if not config_file.exists():
        cfg = GramConfig()
        save_config(cfg, config_file)
        return cfg

    try:
        raw_text = config_file.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        return GramConfig.model_validate(data)
    except Exception:
        # Fallback to defaults on corrupted file
        return GramConfig()


def save_config(config: GramConfig, path: pathlib.Path | None = None) -> None:
    """Save config atomically to disk as formatted JSON."""
    config_file = path or get_config_path()
    config_file.parent.mkdir(parents=True, exist_ok=True)
    temp_file = config_file.with_suffix(".tmp")
    data_json = config.model_dump_json(indent=2)
    temp_file.write_text(data_json, encoding="utf-8")
    temp_file.replace(config_file)


def set_windows_startup(enabled: bool) -> bool:
    """Register or unregister Gram in Windows Registry Run key."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    # PyInstaller standalone binary
                    cmd = f'"{sys.executable}"'
                else:
                    # Running from source: prefer pythonw.exe so no console pops up
                    python_exe = sys.executable
                    if python_exe.lower().endswith("python.exe"):
                        pythonw = pathlib.Path(python_exe).with_name("pythonw.exe")
                        if pythonw.exists():
                            python_exe = str(pythonw)
                    script_path = os.path.abspath(sys.argv[0])
                    cmd = f'"{python_exe}" "{script_path}"'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def is_windows_startup_enabled() -> bool:
    """Check if Gram is currently registered in Windows Startup."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_READ
        ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception:
        return False
