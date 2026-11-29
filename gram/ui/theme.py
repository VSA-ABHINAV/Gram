"""Theme detection and styling for Gram's PyQt6 UI.

Inspects Windows registry for light/dark theme preference and provides modern,
native-feeling stylesheets with rounded corners, subtle shadows, and crisp typography.

Owner: M2 — UI & Diffing.
"""

from __future__ import annotations

import winreg
from dataclasses import dataclass
from typing import Final


def is_system_dark_mode() -> bool:
    """Return True if Windows system theme is currently Dark Mode.

    Queries ``HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize``.
    Defaults to True (dark mode) on any registry read failure.
    """
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return val == 0
    except Exception:
        return True


@dataclass(frozen=True)
class ThemeColors:
    """Palette colors for current UI theme."""

    is_dark: bool
    bg_window: str
    bg_card: str
    bg_card_secondary: str
    border: str
    text_primary: str
    text_secondary: str
    accent: str
    accent_hover: str
    btn_bg: str
    btn_hover: str
    btn_primary_bg: str
    btn_primary_hover: str
    badge_fix_bg: str
    badge_refine_bg: str


DARK_THEME: Final[ThemeColors] = ThemeColors(
    is_dark=True,
    bg_window="#181825",
    bg_card="#1e1e2e",
    bg_card_secondary="#252538",
    border="#313244",
    text_primary="#cdd6f4",
    text_secondary="#a6adc8",
    accent="#89b4fa",
    accent_hover="#b4befe",
    btn_bg="#313244",
    btn_hover="#45475a",
    btn_primary_bg="#89b4fa",
    btn_primary_hover="#b4befe",
    badge_fix_bg="#a6e3a1",
    badge_refine_bg="#fab387",
)

LIGHT_THEME: Final[ThemeColors] = ThemeColors(
    is_dark=False,
    bg_window="#f8f9fa",
    bg_card="#ffffff",
    bg_card_secondary="#f1f3f5",
    border="#dee2e6",
    text_primary="#212529",
    text_secondary="#6c757d",
    accent="#0d6efd",
    accent_hover="#0b5ed7",
    btn_bg="#e9ecef",
    btn_hover="#dee2e6",
    btn_primary_bg="#0d6efd",
    btn_primary_hover="#0b5ed7",
    badge_fix_bg="#d4edda",
    badge_refine_bg="#ffe8cc",
)


def get_current_theme() -> ThemeColors:
    """Return ThemeColors matching Windows system preferences."""
    return DARK_THEME if is_system_dark_mode() else LIGHT_THEME


def generate_stylesheet(theme: ThemeColors) -> str:
    """Generate global QSS stylesheet matching the given theme."""
    primary_text_color = "#11111b" if theme.is_dark else "#ffffff"
    badge_fix_text = "#11111b" if theme.is_dark else "#155724"
    badge_refine_text = "#11111b" if theme.is_dark else "#854d0e"

    return f"""
    QWidget#CentralWidget {{
        background-color: {theme.bg_window};
        border: 1px solid {theme.border};
        border-radius: 10px;
    }}

    QLabel {{
        color: {theme.text_primary};
        font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
    }}

    QLabel#HeaderTitle {{
        font-weight: 600;
        font-size: 14px;
        color: {theme.text_primary};
    }}

    QLabel#StageLabel {{
        font-size: 12px;
        color: {theme.accent};
        font-style: italic;
    }}

    QLabel#BadgeFix {{
        background-color: {theme.badge_fix_bg};
        color: {badge_fix_text};
        font-weight: 600;
        font-size: 11px;
        padding: 2px 8px;
        border-radius: 4px;
    }}

    QLabel#BadgeRefine {{
        background-color: {theme.badge_refine_bg};
        color: {badge_refine_text};
        font-weight: 600;
        font-size: 11px;
        padding: 2px 8px;
        border-radius: 4px;
    }}

    QTextEdit, QTextBrowser {{
        background-color: {theme.bg_card};
        color: {theme.text_primary};
        border: 1px solid {theme.border};
        border-radius: 6px;
        padding: 8px;
        font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
        font-size: 13px;
        selection-background-color: {theme.accent};
        selection-color: {primary_text_color};
    }}

    QTextEdit#PromptEditor {{
        font-family: 'Consolas', 'Segoe UI', monospace;
        font-size: 12px;
        line-height: 1.4;
    }}

    QPushButton {{
        background-color: {theme.btn_bg};
        color: {theme.text_primary};
        border: 1px solid {theme.border};
        border-radius: 6px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 500;
    }}

    QPushButton:hover {{
        background-color: {theme.btn_hover};
    }}

    QPushButton:pressed {{
        background-color: {theme.border};
    }}

    QLabel#DragHandle {{
        color: {theme.text_secondary};
        font-size: 13px;
        font-weight: bold;
        padding-right: 2px;
        opacity: 0.7;
    }}

    QWidget#HeaderWidget {{
        background-color: transparent;
    }}

    QPushButton#BtnPrimary {{
        background-color: {theme.btn_primary_bg};
        color: {primary_text_color};
        border: none;
        font-weight: 600;
    }}

    QPushButton#BtnPrimary:hover {{
        background-color: {theme.btn_primary_hover};
    }}

    QPushButton#BtnDismiss {{
        background-color: {theme.btn_bg};
        color: {theme.text_secondary};
        border: 1px solid {theme.border};
        border-radius: 6px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 500;
    }}

    QPushButton#BtnDismiss:hover {{
        background-color: rgba(243, 139, 168, 0.18);
        color: #f38ba8;
        border-color: rgba(243, 139, 168, 0.35);
    }}

    QPushButton#BtnClose {{
        background-color: transparent;
        color: {theme.text_secondary};
        border: none;
        font-size: 15px;
        font-weight: bold;
        padding: 2px 6px;
        border-radius: 4px;
        min-width: 26px;
        min-height: 26px;
    }}

    QPushButton#BtnClose:hover {{
        background-color: rgba(243, 139, 168, 0.25);
        color: #f38ba8;
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}

    QScrollBar:vertical {{
        border: none;
        background: transparent;
        width: 6px;
        margin: 0px;
    }}

    QScrollBar::handle:vertical {{
        background: {theme.border};
        min-height: 20px;
        border-radius: 3px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {theme.text_secondary};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
