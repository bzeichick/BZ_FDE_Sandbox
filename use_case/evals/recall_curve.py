"""Week 7 (recommended): recall quality at 10, 100 and 1,000 sites for one customer.

  python use_case/evals/recall_curve.py          # no model calls, about 10 seconds

Every lookup is limited to one customer, so the size that matters is sites per customer.
This puts N made-up sites on one customer (the worst case) and asks the same kinds of
questions at every size, with the right answer known for each:

  exact      the site's name + city                          -> that site
  address    its street, spelled differently, + city          -> that site
  joined     its name with words run together ("PolarFoods")  -> that site (exact matching will miss)
  name only  its name, no city                                -> that site if the name is unique, else ambiguous
  not on file  a name + city that isn't stored                -> miss

The number that matters is WRONG HITS: a confident, wrong building. Misses and ambiguous
results are safe (the customer gets asked); they show what exact matching costs in questions.
"""
import random
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "01_Product_Engineering" / "challenge"))

import facility_memory as fm

ACCT = "ZZFDE-CUST-CURVE"
PREFIXES = ["Polar", "Arctic", "Harbor", "Valley", "Summit", "Pacific", "Frost", "Glacier", "Prime", "Golden",
            "Coastal", "Sierra", "Delta", "Redwood", "Bay", "Mesa", "Cascade", "Sunrise", "Pioneer", "Northgate"]
# Some suffixes extend others ("Foods" / "Foods Express"): that is where name matching gets hard
SUFFIXES = ["Foods", "Foods Express", "Cold", "Cold Storage", "Logistics", "Logistics Center",
            "Warehouse", "Distribution", "Foodservice", "Freezer"]
CITIES = ["Vernon", "Commerce", "Fresno", "Ontario", "Modesto", "Stockton", "Sacramento", "Oakland", "Fontana",
          "Riverside", "Salinas", "Visalia", "Bakersfield", "Tracy", "Reno", "Phoenix", "Tolleson", "Dallas",
          "Mesquite", "Garland", "Houston", "Denver", "Seattle", "Portland", "Chicago", "Schaumburg", "Atlanta",
          "Miami", "Jacksonville", "Newark"]
STREETS = ["Harbor", "Industrial", "Commerce", "Airport", "Market", "Valley", "Railroad", "Produce", "Distribution", "Union"]
KINDS = [("Blvd.", "Boulevard"), ("St.", "Street"), ("Ave.", "Avenue"), ("Dr.", "Drive"), ("Way", "Way")]
QUERIES = {"exact": 40, "address": 30, "joined": 30, "name only": 30, "not on file": 70}


def make_sites(n: int, rng: random.Random) -> list[dict]:
    combos = [(f"{p} {s}", c) for p in PREFIXES for s in SUFFIXES for c in CITIES]
    rng.shuffle(combos)
    sites = []
    for name, city in combos[:n]:
        kind = rng.choice(KINDS)
        sites.append({"company": name, "city": city, "state": "CA", "zip": f"9{rng.randint(1000, 9999)}",
                      "number": rng.randint(100, 9999), "street_word": rng.choice(STREETS), "kind": kind})
    for s in sites:
        s["street"] = f"{s['number']} E. {s['street_word']} {s['kind'][0]}"
    return sites


def build(sites: list[dict]):
    conn = fm.connect(":memory:")
    ids = []
    for s in sites:
        addr = {k: s[k] for k in ("company", "street", "city", "state", "zip")}
        fid = fm.add_facility(conn, addr, by="approver-curve", order_ref="ZZFDE-CURVE")
        fm.add_link(conn, customer_acct=ACCT, alias=f"{s['company']} {s['city']}", role="pickup",
                    facility_id=fid, by="approver-curve", order_ref="ZZFDE-CURVE")
        ids.append(fid)
    return conn, ids


def queries(sites: list[dict], ids: list[int], rng: random.Random) -> list[tuple]:
    """(kind, lookup kwargs, expected) where expected is a facility id, 'ambiguous' or 'miss'."""
    stored = {(s["company"], s["city"]) for s in sites}
    name_count = Counter(s["company"] for s in sites)
    out = []
    for kind, count in QUERIES.items():
        for _ in range(count):
            i = rng.randrange(len(sites))
            s, fid = sites[i], ids[i]
            if kind == "exact":
                out.append((kind, {"company": s["company"], "city": s["city"]}, fid))
            elif kind == "address":
                street = f"{s['number']} East {s['street_word']} {s['kind'][1]}"
                out.append((kind, {"street": street, "city": s["city"]}, fid))
            elif kind == "joined":
                out.append((kind, {"company": s["company"].replace(" ", "", 1), "city": s["city"]}, fid))
            elif kind == "name only":
                out.append((kind, {"company": s["company"]}, fid if name_count[s["company"]] == 1 else "ambiguous"))
            else:
                while True:
                    name, city = f"{rng.choice(PREFIXES)} {rng.choice(SUFFIXES)}", rng.choice(CITIES)
                    if (name, city) not in stored:
                        break
                out.append((kind, {"company": name, "city": city}, "miss"))
    return out


def outcome(result: dict, expected) -> str:
    got = result["result"]
    fid = result["facility"]["facility_id"] if result["facility"] else None
    if got == "hit":
        return "right hit" if fid == expected else "WRONG HIT"
    if got == "suggestion":
        return "suggests (asks)"     # a partial name: safe, the customer is asked with a suggestion
    if got == "ambiguous":
        return "right" if expected == "ambiguous" else "ambiguous (asks)"
    return "right" if expected == "miss" else "miss (asks)"


def run(n: int, seed: int = 7) -> tuple[Counter, Counter, float]:
    rng = random.Random(seed)
    sites = make_sites(n, rng)
    conn, ids = build(sites)
    qs = queries(sites, ids, rng)
    totals, wrong_by_kind = Counter(), Counter()
    start = time.perf_counter()
    for kind, ask, expected in qs:
        if "street" in ask:
            r = fm.recall_by_address(conn, customer_acct=ACCT, role="pickup", **ask)
        else:
            r = fm.recall(conn, customer_acct=ACCT, role="pickup", **ask)
        o = outcome(r, expected)
        totals[o] += 1
        if o == "WRONG HIT":
            wrong_by_kind[kind] += 1
    ms = (time.perf_counter() - start) * 1000 / len(qs)
    return totals, wrong_by_kind, ms


SEEDS = range(1, 11)    # 10 different made-up stores per size, so one lucky draw can't decide the curve


def main() -> None:
    cols = ["right hit", "right", "WRONG HIT", "suggests (asks)", "ambiguous (asks)", "miss (asks)"]
    per = sum(QUERIES.values())
    print(f"{per} queries x {len(SEEDS)} stores = {per * len(SEEDS)} lookups per size: "
          + ", ".join(f"{k} {v}" for k, v in QUERIES.items()))
    print("('right' = a correct miss or ambiguous: not on file, or a name used in several cities)\n")
    print("| sites | " + " | ".join(cols) + " | wrong hits by query | ms per lookup |")
    print("| --- |" + " --- |" * (len(cols) + 2))
    for n in (10, 100, 1000):
        totals, wrong, ms_all = Counter(), Counter(), []
        for seed in SEEDS:
            t, w, ms = run(n, seed)
            totals, wrong = totals + t, wrong + w
            ms_all.append(ms)
        rate = 100 * totals["WRONG HIT"] / (per * len(SEEDS))
        print(f"| {n} | " + " | ".join(str(totals[c]) for c in cols[:2])
              + f" | **{totals['WRONG HIT']}** ({rate:.1f}%) | "
              + " | ".join(str(totals[c]) for c in cols[3:])
              + f" | {dict(wrong) or '-'} | {sum(ms_all) / len(ms_all):.2f} |")


if __name__ == "__main__":
    main()