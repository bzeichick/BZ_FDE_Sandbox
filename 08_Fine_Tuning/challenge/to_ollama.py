"""TC8 step 4: put the 350M into Ollama, with or without a LoRA adapter, through one identical path.

  uv run python 08_Fine_Tuning/challenge/to_ollama.py --name lfm25-350m-q8
  uv run python 08_Fine_Tuning/challenge/to_ollama.py --name lfm25-350m-w-r8 --adapter use_case/data/tc8_adapters/weighted-r8

Ollama no longer loads LoRA adapters, so the adapter is merged into the full-precision base first. Base and
fine-tuned models then go through the same steps (llama.cpp's convert_hf_to_gguf.py at q8_0, the chat template
and settings copied from the base model's Ollama Modelfile, a 16k context), so the eval compares only the adapter.
Run from the repo root. Output goes to use_case/data/tc8_gguf/ (gitignored: merged weights carry the training data).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[2]
BASE = "LiquidAI/LFM2.5-350M"
TEMPLATE_FROM = "hf.co/LiquidAI/LFM2.5-350M-GGUF"     # the model the prompted 350M ran on: same chat template
LLAMA_CPP = Path.home() / "llama.cpp"
WORK = ROOT / "use_case" / "data" / "tc8_gguf"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True, help="the Ollama model name to create")
    p.add_argument("--adapter", help="an adapter folder from train_lora.py (leave out for the plain base)")
    args = p.parse_args()

    out = WORK / args.name
    hf_dir = out / "hf"
    out.mkdir(parents=True, exist_ok=True)

    # 1. Full-precision weights: the base, or the base with the adapter merged in.
    model = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float32)
    if args.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, str(ROOT / args.adapter / "adapter")).merge_and_unload()
    model.save_pretrained(hf_dir)
    AutoTokenizer.from_pretrained(BASE).save_pretrained(hf_dir)

    # 2. GGUF at q8_0 (8-bit: small enough, close to full precision).
    gguf = out / f"{args.name}.gguf"
    subprocess.run([sys.executable, str(LLAMA_CPP / "convert_hf_to_gguf.py"), str(hf_dir),
                    "--outtype", "q8_0", "--outfile", str(gguf)], check=True)
    shutil.rmtree(hf_dir)                                    # ~1.4 GB of fp32 weights, no longer needed

    # 3. Modelfile: the base model's own template and settings, our weights, the 16k context.
    base_mf = subprocess.run(["ollama", "show", TEMPLATE_FROM, "--modelfile"],
                             capture_output=True, text=True, check=True).stdout
    keep = [line for line in base_mf.splitlines()
            if not line.startswith(("FROM ", "#", "PARAMETER num_ctx"))]
    modelfile = out / "Modelfile"
    modelfile.write_text(f"FROM {gguf}\n" + "\n".join(keep) + "\nPARAMETER num_ctx 16384\n")
    subprocess.run(["ollama", "create", args.name, "-f", str(modelfile)], check=True)
    print(f"\nOllama model '{args.name}' ready.  LLM_MODEL=ollama_chat/{args.name}")


if __name__ == "__main__":
    main()