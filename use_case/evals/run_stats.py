"""python use_case/evals/run_stats.py runs/NAME.json ...: latency and parse-failure fallbacks for saved runs (TC8)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FALLBACK = "Couldn't read this order reliably"     # solve()'s give-up reply (schema.py)

for arg in sys.argv[1:] or ["baseline.json"]:
    run = json.loads((HERE / arg).read_text())
    secs = sorted(r["seconds"] for r in run["results"])
    p95 = secs[min(len(secs) - 1, round(0.95 * (len(secs) - 1)))]
    fallbacks = [r["index"] + 1 for r in run["results"] if FALLBACK in (r["actual"] or "")]
    print(f"{arg}: model={run['meta'].get('model')}  n={run['n']}  means="
          + ", ".join(f"{k} {v:.3f}" for k, v in run["means"].items())
          + f"\n  latency: median {secs[len(secs) // 2]:.1f}s  p95 {p95:.1f}s  max {secs[-1]:.1f}s"
          + f"\n  parse-failure fallbacks: {len(fallbacks)} of {run['n']}  (golden lines {fallbacks})")