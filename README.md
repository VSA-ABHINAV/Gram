# Gram ✍️

**Desktop Grammar Correction & Prompt Refinement for Windows**  
*Privacy-first. 100% on-device AI. Zero telemetry.*

---

## What is Gram?

Gram is a lightweight, background Windows application that brings local AI-powered writing assistance into every app you use—Notepad, VS Code, Slack, Word, browsers, and terminals—with instant global hotkeys.

- **Fix Mode (`Ctrl+Alt+G`)**: Corrects grammar, spelling, punctuation, and phrasing in-place with instant word-level diff visualization. Preserves Indian English expressions (e.g. *preponed*, *revert back*, *outstation*).
- **Refine Mode (`Ctrl+Alt+P`)**: Upgrades rough instructions into structured, production-ready prompts using battle-tested prompt engineering frameworks (CRAFT, CO-STAR).
- **Zero Cloud Leakage**: All inference runs locally via Ollama (`http://localhost:11434`) using a dedicated, fine-tuned 1.5B model (`gram-fix`). No text ever leaves your machine.

---

## Key Features

- **⚡ Sub-Second In-Place Replacement**: Replaces selected text directly in any application (~500ms response time).
- **🔒 Multi-Format Clipboard Hygiene**: Temporary clipboard operations always snapshot and restore your original clipboard in `finally:` blocks with Windows Clipboard History exclusion flags set.
- **🛡️ Process Blocklist**: Never touches or captures from sensitive processes like password managers (`KeePass`, `Bitwarden`, `1Password`).
- **🎯 Visual Word Diffing**: Modern floating popup highlighting insertions in green, deletions in red, with a collapsible "Why" explanation panel.
- **🖥️ Terminal & Editor Resilient**: Specialized handling for PowerShell/cmd/Windows Terminal (erases with backspaces before pasting) and Electron/VS Code (IPC settle delay compensation).
- **⚙️ Configurable**: Rebindable hotkeys with conflict detection, choice of English variants (Indian / UK / US), customizable Ollama models, and optional local SQLite history.

---

## Prerequisites

1. **Windows 10 / 11 (64-bit)**
2. **[Ollama](https://ollama.com/)** running locally.
3. **`gram-fix` Model** imported into Ollama:
   ```bash
   ollama create gram-fix -f Modelfile
   ```

---

## Quick Start

### Running from Pre-built Executable (`dist\Gram\Gram.exe`)
1. Download or navigate to `dist\Gram\`.
2. Double-click `Gram.exe` (a self-contained standalone binary with zero external dependencies).
3. If running for the first time, the **Welcome Setup Wizard** will appear to verify your local Ollama connection and hotkeys.
4. Once completed, a stylish blue **G** icon will appear in your system tray.

### Running from Source
```powershell
# 1. Clone repository and navigate to folder
cd D:\Gram

# 2. Install dependencies
pip install -r requirements.txt

# 3. Launch Gram
python main.py
```

---

## How to Use

### 1. Fix Grammar (`Ctrl+Alt+G`)
1. Select any text in any application (e.g., Notepad, VS Code, Chrome).
2. Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>G</kbd>.
3. A popup will stream the corrected text and display an inline diff.
4. Press <kbd>Enter</kbd> to replace in-place, or <kbd>Esc</kbd> to dismiss.

### 2. Refine Prompt (`Ctrl+Alt+P`)
1. Select a rough prompt or instruction (e.g., *"write an email to client asking for meeting tomorrow"*).
2. Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>P</kbd>.
3. Gram structures your prompt using CRAFT or CO-STAR.
4. Edit any `[PLACEHOLDER]` directly in the popup, then press <kbd>Enter</kbd> to replace or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>C</kbd> to copy.

### 3. Manual Mode
If you press a hotkey with no text selected, Gram automatically opens in manual input mode so you can type or paste text directly.

### 4. System Tray Menu
Right-click the **G** icon in the Windows taskbar system tray:
- **Fix Selection (`Ctrl+Alt+G`)**
- **Refine Selection (`Ctrl+Alt+P`)**
- **Fix Now (Manual Mode)...**
- **Pause Hotkeys / Resume Hotkeys**
- **History...** (Inspect past transformations)
- **Settings...** (Configure hotkeys, models, blocklist)
- **About Gram**
- **Quit Gram**

---

## Configuration & Storage

Settings and local data are stored in standard Windows AppData directories without secrets:
- **Settings**: `%APPDATA%\Gram\config.json`
- **History**: `%APPDATA%\Gram\history.db` *(Disabled by default; opt-in via Settings)*
- **Model Storage**: Managed by Ollama locally.

---

## Privacy & Security Commitments

1. **Local-Only Inference**: Gram strictly connects to `http://localhost:11434` or `http://127.0.0.1:11434`. All external URLs are rejected.
2. **Zero Telemetry**: No analytics, crash reports, or pings are sent to any server.
3. **Clipboard Isolation**: All internal clipboard interactions use `CF_CLIPBOARD_VIEWER_IGNORE` and history exclusion flags so internal sentinels never appear in your <kbd>Win</kbd>+<kbd>V</kbd> clipboard history.
4. **No Sensitive Logging**: Log files never record user text.

---

## Known Limitations

- **Rich Text Formatting**: In applications like Microsoft Word or rich-text web editors, Gram replaces text as clean Unicode plain text. Rich text styles (bold, font colors) may be normalized.
- **Elevated Windows**: Gram runs with standard user privileges. To replace text in an Administrator-elevated window (e.g. an Admin PowerShell prompt), Gram must also be run as Administrator.

---

## License

MIT License. Free and open source for personal and commercial use.
