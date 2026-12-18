"""Drive the running container with real golden orders, to read its memory under load.

Run while `docker stats` watches the container (see use_case/deployment.md, answer 1):
    uv run python use_case/deploy/load_probe.py            # default http://localhost:7860
Sends four orders from use_case/evals/golden.jsonl (a short one, a typical one, the
longest, and a pasted-table update) through the checked endpoint, then one history
question. Each call makes a real model call, so this costs a few cents.
"""
import json
import sys
import time
from pathlib import Path

from gradio_client import Client

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:7860"
GOLDEN = Path(__file__).resolve().parents[1] / "evals" / "golden.jsonl"
PICK = (9, 0, 17, 21)   # REFER-only (short), "as early as Friday" (typical), longest, pasted-table update

rows = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
client = Client(URL)
for i in PICK:
    order = rows[i]["input"]
    start = time.time()
    client.predict(order["order_text"], order.get("received_date", ""), api_name="/draft_shipment_checked")
    print(f"golden {i:2}: {len(order['order_text']):6,} chars  {time.time() - start:5.1f} s")
start = time.time()
client.predict("Which customers ship frozen most often?", "", api_name="/answer_from_history")
print(f"history question: {time.time() - start:5.1f} s")
