"""First-run setup wizard for Gram.

Guides new users through 4 steps (PLAN.md Section 9 & 14, M3):
1. Check Ollama is running and gram-fix is available.
2. Configure and verify global hotkeys.
3. Select preferred English variant (Indian English default).
4. Review privacy principles and configure Windows startup.

Owner: M3 — Settings & Storage.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gram import config as cfg
from gram import hotkeys, winutil
from gram.llm.ollama_provider import OllamaProvider
from gram.ui import theme


class WizardDialog(QDialog):
    """Four-step onboarding wizard shown on fresh installation."""

    wizard_completed = pyqtSignal(object)  # GramConfig

    def __init__(self, current_config: cfg.GramConfig | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = current_config or cfg.load_config()
        self._setup_window()
        self._setup_ui()
        self.apply_theme()

    def _setup_window(self) -> None:
        self.setWindowTitle("Welcome to Gram — Setup Wizard")
        self.setFixedSize(520, 440)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

    def apply_theme(self) -> None:
        current_theme = theme.get_current_theme()
        self.setStyleSheet(theme.generate_stylesheet(current_theme))

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # Step Indicator
        self.lbl_step_indicator = QLabel("Step 1 of 4: Local AI Engine")
        self.lbl_step_indicator.setObjectName("HeaderTitle")
        main_layout.addWidget(self.lbl_step_indicator)

        # Pages Stack
        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack)

        self._build_page1_ollama()
        self._build_page2_hotkeys()
        self._build_page3_english()
        self._build_page4_privacy()

        # Bottom Navigation
        btn_layout = QHBoxLayout()
        self.btn_back = QPushButton("Back")
        self.btn_back.setEnabled(False)
        self.btn_back.clicked.connect(self._go_back)
        btn_layout.addWidget(self.btn_back)

        btn_layout.addStretch()

        self.btn_next = QPushButton("Next")
        self.btn_next.setObjectName("BtnPrimary")
        self.btn_next.clicked.connect(self._go_next)
        btn_layout.addWidget(self.btn_next)

        main_layout.addLayout(btn_layout)

    # ────────────────────────────────────────────────────────────
    # Step 1: Ollama Verification
    # ────────────────────────────────────────────────────────────

    def _build_page1_ollama(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        desc = QLabel(
            "Gram runs 100% on-device AI inference using Ollama.\n"
            "Ensure Ollama is running and the 'gram-fix' model is ready."
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        card = QFrame()
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(8)

        self.lbl_ollama_status = QLabel("Checking connection to Ollama...")
        card_layout.addWidget(self.lbl_ollama_status)

        self.btn_check_ollama = QPushButton("Test Ollama Connection")
        self.btn_check_ollama.clicked.connect(self._check_ollama)
        card_layout.addWidget(self.btn_check_ollama)

        layout.addWidget(card)
        layout.addStretch()
        self.stack.addWidget(page)

    def _check_ollama(self) -> bool:
        provider = OllamaProvider(host=self.config.ollama_url)
        if provider.health_check(timeout_s=3.0):
            self.lbl_ollama_status.setText("✓ Ollama is running and responding.")
            self.lbl_ollama_status.setStyleSheet("color: #a6e3a1; font-weight: bold;")
            return True
        else:
            self.lbl_ollama_status.setText("✗ Ollama not detected at http://localhost:11434.\n  Run 'ollama serve' first.")
            self.lbl_ollama_status.setStyleSheet("color: #f38ba8; font-weight: bold;")
            return False

    # ────────────────────────────────────────────────────────────
    # Step 2: Hotkeys
    # ────────────────────────────────────────────────────────────

    def _build_page2_hotkeys(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        desc = QLabel(
            "Select text in any app (Notepad, VS Code, Chrome) and press the hotkey:"
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        layout.addWidget(QLabel("Fix Hotkey (Proofread & Correct):"))
        self.input_wizard_fix_hk = QLineEdit(self.config.fix_hotkey)
        layout.addWidget(self.input_wizard_fix_hk)

        layout.addWidget(QLabel("Refine Hotkey (Prompt Engineering):"))
        self.input_wizard_refine_hk = QLineEdit(self.config.refine_hotkey)
        layout.addWidget(self.input_wizard_refine_hk)

        self.btn_wizard_test_hk = QPushButton("Test Hotkeys for Conflicts")
        self.btn_wizard_test_hk.clicked.connect(self._test_wizard_hotkeys)
        layout.addWidget(self.btn_wizard_test_hk)

        self.lbl_hk_status = QLabel("")
        self.lbl_hk_status.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.lbl_hk_status)

        layout.addStretch()
        self.stack.addWidget(page)

    def _test_wizard_hotkeys(self) -> bool:
        fix_str = self.input_wizard_fix_hk.text().strip()
        refine_str = self.input_wizard_refine_hk.text().strip()

        if not fix_str or not refine_str:
            self.lbl_hk_status.setText("✗ Both hotkeys must be provided.")
            self.lbl_hk_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        if fix_str.upper() == refine_str.upper():
            self.lbl_hk_status.setText("✗ Fix and Refine cannot use the same hotkey.")
            self.lbl_hk_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        try:
            fix_mod, fix_vk = hotkeys.parse_chord(fix_str)
            refine_mod, refine_vk = hotkeys.parse_chord(refine_str)
        except Exception as exc:
            self.lbl_hk_status.setText(f"✗ Invalid hotkey format: {exc}")
            self.lbl_hk_status.setStyleSheet("color: #f38ba8; font-size: 11px;")
            return False

        fix_ok, fix_msg = hotkeys.check_hotkey_available(fix_mod, fix_vk)
        if not fix_ok:
            self.lbl_hk_status.setText(f"✗ Fix hotkey: {fix_msg}")
            self.lbl_hk_status.setStyleSheet("color: #fab387; font-size: 11px;")
            return False

        refine_ok, refine_msg = hotkeys.check_hotkey_available(refine_mod, refine_vk)
        if not refine_ok:
            self.lbl_hk_status.setText(f"✗ Refine hotkey: {refine_msg}")
            self.lbl_hk_status.setStyleSheet("color: #fab387; font-size: 11px;")
            return False

        self.lbl_hk_status.setText("✓ Both hotkeys are available and conflict-free.")
        self.lbl_hk_status.setStyleSheet("color: #a6e3a1; font-size: 11px;")
        return True

    # ────────────────────────────────────────────────────────────
    # Step 3: English Variant
    # ────────────────────────────────────────────────────────────

    def _build_page3_english(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        desc = QLabel("Choose your preferred English dialect. Authentic local expressions will be preserved:")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self.btn_group_lang = QButtonGroup(page)
        self.rb_indian = QRadioButton("Indian English (Default — retains preponed, revert back, outstation, etc.)")
        self.rb_uk = QRadioButton("UK English (British spelling & conventions)")
        self.rb_us = QRadioButton("US English (American spelling & conventions)")

        if self.config.english_variant == "UK English":
            self.rb_uk.setChecked(True)
        elif self.config.english_variant == "US English":
            self.rb_us.setChecked(True)
        else:
            self.rb_indian.setChecked(True)

        self.btn_group_lang.addButton(self.rb_indian)
        self.btn_group_lang.addButton(self.rb_uk)
        self.btn_group_lang.addButton(self.rb_us)

        layout.addWidget(self.rb_indian)
        layout.addWidget(self.rb_uk)
        layout.addWidget(self.rb_us)

        layout.addStretch()
        self.stack.addWidget(page)

    # ────────────────────────────────────────────────────────────
    # Step 4: Privacy & Startup
    # ────────────────────────────────────────────────────────────

    def _build_page4_privacy(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        privacy_box = QFrame()
        privacy_box.setFrameShape(QFrame.Shape.StyledPanel)
        p_layout = QVBoxLayout(privacy_box)
        p_layout.setSpacing(6)

        title = QLabel("🛡️ Privacy & Security Commitments")
        title.setStyleSheet("font-weight: bold; font-size: 13px;")
        p_layout.addWidget(title)

        p_desc = QLabel(
            "• Zero Telemetry: Gram makes no external network requests whatsoever.\n"
            "• Local Only: Text is processed entirely through localhost:11434.\n"
            "• Clipboard Hygiene: Temporary clipboard data is excluded from Windows history."
        )
        p_desc.setWordWrap(True)
        p_desc.setStyleSheet("font-size: 12px; line-height: 1.4;")
        p_layout.addWidget(p_desc)

        layout.addWidget(privacy_box)

        self.chk_wizard_startup = QCheckBox("Start Gram automatically with Windows")
        self.chk_wizard_startup.setChecked(self.config.start_with_windows)
        layout.addWidget(self.chk_wizard_startup)

        self.chk_wizard_history = QCheckBox("Enable local transformation history (SQLite)")
        self.chk_wizard_history.setChecked(self.config.history_enabled)
        layout.addWidget(self.chk_wizard_history)

        layout.addStretch()
        self.stack.addWidget(page)

    # ────────────────────────────────────────────────────────────
    # Navigation logic
    # ────────────────────────────────────────────────────────────

    def _go_next(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            # Step 1: verify Ollama
            self.stack.setCurrentIndex(1)
            self.lbl_step_indicator.setText("Step 2 of 4: Global Hotkeys")
            self.btn_back.setEnabled(True)
        elif idx == 1:
            if not self._test_wizard_hotkeys():
                return
            self.stack.setCurrentIndex(2)
            self.lbl_step_indicator.setText("Step 3 of 4: English Variant")
        elif idx == 2:
            self.stack.setCurrentIndex(3)
            self.lbl_step_indicator.setText("Step 4 of 4: Privacy & Startup")
            self.btn_next.setText("Finish Setup")
        elif idx == 3:
            self._finish_wizard()

    def _go_back(self) -> None:
        idx = self.stack.currentIndex()
        if idx > 0:
            self.stack.setCurrentIndex(idx - 1)
            self.btn_next.setText("Next")
            if idx - 1 == 0:
                self.btn_back.setEnabled(False)
                self.lbl_step_indicator.setText("Step 1 of 4: Local AI Engine")
            elif idx - 1 == 1:
                self.lbl_step_indicator.setText("Step 2 of 4: Global Hotkeys")
            elif idx - 1 == 2:
                self.lbl_step_indicator.setText("Step 3 of 4: English Variant")

    def _finish_wizard(self) -> None:
        lang = "Indian English"
        if self.rb_uk.isChecked():
            lang = "UK English"
        elif self.rb_us.isChecked():
            lang = "US English"

        updated = self.config.model_copy(
            update={
                "fix_hotkey": self.input_wizard_fix_hk.text().strip(),
                "refine_hotkey": self.input_wizard_refine_hk.text().strip(),
                "english_variant": lang,
                "start_with_windows": self.chk_wizard_startup.isChecked(),
                "history_enabled": self.chk_wizard_history.isChecked(),
                "first_run_completed": True,
            }
        )

        cfg.set_windows_startup(updated.start_with_windows)
        cfg.save_config(updated)
        self.config = updated
        self.wizard_completed.emit(updated)
        self.accept()
