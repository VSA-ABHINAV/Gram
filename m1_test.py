"""Gram M1 — LLM core CLI test.

Run:
    cd D:\\Gram
    python m1_test.py "your text here"
    python m1_test.py --mode fix "your text here"
    python m1_test.py --mode refine "your text here"
    python m1_test.py  # Interactive mode with on-the-fly mode switching

Single model architecture:
    Uses gram-fix (1.5B) for both Fix and Refine modes, as defined in PLAN.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running from D:\Gram without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gram import postprocess
from gram.llm.base import LLMError
from gram.llm.fix_service import FixService
from gram.llm.ollama_provider import OllamaProvider
from gram.llm.refine_service import RefineService


def load_system_prompt(name: str) -> str:
    """Load a system prompt from the prompts directory."""
    path = Path(__file__).resolve().parent / "gram" / "llm" / "prompts" / name
    return path.read_text(encoding="utf-8")


def run_fix_mode(text: str, fix_service: FixService) -> None:
    print("-" * 66)
    print("  FIX MODE (Model: gram-fix)")
    print("-" * 66)
    try:
        result = fix_service.fix(text)
        print(f"Corrected: {result.text}")
        print(f"Elapsed  : {result.elapsed_ms:.0f}ms")
        changed = result.text.strip().lower() != text.strip().lower()
        print(f"Changed  : {'yes' if changed else 'no (already correct)'}")
    except LLMError as exc:
        print(f"Fix failed: {exc}")
    except Exception as exc:  # noqa: BLE001 - reported to user
        print(f"Fix failed: {type(exc).__name__}: {exc}")


def run_refine_mode(text: str, refine_service: RefineService) -> None:
    print("-" * 66)
    print("  REFINE MODE (Model: gram-fix)")
    print("-" * 66)
    try:
        refined = refine_service.refine(text)
        print(f"Framework     : {refined['framework_name']} ({refined['framework']})")
        print(f"Why           : {refined['why']}")
        print(f"Classification: {refined['classification']}")
        print(f"Slots         : {refined['slots']}")
        print()
        print("Refined prompt:")
        print(refined["prompt"])
    except LLMError as exc:
        print(f"Refine failed: {exc}")
    except Exception as exc:  # noqa: BLE001 - reported to user
        print(f"Refine failed: {type(exc).__name__}: {exc}")


def process_text(
    text: str,
    fix_service: FixService,
    refine_service: RefineService,
    mode: str = "both",
) -> None:
    """Run selected mode(s) on text and display results."""
    print("=" * 66)
    print("  GRAM - M1 LLM CORE TEST")
    print("=" * 66)
    print(f"Input: {text}")
    print()

    if mode in ("fix", "both"):
        run_fix_mode(text, fix_service)
        print()

    if mode in ("refine", "both"):
        run_refine_mode(text, refine_service)
        print()

    print("=" * 66)


def main() -> int:
    parser = argparse.ArgumentParser(description="Gram M1 CLI test")
    parser.add_argument(
        "--mode",
        "-m",
        choices=["fix", "refine", "both"],
        default=None,
        help="Select mode: fix, refine, or both (default: prompt or both)",
    )
    parser.add_argument(
        "text",
        nargs="*",
        help="Text to process. If omitted, starts interactive console.",
    )
    args = parser.parse_args()

    provider = OllamaProvider()

    if not provider.is_available():
        print("ERROR: Ollama is not running at http://localhost:11434")
        print("       Start it with: ollama serve")
        return 1

    fix_prompt = load_system_prompt("fix_system.md")
    fix_service = FixService(provider, fix_prompt)

    refine_prompt = load_system_prompt("refine_system.md")
    refine_service = RefineService(
        provider, refine_prompt, refine_prompt, model="gram-fix"
    )

    if args.text:
        text = " ".join(args.text)
        mode = args.mode or "both"
        process_text(text, fix_service, refine_service, mode=mode)
        return 0

    # Interactive mode
    current_mode = args.mode or "both"
    print("=" * 66)
    print("  GRAM - M1 INTERACTIVE TEST CONSOLE")
    print("=" * 66)
    print("Single fast model: gram-fix (1.5B) for both modes.")
    print("Commands:")
    print("  :fix    -> Switch to Fix mode only")
    print("  :refine -> Switch to Refine mode only")
    print("  :both   -> Switch to Both modes")
    print("  :q      -> Quit")
    print(f"Current mode: {current_mode.upper()}\n")

    while True:
        try:
            prompt_label = f"[{current_mode.upper()}] Enter text > "
            line = input(prompt_label).strip()
            if not line:
                continue

            lower_line = line.lower()
            if lower_line in (":q", "q", "exit", "quit"):
                print("Exiting.")
                break
            elif lower_line in (":fix", "fix", ":1"):
                current_mode = "fix"
                print(f"Switched to {current_mode.upper()} mode.\n")
                continue
            elif lower_line in (":refine", "refine", ":2"):
                current_mode = "refine"
                print(f"Switched to {current_mode.upper()} mode.\n")
                continue
            elif lower_line in (":both", "both", ":3"):
                current_mode = "both"
                print(f"Switched to {current_mode.upper()} mode.\n")
                continue

            process_text(line, fix_service, refine_service, mode=current_mode)
            print()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting.")
            break

    return 0


if __name__ == "__main__":
    sys.exit(main())
