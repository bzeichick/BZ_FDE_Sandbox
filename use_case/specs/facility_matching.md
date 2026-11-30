# Spec: facility name matching (Week 7)

A real piece of the Week 7 work, written as a Session 14 spec: a goal, acceptance
criteria a machine checks, and constraints. The checker is
`use_case/specs/check_facility_matching.py`; it exits 0 only when every criterion holds.

# Goal

A lookup by site name fills an order only when the name is the customer's own confirmed
name for that site. A name that is only part of a longer name on file never fills.

# Acceptance criteria

Run: `python use_case/specs/check_facility_matching.py`

1. Every memory test passes (`use_case/evals/memory_tests.py`, including `test_partial_name`).
2. Recall curve (`use_case/evals/recall_curve.py`, 10 made-up stores x 200 lookups per size):
   **0 wrong hits** at 10, 100 and 1,000 sites.
3. Right hits of at least **940 / 830 / 670** (of 2,000) at 10 / 100 / 1,000 sites.
   Without this, a memory that never fills anything would pass criterion 2.
4. Mean lookup under **10 ms** at 1,000 sites.

# Constraints

- Standard library and SQLite only; no model calls.
- `customer_acct` stays a required argument on every lookup.
- Only a confirmed hit fills. Candidates, suggestions, conflicts, ambiguous results and misses never do.
- The schema in `facility_memory.py` does not change.