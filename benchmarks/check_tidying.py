"""Compare every tidied value with the raw file, read separately with Python's own CSV reader."""
import csv, glob, io, json, os, re, sys
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spreadsheets")
BLANK = {"", "#div/0!", "na", "n/a", "#n/a", "null", "none", "nan", "-", "--", "—", "–", "?", "nil", "n.a.", "missing", "unknown"}


def number(s):
    t = re.sub(r"[,$€£₹%\s]", "", s)
    if t.startswith("(") and t.endswith(")"):
        t = "-" + t[1:-1]
    try:
        return float(t)
    except ValueError:
        return None


bad = checked = 0
for path in sorted(glob.glob(os.path.join(ROOT, "prepared", "*.csv.json"))):
    group, name = os.path.basename(path)[:-5].split("-", 1)
    with open(os.path.join(ROOT, group, name), "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    rows = [r for r in csv.reader(io.StringIO(text)) if r][1:]
    with open(path, encoding="utf-8") as f:
        t = json.load(f)["tidied"]["tables"][0]
    if len(rows) != len(t["rows"]):
        print(f"{group}/{name}: {len(rows)} raw rows, {len(t['rows'])} kept"); bad += 1; continue
    for i, c in enumerate(t["columns"]):
        wrong = []
        for a, b in zip(rows, t["rows"]):
            s, v = (a[i] if i < len(a) else "").strip(), b[i]
            checked += 1
            if v is None:
                ok = s.lower() in BLANK
            elif c["type"] == "VARCHAR":
                ok = " ".join(s.split()).lower() == " ".join(v.split()).lower()
            elif c["type"] == "BOOLEAN":
                ok = s.lower() in (("true", "t", "yes", "y", "1") if v == "true" else ("false", "f", "no", "n", "0"))
            elif c["type"] in ("DATE", "TIMESTAMP"):
                y, m, d = map(int, v[:10].split("-"))
                n = [int(x) for x in re.findall(r"\d+", s)]
                ok = sorted(n[:3]) in (sorted([y, m, d]), sorted([y % 100, m, d])) or (len(n) == 2 and {n[0] % 100, n[1] % 100} == {y % 100, d})
            else:
                x = number(s)
                ok = x is not None and abs(x - float(v)) <= 1e-9 * max(1, abs(x))
            if not ok:
                wrong.append((s[:40], v))
        if wrong:
            bad += len(wrong); print(f"{group}/{name} {c['name']} {c['type']}: {len(wrong)} differ, e.g. {wrong[:3]}")
print(f"{checked} values checked, {bad} wrong")
