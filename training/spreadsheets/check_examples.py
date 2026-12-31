"""Check that every training example's query fits the table text shown with it, and list any that don't."""
import json, os, sys
import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
total = bad = 0
for name in ("examples", "targeted_examples", "missing_examples"):
    with open(os.path.join(HERE, name + ".json"), encoding="utf-8") as f:
        examples = json.load(f)
    cons = {}
    for e in examples:
        total += 1
        if e["schema"] not in cons:
            cons[e["schema"]] = duckdb.connect()
            cons[e["schema"]].execute(e["schema"])
        try:
            cons[e["schema"]].execute("EXPLAIN " + e["sql"])
        except Exception as err:
            bad += 1
            print(name, e["file"], e["sql"], str(err)[:120])
print(f"{total} examples checked, {bad} don't fit their table")
sys.exit(bool(bad))
