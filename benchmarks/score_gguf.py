"""Score compressed (GGUF) models on the same Spider test as the training notebook.

Usage: python score_gguf.py <llama-server> <port> <out folder> <label=model.gguf> [...]
"""
import json, os, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "training"))
import t2s
from huggingface_hub import hf_hub_download

SERVER, PORT, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
REV = "8698f764f0547eb7136b3be9569093c7f4217be4"
get = lambda n: hf_hub_download("prem-research/spider", n, repo_type="dataset", revision=REV)
with open(get("validation.json"), encoding="utf-8") as f:
    items = json.load(f)
test, cons, asked = t2s.load_spider(items, lambda d: get(f"database/{d}/{d}.sqlite"))
print(f"{len(test)} of {asked} questions used", flush=True)
by_db = {}
for i, e in enumerate(test):
    by_db.setdefault(e["db"], []).append(i)

def ask(e):
    body = {"messages": t2s.messages(e["schema"], e["question"]), "temperature": 0, "max_tokens": 256, "cache_prompt": True}
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=300) as f:
        return json.load(f)["choices"][0]["message"].get("content") or ""

for arg in sys.argv[4:]:
    label, model = arg.split("=", 1)
    t = time.time()
    with open(os.path.join(OUT, label + ".log"), "w") as log:
        proc = subprocess.Popen([SERVER, "-m", model, "-t", "6", "-tb", "10", "-c", "16384", "-np", "4", "--host", "127.0.0.1",
                                 "--port", str(PORT), "--jinja"], stdout=subprocess.DEVNULL, stderr=log)
        try:
            while True:
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2); break
                except OSError:
                    if proc.poll() is not None or time.time() - t > 120: raise SystemExit("server did not start; see log")
                    time.sleep(.3)
            answers = [None] * len(test)
            def work(ids):   # one database at a time, so its table list is only read once
                for i in ids: answers[i] = ask(test[i])
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(work, sorted(by_db.values(), key=len, reverse=True)))
        finally:
            proc.terminate(); proc.wait()
    results = t2s.score(test, answers, cons)
    t2s.save_json(os.path.join(OUT, label + "_test.json"), results)
    print(f"[{(time.time() - t) / 60:.1f} min] {label}: {t2s.summary(results)}", flush=True)
