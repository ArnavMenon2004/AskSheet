"""Choose questions with a few real rows, so the notebook can run a model's query and see if the answer is right.

Kaggle limits how big a notebook can be, so this keeps up to 40 rows from as many files as fit.
Usage: python make_rewards.py [KB]      after make_examples.py and make_targeted.py
"""
import json, lzma, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import t2s


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    limit = float(sys.argv[1]) if len(sys.argv) > 1 else 55
    rng = random.Random(3)
    asked = {}
    for name in ("targeted_examples.json", "examples.json"):
        for e in load(name):
            if "renamed" not in e["pattern"]:
                asked.setdefault(e["file"], []).append(e)
    found = []
    for name, own in sorted(asked.items()):
        t = load(f"prepared/train-{name}.csv.json")["tidied"]["tables"][0]
        if len(t["columns"]) > 25:
            continue
        rows = rng.sample(t["rows"], min(40, len(t["rows"])))
        table = {"name": t["name"], "columns": t["columns"], "rows": rows}
        con = t2s.make_database([table])
        good, kinds = [], {}
        for e in own:                                      # the targeted ones come first
            try:
                gold = t2s.run_select(con, e["sql"])
            except Exception:
                continue
            empty = not gold or all(v is None for r in gold for v in r) or (len(gold) == 1 and gold[0][0] in (0, None))
            if empty or kinds.get(e["pattern"], 0) == 2 or not t2s.grade(con, e["sql"], con, e["sql"])[0]:
                continue
            kinds[e["pattern"]] = kinds.get(e["pattern"], 0) + 1
            good.append([e["question"], e["sql"]])
        con.close()
        if len(good) >= 12:
            columns = [list(c) for c in zip(*rows)]
            size = len(lzma.compress(json.dumps(columns, ensure_ascii=False).encode())) * 1.25 / 1000
            found.append((size, name, own[0]["schema"], {**table, "rows": columns}, good[:24]))
    out, used = [], 0
    for size, name, schema, table, good in sorted(found, key=lambda x: x[0]):
        if used + size > limit:
            break
        used += size
        out.append({"file": name, "schema": schema, "table": table, "questions": good})
    t2s.save_json(os.path.join(HERE, "reward_examples.json"), out)
    print(sum(len(o["questions"]) for o in out), "questions about", len(out), f"files, about {used:.0f} KB")


if __name__ == "__main__":
    main()
