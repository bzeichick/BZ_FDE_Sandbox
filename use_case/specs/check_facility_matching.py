"""Checker for use_case/specs/facility_matching.md. Exit 0 = every acceptance criterion holds.

  python use_case/specs/check_facility_matching.py
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "use_case" / "evals"))
sys.path.insert(1, str(ROOT / "01_Product_Engineering" / "challenge"))

import memory_tests
import recall_curve

MIN_RIGHT_HITS = {10: 940, 100: 830, 1000: 670}     # criterion 3: values, not just "no wrong hits"
MAX_MS_AT_1000 = 10.0                               # criterion 4


def check() -> list[str]:
    failures = []
    print("criterion 1: memory tests")
    if not memory_tests.run_all():
        failures.append("1: a memory test failed")
    for n, min_right in MIN_RIGHT_HITS.items():
        totals, ms_all = Counter(), []
        for seed in recall_curve.SEEDS:
            t, _, ms = recall_curve.run(n, seed)
            totals += t
            ms_all.append(ms)
        ms = sum(ms_all) / len(ms_all)
        print(f"{n:>5} sites: {totals['WRONG HIT']} wrong hits, {totals['right hit']} right hits, {ms:.2f} ms per lookup")
        if totals["WRONG HIT"]:
            failures.append(f"2: {totals['WRONG HIT']} wrong hits at {n} sites (must be 0)")
        if totals["right hit"] < min_right:
            failures.append(f"3: {totals['right hit']} right hits at {n} sites (need at least {min_right})")
        if n == 1000 and ms > MAX_MS_AT_1000:
            failures.append(f"4: {ms:.2f} ms per lookup at 1,000 sites (limit {MAX_MS_AT_1000})")
    return failures


if __name__ == "__main__":
    failures = check()
    print("PASS: every acceptance criterion holds" if not failures else "FAIL:\n  " + "\n  ".join(failures))
    sys.exit(1 if failures else 0)