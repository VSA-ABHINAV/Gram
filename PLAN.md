# Gram — Project Plan (v3, final)
# Grammar correction + prompt refinement desktop app for Windows
# Status: Ready for implementation
# Last updated: 2026-11-29

---

## Quick reference — all decisions locked

| Item | Decision |
|---|---|
| App name | Gram |
| Platform | Windows 10/11 desktop |
| Approach | Clipboard-based, hotkey-triggered |
| Fix model | `gram-fix` (fine-tuned Qwen2.5-1.5B-Instruct, local Ollama) |
| Refine model | `gram-fix` — confirmed for v1 |
| Runtime | Local-only Ollama — no cloud, no API key, no data leaves PC |
| Hotkeys | `Ctrl+Alt+G` (Fix), `Ctrl+Alt+P` (Refine), rebindable |
| English variant | Indian English (British-style spelling assumed) |
| Prompt frameworks | CRAFT and CO-STAR, combinable |
| History | Off by default |
| Fine-tune status | Complete — `gram-fix` scores 12/12 on eval |
| GPU | 4 GB VRAM |
| OS | Windows, Python 3.14 |
| M0 gate runner | Owner (you) — OpenCode cannot physically select text |

---

## 1. What Gram does

Gram is a background Windows app with two modes, triggered by hotkeys,
that work in any application:

**Fix mode (Ctrl+Alt+G)**
Select any text anywhere → press hotkey → popup shows corrected text
with changes highlighted → press Enter to replace or Esc to dismiss.

**Refine mode (Ctrl+Alt+P)**
Select any rough idea or instruction → press hotkey → popup shows an
optimised prompt built with CRAFT or CO-STAR → press Enter to replace
or copy.

Nothing leaves your PC. No internet required after setup.

---

## 2. What is already done

| Item | Status |
|---|---|
| Fine-tuned model (gram-fix) | DONE — 12/12 on eval |
| Training dataset | DONE — 600 pairs in gram_dataset.jsonl |
| Hard eval set | DONE — 20 cases in gram_eval_hard.jsonl |
| Eval script | DONE — gram_model_eval.py |
| Dataset generator | DONE — build_gram_dataset.mjs |
| Dataset validator | DONE — check_dataset.mjs |
| Postprocess safety net | DONE — PROTECTED_WORDS dict in eval script |
| All dependencies installed | DONE — PyQt6, pywin32, psutil, pydantic, pyyaml, ollama, httpx, pytest, pytest-qt, pyinstaller |
| Full project plan | DONE — this document |

---

## 3. Project folder structure

```
D:\Gram\
├── main.py
├── gram\
│   ├── config.py
│   ├── hotkeys.py
│   ├── capture.py
│   ├── inject.py
│   ├── winutil.py
│   ├── workers.py
│   ├── postprocess.py
│   ├── history.py
│   ├── diffing.py
│   ├── llm\
│   │   ├── base.py
│   │   ├── ollama_provider.py
│   │   ├── fix_service.py
│   │   ├── refine_service.py
│   │   └── prompts\
│   │       ├── fix_system.md
│   │       ├── refine_system.md
│   │       └── frameworks.yaml
│   └── ui\
│       ├── popup.py
│       ├── diff_view.py
│       ├── tray.py
│       ├── settings_dialog.py
│       ├── toast.py
│       └── theme.py
├── evals\
│   ├── gram_model_eval.py
│   ├── gram_eval_hard.jsonl
│   └── run_hard_eval.py
├── tests\
├── assets\
│   └── icon.ico
├── m0_test.py              <- written by OpenCode, run by owner
├── m1_test.py              <- written by OpenCode, run by owner
├── gram_dataset.jsonl
├── build_gram_dataset.mjs
├── check_dataset.mjs
├── Modelfile
├── Qwen2.5-1.5B-Instruct.Q4_K_M.gguf
├── requirements.txt
├── .gitignore
└── README.md
```

---

## 4. Tech stack

| Component | Choice | Reason |
|---|---|---|
| Language | Python 3.14 | Already installed |
| GUI | PyQt6 6.12.1 | Tray support, transparency, DPI, threading |
| Hotkeys | Win32 RegisterHotKey via ctypes/pywin32 | No admin needed, not flagged by antivirus |
| Input simulation | SendInput via ctypes | Reliable cross-app paste |
| Clipboard | Win32 API via pywin32 | Multi-format save/restore, history exclusion flags |
| Window info | GetForegroundWindow, psutil | Process name detection |
| LLM | Ollama HTTP API (localhost:11434) | Local, private, fast |
| Config | JSON + pydantic | Validated settings |
| Frameworks | frameworks.yaml | Data-driven, no code change to add frameworks |
| Tests | pytest, pytest-qt | Unit and UI tests |
| Packaging | PyInstaller one-folder | No admin install, less antivirus friction |

Python 3.14 note: PyQt6 installed via cp310-abi3 wheel. If any PyQt6
import fails at runtime, report it immediately — do not workaround
without flagging.

---

## 5. How Fix mode works (technical)

```
1.  User selects text, presses Ctrl+Alt+G
2.  Record: foreground HWND, process name, cursor position, monitor
3.  Check blocklist — if match, show toast and stop
4.  Wait for all modifier keys to physically release (max 500ms)
5.  Snapshot the clipboard (all formats)
6.  Put a unique sentinel on the clipboard (history-excluded)
7.  Send Ctrl+C (Ctrl+Insert for terminals — see Section 12)
8.  Poll clipboard until sentinel is replaced (max 400ms)
9.  If sentinel unchanged → no selection → open manual mode
10. Read the captured text
11. Restore original clipboard immediately (try/finally)
12. Send text to gram-fix via Ollama
13. Stream response to popup
14. Apply postprocess() to output
15. Show diff-highlighted popup near cursor
16. User presses Replace (Enter) or Dismiss (Esc)
17. On Replace: refocus original HWND, paste, restore clipboard
```

Critical rule: clipboard must be restored in a try/finally block at
every step. If anything throws, the user's clipboard is never left
altered.

---

## 6. How Refine mode works (technical)

Refine uses a template-driven pipeline. Code does the structuring;
the model only fills small constrained slots.

```
Step 1 — Classify (model, schema-constrained, temperature 0)
         Returns: task_type, needs_audience_tone, has_examples, is_trivial

Step 2 — Select framework (code, deterministic)
         Rule table in frameworks.yaml maps task_type to:
         craft / co-star / hybrid / fallback

Step 3 — Fill slots (model, schema-constrained, temperature 0.2)
         CRAFT slots:   {context, role, action, format, tone}
         CO-STAR slots: {context, objective, style, tone, audience, response}
         Hybrid:        merged, shared slots appear once

Step 4 — Assemble (code)
         Fixed template turns slots into final prompt
         [PLACEHOLDER] inserted for empty required slots
         User's original constraints preserved verbatim

Step 5 — Validate (code)
         Required slots present
         Numbers/names from input still appear in output
         Output not identical to input
         Length within bounds
```

Why this design: a 1.5B model is unreliable at choosing frameworks
and writing structured prompts from scratch. Keeping the model in the
slot-filling role and letting code assemble the final prompt gives
consistent, structured output every time. It also structurally
prevents the model from answering instead of refining.

---

## 7. Framework library (frameworks.yaml)

### Owner-specified frameworks (first class)

CRAFT — Context, Role, Action, Format, Tone
- Use for: structured content generation, writing with clear deliverables
- Required slots: context, role, action, format
- Optional slots: tone

CO-STAR — Context, Objective, Style, Tone, Audience, Response
- Use for: professional writing, communication, audience-aware content
- Required slots: context, objective, audience, response
- Optional slots: style, tone

Hybrid CRAFT+CO-STAR
- Use when: request needs both a structured deliverable AND specific
  audience/style targeting
- Merge rule: shared slots (Context, Tone) appear once, never duplicated
- Cap: maximum two frameworks, never more

### Fallback templates

- Step-by-step reasoning — complex analysis tasks
- Few-shot — when user supplies examples
- Coding-agent spec — goal, constraints, files, acceptance criteria
- Image prompt — subject, style, lighting, camera, parameters
- Plain direct — trivial one-line requests

### Selection rule (code, not model)

```yaml
task_type_rules:
  coding:           craft
  writing:          co-star
  analysis:         craft
  research:         co-star
  data_extraction:  craft
  image_generation: image_prompt
  brainstorming:    craft
  explanation:      co-star
  agentic_task:     coding_spec
  trivial:          plain_direct
  other:            craft
```

---

## 8. LLM settings

| Setting | Fix mode | Refine mode |
|---|---|---|
| Model | gram-fix | gram-fix |
| Temperature | 0.1 | 0 (classify), 0.2 (slots) |
| num_ctx | 1024 | 2048 |
| Thinking | Off | Off |
| keep_alive | 30 minutes | 30 minutes |
| Timeout | 60s total, 20s to first token | 60s total, 20s to first token |
| Streaming | Yes | Partial (slot filling) |

Pre-warm: load model at startup and keep it warm with keep_alive.
First trigger must not be a cold load.

Chunking: inputs over 1200 characters are split by paragraph,
processed in order, and reassembled.

---

## 9. UI specification

### Popup
- Frameless, rounded corners, always-on-top
- Width: 420-560px, max 60% screen height with internal scroll
- Positioned near cursor, clamped inside active monitor work area
- Follows Windows light/dark mode
- Fix mode: non-activating (WS_EX_NOACTIVATE) — source app keeps focus
- Refine mode: activating — has editable text box

Fix popup layout:
```
+------------------------------------------+
| [Fix]                               [x]  |
+------------------------------------------+
| Corrected text with inline highlights    |
| green = added, red/struck = removed      |
+------------------------------------------+
| v Why (collapsible list of changes)      |
+------------------------------------------+
| [Replace Enter]  [Copy]  [Retry]  [Esc]  |
+------------------------------------------+
```

Refine popup layout:
```
+------------------------------------------+
| [Refine] [CO-STAR]                  [x]  |
+------------------------------------------+
| Refined prompt (editable text box)       |
+------------------------------------------+
| Assumptions: ...                         |
| Missing info: [PLACEHOLDER] = ?          |
+------------------------------------------+
| [Replace Enter]  [Copy]  [Retry]  [Esc]  |
+------------------------------------------+
```

Loading state: spinner appears within 150ms of hotkey.
Fix streams text as it generates.
Refine shows stage labels: "Understanding request..." then
"Building prompt..."

Keyboard shortcuts inside popup:
- Enter        -> Replace
- Ctrl+Shift+C -> Copy
- Ctrl+R       -> Retry
- Esc          -> Dismiss
- Click outside -> Dismiss (except when editing refine box)

### Tray
- Icon shows state: active (normal), paused (grey), error (red dot)
- Menu: Pause/Resume, Fix now (manual mode), Settings, History,
  About, Quit

### First-run wizard (4 steps)
1. Check Ollama is running and gram-fix is pulled, with test button
2. Pick hotkeys (defaults pre-filled), test for conflicts
3. Pick English variant (Indian / UK / US)
4. Privacy notice + optional start-with-Windows

### Toasts
- "Copied to clipboard"
- "App is on blocklist"
- "Hotkey conflict detected"
- "Ollama not running — start Ollama first"
- "No text selected — opening manual mode"
- "Run Gram as administrator to work in this app"

---

## 10. Settings

| Setting | Default | Notes |
|---|---|---|
| Fix hotkey | Ctrl+Alt+G | Rebindable |
| Refine hotkey | Ctrl+Alt+P | Rebindable |
| Fix model | gram-fix | Configurable |
| Refine model | gram-fix | Configurable |
| Fix strictness | Standard | Light / Standard / Polished |
| English variant | Indian English | Indian / UK / US |
| Refine framework | Auto | Or forced: /craft /costar |
| Refine output format | Markdown | Markdown / XML / Plain |
| Max input characters | 3000 | Longer text chunked by paragraph |
| Blocklisted apps | KeePass, Bitwarden, common banking apps | Editable |
| Passive clipboard watch | Off | Never auto-triggers |
| Auto select-all if no selection | Off | Manual mode opens instead |
| History | Off | Local SQLite if enabled |
| Start with Windows | Off | Startup folder shortcut |
| Ollama URL | http://localhost:11434 | Local only |
| Keep model loaded | 30 min | keep_alive |
| Request timeout | 60s | Configurable |
| num_ctx Fix | 1024 | Configurable |
| num_ctx Refine | 2048 | Configurable |

Storage:
- Config:  %APPDATA%\Gram\config.json  (no secrets ever)
- Logs:    %LOCALAPPDATA%\Gram\logs\   (rotating, NO user text)
- History: %APPDATA%\Gram\history.db   (local SQLite, user-clearable)

---

## 11. Security and privacy

- Text never leaves the PC. Only network traffic is to localhost:11434.
- Gram refuses any non-localhost Ollama URL unless explicitly confirmed.
- Logs contain event names, durations, error types only. Never user text.
- Clipboard-history exclusion flags on every temporary clipboard write.
- Blocklist plus explicit hotkey trigger defends against accidental capture.
- Model output displayed as plain text only. Never executed or rendered as HTML.
- No telemetry. No auto-updates that phone home.
- Antivirus note: PyInstaller one-folder build + RegisterHotKey (not
  low-level hooks) minimises false positives. README documents whitelisting.

---

## 12. Edge cases — every one must be handled

| Case | Expected behaviour |
|---|---|
| Nothing selected | Open manual mode (input box in popup) |
| Elevated (admin) window | Detect failure, toast: "Run Gram as administrator for this app" |
| Terminal (cmd, PowerShell, Windows Terminal) | Use Ctrl+Insert / Shift+Insert, NEVER Ctrl+C |
| Rich text (Word, Gmail) | Capture as plain text, warn Replace loses formatting |
| Input over 3000 chars | Toast, offer to process first 3000 chars |
| Non-English or mixed language | Preserve language, never translate |
| Text already correct | "No changes needed" state, no Replace button |
| Model returns empty output | Specific message, Retry button |
| Model leaks thinking text | Strip think blocks before showing |
| Ollama not running | "Start Ollama first" with Retry |
| Model not pulled | "Run: ollama pull gram-fix" guidance |
| VRAM exhausted / slow | Show progress, allow Cancel |
| Model busy | Toast, auto-retry after 2s |
| User switches window mid-request | Replace degrades to Copy-only |
| Two hotkey triggers in quick succession | Cancel old request, start new |
| Clipboard held by another process | Retry open for 100ms before failing |
| Non-text clipboard before trigger | Preserve and restore |
| Sleep / resume / lock screen | Re-register hotkeys on wake |
| Second app instance launched | Focus existing instance |
| Unexpected exception | Caught at top level, logged without user text, tray shows error, app keeps running |

---

## 13. Performance targets (provisional for 4GB VRAM)

| Metric | Target |
|---|---|
| Popup visible after hotkey | 150ms |
| Capture complete | 500ms |
| First streamed Fix text (model warm) | 3s |
| Full Fix for 500 chars | 10s |
| Full Refine | 15s |
| Idle CPU | < 1% |
| Gram process memory idle | < 150MB |
| Startup to tray | < 3s |

Actual numbers must be recorded during M0 and targets revised if needed.

---

## 14. Milestones

---

### M0 — Feasibility gate (do this first, nothing else starts until it passes)

#### What OpenCode builds:

m0_test.py — a console script that:
1. Registers Ctrl+Alt+G as a global hotkey using RegisterHotKey
2. When the hotkey fires:
   a. Waits for all modifier keys to physically release (max 500ms,
      poll GetAsyncKeyState)
   b. Saves the current clipboard (all formats)
   c. Puts a unique sentinel string on the clipboard with
      history-exclusion flags set
   d. Sends Ctrl+C to the foreground window
      EXCEPTION: if the foreground process is cmd.exe, powershell.exe,
      or WindowsTerminal.exe — send Ctrl+Insert instead
   e. Polls the clipboard for up to 400ms until the sentinel is replaced
   f. If sentinel unchanged after 400ms: prints "NO SELECTION DETECTED"
      and restores the clipboard
   g. If sentinel replaced: reads the captured text, prints it to console
      prefixed with "CAPTURED:"
   h. Restores the original clipboard (in try/finally — always runs)
   i. Pastes the fixed string "GRAM_TEST_OK" into the foreground window
      using SendInput (Ctrl+V, or Shift+Insert for terminals)
3. Prints one of these result lines after each trigger:
   PASS: captured N chars, pasted replacement
   FAIL-NO-SELECTION: nothing was selected
   FAIL-RESTORE: clipboard restore failed (critical)
   FAIL-PASTE: paste did not work
4. Runs until the user presses Ctrl+C in the console

OpenCode runs m0_test.py and confirms it starts without errors and
the hotkey registers successfully. That is all OpenCode can verify.

#### What the owner (you) must do — M0 manual gate:

Run m0_test.py from PowerShell:
```
cd D:\Gram
python m0_test.py
```

You will see "Hotkey registered. Ready." in the console.

Perform this exact sequence in each of the 4 apps below:

**Test sentence to type every time:**
```
He don't know nothing about this topic.
```

**Steps per app:**
1. Open the app
2. Click into a text area
3. Type the test sentence
4. Select all of it (Ctrl+A or drag)
5. Press Ctrl+Alt+G
6. Look at the console — record what it printed
7. Look at the text area — record whether "GRAM_TEST_OK" replaced the text

**App 1 — Notepad**
- Open: Win+R → notepad → Enter
- Text area: the main editing area
- Pass criteria:
  - Console prints: PASS: captured 42 chars, pasted replacement
  - Text area now contains: GRAM_TEST_OK
  - Your original clipboard is restored (verify by pressing Ctrl+V
    somewhere — it should paste what you had before, not GRAM_TEST_OK)

**App 2 — Chrome**
- Open any page with a text box (try google.com search bar or
  a new tab address bar — if that fails, try gmail.com compose window)
- Pass criteria: same as App 1

**App 3 — VS Code**
- Open VS Code, open any file or a new untitled file
- Click in the editor, type the sentence, select all, press hotkey
- Pass criteria: same as App 1

**App 4 — PowerShell**
- Open a NEW PowerShell window (not the one running m0_test.py)
- Click in it, type the sentence
- Select: click and drag with mouse (Ctrl+A may not work in PS)
- Press Ctrl+Alt+G
- IMPORTANT: m0_test.py must send Ctrl+Insert here, not Ctrl+C,
  because Ctrl+C kills a running process in a terminal
- Pass criteria:
  - Console prints PASS
  - PowerShell window shows GRAM_TEST_OK pasted in
  - The PowerShell process is still running (not killed)

**Report back with this table:**

| App | Console output | Text replaced? | Clipboard restored? | PASS/FAIL |
|---|---|---|---|---|
| Notepad | (paste console line) | Yes/No | Yes/No | |
| Chrome | (paste console line) | Yes/No | Yes/No | |
| VS Code | (paste console line) | Yes/No | Yes/No | |
| PowerShell | (paste console line) | Yes/No | Yes/No | |

#### M0 gate decision:

- 4/4 PASS: proceed to M1 immediately
- 3/4 PASS: proceed to M1, document the failing app and its error,
  OpenCode adds a per-app override for it
- 2/4 or fewer PASS: do NOT proceed. Report results here.
  The capture approach needs to be revised before anything else is built.
- Any FAIL-RESTORE result: STOP regardless of other results.
  Clipboard integrity is non-negotiable.

---

### M1 — LLM core (after M0 gate passes)

OpenCode builds:
- gram/llm/base.py — provider interface and error types
- gram/llm/ollama_provider.py — Ollama HTTP client
- gram/llm/fix_service.py — Fix pipeline with streaming and postprocess
- gram/llm/refine_service.py — template-driven Refine pipeline
- gram/llm/prompts/fix_system.md — Fix system prompt
- gram/llm/prompts/refine_system.md — Refine system prompt
- gram/llm/prompts/frameworks.yaml — CRAFT, CO-STAR, fallbacks
- gram/postprocess.py — PROTECTED_WORDS and postprocess() from eval script
- m1_test.py — CLI that runs Fix and Refine on typed input

OpenCode runs gram_model_eval.py and confirms 12/12.
OpenCode runs evals/run_hard_eval.py and reports score.

Owner runs m1_test.py and confirms Fix and Refine output looks correct
on 3 manually typed sentences.

Gate:
- 12/12 on standard eval
- 15/20 or better on hard eval
- Refine output is a prompt, never an answer to the request
- m1_test.py works from command line

---

### M2 — Popup UI (after M1 gate passes)

OpenCode builds:
- gram/workers.py — QThread LLM calls, cancellation, debounce
- gram/ui/popup.py — frameless PyQt6 popup
- gram/ui/diff_view.py — word-level diff highlight widget
- gram/ui/tray.py — system tray icon and menu
- gram/ui/toast.py — small notification toasts
- gram/ui/theme.py — Windows light/dark mode follow
- gram/diffing.py — local word-level diff (difflib)
- main.py — entry point connecting everything

Owner tests end-to-end: hotkey → capture → LLM → popup → Replace
in Notepad, Chrome, VS Code. Reports pass/fail per app.

Gate:
- Popup appears within 3s of hotkey in all 3 apps
- Replace works and original clipboard is restored
- Dismiss (Esc) works
- UI never freezes while model is running
- Fix streams text visibly as it generates

---

### M3 — Settings and tray (after M2 gate passes)

OpenCode builds:
- gram/config.py — load/save/validate settings with pydantic
- gram/history.py — optional SQLite history
- gram/ui/settings_dialog.py — full settings UI
- First-run wizard integrated into main.py
- Blocklist enforcement in capture.py
- Start-with-Windows option
- Ollama health check on startup

Owner runs fresh setup (delete %APPDATA%\Gram\ first) and goes
through the first-run wizard.

Gate:
- Fresh wizard setup works end-to-end
- Hotkeys are rebindable and conflict detection works
- Blocklisted app shows toast and does not capture
- No network traffic outside localhost

---

### M4 — Hardening (after M3 gate passes)

OpenCode works through every row in Section 12 edge cases.
OpenCode writes the soak test script (100 consecutive Replace
operations, verifies clipboard after each).

Owner runs the soak test and reports result.
Owner manually tests: elevated window, terminal capture, rich text
warning, and sleep/resume hotkey re-registration.

Gate:
- All Section 12 cases handled
- Soak test: 100/100 clipboard restored
- Performance targets from Section 13 recorded (not just estimated)

---

### M5 — Packaging (after M4 gate passes)

OpenCode builds:
- PyInstaller spec file and one-folder build
- Icon integrated
- README.md (install, Ollama setup, hotkeys, limitations, privacy)
- requirements.txt finalised
- .gitignore (never commit GGUF, config, .env)

Owner tests the built folder on their machine.

Gate:
- App launches from the dist\ folder without Python installed
- All features work from the packaged build
- No GGUF or secrets in the dist\ folder

---

### M6 — Later (not v1)

- Fine-tuned Refine model (separate training run)
- Per-app profiles
- Live as-you-type suggestions (requires UI Automation)
- Browser extension
- Custom user frameworks in settings UI
- Ollama model manager inside Gram
- SDK / gram-core Python package

---

## 15. Multi-agent build structure

The build uses 7 specialist agents coordinated by a main agent.
Each agent owns exactly one module group and never writes to
another agent's files.

| Agent | Owns | Key constraint |
|---|---|---|
| AGENT 1 — CAPTURE | gram/capture.py, gram/winutil.py | RegisterHotKey only, Ctrl+Insert for terminals, try/finally on all clipboard ops |
| AGENT 2 — INJECT | gram/inject.py | HWND verification before paste, copy-only fallback if window changed |
| AGENT 3 — LLM | gram/llm/* | Provider interface clean, never import ollama_provider from UI |
| AGENT 4 — POSTPROCESS | gram/postprocess.py | Copy PROTECTED_WORDS from gram_model_eval.py exactly, do not change logic |
| AGENT 5 — UI | gram/ui/* | PyQt6 only, non-activating Fix popup, activating Refine popup, DPI-aware |
| AGENT 6 — CONFIG | gram/config.py, gram/history.py | Pydantic validation, never log user text, %APPDATA% paths |
| AGENT 7 — WORKERS | gram/workers.py, main.py | UI thread never blocks, QThread for all LLM calls, cancellation on new trigger |

Main agent responsibilities:
- Assign tasks in milestone order, never skip
- Review each agent's output before marking done
- Run automated gate checks (evals, unit tests)
- Flag conflicts between agents' files
- Produce a milestone summary before proceeding

---

## 16. Implementing agent rules

1. Build in milestone order. M0 results reported before M1 starts.
2. Every clipboard mutation is in try/finally — no exceptions.
3. UI thread never blocks on LLM calls.
4. Verify Ollama Python client API before coding — do not rely on memory.
5. Provider interface is clean — UI never imports ollama_provider directly.
6. Write unit tests alongside each module with mocked LLM and Win32 layers.
7. Never log user text. Never log API keys.
8. Use RegisterHotKey not low-level keyboard hooks.
9. Use Ctrl+Insert for terminals, never Ctrl+C.
10. When something in the plan is wrong or ambiguous, stop and report.
11. Do not expand scope beyond v1 without owner approval.
12. Never commit GGUF file, .env, or config with real values.
13. M0 gate requires owner to run the manual 4-app test (Section 14 M0).
    OpenCode verifies only that m0_test.py starts and the hotkey registers.

---

## 17. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Capture/replace unreliable across apps | High | High | M0 spike first, per-app overrides, copy-only fallback |
| Ctrl+C kills terminal process | Medium | High | Terminal process detection, Ctrl+Insert instead |
| Modifier keys still held corrupt simulated copy | High | Medium | Wait for physical key release, max 500ms poll |
| Antivirus flags the app | Medium | Medium | RegisterHotKey, one-folder build, whitelist docs |
| Clipboard left altered after error | Medium | High | try/finally everywhere, soak test 100 ops |
| Refine mode answers instead of refining | Medium | High | Template pipeline, slot validation, eval cases |
| 4GB VRAM forces CPU offload | High | High | Context cap, keep-warm, streaming, chunking |
| Thinking mode leaks reasoning text | High | Medium | Thinking off, strip think blocks, eval check |
| Rich text formatting lost on Replace | High | Low | Documented limitation, copy option, warning toast |
| PyQt6 + Python 3.14 incompatibility | Medium | High | Report immediately if import fails, do not workaround silently |
| Scope creep toward live Grammarly | High | High | v1 is hotkey-only, live mode is M6 |

---

## 18. Files already in D:\Gram — do not overwrite or delete

| File | Purpose |
|---|---|
| gram_dataset.jsonl | 600-pair fine-tuning dataset |
| gram_eval_hard.jsonl | 20-case hard eval set |
| gram_model_eval.py | 12-case eval script, 12/12 verified |
| build_gram_dataset.mjs | Dataset generator for future retraining |
| check_dataset.mjs | Dataset validator |
| Modelfile | Ollama config for gram-fix |
| Qwen2.5-1.5B-Instruct.Q4_K_M.gguf | Fine-tuned model weights |

---

## 19. Open items (not blocking v1)

1. SDK design — owner to clarify what SDK means in this context
2. Spelling convention — assumed British-style; confirm or change
3. App icon and branding
4. RTCROS and PRISM framework definitions (optional additions)
