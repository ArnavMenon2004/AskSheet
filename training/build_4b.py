"""Build train_4b.ipynb from train_text_to_sql.ipynb: the same data and scoring, for Qwen3.5-4B. Run build_notebook.py first if the data changed."""
from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).parent
nb = nbf.read(HERE / "train_text_to_sql.ipynb", 4)


def swap(old, new, count=1):
    """Replace text that must appear exactly `count` times, so a change in the first notebook can't go unnoticed."""
    found = sum(c.source.count(old) for c in nb.cells)
    assert found == count, (found, old)
    for c in nb.cells:
        c.source = c.source.replace(old, new)


def replace_cell(start, text):
    hits = [c for c in nb.cells if c.source.startswith(start)]
    assert len(hits) == 1, start
    hits[0].source = text.strip()


def between(start, end, new):
    """Replace everything from `start` up to `end`."""
    hits = [c for c in nb.cells if start in c.source and end in c.source[c.source.index(start):]]
    assert len(hits) == 1, start
    s = hits[0].source
    a = s.index(start)
    hits[0].source = s[:a] + new + s[s.index(end, a):]


replace_cell("# Fine-tune two small", """
# Fine-tune Qwen3.5-4B for text-to-SQL

1. Scores the untrained model on practice questions
2. Fine-tunes it gently on about 9,000 questions with known correct SQL, mostly about spreadsheets
3. Picks the best of three versions (halfway through, half strength, full strength) using the practice questions
4. Scores the winner, then saves a compressed copy that can run in a browser

The locked spreadsheet tests are **not** in this notebook. They are run afterwards, once, on the finished browser file.

**Settings on Kaggle:** Accelerator = **GPU T4 x2**, Internet = **On**.
Run `RUN = "quick"` first. It prints how long the full run should take.
""")

# ---- settings
between("MODELS = {", "WORK = ", '''MODELS = {
    "4B": dict(name="Qwen/Qwen3.5-4B", rev="851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a", batch=4, dtype="float16"),
}
MOST_MINUTES = 360       # stop training here, to leave time for scoring and saving within Kaggle's 12 hours
QUICK_EXAMPLES = 480
if SMOKE:                # a tiny untrained model of the same kind
    MODELS["4B"].update(name=os.environ["T2S_MODEL"], rev=None)
    REWORD = 0

''')
swap('REWARD_MINUTES = {"quick": 4, "full": 45}[RUN]', "REWARD_MINUTES = 0       # it hardly helped the smaller models")
swap('os.makedirs(OUT, exist_ok=True)', '''os.makedirs(OUT, exist_ok=True)
TEMP = "/tmp/t2s" if os.path.isdir("/kaggle/working") else f"{WORK}/temp"      # Kaggle's output folder only holds 20 GB
os.makedirs(TEMP, exist_ok=True)''')

# ---- data: the 4B already writes good SQL, so it gets fewer examples than the small models, mostly about spreadsheets
swap("STRENGTHS = (0.5, 1.0)", 'STRENGTHS = ("halfway", 0.5, 1.0)      # "halfway" is a copy saved in the middle of training')
swap("sheets = t2s.add_other_tables(sheets + targeted, share=0.2, most=1)", """if RUN == "full":
    pick = random.Random(2)
    sheets, human, made = pick.sample(sheets, min(2976, len(sheets))), pick.sample(human, min(2000, len(human))), pick.sample(made, min(500, len(made)))
sheets = t2s.add_other_tables(sheets + targeted, share=0.2, most=1)""")
swap("train = t2s.hide_some_values(train)", '''FULL_SIZE = 9000           # examples in the full run, for the time estimate
if RUN == "quick":
    train = train[:QUICK_EXAMPLES]
train = t2s.hide_some_values(train)''')
swap('''    del model
    free()
    return len(same)''', '''    del model
    free()
    if GPU: shutil.rmtree(os.path.expanduser("~/.cache/huggingface/hub/models--" + REWORDER["name"].replace("/", "--")), ignore_errors=True)
    return len(same)''')

# ---- answering
swap("def generate(model, tok, chats, batch", "def generate_once(model, tok, chats, batch")
swap('STYLES = ["short', """def generate(model, tok, chats, batch=8, **how):
    while True:
        try:
            return generate_once(model, tok, chats, batch=batch, **how)
        except torch.OutOfMemoryError:
            if batch == 1:
                raise
        batch //= 2
        free()
        print("Not enough GPU memory, so answering", batch, "at a time")

STYLES = ["short""")
swap("batch=16, longest=256, **sampling):", "batch=8, longest=256, **sampling):")
swap("        out = model.generate(**enc, max_new_tokens=longest, pad_token_id=tok.pad_token_id, **how)",
     '''        with torch.autocast("cuda", dtype=torch.float16, enabled=GPU):
            out = model.generate(**enc, max_new_tokens=longest, pad_token_id=tok.pad_token_id, use_cache=True, **how)''')

# ---- training: the prompt text must match what the website sends, with "thinking" switched off
between("    rows = [{\"prompt\": t2s.messages", "    fits = ", '''    rows = [{"prompt": tok.apply_chat_template(t2s.messages(e["schema"], e["question"]), tokenize=False, add_generation_prompt=True, enable_thinking=False),
             "completion": e["sql"]} for e in train]
    size = lambda r: len(tok(r["prompt"] + r["completion"])["input_ids"])
''')
swap("def fine_tune(size):", '''class Clock(TrainerCallback):
    """Shows the time left, and stops training if it would run too long."""
    def on_train_begin(self, args, state, control, **kw):
        self.start, self.first = time.time(), state.global_step
    def on_step_end(self, args, state, control, **kw):
        minutes, steps = (time.time() - self.start) / 60, state.global_step - self.first
        if state.global_step == state.max_steps // 2:
            kw["model"].save_pretrained(f"{OUT}/lora_4B_halfway")
        if state.global_step % 100 == 0:
            done(f"step {state.global_step} of {state.max_steps}, about {minutes / steps * (state.max_steps - state.global_step):.0f} minutes of training left")
        if minutes > MOST_MINUTES:
            print("WARNING: training stopped at the time limit, at step", state.global_step, "of", state.max_steps)
            control.should_training_stop = True
        return control
    def on_train_end(self, args, state, control, **kw):
        per_step = (time.time() - self.start) / 60 / max(1, state.global_step - self.first)
        if RUN == "quick":
            print(f"TIME ESTIMATE: training in the full run should take about {per_step * FULL_SIZE / 16 / 60:.1f} hours, plus about 1.5 hours for the rest")

def fine_tune(size):''')
swap("from transformers.trainer_utils import get_last_checkpoint", "from transformers import TrainerCallback\nfrom transformers.trainer_utils import get_last_checkpoint")
swap('        model=how["name"],\n', '        model=load(how["name"], how["rev"])[0],\n')
swap('            model_init_kwargs={"revision": how["rev"], "dtype": getattr(torch, how["dtype"] if GPU else "float32")},\n', "")
swap('''        peft_config=LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"),
''', '''        peft_config=LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"),
        callbacks=[Clock()],
''')

swap("learning_rate=2e-4", "learning_rate=1e-4")
swap("""    model = PeftModel.from_pretrained(model, f"{OUT}/lora_{size}").to(model.device).eval()
    set_strength(model, strength)""", """    half = strength == "halfway"
    model = PeftModel.from_pretrained(model, f"{OUT}/lora_{size}" + ("_halfway" if half else "")).to(model.device).eval()
    set_strength(model, 1.0 if half else strength)""")

# ---- saving
swap('merged = f"{OUT}/model_{size}"', 'merged = f"{TEMP}/model_{size}"')
swap('big, small = f"{OUT}/{size}-f16.gguf"', 'big, small = f"{TEMP}/{size}-f16.gguf"')
# Transformers leaves out an extra prediction layer that the settings file still lists. Without this the finished file won't open.
swap('"--outtype", "f16"]', '"--outtype", "f16", "--no-mtp"]')
swap('evaluate(f"untrained_{size}", model, tok, ("spreadsheets", "not in the file", "practice", "test"))',
     'evaluate(f"untrained_{size}", model, tok, ("spreadsheets", "not in the file", "practice"))')
swap('f"{OUT}/{label}_test.json"', 'f"{OUT}/{label}_spreadsheets.json"')
swap("on the same test questions", "on the same practice spreadsheet questions")
swap("""| `text-to-sql-0.5b-q4_k_m.gguf` | The small model for the website |
| `text-to-sql-1.5b-q4_k_m.gguf` | The more accurate model, about 1 GB |""", "| `text-to-sql-4b-q4_k_m.gguf` | The model for the website, about 2.7 GB |")

nbf.validate(nb)
nbf.write(nb, HERE / "train_4b.ipynb")
print("Wrote", len(nb.cells), "cells,", (HERE / "train_4b.ipynb").stat().st_size // 1000, "KB")
