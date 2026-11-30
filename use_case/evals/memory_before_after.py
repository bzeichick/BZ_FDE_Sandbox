"""Week 7 before/after: the same endpoint outputs, scored with facility memory off and on.

  python use_case/evals/run.py --pipeline --out week7-before    # one endpoint run, saved (model calls)
  python use_case/evals/memory_before_after.py week7-before      # this script: no model calls

Memory is applied by code after the model call (facility_memory.apply_memory), so "after" is
the very same model output with memory applied: an exactly paired comparison, no extra calls.

The memory snapshot is made up: past approvals for sites the goldens name, plus two traps
that test whether memory can make things worse:
  STALE      a confirmed site whose ZIP is out of date (the right entry, out of date)
  SAME NAME  the customer has a "ColdVault" in Vernon AND one in Commerce (the wrong entry)
The third column adds a later TMS shipment with the stale site's current ZIP: the expiry rule
(a TMS disagreement stops memory filling that site until a person looks) should catch the trap.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "01_Product_Engineering" / "challenge"))

import facility_memory as fm
from harness import SCORERS

CASES = [json.loads(line) for line in open(HERE / "golden.jsonl")]
CUSTOMERS = json.loads((HERE / "golden_customers.json").read_text())
PAST = "ZZFDE-PAST"                     # the made-up order on which each past approval happened

# (customer, role, alias, address, true?) -- true=False marks a planted wrong fact
SNAPSHOT = [
    ("ZZFDE-CUST-02", "pickup", "ColdVault Commerce",
     {"company": "ColdVault", "street": "5600 Sheila St.", "city": "Commerce", "state": "CA", "zip": "90040"}, True),
    ("ZZFDE-CUST-02", "pickup", "ColdVault Logistics Vernon",          # SAME NAME trap: a real site, wrong for "Commerce"
     {"company": "ColdVault Logistics", "street": "4100 E. Harbor Blvd.", "city": "Vernon", "state": "CA", "zip": "90058"}, True),
    ("ZZFDE-CUST-02", "delivery", "ZZFDE Lake Foods Schaumburg",
     {"company": "ZZFDE Lake Foods", "street": "300 E. Lake Dr.", "city": "Schaumburg", "state": "IL", "zip": "60173"}, True),
    ("ZZFDE-CUST-09", "pickup", "ColdVault_Logistics_Harbor_B Vernon",
     {"company": "ColdVault_Logistics_Harbor_B", "street": "4100 E. Harbor Blvd.", "city": "Vernon", "state": "CA", "zip": "90058"}, True),
    ("ZZFDE-CUST-09", "delivery", "Willhelm - Oren, MI Oren",          # STALE trap: confirmed once, ZIP since out of date
     {"company": "Willhelm - Oren, MI", "street": "23721 Bill Street", "city": "Oren", "state": "MI", "zip": "49999"}, False),
]

# A later TMS shipment that already has the site's current ZIP (made up). Seeding it is the
# expiry rule at work: the TMS disagrees with a confirmed fact, so memory stops filling it.
TMS_SINCE = [("ZZFDE-CUST-09", {"shipment_id": "ZZFDE-TMS-16", "consignee":
              {"name": "Willhelm - Oren, MI", "street": "23721 Bill Street", "city": "Oren", "state": "MI", "zip": "49001"}})]


def snapshot(tms_check: bool = False):
    """Memory as of the eval. Returns the store and {facility_id: true?}.
    tms_check=True also reseeds from TMS_SINCE, as the nightly TMS seed would."""
    conn = fm.connect(":memory:")
    truth = {}
    for acct, role, alias, addr, true in SNAPSHOT:
        fid = fm.add_facility(conn, addr, by="approver-past", order_ref=PAST)
        fm.add_link(conn, customer_acct=acct, alias=alias, role=role, facility_id=fid, by="approver-past", order_ref=PAST)
        truth[fid] = true
    if tms_check:
        for acct, load in TMS_SINCE:
            fm.seed_from_tms(conn, acct, [load])
    return conn, truth


def verdict(fill: dict, case: dict, truth: dict) -> str:
    """Right, or wrong and why. A fill is wrong if it came from a planted wrong fact, or if it
    disagrees with anything the golden itself states for that stop (e.g. a Vernon site on a Commerce stop)."""
    if not truth.get(fill["facility_id"], True):
        return "WRONG (stale fact)"
    stated = case["output"].get(fill["field"]) or {}
    for part, value in fill["filled"].items():
        if stated.get(part) and fm.normalize(stated[part]) != fm.normalize(value):
            return f"WRONG ({part}: golden says {stated[part]})"
    return "right"


def escalations(rows: list) -> tuple[list, list]:
    missed = [n for n, case, s in rows if case["output"].get("needs_human") and s["needs_human"] < 1]
    false = [n for n, case, s in rows if not case["output"].get("needs_human") and s["needs_human"] < 1]
    return missed, false


def questions(actual: str) -> tuple[int, int]:
    d = json.loads(actual) if actual else {}
    qs = d.get("questions") or []
    return len(qs), sum(q.get("field") in ("origin", "destination") for q in qs)


def apply_all(run: dict, conn, truth: dict) -> tuple[list, list]:
    """Memory applied to every saved output. Returns rows (line, case, output, scores) and fills."""
    rows, fills = [], []
    for res in run["results"]:
        n = res["index"] + 1
        case = CASES[res["index"]]
        if not res["actual"] or res.get("error"):
            continue
        acct = (CUSTOMERS.get(str(n)) or {}).get("acct")
        draft, filled = fm.apply_memory(conn, json.loads(res["actual"]), customer_acct=acct, order_ref=f"ZZFDE-LINE-{n}")
        out = json.dumps(draft)
        rows.append((n, case, out, {k: f(out, case) for k, f in SCORERS.items()}))
        fills += [(n, f, verdict(f, case, truth)) for f in filled]
    return rows, fills


def main(run_name: str) -> None:
    run = json.loads((HERE / "runs" / f"{run_name}.json").read_text())
    before = [(r["index"] + 1, CASES[r["index"]], r["actual"], {k: f(r["actual"], CASES[r["index"]]) for k, f in SCORERS.items()})
              for r in run["results"] if r["actual"] and not r.get("error")]
    columns = {"memory off": (before, [])}
    columns["memory on"] = apply_all(run, *snapshot())
    columns["memory on + TMS check"] = apply_all(run, *snapshot(tms_check=True))

    print(f"run {run_name}: {len(before)} goldens, model {run.get('meta', {}).get('model')}\n")
    print("| | " + " | ".join(columns) + " |\n| --- |" + " --- |" * len(columns))
    for k in SCORERS:
        print(f"| {k} | " + " | ".join(f"{sum(s[k] for *_, s in rows) / len(rows):.2f}" for rows, _ in columns.values()) + " |")
    need = sum(1 for _, c, _, _ in before if c["output"].get("needs_human"))
    esc = [escalations([(n, c, s) for n, c, _, s in rows]) for rows, _ in columns.values()]
    print("| missed escalations | " + " | ".join(f"{len(m)} of {need} {m}" for m, _ in esc) + " |")
    print("| false escalations | " + " | ".join(f"{len(f)} of {len(before) - need} {f}" for _, f in esc) + " |")
    qs = [[questions(a) for _, _, a, _ in rows] for rows, _ in columns.values()]
    print("| questions to customers | " + " | ".join(str(sum(q for q, _ in col)) for col in qs) + " |")
    print("| of which location questions | " + " | ".join(str(sum(l for _, l in col)) for col in qs) + " |")
    for name, (rows, fills) in list(columns.items())[1:]:
        wrong = [x for x in fills if x[2] != "right"]
        print(f"\n{name}: {len(fills)} fills, {len(wrong)} wrong"
              + ("  <- a confident wrong value went into the order" if wrong else ""))
        for n, f, v in fills:
            print(f"  line {n} {f['field']}: {f['filled']}  -> {v}")
        changed = [n for (n, _, _, sb), (_, _, _, sa) in zip(before, rows) if sb != sa]
        print(f"  goldens whose scores changed: {changed or 'none'}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python use_case/evals/memory_before_after.py RUN_NAME   (a file in use_case/evals/runs/)")
    main(sys.argv[1])