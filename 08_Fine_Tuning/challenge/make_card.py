"""TC8 step 5: the adapter card, written from the training record and the eval runs (nothing typed by hand).

  uv run python 08_Fine_Tuning/challenge/make_card.py --adapter weighted-r8 \
      --baseline-run week8-prompted-lfm25-350m-q8 --candidate-run week8-ft-weighted-r8

Saves the card beside the weights (use_case/data/tc8_adapters/<adapter>/card.json, local) and a copy that is
committed (08_Fine_Tuning/challenge/adapter_card.json). Exits non-zero if card.gaps() is not empty.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

from huggingface_hub import hf_hub_download, model_info

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from helpers.adapter import AdapterCard  # noqa: E402

HEADLINE = "needs_human"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--adapter", required=True, help="folder name under use_case/data/tc8_adapters/")
    p.add_argument("--baseline-run", required=True, help="runs/<name>.json of the same base without the adapter")
    p.add_argument("--candidate-run", required=True, help="runs/<name>.json of the adapter")
    p.add_argument("--notes", default="", help="what a reviewer should know (findings, limits)")
    a = p.parse_args()

    folder = ROOT / "use_case" / "data" / "tc8_adapters" / a.adapter
    run = json.loads((folder / "run.json").read_text())
    runs = ROOT / "use_case" / "evals" / "runs"
    base_run = json.loads((runs / f"{a.baseline_run}.json").read_text())
    cand_run = json.loads((runs / f"{a.candidate_run}.json").read_text())

    info = model_info(run["base_model"])
    card = AdapterCard(
        name=f"lfm25-350m-intake-{a.adapter}",
        base_model=run["base_model"],
        base_licence=(str(getattr(info.card_data, "license_name", "") or "")
                      if getattr(info.card_data, "license", "") == "other"
                      else str(getattr(info.card_data, "license", "") or "")),   # from the model's Hugging Face card
        base_revision=info.sha or "",
        rank=run["rank"], alpha=run["alpha"], target_modules=run["target_modules"],
        trained_at=date.today().isoformat(),
        notes=a.notes,
    )
    card.record_base(hf_hub_download(run["base_model"], "config.json"))
    # A relative path (run from the repo root), so the committed card doesn't carry your home folder.
    card.record_data(run["data"], rows=run["data_rows"], notes=(
        "Distilled: real shipment-thread emails from the broker's mailbox (golden threads excluded), redacted with "
        "the goldens' map (partial for other customers), answered by Claude Opus 5.5 through the app's solve(). "
        f"Trained on completions only, {run['steps']} steps, lr {run['lr']}, batch {run['batch']}; "
        f"loss {run['loss_first'][0]} -> {run['loss_last'][-1]}; {run['seconds'] // 60} min on CPU (M1 Pro). "
        "Data and weights stay local; only this card is committed."))
    card.record_eval(baseline=base_run["means"][HEADLINE], candidate=cand_run["means"][HEADLINE],
                     harness=f"use_case/evals (24 goldens, headline {HEADLINE}); "
                             f"baseline run {a.baseline_run}, candidate run {a.candidate_run}")

    gaps = card.gaps()
    card.save(folder / "card.json")
    card.save(ROOT / "08_Fine_Tuning" / "challenge" / "adapter_card.json")
    print(card)
    print("gaps:", gaps or "none")
    sys.exit(1 if gaps else 0)


if __name__ == "__main__":
    main()