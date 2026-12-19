"""How many orders can the app handle at once before it slows down? (Session 19, Task 4)

Run while the container is up:
    uv run python use_case/deploy/load_test.py            # default http://localhost:7860
Sends the same typical order 1, 2, 4, then 8 at a time: 32 real model calls in all.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

from gradio_client import Client

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:7860"
GOLDEN = Path(__file__).resolve().parents[1] / "evals" / "golden.jsonl"
order = json.loads(GOLDEN.read_text().splitlines()[0])["input"]
client = Client(URL, verbose=False)


def send(_):
    """One order, timed from the caller's side, so waiting in the queue counts."""
    start = time.time()
    try:
        client.predict(order["order_text"], order.get("received_date", ""), api_name="/draft_shipment_checked")
        return time.time() - start, True
    except Exception as error:
        print("  failed:", str(error)[:120])
        return time.time() - start, False


if not send(0)[1]:
    sys.exit("The first order failed, so nothing else was sent. The reason is in the terminal running the app.")
print("| At once | Orders sent | Orders/min | Median s | Slowest s | Failed |")
print("| --- | --- | --- | --- | --- | --- |")
for level in (1, 2, 4, 8):
    count = max(4, level * 2)
    start = time.time()
    with ThreadPoolExecutor(max_workers=level) as pool:
        results = list(pool.map(send, range(count)))
    total = time.time() - start
    seconds = [s for s, ok in results if ok] or [0.0]
    failed = sum(not ok for _, ok in results)
    print(f"| {level} | {count} | {(count - failed) / total * 60:.1f} | {median(seconds):.1f} "
          f"| {max(seconds):.1f} | {failed} |", flush=True)