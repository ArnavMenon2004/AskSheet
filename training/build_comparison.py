"""Build compare_models.ipynb: give several small models the same short training, then the same practice questions.

It finds the best model to start from before spending hours on a full run. The locked test is never included.
"""
import base64, json, lzma, random, textwrap
from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).parent
cells = []
md = lambda text: cells.append(nbf.v4.new_markdown_cell(text.strip()))
code = lambda text: cells.append(nbf.v4.new_code_cell(text.strip()))


def pack():
    rng = random.Random(6)
    read = lambda name: json.loads((HERE / "spreadsheets" / name).read_text(encoding="utf-8"))
    train = [[e["schema"], e["question"], e["sql"]] for name, n in (("examples.json", 1500), ("targeted_examples.json", 800), ("missing_examples.json", 100))
             for e in rng.sample(read(name), n)]
    rng.shuffle(train)
    practice = {}
    for folder, group in ((HERE / "spreadsheets", "practice"), (HERE.parent / "benchmarks/spreadsheets", "tuning")):      # never "locked"
        for line in (folder / f"{group}_questions.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                name = line[3:].strip()
                d = json.loads((folder / "prepared" / f"{group}-{name}.json").read_text(encoding="utf-8"))["tidied"]
                tables = [{"name": t["name"], "columns": t["columns"], "rows": list(zip(*t["rows"]))} for t in d["tables"]]
                practice[name] = {"schema": d["schema"], "tables": tables, "questions": []}
            elif " ||| " in line:
                practice[name]["questions"].append(line.strip().split(" ||| "))
    raw = json.dumps({"train": train, "practice": practice}, ensure_ascii=False, separators=(",", ":")).encode()
    return "\n".join(textwrap.wrap(base64.b85encode(lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME)).decode(), 20000))


md("""
# Which small model should we train next?

Each model gets the same 2,400 training examples and then the same 200 practice spreadsheet questions.
If one model fails, the rest still run. **To run:** set Accelerator to GPU T4 x2 and Internet to On, then Save Version → Save & Run All.
""")
code('''
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "0"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
SMOKE = os.environ.get("T2S_SMOKE") == "1"        # tiny run used to test this notebook on a laptop
MINUTES = 35                                      # longest training for one model

# name, exact version, size of the compressed file in GB
MODELS = [
    ("Qwen/Qwen2.5-Coder-1.5B-Instruct", "2e1fd397ee46e1388853d2af2c993145b0f1098a", 0.99),      # the one we use now
    ("Qwen/Qwen3-1.7B", "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e", 1.11),
    ("Qwen/Qwen3.5-2B", "15852e8c16360a2fea060d615a32b45270f8a8fc", 1.28),
    ("ibm-granite/granite-4.2-3b", "4e9c275e232f10211ec88644d106a1f6a1b60e06", 2.1),
    ("Qwen/Qwen3.5-4B", "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a", 2.74),
]
if SMOKE:
    MODELS = [("Qwen/Qwen2.5-Coder-0.5B-Instruct", "ea3f2471cf1b1f0db85067f1ef93848e38e88c25", 0.4), ("no/such-model", "main", 0)]
import subprocess, sys
if not SMOKE:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "trl==1.20.0", "peft==0.22.0",
                    "transformers==5.27.1", "duckdb==2.0.1", "sqlglot==30.41.0"], check=True)
''')
code("%%writefile t2s.py\n" + (HERE / "t2s.py").read_text(encoding="utf-8"))
code("%%writefile spreadsheets.txt\n" + pack())
code('''
import base64, gc, json, lzma, shutil, time, traceback
import torch
import t2s
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, TrainerCallback
from trl import SFTConfig, SFTTrainer

GPU = torch.cuda.is_available()
if not GPU and not SMOKE:
    raise SystemExit("No GPU found. Set Accelerator to GPU T4 x2 in the notebook settings, then run again.")
OUT = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.path.abspath("work")
os.makedirs(OUT, exist_ok=True)
START = time.time()
def done(step): print(f"[{(time.time() - START) / 60:.1f} min] {step}", flush=True)

with open("spreadsheets.txt") as f:
    data = json.loads(lzma.decompress(base64.b85decode("".join(f.read().split()))))
cons = {name: t2s.make_database([t2s.by_row(t) for t in d["tables"]]) for name, d in data["practice"].items()}
practice = [dict(db=name, schema=d["schema"], question=q, sql=sql, kind="spreadsheet")
            for name, d in data["practice"].items() for q, sql in d["questions"]]
train = data["train"]
seen = {t2s.same_question(e["question"]) for e in practice}
assert not any(t2s.same_question(q) in seen for _, q, _ in train), "A practice question is in the training data"
if SMOKE:
    practice, train = practice[:4], train[:6]
print(len(train), "training examples,", len(practice), "practice questions")

def prompt(tok, schema, question):      # the same text for training and answering, with "thinking" switched off
    return tok.apply_chat_template(t2s.messages(schema, question), tokenize=False, add_generation_prompt=True, enable_thinking=False)

@torch.no_grad()
def score(model, tok, label):
    model.eval()
    tok.padding_side = "left"      # training may change it, and answers come out garbled otherwise
    start, prompts = time.time(), [prompt(tok, e["schema"], e["question"]) for e in practice]
    order, answers = sorted(range(len(prompts)), key=lambda i: len(prompts[i])), [None] * len(prompts)
    for s in range(0, len(order), 8):
        ids = order[s:s + 8]
        enc = tok([prompts[i] for i in ids], return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        with torch.autocast("cuda", dtype=torch.float16, enabled=GPU):
            out = model.generate(**enc, max_new_tokens=200, do_sample=False, temperature=None, top_p=None, top_k=None, repetition_penalty=1.0, pad_token_id=tok.pad_token_id, use_cache=True)
        for i, text in zip(ids, tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)):
            answers[i] = text
    results = t2s.score_sheets(practice, answers, cons)
    t2s.save_json(f"{OUT}/{label.replace('/', '_')}.json", results)
    summary = t2s.summary(results)
    done(f"{label}: {summary['correct_pct']}% right, {summary['failed_to_run_pct']}% failed to run, {time.time() - start:.0f} seconds")
    return summary["correct_pct"]

class StopAfter(TrainerCallback):
    def on_train_begin(self, *a, **kw): self.end = time.time() + 60 * MINUTES
    def on_step_end(self, args, state, control, **kw):
        if time.time() > self.end: control.should_training_stop = True
        return control

def compare(name, rev, gb):
    row = {"model": name, "download_gb": gb}
    tok = AutoTokenizer.from_pretrained(name, revision=rev, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(name, revision=rev, dtype=torch.float16 if GPU else torch.float32).to("cuda" if GPU else "cpu")
    row["parameters_billion"] = round(sum(p.numel() for p in model.parameters()) / 1e9, 2)
    row["untrained_pct"] = score(model, tok, f"{name} untrained")
    rows = [{"prompt": prompt(tok, s, q), "completion": sql} for s, q, sql in train]
    rows = [r for r in rows if len(tok(r["prompt"] + r["completion"])["input_ids"]) <= 1300]
    trainer = SFTTrainer(
        model=model,
        args=SFTConfig(output_dir=f"{OUT}/tmp", num_train_epochs=1, max_steps=2 if SMOKE else -1, per_device_train_batch_size=2 if SMOKE else 4,
                       gradient_accumulation_steps=1 if SMOKE else 4, auto_find_batch_size=GPU, learning_rate=2e-4, lr_scheduler_type="cosine",
                       warmup_steps=0 if SMOKE else 10, max_length=1300, fp16=GPU, bf16=False, logging_steps=25, save_strategy="no",
                       report_to="none", use_cpu=not GPU, seed=0),
        train_dataset=Dataset.from_list(rows), processing_class=tok, callbacks=[StopAfter()],
        peft_config=LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"))
    start = time.time()
    trainer.train()
    row["training_minutes"], row["steps"] = round((time.time() - start) / 60, 1), trainer.state.global_step
    row["trained_pct"] = score(trainer.model, tok, f"{name} trained")
    return row
''')
code('''
table = []
for name, rev, gb in MODELS:
    try:
        table.append(compare(name, rev, gb))
    except Exception as e:          # keep going with the other models
        traceback.print_exc()
        table.append({"model": name, "download_gb": gb, "problem": repr(e)[:200]})
    gc.collect()
    if GPU:
        torch.cuda.empty_cache()
        shutil.rmtree(os.path.expanduser("~/.cache/huggingface/hub/models--" + name.replace("/", "--")), ignore_errors=True)      # free the disk
    t2s.save_json(f"{OUT}/comparison.json", table)
print("\\nRESULTS (copy from here)")
for row in sorted(table, key=lambda r: -r.get("trained_pct", -1)):
    print(row)
print("Finished:", sum("problem" not in r for r in table), "of", len(table), "models")
''')

nb = nbf.v4.new_notebook(cells=cells, metadata={
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python"},
    "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True},
})
for i, c in enumerate(nb.cells):
    c["id"] = f"cell-{i:02d}"
nbf.validate(nb)
nbf.write(nb, HERE / "compare_models.ipynb")
print("Wrote", len(nb.cells), "cells,", (HERE / "compare_models.ipynb").stat().st_size // 1000, "KB")
