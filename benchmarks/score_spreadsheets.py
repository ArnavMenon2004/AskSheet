"""Score models on real spreadsheets, prepared by the website's own code (web/src/lib/prepare.bench.ts).

Usage: python score_spreadsheets.py check
       python score_spreadsheets.py <llama-server> <port> <tuning|locked|final|practice|missing> <label=model.gguf> [...]
       ("missing" holds questions the files can't answer, so "right" means the model said so)
       python score_spreadsheets.py report <label> [...]      grade the saved answers again, and show the spread across files
"""
import collections, json, os, re, statistics, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "training"))
import t2s

ROOT = os.path.join(HERE, "spreadsheets")
PRACTICE = os.path.join(HERE, "..", "training", "spreadsheets")


def load(group):
    """Each file as the website sees it with its tidying on ("tidied") and off ("original")."""
    files, name = {}, None
    kind = "practice" if group == "missing" else group
    root = PRACTICE if group in ("practice", "missing") else ROOT
    with open(os.path.join(root, f"{group}_questions.txt"), encoding="utf-8") as f:
        for line in filter(None, map(str.strip, f)):
            if line.startswith("## "):
                name = line[3:]
                with open(os.path.join(root, "prepared", f"{kind}-{name}.json"), encoding="utf-8") as p:
                    data = json.load(p)
                files[name] = {"questions": [], **{m: (d["schema"], t2s.make_database(d["tables"])) for m, d in data.items()}}
            else:
                q, sql = line.split(" ||| ")
                files[name]["questions"].append((q, sql))
    return files


def ask(port, schema, question):
    body = {"messages": t2s.messages(schema, question), "temperature": 0, "max_tokens": 256, "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False}}      # only matters for models that can "think" first
    r = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=300) as f:
        return t2s.extract_sql(json.load(f)["choices"][0]["message"].get("content") or "")


def main():
    server, port, group = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    files = load(group)
    for arg in sys.argv[4:]:
        label, model = arg.split("=", 1)
        start = time.time()
        proc = subprocess.Popen([server, "-m", model, "-t", "6", "-tb", "10", "-c", "16384", "-np", "4", "--host", "127.0.0.1", "--port", str(port), "--jinja"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            while True:
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)
                    break
                except OSError:
                    if proc.poll() is not None or time.time() - start > 120:
                        raise SystemExit("server did not start")
                    time.sleep(0.3)
            work = [(name, mode) for name in files for mode in ("original", "tidied") if mode in files[name]]
            with ThreadPoolExecutor(4) as pool:
                answers = list(pool.map(lambda w: [ask(port, files[w[0]][w[1]][0], q) for q, _ in files[w[0]]["questions"]], work))
        finally:
            proc.terminate()
            proc.wait()
        out = []
        for (name, mode), sqls in zip(work, answers):
            f = files[name]
            for (q, gold), sql in zip(f["questions"], sqls):
                row = {"file": name, "mode": mode, "question": q, "gold": gold, "sql": sql, "ok": False, "extra": False, "error": None}
                try:
                    row["ok"], row["extra"] = t2s.grade(f[mode][1], sql, f["tidied"][1], gold)
                except Exception as e:
                    row["error"] = str(e)[:200]
                out.append(row)
        t2s.save_json(os.path.join(HERE, "results", f"{group}_{label}.json"), out)
        for mode in ("original", "tidied"):
            r = [x for x in out if x["mode"] == mode]
            if not r:
                continue
            print(f"[{(time.time() - start) / 60:.1f} min] {group} {label} {mode}: {sum(x['ok'] for x in r)}/{len(r)} right, "
                  f"{sum(bool(x['error']) for x in r)} failed to run, {sum(x['ok'] and x['extra'] for x in r)} right with extra columns", flush=True)


def report():
    """Totals and per-file spread. File names are shown for practice files only, so the locked test stays locked."""
    for title, groups in (("practice (200)", ("practice", "tuning")), ("locked (150)", ("locked",)), ("final (150)", ("final",))):
        files = {g: load(g) for g in groups}
        for label in sys.argv[2:]:
            paths = [os.path.join(HERE, "results", f"{g}_{label}.json") for g in groups]
            if not all(map(os.path.exists, paths)):
                continue
            marks, before, refused = collections.defaultdict(list), 0, 0
            for g, path in zip(groups, paths):
                with open(path, encoding="utf-8") as f:
                    rows = [r for r in json.load(f) if r["mode"] == "tidied"]
                for r in rows:
                    f = files[g][r["file"]]
                    try:
                        ok = t2s.grade(f["tidied"][1], r["sql"], f["tidied"][1], r["gold"])[0]
                    except Exception:
                        ok = False
                    before += r["ok"]
                    refused += t2s.tidy_spaces(r["sql"]).lower() == t2s.NOT_HERE.lower()
                    marks[r["file"]].append(ok)
            share = {k: sum(v) / len(v) for k, v in marks.items()}
            right, n = sum(map(sum, marks.values())), sum(map(len, marks.values()))
            low = ", ".join(f"{k} {v:.0%}" for k, v in sorted(share.items(), key=lambda x: x[1])[:3])
            print(f"{title} {label}: {right}/{n} right ({right / n:.1%}; {before} when first saved; {refused} wrongly called unanswerable) | {len(share)} files: average {statistics.mean(share.values()):.0%}, "
                  f"middle {statistics.median(share.values()):.0%}, lowest {min(share.values()):.0%}" + ("" if groups[0] in ("locked", "final") else f" | {low}"))


def check():
    for group in sys.argv[2:] or ("tuning", "locked", "final", "practice"):
        n = 0
        for name, f in load(group).items():
            print("##", group, name)
            con = f["tidied"][1]
            for q, sql in f["questions"]:
                n += 1
                try:
                    rows = t2s.run_select(con, sql)
                    same = t2s.grade(con, sql, con, sql)[0]
                    note = "" if rows and t2s.has_values(rows) and same else "  <<<<< CHECK"
                    print(f"  {q[:75]} -> {len(rows)} rows {str(rows[:3])[:150]}{note}")
                except Exception as e:
                    print("  <<<<< ERROR", q, str(e)[:200])
        print(group, n, "questions")


if __name__ == "__main__":
    {"check": check, "report": report}.get(sys.argv[1], main)()
