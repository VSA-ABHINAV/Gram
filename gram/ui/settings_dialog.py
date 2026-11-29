"""Full settings dialog for Gram.

Tabs:
1. General: Hotkeys, English variant, strictness, Windows startup, local history.
2. Models & LLM: Ollama URL, connection test, models, framework selection, keep-alive.
3. Blocklist: Process names where Gram will never capture or replace text.

Owner: M3 — Settings & Storage.
"""

from __future__ import annotations

import os
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gram import config as cfg
from gram import history, hotkeys
from gram.llm.ollama_provider import OllamaProvider
from gram.ui import theme


class SettingsDialog(QDialog):
    """Configuration management dialog."""

    config_saved = pyqtSignal(object)  # GramConfig

    def __init__(
        self,
        current_config: cfg.GramConfig | None = None,
        db_path: pathlib.Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = current_config or cfg.load_config()
        self._db_path = db_path
        self._setup_window()
        self._setup_ui()
        self._load_values()
        self.apply_theme()

    def _setup_window(self) -> None:
        self.setWindowTitle("Gram Settings")
        self.setMinimumSize(540, 520)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

    def apply_theme(self) -> None:
        current_theme = theme.get_current_theme()
        self.setStyleSheet(theme.generate_stylesheet(current_theme))

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Tab Widget
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # Tab 1: General
        tab_general = QWidget()
        general_layout = QFormLayout(tab_general)
        general_layout.setContentsMargins(12, 12, 12, 12)
        general_layout.setSpacing(10)

        self.input_fix_hotkey = QLineEdit()
        general_layout.addRow("Fix Hotkey:", self.input_fix_hotkey)

        self.input_refine_hotkey = QLineEdit()
        general_layout.addRow("Refine Hotkey:", self.input_refine_hotkey)

        hk_btn_row = QHBoxLayout()
        self.btn_test_hotkeys = QPushButton("Test Hotkeys for Conflicts")
        self.btn_test_hotkeys.clicked.connect(self._test_hotkeys)
        hk_btn_row.addWidget(self.btn_test_hotkeys)
        hk_btn_row.addStretch()
        general_layout.addRow("", hk_btn_row)

        self.lbl_hotkey_status = QLabel("")
        self.lbl_hotkey_status.setStyleSheet("font-size: 11px;")
        general_layout.addRow("", self.lbl_hotkey_status)

        self.combo_english_variant = QComboBox()
        self.combo_english_variant.addItems(["Indian English", "UK English", "US English"])
        general_layout.addRow("English Variant:", self.combo_english_variant)

        self.combo_strictness = QComboBox()
        self.combo_strictness.addItems(["Standard", "Light", "Polished"])
        general_layout.addRow("Fix Strictness:", self.combo_strictness)

        self.chk_startup = QCheckBox("Start Gram automatically with Windows")
        general_layout.addRow("", self.chk_startup)

        # History subsection
        history_frame = QFrame()
        history_frame.setFrameShape(QFrame.Shape.StyledPanel)
        history_layout = QVBoxLayout(history_frame)
        history_layout.setContentsMargins(8, 8, 8, 8)
        history_layout.setSpacing(6)

        self.chk_history = QCheckBox("Enable local SQLite history (Stored locally in %APPDATA%\\Gram)")
        history_layout.addWidget(self.chk_history)

        hist_btn_row = QHBoxLayout()
        self.lbl_history_count = QLabel("Records: 0")
        hist_btn_row.addWidget(self.lbl_history_count)
        hist_btn_row.addStretch()

        self.btn_clear_history = QPushButton("Clear History")
        self.btn_clear_history.clicked.connect(self._clear_history)
        hist_btn_row.addWidget(self.btn_clear_history)
        history_layout.addLayout(hist_btn_row)

        general_layout.addRow("History:", history_frame)
        self.tabs.addTab(tab_general, "General")

        # Tab 2: Models & LLM
        tab_models = QWidget()
        models_layout = QFormLayout(tab_models)
        models_layout.setContentsMargins(12, 12, 12, 12)
        models_layout.setSpacing(10)

        url_row = QHBoxLayout()
        self.input_ollama_url = QLineEdit()
        url_row.addWidget(self.input_ollama_url)

        self.btn_test_conn = QPushButton("Test")
        self.btn_test_conn.clicked.connect(self._test_ollama_connection)
        url_row.addWidget(self.btn_test_conn)
        models_layout.addRow("Ollama Server URL:", url_row)

        self.lbl_conn_status = QLabel("")
        self.lbl_conn_status.setStyleSheet("font-size: 11px;")
        models_layout.addRow("", self.lbl_conn_status)

        self.input_fix_model = QLineEdit()
        models_layout.addRow("Fix Model:", self.input_fix_model)

        self.input_refine_model = QLineEdit()
        models_layout.addRow("Refine Model:", self.input_refine_model)

        self.combo_framework = QComboBox()
        self.combo_framework.addItems(["Auto", "CRAFT", "CO-STAR", "Hybrid", "Coding Spec"])
        models_layout.addRow("Refine Framework:", self.combo_framework)

        self.combo_format = QComboBox()
        self.combo_format.addItems(["Markdown", "XML", "Plain"])
        models_layout.addRow("Refine Format:", self.combo_format)

        self.spin_keep_alive = QSpinBox()
        self.spin_keep_alive.setRange(1, 1440)
        self.spin_keep_alive.setSuffix(" min")
        models_layout.addRow("Keep Model Loaded:", self.spin_keep_alive)

        self.spin_timeout = QSpinBox()
        self.spin_timeout.setRange(5, 300)
        self.spin_timeout.setSuffix(" s")
        models_layout.addRow("Request Timeout:", self.spin_timeout)

        self.tabs.addTab(tab_models, "Models & LLM")

        # Tab 3: Blocklist
        tab_blocklist = QWidget()
        blocklist_layout = QVBoxLayout(tab_blocklist)
        blocklist_layout.setContentsMargins(12, 12, 12, 12)
        blocklist_layout.setSpacing(8)

        desc = QLabel(
            "Processes where Gram will never capture or replace text (passwords, banking, RDP):"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 11px; opacity: 0.85;")
        blocklist_layout.addWidget(desc)

        self.list_blocklist = QListWidget()
        blocklist_layout.addWidget(self.list_blocklist)

        add_row = QHBoxLayout()
        self.input_blocklist_app = QLineEdit()
        self.input_blocklist_app.setPlaceholderText("process_name.exe")
        add_row.addWidget(self.input_blocklist_app)

        self.btn_add_blocklist = QPushButton("Add")
        self.btn_add_blocklist.clicked.connect(self._add_blocklist_item)
        add_row.addWidget(self.btn_add_blocklist)

        self.btn_remove_blocklist = QPushButton("Remove Selected")
        self.btn_remove_blocklist.clicked.connect(self._remove_blocklist_item)
        add_row.addWidget(self.btn_remove_blocklist)

        blocklist_layout.addLayout(add_row)
        self.tabs.addTab(tab_blocklist, "Blocklist")

        # Footer Buttons
        footer_layout = QHBoxLayout()
        footer_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        footer_layout.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save Settings")
        self.btn_save.setObjectName("BtnPrimary")
        self.btn_save.clicked.connect(self._save_settings)
        footer_layout.addWidget(self.btn_save)

        layout.addLayout(footer_layout)

    def _load_values(self) -> None:
        """Populate UI from config object."""
        self.input_fix_hotkey.setText(self.config.fix_hotkey)
        self.input_refine_hotkey.setText(self.config.refine_hotkey)
        self.combo_english_variant.setCurrentText(self.config.english_variant)
        self.combo_strictness.setCurrentText(self.config.fix_strictness)
        self.chk_startup.setChecked(self.config.start_with_windows)
        self.chk_history.setChecked(self.config.history_enabled)

        # History count
        count = history.get_history_count(db_path=self._db_path)
        self.lbl_history_count.setText(f"Records: {count}")

        # Models tab
        self.input_ollama_url.setText(self.config.ollama_url)
        self.input_fix_model.setText(self.config.fix_model)
        self.input_refine_model.setText(self.config.refine_model)
        self.combo_framework.setCurrentText(self.config.refine_framework)
        self.combo_format.setCurrentText(self.config.refine_output_format)
        self.spin_keep_alive.setValue(self.config.keep_model_loaded_min)
        self.spin_timeout.setValue(int(self.config.request_timeout_s))

        # Blocklist tab
        self.list_blocklist.clear()
        for app in self.config.blocklisted_apps:
            self.list_blocklist.addItem(app)

    def _test_hotkeys(self) -> bool:
        """Test configured hotkeys for format errors and conflicts."""
        fix_str = self.input_fix_hotkey.text().strip()
        refine_str = self.input_refine_hotkey.text().strip()

        if not fix_str or not refine_str:
            self.lbl_hotkey_status.setText("✗ Both hotkeys must be provided.")
            self.lbl_hotkey_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        if fix_str.upper() == refine_str.upper():
            self.lbl_hotkey_status.setText("✗ Fix and Refine cannot use the same hotkey.")
            self.lbl_hotkey_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        try:
            fix_mod, fix_vk = hotkeys.parse_chord(fix_str)
            refine_mod, refine_vk = hotkeys.parse_chord(refine_str)
        except Exception as exc:
            self.lbl_hotkey_status.setText(f"✗ Invalid hotkey format: {exc}")
            self.lbl_hotkey_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        # Test availability
        fix_ok, fix_msg = hotkeys.check_hotkey_available(fix_mod, fix_vk)
        if not fix_ok:
            self.lbl_hotkey_status.setText(f"✗ Fix hotkey: {fix_msg}")
            self.lbl_hotkey_status.setStyleSheet("color: #fab387; font-size: 11px;")
            return False

        refine_ok, refine_msg = hotkeys.check_hotkey_available(refine_mod, refine_vk)
        if not refine_ok:
            self.lbl_hotkey_status.setText(f"✗ Refine hotkey: {refine_msg}")
            self.lbl_hotkey_status.setStyleSheet("color: #fab387; font-size: 11px;")
            return False

        self.lbl_hotkey_status.setText("✓ Both hotkeys are available and conflict-free.")
        self.lbl_hotkey_status.setStyleSheet("color: #a6e3a1; font-size: 11px;")
        return True

    def _test_ollama_connection(self) -> None:
        """Ping Ollama server."""
        url = self.input_ollama_url.text().strip()
        try:
            cfg.GramConfig.validate_ollama_localhost(url)
            provider = OllamaProvider(host=url)
            if provider.health_check(timeout_s=3.0):
                self.lbl_conn_status.setText("✓ Connected to Ollama successfully!")
                self.lbl_conn_status.setStyleSheet("color: #a6e3a1; font-size: 11px;")
            else:
                self.lbl_conn_status.setText("✗ Cannot reach Ollama at this URL.")
                self.lbl_conn_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
        except Exception as exc:
            self.lbl_conn_status.setText(f"✗ {exc}")
            self.lbl_conn_status.setStyleSheet("color: #f38ba8; font-size: 11px;")

    def _add_blocklist_item(self) -> None:
        item = self.input_blocklist_app.text().strip().lower()
        if item:
            if not item.endswith(".exe"):
                item += ".exe"
            existing = [
                self.list_blocklist.item(i).text().lower()
                for i in range(self.list_blocklist.count())
            ]
            if item not in existing:
                self.list_blocklist.addItem(item)
            self.input_blocklist_app.clear()

    def _remove_blocklist_item(self) -> None:
        for item in self.list_blocklist.selectedItems():
            self.list_blocklist.takeItem(self.list_blocklist.row(item))

    def _clear_history(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Are you sure you want to delete all transformation history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            history.clear_history(db_path=self._db_path)
            self.lbl_history_count.setText("Records: 0")

    def _save_settings(self) -> None:
        """Validate and commit new settings."""
        try:
            # Blocklist list
            blocklist = [
                self.list_blocklist.item(i).text().strip()
                for i in range(self.list_blocklist.count())
            ]

            updated = self.config.model_copy(
                update={
                    "fix_hotkey": self.input_fix_hotkey.text().strip(),
                    "refine_hotkey": self.input_refine_hotkey.text().strip(),
                    "english_variant": self.combo_english_variant.currentText(),
                    "fix_strictness": self.combo_strictness.currentText(),
                    "start_with_windows": self.chk_startup.isChecked(),
                    "history_enabled": self.chk_history.isChecked(),
                    "ollama_url": self.input_ollama_url.text().strip(),
                    "fix_model": self.input_fix_model.text().strip(),
                    "refine_model": self.input_refine_model.text().strip(),
                    "refine_framework": self.combo_framework.currentText(),
                    "refine_output_format": self.combo_format.currentText(),
                    "keep_model_loaded_min": self.spin_keep_alive.value(),
                    "request_timeout_s": float(self.spin_timeout.value()),
                    "blocklisted_apps": blocklist,
                }
            )

            # Validate localhost
            cfg.GramConfig.validate_ollama_localhost(updated.ollama_url)

            # Validate hotkeys
            if updated.fix_hotkey.strip().upper() == updated.refine_hotkey.strip().upper():
                raise ValueError("Fix hotkey and Refine hotkey cannot be the same chord.")

            # Windows startup registry update
            cfg.set_windows_startup(updated.start_with_windows)

            # Save to disk
            cfg.save_config(updated)
            self.config = updated
            self.config_saved.emit(updated)
            self.accept()

        except Exception as exc:
            QMessageBox.critical(self, "Invalid Settings", str(exc))
