"""Week 7 before/after: the same endpoint outputs, scored with facility memory off and on.

  python use_case/evals/run.py --pipeline --out week7-before    # one endpoint run, saved (model calls)
  python use_case/evals/memory_before_after.py week7-before      # this script: no model calls

Memory is applied by code after the model call (facility_memory.apply_memory), so every column
is the very same model output: an exactly paired comparison, no extra calls.

After review, memory is no longer a made-up snapshot. It is built by REPLAYING the goldens in
the order they were received: each order is drafted with whatever memory holds at that moment,
then "approved", and the approval confirms the stops that order states in full, for that
order's customer. The customer comes from the order's envelope (golden_envelopes.json) through
customer_for_sender(): broker-sent emails and unknown senders get no customer, so no lookup. When
a person approves a broker-sent order they confirm its customer (approver_named), and only then
are its stated sites saved for that customer: a person supplies the key, never the email text. A fill is checked against every golden that states the same building, so a
value that contradicts another order is caught even if this order doesn't state it.

Two extra columns plant a stale fact openly on top (a confirmed ZIP since out of date), then add
the TMS check that should catch it.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "01_Product_Engineering" / "challenge"))

import facility_memory as fm
from harness import SCORERS

CASES = [json.loads(line) for line in open(HERE / "golden.jsonl")]
ENV = json.loads((HERE / "golden_envelopes.json").read_text())
APPROVER = "approver-replay"
PARTS = ("company", "street", "city", "state", "zip")

# Planted openly: a site confirmed in the past whose ZIP is now out of date (line 16's consignee).
STALE = ("ZZFDE-CUST-09", "delivery",
         {"company": "Willhelm - Oren, MI", "street": "23721 Bill Street", "city": "Oren", "state": "MI", "zip": "49999"})
# A later TMS shipment that already has that site's current ZIP (made up): the expiry rule should catch the trap.
TMS_SINCE = ("ZZFDE-CUST-09", {"shipment_id": "ZZFDE-TMS-16", "consignee":
             {"name": "Willhelm - Oren, MI", "street": "23721 Bill Street", "city": "Oren", "state": "MI", "zip": "49001"}})


def customer(n: int) -> str | None:
    e = ENV["envelopes"][str(n)]
    return fm.customer_for_sender(e["sender"], verified=e["verified"], accounts=ENV["accounts"],
                                  internal_domain=ENV["internal_domain"])


def stated(stop: dict | None) -> bool:
    return bool(stop and stop.get("company") and stop.get("street") and stop.get("city"))


def approve(conn, acct: str, case: dict, order_ref: str) -> None:
    """What the approver confirms on this order: every stop the golden (the approved record) states in full."""
    for field, role in fm.ROLE_OF.items():
        stop = case["output"].get(field)
        if not stated(stop):
            continue
        addr = {p: stop.get(p) for p in PARTS}
        live = fm._find_facility(conn, addr)
        if live is None:
            facility_id = fm.add_facility(conn, addr, by=APPROVER, order_ref=order_ref)
        else:
            facility_id = live["facility_id"]
            fix = {p: addr[p] for p in ("state", "zip") if addr.get(p) and addr[p] != live[p]}
            if fix:
                fm.correct_address(conn, facility_id, fix, by=APPROVER, order_ref=order_ref)
            elif live["status"] != "confirmed":
                fm.confirm_facility(conn, live["id"], by=APPROVER, order_ref=order_ref)
        alias = fm.normalize(f"{stop['company']} {stop['city']}")
        link = conn.execute("SELECT * FROM customer_links WHERE customer_acct = ? AND alias = ? AND role = ?"
                            " AND superseded_at IS NULL", (acct, alias, role)).fetchone()
        if link is None:
            fm.add_link(conn, customer_acct=acct, alias=alias, role=role, facility_id=facility_id,
                        by=APPROVER, order_ref=order_ref)
        elif link["facility_id"] != facility_id:
            fm.move_link(conn, customer_acct=acct, alias=alias, role=role, new_facility_id=facility_id,
                         by=APPROVER, order_ref=order_ref)


def truth_index() -> dict:
    """Every value any golden states for a building: {building key: {part: {value: [lines]}}}."""
    index = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for n, case in enumerate(CASES, 1):
        for field in fm.ROLE_OF:
            stop = case["output"].get(field)
            if stated(stop):
                for p in PARTS:
                    if stop.get(p):
                        index[fm._key(stop)][p][fm.normalize(stop[p])].append(n)
    return index


TRUTH = truth_index()


def verdict(stop: dict, fill: dict, planted: set) -> str:
    """Right, or wrong and why: from the planted stale fact, or contradicting a golden that states this building."""
    if fill["facility_id"] in planted:
        return "WRONG (planted stale fact)"
    known = TRUTH.get(fm._key(stop), {})
    for part, value in fill["filled"].items():
        seen = known.get(part)
        if seen and fm.normalize(value) not in seen:
            other = next(iter(seen.items()))
            return f"WRONG ({part} {value!r}; line {other[1][0]} says {other[0]!r})"
    return "right"


def replay(run: dict, stale: bool = False, tms_check: bool = False):
    """Memory built by replaying the goldens in received order. Returns rows, fills and skipped lines."""
    conn, planted = fm.connect(":memory:"), set()
    if stale:
        acct, role, addr = STALE
        fid = fm.add_facility(conn, addr, by="approver-past", order_ref="ZZFDE-PAST")
        fm.add_link(conn, customer_acct=acct, alias=f"{addr['company']} {addr['city']}", role=role,
                    facility_id=fid, by="approver-past", order_ref="ZZFDE-PAST")
        planted.add(fid)
    if tms_check:
        fm.seed_from_tms(conn, TMS_SINCE[0], [TMS_SINCE[1]])
    outputs = {r["index"] + 1: r["actual"] for r in run["results"] if r["actual"] and not r.get("error")}
    order = sorted(outputs, key=lambda n: (CASES[n - 1]["input"]["received_date"], n))
    rows, fills, skipped = {}, [], []
    for n in order:
        case, acct = CASES[n - 1], customer(n)
        if acct is None:
            skipped.append(n)                       # broker-sent or unknown: no lookup, whatever the text says
            out = outputs[n]
            named = ENV.get("approver_named", {}).get(str(n))
            if named:                               # the approver confirmed the customer: save this order's sites
                approve(conn, named, case, f"ZZFDE-LINE-{n}")
        else:
            draft, filled = fm.apply_memory(conn, json.loads(outputs[n]), customer_acct=acct, order_ref=f"ZZFDE-LINE-{n}")
            out = json.dumps(draft)
            fills += [(n, f, verdict(draft[f["field"]], f, planted)) for f in filled]
            approve(conn, acct, case, f"ZZFDE-LINE-{n}")
        rows[n] = (n, case, out, {k: f(out, case) for k, f in SCORERS.items()})
    return [rows[n] for n in sorted(rows)], fills, sorted(skipped)


def escalations(rows: list) -> tuple[list, list]:
    missed = [n for n, case, _, s in rows if case["output"].get("needs_human") and s["needs_human"] < 1]
    false = [n for n, case, _, s in rows if not case["output"].get("needs_human") and s["needs_human"] < 1]
    return missed, false


def questions(actual: str) -> tuple[int, int]:
    d = json.loads(actual) if actual else {}
    qs = d.get("questions") or []
    return len(qs), sum(q.get("field") in ("origin", "destination") for q in qs)


def main(run_name: str) -> None:
    run = json.loads((HERE / "runs" / f"{run_name}.json").read_text())
    before = sorted([(r["index"] + 1, CASES[r["index"]], r["actual"], {k: f(r["actual"], CASES[r["index"]]) for k, f in SCORERS.items()})
                     for r in run["results"] if r["actual"] and not r.get("error")])
    columns = {"memory off": (before, [], [])}
    columns["replay"] = replay(run)
    columns["replay + stale fact"] = replay(run, stale=True)
    columns["replay + stale fact + TMS check"] = replay(run, stale=True, tms_check=True)

    print(f"run {run_name}: {len(before)} goldens, model {run.get('meta', {}).get('model')}")
    print(f"no verified customer, so no memory lookup: lines {columns['replay'][2]}\n")
    print("| | " + " | ".join(columns) + " |\n| --- |" + " --- |" * len(columns))
    for k in SCORERS:
        print(f"| {k} | " + " | ".join(f"{sum(s[k] for *_, s in rows) / len(rows):.2f}" for rows, _, _ in columns.values()) + " |")
    need = sum(1 for _, c, _, _ in before if c["output"].get("needs_human"))
    esc = [escalations(rows) for rows, _, _ in columns.values()]
    print("| missed escalations | " + " | ".join(f"{len(m)} of {need} {m}" for m, _ in esc) + " |")
    print("| false escalations | " + " | ".join(f"{len(f)} of {len(before) - need} {f}" for _, f in esc) + " |")
    qs = [[questions(a) for _, _, a, _ in rows] for rows, _, _ in columns.values()]
    print("| questions to customers | " + " | ".join(str(sum(q for q, _ in col)) for col in qs) + " |")
    print("| of which location questions | " + " | ".join(str(sum(l for _, l in col)) for col in qs) + " |")
    print("| wrong fills | — | " + " | ".join(f"{sum(v != 'right' for *_, v in fl)} of {len(fl)}"
                                            for _, fl, _ in list(columns.values())[1:]) + " |")
    for name, (rows, fills, _) in list(columns.items())[1:]:
        print(f"\n{name}: {len(fills)} fills")
        for n, f, v in fills:
            print(f"  line {n} {f['field']}: {f['filled']}  -> {v}")
        changed = [n for (n, _, _, sb), (_, _, _, sa) in zip(before, rows) if sb != sa]
        print(f"  goldens whose scores changed: {changed or 'none'}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python use_case/evals/memory_before_after.py RUN_NAME   (a file in use_case/evals/runs/)")
    main(sys.argv[1])
