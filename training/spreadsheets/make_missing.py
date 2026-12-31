"""Write training questions that a file can't answer, so the model learns to say so.

Two kinds, about equal in number:
- a real question whose column has been taken out of the table, with nothing similar left
- a question about something common (price, phone number...) that the table never had

Usage: python make_missing.py [how many]     after make_examples.py
"""
import json, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import t2s
from make_examples import QUESTIONS, Table

# what is asked about: words that mean a table might have it after all
COMMON = {
    "price": "price cost amount dollar usd gbp fee revenue sales fare", "phone number": "phone tel contact", "email address": "email mail contact",
    "weight": "weight mass kg lb pound ton size", "height": "height tall elevation cm size", "colour": "colour color hue shade",
    "website": "website url link web site", "salary": "salary wage pay income earn revenue money", "opening time": "open hour time",
    "population": "population pop people inhabitants residents", "temperature": "temp degree weather celsius", "manager": "manager boss director coach head lead",
    "customer rating": "rating score star review vote grade", "delivery time": "deliver time duration day hour", "profit": "profit revenue sales income money earn gross",
    "distance": "distance km mile length far", "nationality": "nationality country nation origin birth", "discount": "discount price sale offer",
}
ASK = ["What is the average {a} of the {r}?", "Which of the {r} has the highest {a}?", "Show the {a} for each of the {r}", "List the {r} with their {a}",
       "How many {r} have {n} {a} above 50?"]
NUMBERS = {"price", "weight", "height", "salary", "population", "temperature", "customer rating", "delivery time", "profit", "distance", "discount"}
# If one of these is asked about, another in the same group could still answer it.
SAME = ["country nation state region code iso stcd county location place", "hometown birthplace birth born city place", "name title id",
        "age birth dob born death date year", "day week weekday month season quarter date time"]
SMALL = {"the", "of", "in", "per", "number", "for", "and", "is", "to", "a", "by", "at", "on", "with", "or"}


def words(s):
    return {re.sub(r"(ies|es|s)$", "", w) for w in re.findall(r"[a-z]+", s.lower()) if len(w) > 2 and w not in SMALL}


def related(a, b):
    """True if two sets share a word, or words that start alike (winning, winners)."""
    return any(x[:4] == y[:4] for x in a for y in b)


def without(schema, columns, gone):
    """The CREATE TABLE text with one column taken out."""
    starts = []
    at = schema.index("(")
    for c in columns:
        at = re.compile(r"(?<=[(\s])" + re.escape(f"{t2s.ident(c['name'])} {c['type']}")).search(schema, at).start()
        starts.append(at)
    parts = [schema[a:b] for a, b in zip(starts, starts[1:] + [len(schema)])]
    parts[-1] = parts[-1][:-2]                                    # the closing );
    keep = [p.removesuffix(", ") for p, c in zip(parts, columns) if c["name"] != gone]
    return schema[:starts[0]] + ", ".join(keep) + ");"


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    rng = random.Random(7)
    with open(os.path.join(HERE, "examples.json"), encoding="utf-8") as f:
        examples = json.load(f)
    by_file = {}
    for e in examples:
        by_file.setdefault(e["file"], []).append(e)
    with open(os.path.join(HERE, "describe.txt"), encoding="utf-8") as f:
        lines = {l.split("|")[0].strip(): l for l in f if l.strip() and l[0] != "#"}
    held_out = {t2s.same_question(l.split(" ||| ")[0]) for p in QUESTIONS + [os.path.join(HERE, "missing_questions.txt")] for l in open(p, encoding="utf-8") if " ||| " in l}
    taken, never = [], []
    for name, own in sorted(by_file.items()):
        T = Table(lines[name], rng)
        with open(os.path.join(HERE, "prepared", f"train-{name}.csv.json"), encoding="utf-8") as f:
            columns = json.load(f)["tidied"]["tables"][0]["columns"]
        if "\n" in T.schema:                                      # keep to files with one table
            continue
        seen = 0
        for e in rng.sample(own, len(own)):
            if seen == 3 or len(columns) < 4:
                break
            for c, said in rng.sample([x for k in "lcm" for x in T.role[k]], len([x for k in "lcm" for x in T.role[k]])):
                topic = words(c.replace("_", " ")) | words(said)
                if not topic or c in T.adds or re.match("total", said) or not re.search(rf"\b{re.escape(t2s.ident(c))}(?!\w)", e["sql"]) or said.lower() not in e["question"].lower():
                    continue
                schema = without(T.schema, columns, c)
                topic |= {w for g in SAME if related(topic, set(g.split())) for w in g.split()}
                if related(topic, words(re.sub(r"\W|_", " ", schema)) | words(T.rows)):
                    continue
                taken.append({"file": name, "pattern": "column taken out", "schema": schema, "question": e["question"], "sql": t2s.NOT_HERE})
                seen += 1
                break
        have = words(re.sub(r"\W|_", " ", T.schema)) | words(lines[name])
        topics = [a for a, near in COMMON.items() if not any(h.startswith(n) or n.startswith(h) for n in near.split() for h in have)]
        if re.search("records|entries|rows|results", T.rows):          # "the price of the records" is not a real question
            topics = []
        for a in rng.sample(topics, min(3, len(topics))):
            ask = rng.choice(ASK if a in NUMBERS else ASK[2:4])
            never.append({"file": name, "pattern": "never there", "schema": T.schema, "question": ask.format(a=a, r=T.rows, n="an" if a[0] in "aeiou" else "a"), "sql": t2s.NOT_HERE})
    rng.shuffle(taken)
    rng.shuffle(never)
    out = [e for e in taken[:want // 2] + never[:want // 2] if t2s.same_question(e["question"]) not in held_out]
    t2s.save_json(os.path.join(HERE, "missing_examples.json"), out)
    print(len(out), "examples from", len({e["file"] for e in out}), "files;", len(taken), "taken out and", len(never), "never there were possible")


if __name__ == "__main__":
    main()
