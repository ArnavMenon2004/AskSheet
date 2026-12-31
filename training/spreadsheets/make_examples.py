"""Write training questions about real spreadsheets, from describe.txt and the prepared files.

Every question comes from a pattern, so its SQL is right by construction as long as describe.txt
describes the column properly. A question is dropped if its answer is empty, blank or a tie.

Usage: python make_examples.py [questions per file]
"""
import datetime, json, os, random, re, sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import t2s

TESTS = os.path.join(HERE, "..", "..", "benchmarks", "spreadsheets")
QUESTIONS = [os.path.join(HERE, "practice_questions.txt"), os.path.join(TESTS, "tuning_questions.txt"), os.path.join(TESTS, "locked_questions.txt")]
BLANK = {None, "", "NA", "N/A", "n/a", "na", "-", "Unknown", "unknown", "None", "NULL", "NaN"}


def plural(w):
    odd = {"woman": "women", "person": "people", "media": "media", "species": "species", "day of the week": "days of the week"}
    if w in odd:
        return odd[w]
    m = re.match(r"(.+?) ((?:of|per|for|in) .+)$", w)      # places of birth, not place of births
    if m:
        return plural(m[1]) + " " + m[2]
    if re.search(r"(s|data|status|series|people)$", w) and not re.search(r"(ss|us)$", w):
        return w
    if re.search(r"(ch|sh|ss|x|us)$", w):
        return w + "es"
    return w[:-1] + "ies" if re.search(r"[^aeiou]y$", w) else w + "s"


def an(w):
    return ("an " if re.match(r"[aeio]|IMDb|AI|R&D|HP", w) else "a ") + w


def lit(v):
    return "'" + v.replace("'", "''") + "'" if isinstance(v, str) else str(v)


class Table:
    def __init__(self, line, rng):
        p = [x.strip() for x in line.split("|")]
        self.file, self.rows, self.rng = p[0], p[1], rng
        with open(os.path.join(HERE, "prepared", f"train-{p[0]}.csv.json"), encoding="utf-8") as f:
            data = json.load(f)["tidied"]
        self.schema, self.con = data["schema"], t2s.make_database(data["tables"])
        self.t = t2s.ident(data["tables"][0]["name"])
        self.types = {c["name"]: c["type"] for c in data["tables"][0]["columns"]}
        self.role = {k: [] for k in "lcmydb"}
        self.adds = set()
        for part in filter(None, p[2:]):
            k, cols = part.split(":", 1)
            for x in cols.split(","):
                c, words = x.split("=", 1) if "=" in x else (x, x.replace("_", " "))
                if c[0] == "+":
                    c = c[1:]
                    self.adds.add(c)
                self.role[k].append((c, words))
        self.n = self.one(f"SELECT count(*) FROM {self.t}")
        self.unique = {c for k in "ly" for c, _ in self.role[k]
                       if self.one(f"SELECT count(*) = count(DISTINCT {t2s.ident(c)}) FROM {self.t}")}
        self.common = {}
        for c, _ in self.role["c"] + self.role["l"]:
            i = t2s.ident(c)
            self.common[c] = [(v, n) for v, n in self.all(
                f"SELECT {i}, count(*) FROM {self.t} WHERE {i} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 400")
                if v not in BLANK and len(str(v)) <= 40 and "\n" not in str(v)]
            # Where cells hold lists, "genre Drama" could mean Drama alone or any list with it. Don't ask.
            texts = [v for v, _ in self.common[c] if isinstance(v, str)]
            lists = [v for v in texts if re.search(r"[A-Za-z)][,;/] ?[A-Za-z]", v)]
            if len(lists) * 10 > len(texts):
                joined = "\n".join(lists).lower()
                self.common[c] = [(v, n) for v, n in self.common[c] if not isinstance(v, str) or v in lists or v.lower() not in joined]

    def all(self, sql):
        return self.con.execute(sql).fetchall()

    def one(self, sql):
        return self.all(sql)[0][0]

    def pick(self, k, but=(), need=1):
        r = [x for x in self.role[k] if x[0] not in but]
        if len(r) < need:
            raise LookupError
        return self.rng.choice(r)

    def cat(self, most=10**9, but=()):
        r = [x for x in self.role["c"] if x[0] not in but and 2 <= len(self.common[x[0]]) <= most]
        if not r:
            raise LookupError
        return self.rng.choice(r)

    def value(self, c, least=1):
        """A value of a column: how a person might type it, and how the data has it."""
        r = [v for v, n in self.common[c] if n >= least]
        if not r:
            raise LookupError
        v = self.rng.choice(r[:3] if self.rng.random() < 0.4 else r[:40])
        said = str(v)
        # A different spelling is only fair if the model is shown the real one.
        if isinstance(v, str) and v in [x for x, _ in self.common[c]][:3] and v in self.schema and self.rng.random() < 0.35:
            said = v.lower()
        return said, lit(v)

    def level(self, m):
        """A round number that splits a column."""
        i = t2s.ident(m)
        q = self.rng.choice((0.5, 0.75, 0.9, 0.95))
        x = self.one(f"SELECT quantile_cont({i}, {q}) FROM {self.t}")
        if x is None or not x:
            raise LookupError
        x = float(x)
        digits = len(str(int(abs(x))))
        x = round(x, 1) if abs(x) < 20 else round(x, 1 - digits if digits > 2 else -1)
        return int(x) if x == int(x) else x

    def no_tie(self, tail, order, k):
        """The first k results are clear: no tie with the next one and no blanks."""
        r = [x[0] for x in self.all(f"SELECT {order.replace(' DESC', '')} {tail} ORDER BY {order} LIMIT {k + 1}")]
        if len(r) < k or None in r[:k] or (len(r) > k and r[k] == r[k - 1]):
            raise LookupError


AGG = {"AVG": ("average", "mean"), "SUM": ("total",), "MAX": ("highest", "maximum", "largest"), "MIN": ("lowest", "minimum", "smallest")}


def agg(T, m):
    a = T.rng.choice(["AVG", "AVG", "MAX", "MIN"] + ["SUM"] * 3 * (m in T.adds))
    return a, T.rng.choice(AGG[a])


def shown(m):
    """'total points' reads better than 'total total points'."""
    return re.sub(r"^(total|average|mean|maximum|minimum|highest|lowest) ", "", m)


# ---------- patterns: each returns a list of wordings and the query ----------
def count_where(T):
    c, w = T.cat(); s, v = T.value(c); N = T.rows
    return [f"How many {N} have the {w} {s}?", f"How many {N} are there where the {w} is {s}?", f"Number of {N} with {w} {s}",
            f"Count the {N} whose {w} is {s}"], f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(c)} = {v}"

def count_two(T):
    c, w = T.cat(60); c2, w2 = T.cat(60, (c,)); s, v = T.value(c, 3); s2, v2 = T.value(c2, 3); N = T.rows
    return [f"How many {N} have the {w} {s} and the {w2} {s2}?", f"Number of {N} where {w} is {s} and {w2} is {s2}"], \
        f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(c)} = {v} AND {t2s.ident(c2)} = {v2}"

def count_not(T):
    c, w = T.cat(30); s, v = T.value(c, 2)
    if T.one(f"SELECT count(*) FROM {T.t} WHERE {t2s.ident(c)} IS NULL"):
        raise LookupError
    return [f"How many {T.rows} have a {w} other than {s}?", f"How many {T.rows} are there where the {w} is not {s}?"], \
        f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(c)} <> {v}"

def distinct(T):
    c, w = T.cat() if T.rng.random() < .8 or not T.role["l"] else T.pick("l")
    if c in T.unique: raise LookupError
    return [f"How many different {plural(w)} are there?", f"How many unique {plural(w)} are in the data?", f"Number of distinct {plural(w)}"], \
        f"SELECT COUNT(DISTINCT {t2s.ident(c)}) FROM {T.t}"

def values_of(T):
    c, w = T.cat(40); i = t2s.ident(c)
    return [f"What are the different {plural(w)}?", f"List all the {plural(w)} once each", f"Which {plural(w)} appear in the data?"], \
        f"SELECT DISTINCT {i} FROM {T.t} WHERE {i} IS NOT NULL"

def count_by(T):
    c, w = T.cat(80); i = t2s.ident(c); N = T.rows
    sql = f"SELECT {i}, COUNT(*) FROM {T.t} GROUP BY {i}"
    r = T.rng.random()
    if r < .4:
        return [f"How many {N} are there for each {w}?", f"Number of {N} by {w}", f"Count of {N} per {w}", f"Show how many {N} each {w} has"], sql
    if r < .85:
        return [f"How many {N} does each {w} have, most first?", f"Number of {N} by {w}, highest first", f"{N} per {w}, from most to fewest",
                f"Rank every {w} by its number of {N}"], sql + " ORDER BY COUNT(*) DESC"
    return [f"Number of {N} per {w}, fewest first", f"How many {N} for each {w}? Sort from lowest to highest"], sql + " ORDER BY COUNT(*)"

def most_rows(T):
    c, w = T.cat(); i = t2s.ident(c); N = T.rows; k = T.rng.choice((1, 1, 1, 3, 5, 10))
    tail = f"FROM {T.t} GROUP BY {i}"
    T.no_tie(tail, "COUNT(*) DESC", k)
    if k == 1:
        return [f"Which {w} has the most {N}?", f"What is the most common {w}?", f"Which {w} appears most often?"], f"SELECT {i} {tail} ORDER BY COUNT(*) DESC LIMIT 1"
    if T.rng.random() < .5:
        return [f"Top {k} {plural(w)} by number of {N}, with the counts", f"Which {k} {plural(w)} have the most {N}, and how many each?"], \
            f"SELECT {i}, COUNT(*) {tail} ORDER BY COUNT(*) DESC LIMIT {k}"
    return [f"Which {k} {plural(w)} have the most {N}?", f"Top {k} {plural(w)} by number of {N}"], f"SELECT {i} {tail} ORDER BY COUNT(*) DESC LIMIT {k}"

def having(T):
    c, w = T.cat(); i = t2s.ident(c); ns = [n for _, n in T.common[c]]
    k = T.rng.choice([x for x in (2, 3, 5, 10, 20, 50, 100, 200, 500) if 1 < sum(n > x for n in ns) <= 30] or [None])
    if k is None: raise LookupError
    if T.rng.random() < .5:
        return [f"Which {plural(w)} have more than {k} {T.rows}?", f"List the {plural(w)} with over {k} {T.rows}"], \
            f"SELECT {i} FROM {T.t} GROUP BY {i} HAVING COUNT(*) > {k}"
    return [f"Which {plural(w)} have at least {k} {T.rows}?", f"{plural(w)} with {k} or more {T.rows}"], f"SELECT {i} FROM {T.t} GROUP BY {i} HAVING COUNT(*) >= {k}"

def overall(T):
    m, w = T.pick("m"); a, s = agg(T, m)
    return [f"What is the {s} {shown(w)}?", f"What's the {s} {shown(w)} across all {T.rows}?", f"{s} {shown(w)}"], f"SELECT {a}({t2s.ident(m)}) FROM {T.t}"

def overall_where(T):
    m, w = T.pick("m"); a, s = agg(T, m); c, cw = T.cat(); said, v = T.value(c, 2)
    return [f"What is the {s} {shown(w)} for {T.rows} with the {cw} {said}?", f"{s} {shown(w)} where the {cw} is {said}",
            f"What was the {s} {shown(w)} when the {cw} is {said}?"], f"SELECT {a}({t2s.ident(m)}) FROM {T.t} WHERE {t2s.ident(c)} = {v}"

def agg_by(T):
    m, w = T.pick("m"); a, s = agg(T, m); c, cw = T.cat(60); i, e = t2s.ident(c), f"{a}({t2s.ident(m)})"; w = shown(w)
    sql = f"SELECT {i}, {e} FROM {T.t} GROUP BY {i}"
    if T.rng.random() < .45:
        return [f"What is the {s} {w} for each {cw}?", f"{s} {w} by {cw}", f"Show the {s} {w} per {cw}", f"Compare the {s} {w} of each {cw}"], sql
    if T.rng.random() < .75:
        return [f"{s} {w} by {cw}, highest first", f"What is the {s} {w} for each {cw}, from highest to lowest?", f"Rank every {cw} by {s} {w}, highest first"], sql + f" ORDER BY {e} DESC"
    return [f"{s} {w} by {cw}, lowest first", f"Show the {s} {w} of every {cw}, starting with the lowest"], sql + f" ORDER BY {e}"

def agg_two(T):
    m, w = T.pick("m"); c, cw = T.cat(40); i = t2s.ident(c)
    return [f"Show the number of {T.rows} and the average {shown(w)} for each {cw}", f"For each {cw}, how many {T.rows} are there and what is the average {shown(w)}?"], \
        f"SELECT {i}, COUNT(*), AVG({t2s.ident(m)}) FROM {T.t} GROUP BY {i}"

def best_group(T):
    m, w = T.pick("m"); a = T.rng.choice(["AVG"] + ["SUM"] * 2 * (m in T.adds)); s = AGG[a][0]; c, cw = T.cat(); i = t2s.ident(c); e = f"{a}({t2s.ident(m)})"
    up = T.rng.random() < .3; k = 1 if up else T.rng.choice((1, 1, 3, 5)); order = e + ("" if up else " DESC")
    tail = f"FROM {T.t} GROUP BY {i}"; T.no_tie(tail, order, k); w = shown(w); hi = "lowest" if up else "highest"
    q = [f"Which {cw} has the {hi} {s} {w}?", f"What {cw} has the {hi} {s} {w}?"] if k == 1 else [f"Which {k} {plural(cw)} have the {hi} {s} {w}?", f"Top {k} {plural(cw)} by {s} {w}"]
    return q, f"SELECT {i} {tail} ORDER BY {order} LIMIT {k}"

def group_level(T):
    m, w = T.pick("m"); c, cw = T.cat(80); i = t2s.ident(c); e = f"AVG({t2s.ident(m)})"; x = T.level(m)
    if not 1 <= T.one(f"SELECT count(*) FROM (SELECT 1 FROM {T.t} GROUP BY {i} HAVING {e} > {x})") <= 30: raise LookupError
    return [f"Which {plural(cw)} have an average {shown(w)} above {x}?", f"{plural(cw)} where the average {shown(w)} is over {x}"], f"SELECT {i} FROM {T.t} GROUP BY {i} HAVING {e} > {x}"

def best_row(T):
    l, lw = T.pick("l"); m, w = T.pick("m"); where = said = ""
    if T.role["c"] and T.rng.random() < .4:
        c, cw = T.cat(); s, v = T.value(c, 4); where = f" WHERE {t2s.ident(c)} = {v}"; said = T.rng.choice((f" where the {cw} is {s}", f" among {T.rows} with {cw} {s}"))
    up = T.rng.random() < .3; order = t2s.ident(m) + ("" if up else " DESC"); hi = "lowest" if up else "highest"
    k = T.rng.choice((1, 1, 1, 3, 5, 10)); tail = f"FROM {T.t}{where}"; T.no_tie(tail, order, k); i = t2s.ident(l)
    if k > 1 and l not in T.unique:
        r = T.all(f"SELECT {i} {tail} ORDER BY {order} LIMIT {k}")
        if len(set(r)) < k: raise LookupError
    if k == 1:
        q = [f"Which {lw} has the {hi} {w}{said}?", f"What is the {lw} with the {hi} {w}{said}?"]
        if T.rng.random() < .25:
            return [x[:-1] + ", and what is it?" if not said else f"Show the {lw} with the {hi} {w}{said}, and its {w}" for x in q], f"SELECT {i}, {t2s.ident(m)} {tail} ORDER BY {order} LIMIT 1"
        return q, f"SELECT {i} {tail} ORDER BY {order} LIMIT 1"
    if T.rng.random() < .5:
        return [f"Show the {k} {plural(lw)} with the {hi} {w}{said}, and their {w}", f"{k} {plural(lw)} with the {hi} {w}{said}, including the {w}"], \
            f"SELECT {i}, {t2s.ident(m)} {tail} ORDER BY {order} LIMIT {k}"
    return [f"Which {k} {plural(lw)} have the {hi} {w}{said}?", f"{'Bottom' if up else 'Top'} {k} {plural(lw)} by {w}{said}"], f"SELECT {i} {tail} ORDER BY {order} LIMIT {k}"

def second(T):
    l, lw = T.pick("l"); m, w = T.pick("m"); tail = f"FROM {T.t}"; o = t2s.ident(m) + " DESC"
    T.no_tie(tail, o, 1); T.no_tie(tail, o, 2)
    return [f"Which {lw} has the second highest {w}?"], f"SELECT {t2s.ident(l)} {tail} ORDER BY {o} LIMIT 1 OFFSET 1"

def count_level(T):
    m, w = T.pick("m"); x = T.level(m); i = t2s.ident(m); op, s = T.rng.choice(((">", "above"), (">", "over"), (">", "of more than"), ("<", "below"), ("<", "under"), (">=", "of at least"), ("<=", "of at most")))
    return [f"How many {T.rows} have {an(w)} {s} {x}?", f"Number of {T.rows} with {an(w)} {s} {x}"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} {op} {x}"

def count_between(T):
    m, w = T.pick("m"); a, b = sorted((T.level(m), T.level(m)))
    if a == b: raise LookupError
    return [f"How many {T.rows} have {an(w)} between {a} and {b}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(m)} BETWEEN {a} AND {b}"

def short_list(T, l, where):
    i = t2s.ident(l); n = T.one(f"SELECT count(DISTINCT {i}) FROM {T.t} WHERE {where}")
    if not 1 <= n <= 60: raise LookupError
    return f"SELECT {'' if l in T.unique else 'DISTINCT '}{i} FROM {T.t} WHERE {where}"

def list_level(T):
    l, lw = T.pick("l"); m, w = T.pick("m"); x = T.level(m); up = T.rng.random() < .7
    return [f"Which {plural(lw)} have {an(w)} {'above' if up else 'below'} {x}?", f"List the {plural(lw)} with {an(w)} {'over' if up else 'under'} {x}"], \
        short_list(T, l, f"{t2s.ident(m)} {'>' if up else '<'} {x}")

def list_where(T):
    l, lw = T.pick("l"); c, w = T.cat(); s, v = T.value(c)
    return [f"Which {plural(lw)} have the {w} {s}?", f"List the {plural(lw)} where the {w} is {s}", f"Show all {plural(lw)} with {w} {s}"], short_list(T, l, f"{t2s.ident(c)} = {v}")

def list_both(T):
    l, lw = T.pick("l"); c, w = T.cat(); s, v = T.value(c, 3); m, mw = T.pick("m"); x = T.level(m)
    return [f"Which {plural(lw)} with {w} {s} have {an(mw)} over {x}?", f"List the {plural(lw)} where the {w} is {s} and the {mw} is above {x}"], \
        short_list(T, l, f"{t2s.ident(c)} = {v} AND {t2s.ident(m)} > {x}")

def percent(T):
    c, w = T.cat(); s, v = T.value(c, 3); i = t2s.ident(c)
    return [f"What percentage of {T.rows} have the {w} {s}?", f"What percent of {T.rows} have {w} {s}?", f"Share of {T.rows} where the {w} is {s}, as a percentage"], \
        f"SELECT 100.0 * COUNT(*) FILTER (WHERE {i} = {v}) / COUNT(*) FROM {T.t}"

def percent_sum(T):
    m, w = T.pick("m"); c, cw = T.cat(); s, v = T.value(c, 1); i = t2s.ident(m)
    if m not in T.adds: raise LookupError
    return [f"What percentage of the total {shown(w)} comes from {cw} {s}?"], f"SELECT 100.0 * SUM({i}) FILTER (WHERE {t2s.ident(c)} = {v}) / SUM({i}) FROM {T.t}"

def missing(T):
    k = T.rng.choice([k for k in "lcmd" if T.role[k]]); c, w = T.pick(k); i = t2s.ident(c)
    if not T.one(f"SELECT count(*) FROM {T.t} WHERE {i} IS NULL"): raise LookupError
    return [f"How many {T.rows} have no {w}?" if k != "m" else f"How many {T.rows} have a blank {w}?", f"How many {T.rows} are missing the {w}?", f"For how many {T.rows} is the {w} blank?"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} IS NULL"

def above_average(T):
    m, w = T.pick("m"); i = t2s.ident(m)
    return [f"How many {T.rows} have {an(w)} above the average?", f"How many {T.rows} are above average for {w}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} > (SELECT AVG({i}) FROM {T.t})"

def compare(T):
    m, w = T.pick("m"); c, cw = T.cat(60); i = t2s.ident(c); s, v = T.value(c, 2); s2, v2 = T.value(c, 2)
    if v == v2: raise LookupError
    return [f"What is the average {shown(w)} for the {plural(cw)} {s} and {s2}?", f"Compare the average {shown(w)} of {s} and {s2}"], f"SELECT {i}, AVG({t2s.ident(m)}) FROM {T.t} WHERE {i} IN ({v}, {v2}) GROUP BY {i}"

def lookup(T):
    l, lw = T.pick("l"); c, w = T.pick("m") if T.role["m"] and T.rng.random() < .6 else T.cat()
    v = T.rng.choice(T.common[l] or [(None, 0)]); i = t2s.ident(l)
    if v[1] != 1 or not isinstance(v[0], str): raise LookupError
    return [f"What is the {w} of {v[0]}?", f"What is the {w} for {v[0]}?", f"Find the {w} of the {lw} {v[0]}"], f"SELECT {t2s.ident(c)} FROM {T.t} WHERE {i} = {lit(v[0])}"

def contains(T):
    l, lw = T.pick("l")
    words = [x for v, _ in T.common[l] if isinstance(v, str) for x in re.findall(r"[A-Za-z]{4,}", v)]
    if not words: raise LookupError
    x = T.rng.choice(words).lower()
    return [f"How many {T.rows} have the word {x} in the {lw}?", f"How many {T.rows} have {an(lw)} containing \"{x}\"?"], f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(l)} ILIKE '%{x}%'"

def flag(T):
    b, w = T.pick("b"); i = t2s.ident(b); isb = T.types[b] == "BOOLEAN"; yes = i if isb else f"{i} = 1"; r = T.rng.random()
    if r < .35: return [f"How many {T.rows} {w}?", f"Number of {T.rows} that {w}"], f"SELECT COUNT(*) FROM {T.t} WHERE {yes}"
    if r < .55: return [f"What percentage of {T.rows} {w}?"], f"SELECT 100.0 * COUNT(*) FILTER (WHERE {yes}) / COUNT(*) FROM {T.t}"
    if r < .75:
        c, cw = T.cat(60); return [f"How many {T.rows} {w} for each {cw}?", f"By {cw}, how many {T.rows} {w}?"], f"SELECT {t2s.ident(c)}, COUNT(*) FROM {T.t} WHERE {yes} GROUP BY {t2s.ident(c)}"
    if r < .9:
        c, cw = T.cat(); s, v = T.value(c, 3); return [f"How many {T.rows} with {cw} {s} {w}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {t2s.ident(c)} = {v} AND {yes}"
    l, lw = T.pick("l"); return [f"Which {plural(lw)} {w}?"], short_list(T, l, yes)

def years(T):
    y, _ = T.pick("y"); i = t2s.ident(y); N = T.rows; ys = [x[0] for x in T.all(f"SELECT DISTINCT {i} FROM {T.t} WHERE {i} IS NOT NULL ORDER BY 1")]
    if len(ys) < 3: raise LookupError
    a = T.rng.choice(ys[1:-1]); b = T.rng.choice([v for v in ys if v > a]); r = T.rng.random(); single = y in T.unique
    span, said = T.rng.choice(((f"{i} >= {a}", f"since {a}"), (f"{i} >= {a}", f"from {a} onwards"), (f"{i} > {a}", f"after {a}"), (f"{i} < {b}", f"before {b}"),
                               (f"{i} BETWEEN {a} AND {b}", f"between {a} and {b}"), (f"{i} BETWEEN {a} AND {b}", f"from {a} to {b}")))
    if r < .5 and T.role["m"]:
        m, w = T.pick("m"); k = t2s.ident(m); f, s = agg(T, m); w0, w = w, shown(w)
        if single:
            z = T.rng.randrange(5)
            if z == 0: return [f"What was the {w0} in {a}?", f"How much was the {w0} in {a}?"], f"SELECT {k} FROM {T.t} WHERE {i} = {a}"
            if z == 1:
                T.no_tie(f"FROM {T.t}", k + " DESC", 1); return [f"Which year had the highest {w0}?", f"In which year was the {w0} highest?"], f"SELECT {i} FROM {T.t} ORDER BY {k} DESC LIMIT 1"
            if z == 2: return [f"Show the {w0} for each year {said}", f"{w0} by year {said}"], f"SELECT {i}, {k} FROM {T.t} WHERE {span} ORDER BY {i}"
            if z == 3: return [f"What was the average {w} per decade?", f"Average {w} by decade"], f"SELECT {i} // 10 * 10 AS decade, AVG({k}) FROM {T.t} GROUP BY 1 ORDER BY 1"
            return [f"What was the {s} {w} {said}?"], f"SELECT {f}({k}) FROM {T.t} WHERE {span}"
        z = T.rng.randrange(4)
        if z == 0: return [f"What was the {s} {w} in {a}?", f"{s} {w} in {a}"], f"SELECT {f}({k}) FROM {T.t} WHERE {i} = {a}"
        if z == 1: return [f"What was the {s} {w} each year?", f"{s} {w} by year, in order", f"Show how the {s} {w} changed over the years"], f"SELECT {i}, {f}({k}) FROM {T.t} GROUP BY {i} ORDER BY {i}"
        if z == 2:
            f = "SUM" if m in T.adds else "AVG"; T.no_tie(f"FROM {T.t} GROUP BY {i}", f"{f}({k}) DESC", 1)
            return [f"Which year had the highest {AGG[f][0]} {w}?"], f"SELECT {i} FROM {T.t} GROUP BY {i} ORDER BY {f}({k}) DESC LIMIT 1"
        return [f"What was the {s} {w} {said}?"], f"SELECT {f}({k}) FROM {T.t} WHERE {span}"
    if single: raise LookupError
    z = T.rng.randrange(7)
    if z == 0: return [f"How many {N} were there in {a}?", f"Number of {N} in {a}"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} = {a}"
    if z == 1: return [f"How many {N} were there each year?", f"Number of {N} by year, in order", f"{N} per year"], f"SELECT {i}, COUNT(*) FROM {T.t} GROUP BY {i} ORDER BY {i}"
    if z == 2:
        T.no_tie(f"FROM {T.t} GROUP BY {i}", "COUNT(*) DESC", 1); return [f"Which year had the most {N}?"], f"SELECT {i} FROM {T.t} GROUP BY {i} ORDER BY COUNT(*) DESC LIMIT 1"
    if z == 3: return [f"How many {N} were there {said}?", f"Number of {N} {said}"], f"SELECT COUNT(*) FROM {T.t} WHERE {span}"
    if z == 4: return [f"How many {N} were there per decade?", f"Number of {N} by decade"], f"SELECT {i} // 10 * 10 AS decade, COUNT(*) FROM {T.t} GROUP BY 1 ORDER BY 1"
    c, cw = T.cat(60); s, v = T.value(c, 3); j = t2s.ident(c)
    if z == 5: return [f"How many {N} with {cw} {s} were there {said}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {j} = {v} AND {span}"
    return [f"How many {N} did each {cw} have {said}?", f"Number of {N} by {cw} {said}, most first"][:1], f"SELECT {j}, COUNT(*) FROM {T.t} WHERE {span} GROUP BY {j}"

MONTHS = "January February March April May June July August September October November December".split()

def dates(T):
    d, w = T.pick("d"); i = t2s.ident(d); N = T.rows; r = [x[0] for x in T.all(f"SELECT {i} FROM {T.t} WHERE {i} IS NOT NULL ORDER BY hash({i}) LIMIT 50")]
    x = T.rng.choice(r); a = x.replace(day=1); nxt = datetime.date(a.year + a.month // 12, a.month % 12 + 1, 1); first = datetime.date(a.year, a.month, 1)
    birth = d in ("dob", "birthday", "birth_date"); verb = "were born" if birth else "were there"
    month = f"{i} >= '{first}' AND {i} < '{nxt}'"; year = f"{i} >= '{a.year}-01-01' AND {i} < '{a.year + 1}-01-01'"; z = T.rng.randrange(9)
    if z == 0: return [f"How many {N} {verb} in {MONTHS[a.month - 1]} {a.year}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {month}"
    if z == 1: return [f"How many {N} {verb} in {a.year}?"], f"SELECT COUNT(*) FROM {T.t} WHERE {year}"
    if z == 2: return [f"How many {N} {verb} each month in {a.year}?", f"Number of {N} per month in {a.year}" if not birth else f"Births per month in {a.year}"], \
        f"SELECT date_trunc('month', {i}) AS month, COUNT(*) FROM {T.t} WHERE {year} GROUP BY 1 ORDER BY 1"
    if z == 3: return [f"How many {N} {verb} each year?", f"{N} per year, in order"][:1 if birth else 2], f"SELECT year({i}) AS year, COUNT(*) FROM {T.t} WHERE {i} IS NOT NULL GROUP BY 1 ORDER BY 1"
    if z == 4 and T.role["m"] and not birth:
        m, mw = T.pick("m"); f, s = agg(T, m); return [f"{s} {shown(mw)} by month", f"What was the {s} {shown(mw)} each month, in order?"], \
            f"SELECT date_trunc('month', {i}) AS month, {f}({t2s.ident(m)}) FROM {T.t} WHERE {i} IS NOT NULL GROUP BY 1 ORDER BY 1"
    if z == 5 and T.role["m"] and not birth:
        m, mw = T.pick("m"); f, s = agg(T, m); return [f"What was the {s} {shown(mw)} in {a.year}?"], f"SELECT {f}({t2s.ident(m)}) FROM {T.t} WHERE {year}"
    if z == 6 and T.role["l"]:
        l, lw = T.pick("l"); up = T.rng.random() < .5; o = i + ("" if up else " DESC"); T.no_tie(f"FROM {T.t}", o, 1)
        s = ("oldest" if up else "youngest") if birth else ("earliest" if up else "most recent"); return [f"What is the {s} {lw}?", f"Which {lw} is the {s}?"], f"SELECT {t2s.ident(l)} FROM {T.t} ORDER BY {o} LIMIT 1"
    if z == 7 and T.role["l"]:
        l, lw = T.pick("l"); return [f"Which {plural(lw)} {'were born' if birth else 'are'} from {MONTHS[a.month - 1]} {a.year}?" if not birth else f"Which {plural(lw)} were born in {MONTHS[a.month - 1]} {a.year}?"], short_list(T, l, month)
    return [f"How many {N} {verb} since {a.year}?", f"How many {N} {verb} from {a.year} onwards?"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} >= '{a.year}-01-01'"

PLACE = re.compile(r"^(host |birth )?(country|city|state|region|continent|county|suburb|location|area|site)$")

def said_shortly(T):
    """A value whose column goes without saying, because it is a place or the model is shown it."""
    c, w = T.cat(); s, v = T.value(c, 2)
    if v[0] != "'" or len(s) < 4 or not (PLACE.match(w) or re.search(re.escape(v[1:-1]) + r"[,\s]", T.schema)):
        raise LookupError
    return t2s.ident(c), v, s, "in" if PLACE.match(w) else "for"

def short_agg(T):
    i, v, s, prep = said_shortly(T); m, w = T.pick("m"); a, x = agg(T, m); w = shown(w)
    return [f"What is the {x} {w} {prep} {s}?", f"{x} {w} {prep} {s}", f"What's the {x} {w} {prep} {s}?"], f"SELECT {a}({t2s.ident(m)}) FROM {T.t} WHERE {i} = {v}"

def short_count(T):
    i, v, s, prep = said_shortly(T)
    return [f"How many {T.rows} are there {prep} {s}?", f"Number of {T.rows} {prep} {s}"], f"SELECT COUNT(*) FROM {T.t} WHERE {i} = {v}"

def short_best(T):
    i, v, s, prep = said_shortly(T); l, lw = T.pick("l"); m, w = T.pick("m"); tail = f"FROM {T.t} WHERE {i} = {v}"; o = t2s.ident(m) + " DESC"
    T.no_tie(tail, o, 1)
    return [f"Which {lw} has the highest {w} {prep} {s}?", f"{prep} {s}, which {lw} has the highest {w}?"], f"SELECT {t2s.ident(l)} {tail} ORDER BY {o} LIMIT 1"

def how_many_total(T):
    """'How many goals' adds a column up, while 'how many matches' counts rows."""
    m, w = T.pick("m"); i = t2s.ident(m)
    if m not in T.adds or not re.search(r"s$", w) or re.search(r" (in|of) ", w): raise LookupError
    if T.rng.random() < .5: return [f"How many {w} are there in total?", f"How many {w} are there altogether?"], f"SELECT SUM({i}) FROM {T.t}"
    c, cw = T.cat(60); j = t2s.ident(c)
    return [f"How many {w} are there for each {cw}?", f"How many {w} does each {cw} have in total?"], f"SELECT {j}, SUM({i}) FROM {T.t} GROUP BY {j}"

PATTERNS = {short_agg: 4, short_count: 3, short_best: 2, how_many_total: 2, count_where: 3, count_two: 2, count_not: 1, distinct: 2, values_of: 1, count_by: 5, most_rows: 4, having: 2, overall: 3, overall_where: 4, agg_by: 7, agg_two: 1, best_group: 5,
            group_level: 2, best_row: 6, second: 1, count_level: 3, count_between: 1, list_level: 2, list_where: 2, list_both: 2, percent: 2, percent_sum: 1, missing: 2,
            above_average: 1, compare: 1, lookup: 3, contains: 1, flag: 4, years: 9, dates: 9}


def say(q, rng):
    q = re.sub(r"\s+", " ", q).strip()
    q = re.sub(r"\ba (?=[aeioAEIO](?!ne\b|ur))", "an ", q)
    q = q[0].upper() + q[1:]
    r = rng.random()
    if r < .08: return q[0].lower() + q[1:].rstrip("?")
    if r < .12 and q.endswith("?"): return "Can you tell me: " + q[0].lower() + q[1:]
    return q


def examples(job):
    line, want = job
    rng = random.Random(line.split("|")[0])
    T = Table(line, rng)
    if len(T.schema) > 4000:
        return []
    out, asked, used = [], set(), {}
    names, weights = list(PATTERNS), list(PATTERNS.values())
    for _ in range(want * 12):
        if len(out) >= want:
            break
        p = rng.choices(names, weights)[0]
        if used.get(p, 0) >= max(2, want // 8):
            continue
        try:
            wordings, sql = p(T)
            rows = t2s.run_select(T.con, sql)
        except (LookupError, ValueError):
            continue
        rows = rows[0] if isinstance(rows, tuple) else rows
        first = rows[0] if rows else ()
        if not rows or all(v is None for r in rows for v in r) or (len(rows) == 1 and (first[0] in BLANK or first[0] == 0)):
            continue
        q = say(rng.choice(wordings), rng)
        if sql in asked or q.lower() in asked:
            continue
        asked |= {sql, q.lower()}
        used[p] = used.get(p, 0) + 1
        out.append({"file": T.file, "pattern": p.__name__, "schema": T.schema, "question": q, "sql": sql})
    return out


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 32
    dropped = set(json.load(open(os.path.join(HERE, "dropped.json"))))
    with open(os.path.join(HERE, "describe.txt"), encoding="utf-8") as f:
        lines = [l for l in f if l.strip() and l[0] != "#" and l.split("|")[0].strip() + ".csv" not in dropped]
    with ProcessPoolExecutor(5) as pool:
        out = [e for r in pool.map(examples, [(l, want) for l in lines]) for e in r]
    held_out = {t2s.same_question(l.split(" ||| ")[0]) for f in QUESTIONS for l in open(f, encoding="utf-8") if " ||| " in l}
    out = [e for e in out if t2s.same_question(e["question"]) not in held_out]
    t2s.save_json(os.path.join(HERE, "examples.json"), out)
    import collections
    print(len(out), "examples from", len({e["file"] for e in out}), "files")
    print(collections.Counter(e["pattern"] for e in out).most_common())
    few = collections.Counter(e["file"] for e in out)
    print("under 20:", [(k, v) for k, v in few.items() if v < 20])


if __name__ == "__main__":
    main()
