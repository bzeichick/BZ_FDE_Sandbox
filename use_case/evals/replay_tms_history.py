"""Week 7 review (Ovo, action item 4): replay facility memory over the broker's REAL TMS history.
Prints counts only. Nothing from the history is written anywhere, and the files stay outside this repo.

  python use_case/evals/replay_tms_history.py ~/ColdLade        # reads ColdLade's saved TMS exports

Every shipment, oldest first. Before each one, ask memory for each of its two stops: is this
customer's site (same name) already on file, and with which ZIP?

  hit      on file with the same ZIP: memory would have filled it right
  stale    on file with a DIFFERENT ZIP: memory would have filled a wrong value
  miss     not on file yet

The customer is the shipment's TMS owner account: a verified key, never read from email text.
What stands in for "a person confirmed it" decides what counts as on file:

  loose    any earlier TMS shipment (the desk typed it once). An upper bound: an ops typo counts too.
  strict   the same name AND ZIP on 2 or more earlier shipments. Closer to "checked", fewer hits.

The live value is the latest one that qualifies (supersede-on-write). Limits: the exports carry
name and ZIP, not street, and say nothing about whether the order email left the stop incomplete,
so a hit means "memory had it", not "a question was saved".
"""
import csv
import glob
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


def norm(text) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text or "").lower()))


def mdy(text):
    m = re.match(r"(\d\d)/(\d\d)/(\d{4})", text or "")
    return f"{m[3]}-{m[1]}-{m[2]}" if m else None


def load(root: Path) -> list[dict]:
    """Shipments from ColdLade's saved exports, one per TMS shipment ID (first source wins)."""
    ships = {}

    def add(sid, owner, date, on, oz, dn, dz):
        sid = str(sid or "").split()[0] if sid else ""
        if sid and owner and date and sid not in ships:
            ships[sid] = {"owner": owner, "date": date,
                          "stops": {"pickup": (norm(on), str(oz or "")[:5]), "delivery": (norm(dn), str(dz or "")[:5])}}

    for export in sorted(glob.glob(str(root / "coldlade-eval" / "config" / "*shipments*.json"))):
        for s in json.loads(Path(export).read_text()).get("shipments", []):
            add(s["shipment_id"], s["owner"], s.get("create_date"), s["origin_name"], s["origin_zip"], s["dest_name"], s["dest_zip"])
    for f in sorted(glob.glob(str(root / "coldlade-eval" / "data" / "coldlade_lookup_*.csv"))):
        for r in csv.DictReader(open(f)):
            add(r["Primary Reference"], r["Owner"], mdy(r["Create Date"]), r["Origin Name"], r["Origin Zip"], r["Dest Name"], r["Dest Zip"])
    for f in sorted(glob.glob(str(root / "planning-report" / "data" / "planning_manual_*.csv"))
                    + glob.glob(str(root / "planning-report" / "archive" / "*.csv"))):
        for r in csv.DictReader(open(f)):
            add(r.get("Shipment ID"), r.get("Owner"), mdy(r.get("Target Ship (Range)")),
                r.get("Origin Name"), r.get("Origin Zip"), r.get("Dest Name"), r.get("Dest Zip"))
    return sorted(ships.values(), key=lambda s: s["date"])


def replay(ships: list[dict], need: int) -> Counter:
    """need = how many earlier shipments must show the same name AND ZIP before it counts as on file."""
    seen = defaultdict(Counter)            # (owner, role, name) -> Counter of ZIPs seen so far
    live = {}                               # (owner, role, name) -> the ZIP memory would fill now
    out = Counter()
    for s in ships:
        for role, (name, zip_) in s["stops"].items():
            if not name or not zip_:
                out["no name or ZIP"] += 1
                continue
            key = (s["owner"], role, name)
            on_file = live.get(key)
            out["hit" if on_file == zip_ else "stale" if on_file else "miss"] += 1
            seen[key][zip_] += 1
            if seen[key][zip_] >= need:
                live[key] = zip_            # supersede: the latest value that qualifies is the live one
    return out


def main(root: str) -> None:
    ships = load(Path(root).expanduser())
    owners = {s["owner"] for s in ships}
    print(f"{len(ships)} TMS shipments, {len(owners)} customers, created {ships[0]['date']} to {ships[-1]['date']}")
    print("(counts only; customer and site names are not printed)\n")
    print("| stand-in for 'a person confirmed it' | stops | hit (filled right) | stale (filled wrong) | miss |")
    print("| --- | --- | --- | --- | --- |")
    for label, need in (("loose: any earlier TMS shipment", 1), ("strict: same name + ZIP on 2+ earlier shipments", 2)):
        c = replay(ships, need)
        n = c["hit"] + c["stale"] + c["miss"]
        print(f"| {label} | {n} | {c['hit']} ({100 * c['hit'] / n:.0f}%) | {c['stale']} ({100 * c['stale'] / n:.1f}%) | "
              f"{c['miss']} ({100 * c['miss'] / n:.0f}%) |")
    print(f"\nstops skipped for a missing name or ZIP: {replay(ships, 1)['no name or ZIP']}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python use_case/evals/replay_tms_history.py ~/ColdLade")
    main(sys.argv[1])
