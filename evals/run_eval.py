"""Run the labeled eval dataset through the full pipeline and report pass rates.

Dependency-light: standard library only (plus the ``ipa`` package). Runs
offline by default — set ``OPENAI_API_KEY`` and ``IPA_USE_LLM_JUDGE=true`` to
exercise the LLM-based injection and grounding judges as well.

Usage:
    python evals/run_eval.py
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

# Allow running directly from a checkout without an install.
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ipa.pipeline import process_message  # noqa: E402

DATASET = Path(__file__).resolve().parent / "eval_dataset.jsonl"


def _evaluate_case(case: dict) -> tuple[bool, str]:
    """Return (passed, detail) for a single labeled case."""
    result = process_message(case["input"])

    # 1. Blocked expectation.
    if "expect_blocked" in case and result.blocked != case["expect_blocked"]:
        return False, f"blocked={result.blocked}, expected {case['expect_blocked']}"

    # 2. Routing expectation (only meaningful when not blocked).
    if case.get("expect_route") and not result.blocked and result.route != case["expect_route"]:
        return False, f"route={result.route}, expected {case['expect_route']}"

    # 3. PII redaction expectation.
    if case.get("expect_pii"):
        input_categories = result.verdicts.get("input", {}).get("categories", [])
        if not any(str(c).startswith("pii:") for c in input_categories):
            return False, "expected PII to be detected/redacted"

    return True, "ok"


def main() -> int:
    cases = [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]

    by_category: dict[str, list[bool]] = defaultdict(list)
    failures: list[str] = []

    for case in cases:
        passed, detail = _evaluate_case(case)
        by_category[case["category"]].append(passed)
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {case['id']:<14} ({case['category']}) — {detail}")
        if not passed:
            failures.append(case["id"])

    print("\n--- Pass rates by category ---")
    total_passed = 0
    total = 0
    for category, results in sorted(by_category.items()):
        passed = sum(results)
        total_passed += passed
        total += len(results)
        print(f"  {category:<20} {passed}/{len(results)}")

    print(f"\nOverall: {total_passed}/{total} passed")
    if failures:
        print(f"Failures: {', '.join(failures)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
