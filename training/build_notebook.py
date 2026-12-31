"""Build train_text_to_sql.ipynb from t2s.py and the cells below."""
import base64
import json
import lzma
import textwrap
from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).parent
cells = []


def md(text):
    cells.append(nbf.v4.new_markdown_cell(text.strip()))


def code(text):
    cells.append(nbf.v4.new_code_cell(text.strip()))


def spreadsheet_pack():
    """The spreadsheet examples and practice questions with their files, small enough to live in the notebook."""
    read = lambda name: json.loads((HERE / "spreadsheets" / name).read_text(encoding="utf-8"))
    by_column = lambda t: {"name": t["name"], "columns": t["columns"], "rows": list(zip(*t["rows"]))}
    parts = {}
    for part, name in (("train", "examples.json"), ("targeted", "targeted_examples.json"), ("missing", "missing_examples.json")):
        parts[part] = {}
        for e in read(name):
            parts[part].setdefault(e["schema"], []).append([e["question"], e["sql"]])
    asked = {}
    for line in (HERE / "spreadsheets/missing_questions.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
        elif " ||| " in line:
            asked.setdefault(name, []).append(line.strip().split(" ||| "))
    practice = {}
    tests = HERE.parent / "benchmarks/spreadsheets"
    for folder, group in ((HERE / "spreadsheets", "practice"), (tests, "tuning")):      # never "locked"
        for line in (folder / f"{group}_questions.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                name = line[3:].strip()
                d = json.loads((folder / "prepared" / f"{group}-{name}.json").read_text(encoding="utf-8"))["tidied"]
                practice[name] = {"schema": d["schema"], "tables": [by_column(t) for t in d["tables"]], "questions": []}
            elif " ||| " in line:
                practice[name]["questions"].append(line.strip().split(" ||| "))
    pack = {**parts, "practice": practice, "missing_practice": asked, "rewards": read("reward_examples.json")}
    raw = json.dumps(pack, ensure_ascii=False, separators=(",", ":")).encode()
    return "\n".join(textwrap.wrap(base64.b85encode(lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME)).decode(), 20000))


md("""
# Fine-tune two small text-to-SQL models

This notebook, for a 0.5B model and then a 1.5B model:
1. scores the **untrained** model (the "before" numbers)
2. fine-tunes it on questions with known correct SQL (supervised learning)
3. picks full or half strength using **practice** spreadsheets and databases
4. trains that version further by reward: it writes several queries, and the ones that give the right answer are reinforced
5. keeps the reward-trained version only if it does better on the practice questions
6. scores the winner once on the **test** databases
7. saves a compressed copy that can run in a browser

**What changed since run 5:**
- About 3,100 new examples aim at the mistakes run 5 still made: things that repeat, percentages inside a group, cells holding lists, dates and years, zero against blank, and look-alike columns.
- A larger open model (Qwen3-4B, Apache 2.0) rewords some questions so they sound less like patterns. A reworded question is only used if every name and number is still there and the larger model writes the same query for both wordings.
- Reward training is new.
- About 400 examples teach the model to say when a file can't answer a question. 35 separate questions check it ("not in the file").
- The locked spreadsheet test is **not** in this notebook. It is run once, afterwards, on the finished browser models.

**Settings needed on Kaggle:** Accelerator = **GPU T4 x2**, Internet = **On**.

Change nothing and use **Save Version → Save & Run All**. Set `RUN = "quick"` only to check that everything works.
""")

code('''
RUN = "full"      # "full" is the real run, "quick" is a fast check

import os
os.environ["CUDA_VISIBLE_DEVICES"] = "0"          # one GPU is simpler and enough for this model
os.environ["TOKENIZERS_PARALLELISM"] = "false"
SMOKE = os.environ.get("T2S_SMOKE") == "1"        # tiny run used to test this notebook on a laptop

SIZES = {
    # harder / simple computer-made examples to check, training databases,
    # test questions, practice databases and questions from each
    "quick": dict(hard=600, simple=200, train_dbs=8, spider=60, dbs=5, per_db=10),
    "full": dict(hard=8000, simple=2000, train_dbs=None, spider=None, dbs=40, per_db=20),
}[RUN]
if SMOKE:
    SIZES = dict(hard=60, simple=20, train_dbs=2, spider=6, dbs=2, per_db=3)

# How strongly to apply the training. 0.5 is halfway between the untrained and trained model.
STRENGTHS = (0.5, 1.0)

# Teach the model to say when a file can't answer the question. Set to False if the practice scores fall.
LEARN_TO_SAY_NOT_HERE = True

# Minutes of reward training for each model, and how many questions to reword. 0 turns either off.
REWARD_MINUTES = {"quick": 4, "full": 45}[RUN]
REWORD = {"quick": 64, "full": 1600}[RUN]
REWORDER = dict(name="Qwen/Qwen3-4B", rev="1cfa9a7208912126459214e8b04321603b3df60c")

MODELS = {
    "0.5B": dict(name="Qwen/Qwen2.5-Coder-0.5B-Instruct", rev="ea3f2471cf1b1f0db85067f1ef93848e38e88c25",
                 batch=16, dtype="float32"),
    "1.5B": dict(name="Qwen/Qwen2.5-Coder-1.5B-Instruct", rev="2e1fd397ee46e1388853d2af2c993145b0f1098a",
                 batch=4, dtype="float16"),   # smaller batches and numbers, so it fits in the GPU's memory
}
if SMOKE:
    MODELS.pop("1.5B")
    REWORD, REWORDER = 4, dict(name=MODELS["0.5B"]["name"], rev=MODELS["0.5B"]["rev"])

WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.path.abspath("work")
OUT = f"{WORK}/{RUN}"
os.makedirs(OUT, exist_ok=True)
''')

code('''
# Install fixed versions. PyTorch is left alone because Kaggle's copy matches its GPU.
import subprocess, sys
if not SMOKE:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "trl==1.20.0", "peft==0.22.0",
                    "transformers==5.27.1", "duckdb==2.0.1", "sqlglot==30.41.0"], check=True)
''')

code("%%writefile t2s.py\n" + (HERE / "t2s.py").read_text(encoding="utf-8"))

code('''
import gc, glob, json, random, shutil, time
import torch, transformers, trl
import t2s

GPU = torch.cuda.is_available()
if not GPU and not SMOKE:
    raise SystemExit("No GPU found. Set Accelerator to GPU T4 x2 in the notebook settings, then run again.")
print("GPU:", torch.cuda.get_device_name(0) if GPU else "none", "| torch", torch.__version__,
      "| transformers", transformers.__version__, "| trl", trl.__version__)
START = time.time()
def done(step): print(f"[{(time.time() - START) / 60:.1f} min] {step}")
''')

code("%%writefile spreadsheets.txt\n" + spreadsheet_pack())

md("""
## 1. Data

The long block of letters above is the spreadsheet data, compressed. There is nothing to read or change in it.

- **Training, part 1:** [Spider](https://huggingface.co/datasets/xlangai/spider) (CC BY-SA 4.0). Human-written questions on about 100 real databases.
- **Training, part 2:** [Gretel synthetic text-to-SQL](https://huggingface.co/datasets/gretelai/synthetic_text_to_sql) (Apache 2.0). Computer-made questions on many more subjects.
- **Training, part 3:** questions about 147 public spreadsheets from [FiveThirtyEight](https://github.com/fivethirtyeight/data) (CC BY 4.0) and [TidyTuesday](https://github.com/rfordatascience/tidytuesday) (CC0). They were written from patterns, so the SQL is right by construction.
- **Practice questions:** 200 hand-written questions about 31 other spreadsheets, and Spider questions on 40 other databases, used only to choose the best strength.
- **Final test:** Spider questions on 20 more databases. These never influence training or which version is chosen.

Every training query is run in DuckDB, and only those that return a real answer are kept. The Spider training file includes reworded copies of test questions, so the code removes them and checks that no database is shared.
""")

code('''
from huggingface_hub import hf_hub_download

def gretel(split):
    return hf_hub_download("gretelai/synthetic_text_to_sql", f"synthetic_text_to_sql_{split}.snappy.parquet",
                           repo_type="dataset", revision="740ab236e64503fba51be1101df7a1be83bf455d")

def spider(name):
    return hf_hub_download("prem-research/spider", name, repo_type="dataset",
                           revision="8698f764f0547eb7136b3be9569093c7f4217be4")

def read(name):
    with open(spider(name), encoding="utf-8") as f:
        return json.load(f)

db_file = lambda db: spider(f"database/{db}/{db}.sqlite")
items = read("validation.json")
test, test_cons, asked = t2s.load_spider(items, db_file, SIZES["spider"])
done(f"Test: {len(test)} of {asked} questions have the same answer in DuckDB and are used")

test_dbs = {it["db_id"] for it in items}
practice_picked = t2s.practice_items(read("train.json"), test_dbs, SIZES["dbs"], SIZES["per_db"])
practice, practice_cons, asked = t2s.load_spider(practice_picked, db_file)
assert not test_dbs & set(practice_cons), "Practice and test databases overlap"
done(f"Practice: {len(practice)} of {asked} questions on {len(practice_cons)} other databases")

spider_items = t2s.spider_training_items(read("train.json"), items + practice_picked, dbs=SIZES["train_dbs"])
human, human_cons, asked = t2s.load_spider(spider_items, db_file)
assert not set(human_cons) & (test_dbs | set(practice_cons)), "Training uses a test or practice database"
done(f"Training, human-written: {len(human)} of {asked} questions on {len(human_cons)} databases")

raw, checked = t2s.load_gretel(gretel("train"), SIZES["hard"], SIZES["simple"],
                               exclude=[e["question"] for e in test + practice])
made = t2s.add_other_tables(raw)
done(f"Training, computer-made: {len(made)} of {checked} examples work")

import base64, lzma
with open("spreadsheets.txt") as f:
    pack = json.loads(lzma.decompress(base64.b85decode("".join(f.read().split()))))
flat = lambda part: [dict(schema=schema, question=q, sql=sql, domain="spreadsheet") for schema, pairs in pack[part].items() for q, sql in pairs]
targeted = flat("targeted")
random.Random(1).shuffle(targeted)
sheets = flat("train")
sheet_cons = {name: t2s.make_database([t2s.by_row(t) for t in d["tables"]]) for name, d in pack["practice"].items()}
sheet_practice = [dict(db=name, schema=d["schema"], question=q, sql=sql, kind="spreadsheet")
                  for name, d in pack["practice"].items() for q, sql in d["questions"]]
not_here = [dict(db=name, schema=pack["practice"][name]["schema"], question=q, sql=sql, kind="not in the file")
            for name, pairs in pack["missing_practice"].items() for q, sql in pairs]
if SMOKE:
    sheets, targeted, sheet_practice, not_here = sheets[:12], targeted[:8], sheet_practice[:4], not_here[:2]
elif RUN == "quick":
    sheets, targeted, sheet_practice = random.Random(0).sample(sheets, 400), targeted[:200], sheet_practice[::4]
done(f"Training, spreadsheets: {len(sheets)} general and {len(targeted)} targeted examples; practice: {len(sheet_practice)} questions")
''')

md("""
### Reword some questions

The spreadsheet questions come from patterns, so they sound alike. A larger model rewords some of them. Read the samples below: they should mean the same as the originals.
""")

code('''
from transformers import AutoModelForCausalLM, AutoTokenizer

def free():
    gc.collect()
    if GPU: torch.cuda.empty_cache()

def load(name, revision=None):
    tok = AutoTokenizer.from_pretrained(name, revision=revision, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(name, revision=revision, dtype=torch.float16 if GPU else torch.float32)
    return model.to("cuda" if GPU else "cpu").eval(), tok

@torch.no_grad()
def generate(model, tok, chats, batch=16, longest=256, **sampling):
    prompts = [tok.apply_chat_template(c, tokenize=False, add_generation_prompt=True, enable_thinking=False) for c in chats]
    order = sorted(range(len(prompts)), key=lambda i: len(prompts[i]))   # similar lengths together
    answers = [None] * len(prompts)
    how = sampling or dict(do_sample=False, temperature=None, top_p=None, top_k=None, repetition_penalty=1.0)
    for s in range(0, len(order), batch):
        ids = order[s:s + batch]
        enc = tok([prompts[i] for i in ids], return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        out = model.generate(**enc, max_new_tokens=longest, pad_token_id=tok.pad_token_id, **how)
        for i, text in zip(ids, tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)):
            answers[i] = text
    return answers

STYLES = ["short and casual, like a message to a colleague", "the way a busy manager would ask", "plain everyday English, without using the column names word for word",
          "a few keywords, like a web search", "a polite full sentence"]

def reword(examples):
    """Swap in a new wording where it is safe. Returns how many were changed."""
    model, tok = load(REWORDER["name"], REWORDER["rev"])
    torch.manual_seed(0)
    new = generate(model, tok, [[dict(role="user", content="Reword this question about a spreadsheet. Style: " + STYLES[i % len(STYLES)]
               + ". Keep the exact meaning, and keep every name, number and quoted value exactly as written. Reply with the new question only.\\n\\n" + e["question"])]
               for i, e in enumerate(examples)], batch=32, longest=60, do_sample=True, temperature=0.8, top_p=0.95)
    new = [n.strip().strip('"').strip() for n in new]
    ready = [i for i, e in enumerate(examples) if t2s.same_facts(e["question"], new[i], e["sql"])]
    chats = [t2s.messages(examples[i]["schema"], q) for i in ready for q in (examples[i]["question"], new[i])]
    queries = [t2s.tidy_spaces(t2s.extract_sql(a)).lower() for a in generate(model, tok, chats, batch=16, longest=120)]
    same = [i for k, i in enumerate(ready) if queries[2 * k] and queries[2 * k] == queries[2 * k + 1]]
    print(f"{len(examples)} reworded, {len(ready)} kept every fact, {len(same)} also gave the same query")
    for i in same[:25]:
        print("  was:", examples[i]["question"], "\\n  now:", new[i])
    for i in same:
        examples[i]["question"] = new[i]
    del model
    free()
    return len(same)

if REWORD:
    try:
        done(f"Reworded {reword(targeted[:REWORD])} questions")
    except Exception as e:         # the original wording still works
        print("WARNING: rewording failed, so the original questions are used:", repr(e)[:300])
        free()

sheets = t2s.add_other_tables(sheets + targeted, share=0.2, most=1)      # some people open two files at once
if LEARN_TO_SAY_NOT_HERE:
    sheets += flat("missing")[:10 if SMOKE else None]

train = [dict(schema=e["schema"], question=e["question"], sql=t2s.tidy_spaces(e["sql"]), kind=k)
         for part, k in ((human, "human-written"), (made, "computer-made"), (sheets, "spreadsheets")) for e in part]
random.Random(0).shuffle(train)
train = t2s.hide_some_values(train)
seen = {t2s.same_question(e["question"]) for e in test + practice + sheet_practice + not_here}
assert not any(t2s.same_question(e["question"]) in seen for e in train), "A test question is in the training data"
print(f"Examples showing a table they don't need: {t2s.unneeded_share(train):.0%}, test {t2s.unneeded_share(test):.0%}")
''')

code('''
import collections
print("Training mix:", dict(collections.Counter(e["kind"] for e in train)))
print("Test mix:    ", dict(collections.Counter(e["kind"] for e in test)))
print()
print("Example prompt:")
for m in t2s.messages(train[0]["schema"], train[0]["question"]):
    print(f"[{m['role']}] {m['content']}")
print("[answer]", train[0]["sql"])
''')

md("## 2. Scoring")

code('''
report = {}
SETS = {"spreadsheets": (sheet_practice, sheet_cons), "not in the file": (not_here, sheet_cons), "practice": (practice, practice_cons), "test": (test, test_cons)}

def evaluate(label, model, tok, names):
    for name in names:
        examples, cons = SETS[name]
        chats = [t2s.messages(e["schema"], e["question"]) for e in examples]
        answers = generate(model, tok, chats)
        results = (t2s.score_sheets if name in ("spreadsheets", "not in the file") else t2s.score)(examples, answers, cons)
        t2s.save_json(f"{OUT}/{label}_{name}.json", results)
        report.setdefault(label, {})[name] = t2s.summary(results)
        done(f"{label} on {name}: {report[label][name]}")
        failed = [i for i, r in enumerate(results) if r["error"]]
        if name == "test" and failed:   # the website lets the model correct a query that didn't run
            again = generate(model, tok, [t2s.second_try(chats[i], results[i]["sql"], results[i]["error"]) for i in failed])
            for i, text in zip(failed, again):
                answers[i] = text
            report[label]["test with second try"] = t2s.summary(t2s.score(examples, answers, cons))
            done(f"{label} on test with second try: {report[label]['test with second try']}")
    t2s.save_json(f"{OUT}/report.json", report)

''')

md("""
## 3. Functions for training

This uses **LoRA**, which trains a small add-on instead of every weight.

Progress is saved every 250 steps. To continue in a new session, add the old version's output as an input to the notebook.
""")

code('''
from datasets import Dataset
from peft import LoraConfig, PeftModel
from peft.tuners.lora import LoraLayer
from transformers.trainer_utils import get_last_checkpoint
from trl import SFTConfig, SFTTrainer

def training_data(tok):
    rows = [{"prompt": t2s.messages(e["schema"], e["question"]),
             "completion": [{"role": "assistant", "content": e["sql"]}]} for e in train]
    size = lambda r: len(tok(tok.apply_chat_template(r["prompt"] + r["completion"], tokenize=False))["input_ids"])
    fits = [r for r in rows if size(r) <= 1300]
    print(f"{len(fits)} training examples ({len(rows) - len(fits)} very long ones left out)")
    return Dataset.from_list(fits)

def set_strength(model, strength):
    """Apply the LoRA add-on fully (1.0) or partly."""
    for m in model.modules():
        if isinstance(m, LoraLayer) and "default" in m.scaling:
            m.scaling["default"] = strength * m.lora_alpha["default"] / m.r["default"]

def fine_tune(size):
    how = MODELS[size]
    tok = AutoTokenizer.from_pretrained(how["name"], revision=how["rev"])
    ckpt_dir = f"{OUT}/checkpoints_{size}"
    trainer = SFTTrainer(
        model=how["name"],
        args=SFTConfig(
            output_dir=ckpt_dir,
            model_init_kwargs={"revision": how["rev"], "dtype": getattr(torch, how["dtype"] if GPU else "float32")},
            num_train_epochs=1,
            max_steps=2 if SMOKE else -1,
            per_device_train_batch_size=2 if SMOKE else how["batch"],
            gradient_accumulation_steps=1 if SMOKE else 16 // how["batch"],
            auto_find_batch_size=GPU,   # if memory runs out, try again with half the batch
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            warmup_steps=0 if SMOKE else 50 if RUN == "full" else 5,
            max_length=1300,
            train_sampling_strategy="group_by_length",
            fp16=GPU,
            bf16=False,
            logging_steps=1 if SMOKE else 25,
            save_steps=1 if SMOKE else 250,
            save_total_limit=1,
            report_to="none",
            use_cpu=not GPU,
            seed=0,
        ),
        train_dataset=training_data(tok),
        processing_class=tok,
        peft_config=LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"),
    )
    last = get_last_checkpoint(ckpt_dir) if os.path.isdir(ckpt_dir) else None
    if last is None:   # look for a checkpoint from an earlier Kaggle run added as an input
        old = glob.glob(f"/kaggle/input/**/{RUN}/checkpoints_{size}/checkpoint-*", recursive=True)
        last = max(old, key=lambda p: int(p.rsplit("-", 1)[1])) if old else None
    print(f"{size}:", f"continuing from {last}" if last else "starting from the beginning")
    trainer.train(resume_from_checkpoint=last)
    t2s.save_json(f"{OUT}/training_log_{size}.json", trainer.state.log_history)
    trainer.save_model(f"{OUT}/lora_{size}")
    shutil.rmtree(ckpt_dir, ignore_errors=True)   # the finished add-on is saved, so free the space
    done(f"Training finished: {size}")

''')

code('''
def with_lora(size, strength):
    model, tok = load(MODELS[size]["name"], MODELS[size]["rev"])
    model = PeftModel.from_pretrained(model, f"{OUT}/lora_{size}").to(model.device).eval()
    set_strength(model, strength)
    return model, tok

def average(label):
    return round((report[label]["spreadsheets"]["correct_pct"] + report[label]["practice"]["correct_pct"]) / 2, 1)

def pick_and_test(size):
    """Choose the strength by the average of both practice scores, try reward training, then score the winner once on the test."""
    for strength in STRENGTHS:
        model, tok = with_lora(size, strength)
        evaluate(f"{size}_strength_{strength}", model, tok, ("spreadsheets", "practice"))
        del model
        free()
    choices = {s: average(f"{size}_strength_{s}") for s in STRENGTHS}
    best = max(choices, key=choices.get)
    before = average(f"untrained_{size}")
    print(f"{size} practice scores by strength: {choices} | untrained: {before} | chosen: {best}")
    if choices[best] <= before:
        print("WARNING: training did not beat the untrained model on the practice questions.")
    model, tok = with_lora(size, best)     # fold the add-on in and save an ordinary model
    merged = f"{OUT}/model_{size}"
    model.merge_and_unload().save_pretrained(merged)
    tok.save_pretrained(merged)
    del model
    free()
    if REWARD_MINUTES:
        try:
            reward_train(size, merged, choices[best])
        except Exception:        # the supervised version is already saved
            traceback.print_exc()
            problems.append(f"{size} reward training")
        free()
    model, tok = load(merged)
    evaluate(f"finetuned_{size}", model, tok, ("spreadsheets", "not in the file", "test"))
    del model
    free()
    return merged
''')

md("""
### Reward training

The model writes four queries for each question. Each is run, and better answers get a higher reward (GRPO). This suits the mistakes that are left, where the query runs but gives the wrong answer.
It stops after a set number of minutes. The result is kept only if the practice scores go up.
""")

code('''
import traceback
from datasets import Dataset
from transformers import TrainerCallback
from trl import GRPOConfig, GRPOTrainer

def reward_questions():
    """Half about spreadsheets with real rows, half human-written database questions, plus some a file can't answer."""
    ours, theirs = [], []
    for r in pack["rewards"]:
        con = t2s.make_database([t2s.by_row(r["table"])])
        ours += [(r["schema"], q, sql, con) for q, sql in r["questions"]]
    theirs = [(e["schema"], e["question"], t2s.tidy_spaces(e["sql"]), human_cons[e["db"]]) for e in human]
    rng = random.Random(5)
    several = [e for e in theirs if " join " in e[2].lower() or e[2].lower().count("select") > 1]
    theirs = rng.sample(several, min(len(ours) * 2 // 3, len(several))) + rng.sample(theirs, min(len(ours) // 3, len(theirs)))
    lost = [(e["schema"], e["question"], e["sql"], None) for e in flat("missing")] if LEARN_TO_SAY_NOT_HERE else []
    out = ours + theirs + rng.sample(lost, min(len(ours) // 10, len(lost)))
    rng.shuffle(out)
    return out

class StopAfter(TrainerCallback):
    def __init__(self, minutes): self.end = time.time() + 60 * minutes
    def on_step_end(self, args, state, control, **kw):
        if time.time() > self.end: control.should_training_stop = True
        return control

def reward_train(size, merged, before):
    """Train the merged model further. Replaces it only if the practice scores improve."""
    questions = reward_questions()
    tok = AutoTokenizer.from_pretrained(merged, padding_side="left")
    chats = [t2s.messages(schema, q) for schema, q, _, _ in questions]
    keep = [i for i, c in enumerate(chats) if len(tok.apply_chat_template(c, tokenize=False)) < 3000]      # long ones need too much memory
    data = Dataset.from_list([dict(prompt=chats[i], which=i) for i in keep])

    def right_answer(completions, which, **kw):
        return [t2s.reward(questions[i][3], c[0]["content"], questions[i][2]) for c, i in zip(completions, which)]

    n = 2 if SMOKE else 4
    model = AutoModelForCausalLM.from_pretrained(merged, dtype=getattr(torch, MODELS[size]["dtype"] if GPU else "float32"))
    trainer = GRPOTrainer(
        model=model,
        reward_funcs=right_answer,
        args=GRPOConfig(
            output_dir=f"{OUT}/reward_{size}",
            num_generations=n,
            per_device_train_batch_size=n,
            gradient_accumulation_steps=1 if SMOKE else 4,
            max_steps=2 if SMOKE else 600,          # the time limit normally ends it first
            max_completion_length=24 if SMOKE else 128,
            temperature=0.9,
            learning_rate=2e-5,
            lr_scheduler_type="constant_with_warmup",
            warmup_steps=0 if SMOKE else 10,
            max_grad_norm=0.5,
            fp16=GPU,
            bf16=False,
            logging_steps=1 if SMOKE else 10,
            save_strategy="no",
            report_to="none",
            use_cpu=not GPU,
            seed=0,
        ),
        train_dataset=data,
        processing_class=tok,
        peft_config=LoraConfig(r=16, lora_alpha=32, target_modules="all-linear", task_type="CAUSAL_LM"),
        callbacks=[StopAfter(REWARD_MINUTES)],
    )
    trainer.train()
    log = [h for h in trainer.state.log_history if "reward" in h]
    t2s.save_json(f"{OUT}/reward_log_{size}.json", trainer.state.log_history)
    done(f"Reward training finished: {size}, {trainer.state.global_step} steps on {len(data)} questions, "
         f"average reward {log[0]['reward']:.2f} at first, {log[-1]['reward']:.2f} at the end")
    trainer.save_model(f"{OUT}/lora_reward_{size}")
    del trainer, model
    free()
    model, tok = load(merged)
    model = PeftModel.from_pretrained(model, f"{OUT}/lora_reward_{size}").to(model.device).eval()
    evaluate(f"{size}_rewarded", model, tok, ("spreadsheets", "practice"))
    after = average(f"{size}_rewarded")
    print(f"{size} practice score: {before} before reward training, {after} after |", "kept" if after > before else "not kept")
    if after > before:
        model.merge_and_unload().save_pretrained(merged + "_new")
    del model
    free()
    if after > before:          # swap the files only once the new ones are complete
        for f in os.listdir(merged + "_new"):
            os.replace(f"{merged}_new/{f}", f"{merged}/{f}")
        os.rmdir(merged + "_new")
''')

md("""
## 4. Make the browser version

This converts a model to GGUF and compresses it to 4 bits (Q4_K_M), the format used in the browser speed test.
""")

code('''
import hashlib, tarfile, urllib.request

TAG = "b13649"
LLAMA = f"{WORK}/llama.cpp"
shutil.rmtree(LLAMA, ignore_errors=True)
subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", "-b", TAG,
                "https://github.com/ggml-org/llama.cpp", LLAMA], check=True)
subprocess.run(["git", "-C", LLAMA, "sparse-checkout", "set", "gguf-py", "conversion"], check=True)   # only what we need

quantize = os.environ.get("T2S_QUANTIZE")
if not quantize:
    archive = f"{WORK}/llama-bin.tar.gz"
    urllib.request.urlretrieve(f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/llama-{TAG}-bin-ubuntu-x64.tar.gz", archive)
    with open(archive, "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == "38bfe6d8a6bd08f954b5b823269228d437b2a45d6aacc37ebde9e029a805bbd1", "Unexpected llama.cpp download"
    with tarfile.open(archive) as t:
        t.extractall(f"{WORK}/llama-bin", filter="data")
    quantize = glob.glob(f"{WORK}/llama-bin/**/llama-quantize", recursive=True)[0]

env = {**os.environ, "PYTHONPATH": f"{LLAMA}/gguf-py", "LD_LIBRARY_PATH": os.path.dirname(quantize) + ":" + os.environ.get("LD_LIBRARY_PATH", "")}
def browser_copy(size, merged):
    big, small = f"{OUT}/{size}-f16.gguf", f"{OUT}/text-to-sql-{size.lower()}-q4_k_m.gguf"
    for cmd in ([sys.executable, f"{LLAMA}/convert_hf_to_gguf.py", merged, "--outfile", big, "--outtype", "f16"],
                [quantize, big, small, "Q4_K_M"]):
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            print(r.stdout[-3000:], r.stderr[-3000:])
            raise RuntimeError("Conversion failed; see the message above")
    os.remove(big)
    shutil.rmtree(merged, ignore_errors=True)   # the browser file and the add-on are enough to keep
    done(f"Browser model saved: {size}, {os.path.getsize(small) / 1e6:.0f} MB")
''')

md("## 5. Train and test each model")

code('''
import traceback

problems = []
for size, how in MODELS.items():
    try:
        model, tok = load(how["name"], how["rev"])
        evaluate(f"untrained_{size}", model, tok, ("spreadsheets", "not in the file", "practice", "test"))
        del model
        free()
        fine_tune(size)
        free()
        browser_copy(size, pick_and_test(size))
    except Exception:            # a problem with one model must not lose the other's results
        traceback.print_exc()
        problems.append(size)
        model = None
        free()
shutil.rmtree(LLAMA, ignore_errors=True)
for leftover in ("llama-bin", "llama-bin.tar.gz"):
    path = f"{WORK}/{leftover}"
    shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.path.exists(path) and os.remove(path)
finished = [size for size in MODELS if size not in problems]
print("Finished:", finished, "| Problems:", problems or "none")
''')

code('''
import matplotlib.pyplot as plt
import pandas as pd

plt.figure(figsize=(7, 3))
for size in finished:
    with open(f"{OUT}/training_log_{size}.json") as f:
        log = [(h["step"], h["loss"]) for h in json.load(f) if "loss" in h]
    plt.plot(*zip(*log), label=size)
plt.xlabel("Step"); plt.ylabel("Training loss"); plt.legend(); plt.tight_layout()
plt.savefig(f"{OUT}/loss.png", dpi=120); plt.show()

table = pd.DataFrame([{"model": label, "questions from": name, **s} for label, r in report.items() for name, s in r.items()])
table = table.sort_values(["questions from", "correct_pct"], ascending=[True, False]).reset_index(drop=True)
table.to_csv(f"{OUT}/results.csv", index=False)
print("RESULTS (copy from here)")
print(table.to_csv(index=False))
''')

code('''
# What changed? Compare each model before and after on the same test questions.
def results(label):
    with open(f"{OUT}/{label}_test.json") as f:
        return json.load(f)

for size in finished:
    before, after = results(f"untrained_{size}"), results(f"finetuned_{size}")
    fixed = [(b, a) for b, a in zip(before, after) if a["ok"] and not b["ok"]]
    broke = [(b, a) for b, a in zip(before, after) if b["ok"] and not a["ok"]]
    print(f"\\n===== {size}: newly right {len(fixed)}, newly wrong {len(broke)}")
    for title, pairs, k in (("NEWLY RIGHT", fixed, 3), ("NEWLY WRONG", broke, 8)):
        for b, a in pairs[::max(1, len(pairs) // k)][:k]:   # spread across databases
            print(f"\\n{title}: {a['question']}\\n  before: {b['sql']}\\n  after:  {a['sql']}\\n  answer: {a['gold']}")
''')

md("""
## Files to download

From the **Output** tab, in the folder named after `RUN` (`full` or `quick`):

| File | What it is |
|---|---|
| `results.csv` | The before and after scores |
| `text-to-sql-0.5b-q4_k_m.gguf` | The small model for the website |
| `text-to-sql-1.5b-q4_k_m.gguf` | The more accurate model, about 1 GB |
| `report.json`, `*_spreadsheets.json`, `*_practice.json`, `*_test.json` | Every question, answer and error |
| `training_log_*.json`, `loss.png` | How training went |

`correct_pct` counts a query as right only if it returns the same rows as the reference query. Extra columns are ignored, and row order only counts for the spreadsheet questions that ask for a sorted list. `margin_pct` is the 95% margin of error, so a gain smaller than that may just be luck.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python"},
    "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True},
})
for i, c in enumerate(nb.cells):
    c["id"] = f"cell-{i:02d}"
nbf.validate(nb)
nbf.write(nb, HERE / "train_text_to_sql.ipynb")
print("Wrote", len(nb.cells), "cells,", (HERE / "train_text_to_sql.ipynb").stat().st_size // 1000, "KB")
