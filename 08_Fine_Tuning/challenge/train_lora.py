"""TC8 step 2: LoRA fine-tune of LFM2.5-350M on the CPU (Session 15's no-GPU path). One rank per run.

  uv run python 08_Fine_Tuning/challenge/train_lora.py --data use_case/data/tc8_train/weighted.jsonl --rank 8 --check
  uv run python 08_Fine_Tuning/challenge/train_lora.py --data use_case/data/tc8_train/weighted.jsonl --rank 8 --steps 2
  uv run python 08_Fine_Tuning/challenge/train_lora.py --data use_case/data/tc8_train/weighted.jsonl --rank 8

--check prints what the loss will be scored on and stops (no training). --steps 2 is a timing test.
Adapters go to use_case/data/tc8_adapters/<name>/ (gitignored): trained on real email, so the weights stay local.
"""
import argparse
import hashlib
import json
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, DataCollatorForSeq2Seq, Trainer, TrainingArguments

ROOT = Path(__file__).resolve().parents[2]
BASE = "LiquidAI/LFM2.5-350M"
TARGET_MODULES = ["q_proj", "v_proj"]           # Session 15's choice for this model
OUT = ROOT / "use_case" / "data" / "tc8_adapters"


def to_training_example(messages, tokenizer):
    """Session 15's helper, extended to system + user + assistant. Everything before the answer is
    masked with -100, so the loss is scored on the JSON answer only (the prompt is never learned)."""
    prompt = tokenizer.apply_chat_template(messages[:-1], add_generation_prompt=True, tokenize=False)
    prompt_ids = tokenizer(prompt, add_special_tokens=False).input_ids
    full_ids = tokenizer(prompt + messages[-1]["content"] + tokenizer.eos_token,
                         add_special_tokens=False).input_ids
    return {"input_ids": full_ids, "labels": [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True, help="a chat-format .jsonl from build_train_set.py split")
    p.add_argument("--rank", type=int, required=True, help="LoRA rank r")
    p.add_argument("--alpha", type=int, help="LoRA alpha (default: 2 x rank, as in Session 15)")
    p.add_argument("--steps", type=int, default=40, help="optimizer steps (40 x 4 examples = about 3 passes over 50)")
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--name", help="adapter folder name (default: <data>-r<rank>)")
    p.add_argument("--check", action="store_true", help="show what is scored, then stop")
    args = p.parse_args()
    alpha = args.alpha or 2 * args.rank
    name = args.name or f"{Path(args.data).stem}-r{args.rank}"

    tok = AutoTokenizer.from_pretrained(BASE)
    rows = [json.loads(line)["messages"] for line in open(args.data)]
    examples = [to_training_example(m, tok) for m in rows]
    lengths = sorted(len(e["input_ids"]) for e in examples)
    answers = sorted(sum(1 for x in e["labels"] if x != -100) for e in examples)
    print(f"{len(examples)} examples · tokens per example: median {lengths[len(lengths) // 2]}, max {lengths[-1]}"
          f" · scored (answer) tokens: median {answers[len(answers) // 2]}, max {answers[-1]}")

    if args.check:
        ex = examples[0]
        scored = [t for t, lab in zip(ex["input_ids"], ex["labels"]) if lab != -100]
        print("\n=== the loss is scored on exactly this (example 1) ===\n" + tok.decode(scored))
        print("\n=== the last 200 characters of the masked prompt, just before it ===")
        masked = [t for t, lab in zip(ex["input_ids"], ex["labels"]) if lab == -100]
        print(repr(tok.decode(masked)[-200:]))
        return

    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float32)
    # Long examples (~6-8k tokens, mostly the rules prompt): recompute activations instead of storing them.
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=alpha, target_modules=TARGET_MODULES,
                                             task_type="CAUSAL_LM"))
    model.print_trainable_parameters()

    out = OUT / name
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(out / "trainer"), max_steps=args.steps,
            per_device_train_batch_size=1, gradient_accumulation_steps=4,   # batch 1: one long example at a time
            learning_rate=args.lr, use_cpu=True, save_strategy="no", report_to=[], logging_steps=1),
        train_dataset=examples,
        data_collator=DataCollatorForSeq2Seq(tok, padding=True),
    )
    started = time.time()
    trainer.train()
    seconds = time.time() - started

    model.save_pretrained(out / "adapter")
    losses = [round(h["loss"], 4) for h in trainer.state.log_history if "loss" in h]
    run = {
        "name": name, "base_model": BASE, "rank": args.rank, "alpha": alpha, "target_modules": TARGET_MODULES,
        "steps": args.steps, "lr": args.lr, "batch": "1 x 4 accumulation", "train_on": "completions only (prompt = -100)",
        "data": args.data, "data_rows": len(examples),
        "data_sha256": hashlib.sha256(Path(args.data).read_bytes()).hexdigest(),
        "seconds": round(seconds), "loss_first": losses[:3], "loss_last": losses[-3:],
    }
    (out / "run.json").write_text(json.dumps(run, indent=2))
    print(f"\nadapter -> {(out / 'adapter').relative_to(ROOT)}  ·  {seconds / 60:.1f} min  ·  "
          f"loss {losses[0] if losses else '?'} -> {losses[-1] if losses else '?'}")


if __name__ == "__main__":
    main()