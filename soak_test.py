"""Milestone M4 Soak Test for Gram.

Performs 100 consecutive operations and verifies clipboard integrity after each.
Requirements (PLAN.md Section 14, M4 Gate):
- All Section 12 edge cases handled.
- Soak test: 100/100 clipboard restored successfully without corruption or leaks.
- Performance targets from Section 13 recorded.

Usage:
    python soak_test.py              # Automated 100-run clipboard stress test
    python soak_test.py --live       # Interactive 100-run live paste test against foreground window
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time

import psutil

from gram import capture, inject, winutil


TEST_PAYLOADS = [
    "Hello world!",
    "Simple grammatical sentence with punctuation.",
    "Multiline text:\nLine 1: Indented\n\tLine 2: Tabs and spaces\nLine 3: End.",
    "Unicode: Café résumé naïve façade 123.",
    "Indian English: Meeting was preponed, please revert back with the updation.",
    "Emoji string: 🚀✨ Antigravity Gram AI 2026 🔥💯",
    "Special symbols: <> & ' \" \\ / @ # $ % ^ * ( ) _ + - = ~ ` [ ] { } | : ; , . ?",
    "Long text block: " + ("The quick brown fox jumps over the lazy dog. " * 30),
    "Edge case: leading and trailing whitespace   \n\n\t   ",
    "",  # Empty clipboard edge case
]


def run_clipboard_soak_test(iterations: int = 100) -> bool:
    """Run 100 consecutive clipboard snapshot/modify/restore cycles.

    Verifies after each operation that:
    1. Clipboard content matches the exact original text.
    2. restore_ok is True.
    3. Clipboard format integrity is preserved.
    """
    proc = psutil.Process(os.getpid())
    initial_rss = proc.memory_info().rss / (1024 * 1024)
    print("=" * 70)
    print(f"Gram M4 Soak Test — {iterations} Consecutive Operations")
    print(f"Initial Process Memory (RSS): {initial_rss:.2f} MB")
    print("=" * 70)

    latencies: list[float] = []
    success_count = 0
    failures: list[dict] = []

    for i in range(1, iterations + 1):
        original_text = TEST_PAYLOADS[(i - 1) % len(TEST_PAYLOADS)]
        replacement_text = f"Gram Replacement #{i} [OK]"

        # 1. Seed clipboard with original test payload
        winutil.set_clipboard_text(original_text, exclude_history=False)
        time.sleep(0.01)

        # 2. Measure snapshot -> intermediate modification -> restore cycle
        t0 = time.perf_counter()
        snapshot = winutil.ClipboardSnapshot.take()

        # Simulate internal operation: set intermediate replacement with history exclusion
        winutil.set_clipboard_text(replacement_text, exclude_history=True)

        # Restore original clipboard
        restore_ok, failed_formats = snapshot.restore()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies.append(elapsed_ms)

        # 3. Read back clipboard and verify byte-for-byte fidelity
        read_back = winutil.read_clipboard_text(retry_ms=50)

        # Verification
        content_matches = (read_back == original_text)
        is_success = restore_ok and content_matches and len(failed_formats) == 0

        if is_success:
            success_count += 1
            status_char = "."
        else:
            status_char = "F"
            failures.append({
                "iteration": i,
                "expected": original_text[:30],
                "actual": (read_back or "")[:30],
                "restore_ok": restore_ok,
                "failed_formats": failed_formats,
            })

        print(status_char, end="", flush=True)
        if i % 50 == 0:
            print(f"  [{i}/{iterations}]")

    print("\n")
    final_rss = proc.memory_info().rss / (1024 * 1024)
    memory_delta = final_rss - initial_rss

    # Summary Statistics
    mean_lat = statistics.mean(latencies)
    median_lat = statistics.median(latencies)
    p95_lat = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 20 else max(latencies)
    min_lat = min(latencies)
    max_lat = max(latencies)

    print("-" * 70)
    print("SOAK TEST RESULTS & PERFORMANCE METRICS")
    print("-" * 70)
    print(f"Total Iterations:        {iterations}")
    print(f"Successful Restorations: {success_count} / {iterations} ({success_count / iterations * 100:.1f}%)")
    print(f"Failed Restorations:     {len(failures)}")
    print(f"Min Latency:             {min_lat:.2f} ms")
    print(f"Mean Latency:            {mean_lat:.2f} ms")
    print(f"Median Latency:          {median_lat:.2f} ms")
    print(f"P95 Latency:             {p95_lat:.2f} ms")
    print(f"Max Latency:             {max_lat:.2f} ms")
    print(f"Memory (Start -> End):   {initial_rss:.2f} MB -> {final_rss:.2f} MB (Delta: {memory_delta:+.2f} MB)")
    print("-" * 70)

    if failures:
        print("\nFailures Detail:")
        for f in failures:
            print(f"  Iteration {f['iteration']}: restore_ok={f['restore_ok']}, expected={f['expected']!r}, got={f['actual']!r}")
        return False

    print("GATE RESULT: PASSED (100/100 Clipboard Restored Cleanly)\n")
    return True


def run_live_soak_test(iterations: int = 50) -> bool:
    """Run live injection operations against the active foreground application."""
    print("=" * 70)
    print("Gram Live Injection Soak Test")
    print("Please focus your target text editor (e.g., Notepad) now.")
    print("Starting in 3 seconds...")
    for sec in range(3, 0, -1):
        print(f"  {sec}...")
        time.sleep(1.0)

    target = capture.resolve_target()
    print(f"Target Acquired: {target.process_name} (HWND=0x{target.hwnd:X})")
    print(f"Executing {iterations} consecutive real injections...")
    print("=" * 70)

    success_count = 0
    latencies: list[float] = []

    for i in range(1, iterations + 1):
        original_sample = f"Original user clipboard state #{i}"
        winutil.set_clipboard_text(original_sample, exclude_history=False)
        time.sleep(0.01)

        rep_text = f"Gram live test #{i}\n"
        res = inject.inject_replacement(target, rep_text, settle_ms=100)
        latencies.append(res.elapsed_ms)

        read_back = winutil.read_clipboard_text(retry_ms=50)
        if res.pasted and res.restore_ok and read_back == original_sample:
            success_count += 1
            print(".", end="", flush=True)
        else:
            print("x", end="", flush=True)

        if i % 25 == 0:
            print(f" [{i}/{iterations}]")

    print("\n")
    print(f"Live Injections: {success_count}/{iterations} succeeded ({success_count/iterations*100:.1f}%)")
    return success_count == iterations


def main() -> int:
    parser = argparse.ArgumentParser(description="Gram M4 Soak Test")
    parser.add_argument("--iterations", type=int, default=100, help="Number of iterations (default: 100)")
    parser.add_argument("--live", action="store_true", help="Run live paste operations against foreground window")
    args = parser.parse_args()

    if args.live:
        ok = run_live_soak_test(args.iterations)
    else:
        ok = run_clipboard_soak_test(args.iterations)

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
