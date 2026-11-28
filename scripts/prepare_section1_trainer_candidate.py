"""Create a gated QLoRA notebook copy for the assembled Section 1 candidate."""
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "datasets" / "train-qlora.ipynb"
OUTPUT = ROOT / "datasets" / "training-candidate-assembled-20261118" / "train-qlora-candidate.ipynb"


def cell_source(cell: dict, source: str) -> None:
    cell["source"] = source.splitlines(keepends=True)


def main() -> None:
    status_path = OUTPUT.parent / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status.setdefault("manual_training_approval", False)
    status.setdefault("approval_checks", {
        "license": "pending",
        "semantic": "pending",
        "contamination": "pending",
        "split_provenance": "pending",
        "trainer": "pending",
    })
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    notebook = json.loads(SOURCE.read_text(encoding="utf-8"))
    cell_source(notebook["cells"][0], """# Gated Section 1 candidate — QLoRA on Qwen2.5-Coder-7B

This notebook applies the candidate's Train-only caps and square-root mix fractions. It stops before loading the model unless the adjacent `candidate-status.json` explicitly records training approval. Current candidate status is blocked; this copy is prepared for later use after all reviews.
""")
    cell_source(notebook["cells"][2], """import os
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
import re, json, math, random
from collections import Counter
from pathlib import Path
import numpy as np, torch
from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig,
                          TrainingArguments, Trainer, DataCollatorForSeq2Seq)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from datasets import Dataset

MODEL_ID  = "Qwen/Qwen2.5-Coder-7B-Instruct"
AGENTS    = ["debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops"]
MAX_LEN   = 1024
SEED      = 20261118
VAL_EVAL  = 800
EPOCHS    = 1
LR        = 2e-4
BSZ       = 1
GRAD_ACC  = 16
random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)

def find_root():
    for c in (Path("datasets"), Path("/kaggle/working/datasets")):
        if (c/"candidate-status.json").is_file() and all((c/a/"train.jsonl").is_file() for a in AGENTS):
            return c
    base, best, best_n = Path("/kaggle/input"), None, 0
    if base.exists():
        for d, _s, _f in os.walk(base):
            d = Path(d); n = sum((d/a/"train.jsonl").is_file() for a in AGENTS)
            if n > best_n and (d/"candidate-status.json").is_file(): best, best_n = d, n
    return best

DATA_ROOT = find_root()
if DATA_ROOT is None:
    raise RuntimeError("Section 1 candidate not found; attach the assembled candidate folder as input")
gate = json.loads((DATA_ROOT/"candidate-status.json").read_text(encoding="utf-8"))
required_reviews = ("license", "semantic", "contamination", "split_provenance", "trainer")
checks = gate.get("approval_checks", {})
if (gate.get("status") != "approved_for_training"
        or gate.get("manual_training_approval") is not True
        or any(checks.get(name) != "approved" for name in required_reviews)):
    raise RuntimeError("Training blocked: candidate reviews and manual approval are incomplete")
OUT = Path("/kaggle/working/forge-qlora"); OUT.mkdir(parents=True, exist_ok=True)
print("DATA_ROOT =", DATA_ROOT)
""")
    cell_source(notebook["cells"][3], """### Load Train pools, apply caps, then draw the planned square-root mixture

The weighted draw uses replacement so that every task can receive its planned share even when its unique pool is small. Validation remains a separate, unweighted per-agent sample.
""")
    cell_source(notebook["cells"][4], """def read_jsonl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]

plan_doc = json.loads((DATA_ROOT/"sampling-plan.json").read_text(encoding="utf-8"))
if plan_doc.get("training_approved") is not True:
    raise RuntimeError("Training blocked: sampling-plan.json is not approved")
plan = plan_doc["agents"]
if set(plan) != set(AGENTS):
    raise ValueError("Sampling plan does not match the six candidate agents")
fractions = {a: float(plan[a]["mix_fraction"]) for a in AGENTS}
if any(not math.isfinite(v) or v <= 0 for v in fractions.values()) or not math.isclose(sum(fractions.values()), 1.0, abs_tol=2e-6):
    raise ValueError("Sampling fractions must be positive and sum to one")

rng = random.Random(SEED)
train_rows, val_rows, capped_counts = [], [], {}
for a in AGENTS:
    tr = read_jsonl(DATA_ROOT/a/"train.jsonl")
    rng.shuffle(tr)
    cap = plan[a]["cap"]
    if cap is not None:
        tr = tr[:int(cap)]
    capped_counts[a] = len(tr)
    train_rows.extend({"messages": r["messages"], "agent": a} for r in tr)
    val_rows.extend({"messages": r["messages"]} for r in read_jsonl(DATA_ROOT/a/"validation.jsonl"))
rng.shuffle(val_rows)
val_rows = val_rows[:VAL_EVAL]
print("capped Train pools:", capped_counts, "| raw pool:", len(train_rows), "| val sample:", len(val_rows))
""")
    cell_source(notebook["cells"][5], """### Tokenise with assistant-answer-only loss, then apply the planned mixture
""")
    cell_source(notebook["cells"][6], """tok = AutoTokenizer.from_pretrained(MODEL_ID)
if tok.pad_token is None: tok.pad_token = tok.eos_token

def encode(ex):
    msgs = ex["messages"]
    full = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False)
    prefix = tok.apply_chat_template(msgs[:2], tokenize=False, add_generation_prompt=True)
    ids = tok(full, add_special_tokens=False)["input_ids"]
    if len(ids) > MAX_LEN:
        return {"input_ids": [], "attention_mask": [], "labels": []}
    pref = tok(prefix, add_special_tokens=False)["input_ids"]
    cut = 0
    for left, right in zip(pref, ids):
        if left != right: break
        cut += 1
    labels = [-100]*cut + ids[cut:]
    return {"input_ids": ids, "attention_mask": [1]*len(ids), "labels": labels}

def keep(e):
    return len(e["input_ids"]) > 0 and any(x != -100 for x in e["labels"])

train_ds = Dataset.from_list(train_rows).map(encode, remove_columns=["messages"]).filter(keep)
val_ds = Dataset.from_list(val_rows).map(encode, remove_columns=["messages"]).filter(keep)
eligible_counts = Counter(train_ds["agent"])
if set(eligible_counts) != set(AGENTS):
    raise ValueError("At least one agent has no trainable rows after token-length filtering")
row_weights = np.array([fractions[a] / eligible_counts[a] for a in train_ds["agent"]], dtype=np.float64)
row_weights /= row_weights.sum()
draws = np.random.default_rng(SEED).choice(len(train_ds), size=len(train_ds), replace=True, p=row_weights)
sampled_agents = Counter(train_ds.select(draws.tolist())["agent"])
train_ds = train_ds.select(draws.tolist()).remove_columns(["agent"])
print("eligible capped rows:", dict(eligible_counts))
print("weighted Train draws:", dict(sampled_agents), "| total:", len(train_ds), "| val:", len(val_ds))
""")
    cell_source(notebook["cells"][10], """import inspect
desired = dict(
    output_dir=str(OUT/"checkpoints"), num_train_epochs=EPOCHS,
    per_device_train_batch_size=BSZ, per_device_eval_batch_size=BSZ,
    gradient_accumulation_steps=GRAD_ACC, learning_rate=LR, warmup_ratio=0.03,
    lr_scheduler_type="cosine", logging_steps=10, logging_first_step=True,
    disable_tqdm=False, eval_strategy="steps", eval_steps=100,
    save_strategy="steps", save_steps=100, save_total_limit=2,
    load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
    bf16=torch.cuda.is_bf16_supported(), fp16=not torch.cuda.is_bf16_supported(),
    gradient_checkpointing=True, report_to="none", seed=SEED)
valid = set(inspect.signature(TrainingArguments.__init__).parameters)
if "eval_strategy" not in valid and "evaluation_strategy" in valid:
    desired["evaluation_strategy"] = desired.pop("eval_strategy")
args = TrainingArguments(**{k: v for k, v in desired.items() if k in valid})
collator = DataCollatorForSeq2Seq(tok, label_pad_token_id=-100, padding=True)
trainer = Trainer(model=model, args=args, train_dataset=train_ds, eval_dataset=val_ds, data_collator=collator)
train_result = trainer.train()
print(train_result.metrics)
""")
    cell_source(notebook["cells"][12], """import shutil
from IPython.display import FileLink

model.save_pretrained(OUT/"adapter")
tok.save_pretrained(OUT/"adapter")
hist = trainer.state.log_history
report = {"model": MODEL_ID, "method": "QLoRA (4-bit nf4 + LoRA r16)", "seed": SEED,
          "sampling_plan": plan_doc, "capped_train_rows": capped_counts,
          "eligible_train_rows": dict(eligible_counts), "weighted_draws": dict(sampled_agents),
          "epochs": EPOCHS, "lr": LR, "train_examples": len(train_ds), "val_examples": len(val_ds),
          "final": train_result.metrics,
          "best_eval_loss": min([h["eval_loss"] for h in hist if "eval_loss" in h], default=None),
          "log_history": hist}
(OUT/"training-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
archive = shutil.make_archive("/kaggle/working/forge-qlora-adapter", "zip", OUT)
print("zip:", archive)
FileLink(archive)
""")
    for cell in notebook["cells"]:
        if cell.get("cell_type") == "code":
            cell["execution_count"] = None
            cell["outputs"] = []
    OUTPUT.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
