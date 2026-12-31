"""Write training questions aimed at the kinds of mistake run 5 still made on the practice spreadsheets.

Same idea as make_examples.py (patterns over described columns, SQL right by construction), but about:
things that repeat, percentages inside a group, cells that hold lists, dates and years, zero against blank,
sums and gaps of two columns, and columns with look-alike names. The wording is looser, more like people type.

Usage: python make_targeted.py [questions per file]      after make_examples.py
"""
import json, os, random, re, sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import t2s
from make_examples import AGG, BLANK, MONTHS, QUESTIONS, Table, agg, an, lit, plural, say, short_list, shown

q = t2s.ident


class Table2(Table):
    """Half of the time, prefers a column whose name looks like another column's."""
    def __init__(self, *a):
        super().__init__(*a)
        parts = {c: {w for w in re.split(r"[_\d]+", c.lower()) if len(w) > 2} for c in self.types}
        self.alike = {c for c in parts if any(o != c and parts[c] & parts[o] for o in parts)}

    def prefer(self, r):
        near = [x for x in r if x[0] in self.alike]
        return near if near and self.rng.random() < .5 else r

    def pick(self, k, but=(), need=1):
        r = [x for x in self.role[k] if x[0] not in but]
        if len(r) < need or not r: raise LookupError
        return self.rng.choice(self.prefer(r))

    def cat(self, most=10**9, but=()):
        r = [x for x in self.role["c"] if x[0] not in but and 2 <= len(self.common[x[0]]) <= most]
        if not r: raise LookupError
        return self.rng.choice(self.prefer(r))

    def repeats(self):
        """A named thing that is on several rows, so counting rows is not counting things."""
        r = [x for x in self.role["l"] if x[0] not in self.unique and x[1] not in self.rows and plural(x[1]) != self.rows
             and self.one(f"SELECT count(DISTINCT {q(x[0])}) * 1.0 / nullif(count({q(x[0])}), 0) FROM {self.t}") < .9]
        if not r: raise LookupError
        return self.rng.choice(r)


def when(T, c, w):
    s, v = T.value(c, 3)
    return T.rng.choice((f"with {w} {s}", f"where {w} is {s}", f"whose {w} is {s}")), f"{q(c)} = {v}", s


# ---------- things that repeat ----------
def things(T):
    l, w = T.repeats()
    return [f"How many {plural(w)} are there?", f"how many {plural(w)} do we have", f"number of {plural(w)}", f"How many {plural(w)} are listed in total?"], f"SELECT COUNT(DISTINCT {q(l)}) FROM {T.t}"

def things_where(T):
    l, w = T.repeats(); c, cw = T.cat(); said, cond, _ = when(T, c, cw)
    return [f"How many {plural(w)} are there {said}?", f"How many different {plural(w)} {said}?", f"count of unique {plural(w)} {said}"], f"SELECT COUNT(DISTINCT {q(l)}) FROM {T.t} WHERE {cond}"

def things_by(T):
    l, w = T.repeats(); c, cw = T.cat(60); e = f"COUNT(DISTINCT {q(l)})"; sql = f"SELECT {q(c)}, {e} FROM {T.t} GROUP BY {q(c)}"
    if T.rng.random() < .5: return [f"How many {plural(w)} are there in each {cw}?", f"{plural(w)} per {cw}", f"number of different {plural(w)} by {cw}"], sql
    return [f"How many different {plural(w)} does each {cw} have, most first?", f"{plural(w)} by {cw}, biggest first"], sql + f" ORDER BY {e} DESC"

def cats_where(T):
    a, aw = T.cat(); c, cw = T.cat(but=(a,)); said, cond, _ = when(T, c, cw)
    return [f"How many different {plural(aw)} are there {said}?", f"number of {plural(aw)} {said}"], f"SELECT COUNT(DISTINCT {q(a)}) FROM {T.t} WHERE {cond}"

def thing_total(T):
    l, w = T.repeats(); m, mw = T.pick("m")
    if m not in T.adds: raise LookupError
    v = T.rng.choice([v for v, n in T.common[l] if n > 1 and isinstance(v, str)] or [None])
    if v is None: raise LookupError
    return [f"How much {mw} did {v} have in total?", f"total {shown(mw)} for {v}", f"What is {v}'s total {shown(mw)}?"], f"SELECT SUM({q(m)}) FROM {T.t} WHERE {q(l)} = {lit(v)}"

def thing_top(T):
    l, w = T.repeats(); m, mw = T.pick("m"); a = "SUM" if m in T.adds else "AVG"; k = T.rng.choice((1, 3, 5, 10)); e = f"{a}({q(m)})"
    tail = f"FROM {T.t} GROUP BY {q(l)}"; T.no_tie(tail, e + " DESC", k); s = AGG[a][0]; mw = shown(mw)
    if k == 1: return [f"Which {w} has the highest {s} {mw}?", f"{w} with the highest {s} {mw}"], f"SELECT {q(l)} {tail} ORDER BY {e} DESC LIMIT 1"
    return [f"Top {k} {plural(w)} by {s} {mw}", f"Which {k} {plural(w)} have the highest {s} {mw}?"], f"SELECT {q(l)} {tail} ORDER BY {e} DESC LIMIT {k}"

def names_where(T):
    l, w = T.repeats(); c, cw = T.cat(); said, cond, _ = when(T, c, cw)
    return [f"Which {plural(w)} are there {said}?", f"names of the {plural(w)} {said}", f"Give me the {plural(w)} {said}"], short_list(T, l, cond)


# ---------- percentages inside a group ----------
def percent_inside(T):
    a, aw = T.cat(); b, bw = T.cat(but=(a,)); sa, va = T.value(a, 5); sb, vb = T.value(b, 2)
    n = T.one(f"SELECT count(*) FROM {T.t} WHERE {q(a)} = {va} AND {q(b)} = {vb}")
    if not n or n == T.one(f"SELECT count(*) FROM {T.t} WHERE {q(a)} = {va}"): raise LookupError
    return [f"What percentage of {T.rows} with {aw} {sa} have the {bw} {sb}?", f"Of the {T.rows} with {aw} {sa}, what percent have {bw} {sb}?",
            f"Among {sa} {T.rows}, what share are {sb}?" if PLAIN.search(aw) and PLAIN.search(bw) else f"For {aw} {sa}, what % of {T.rows} have {bw} {sb}?"], \
        f"SELECT 100.0 * COUNT(*) FILTER (WHERE {q(b)} = {vb}) / COUNT(*) FROM {T.t} WHERE {q(a)} = {va}"

PLAIN = re.compile(r"(type|category|gender|sex|status|genre|style|kind|class)$")

def yes(T, b):
    return q(b) if T.types[b] == "BOOLEAN" else f"{q(b)} = 1"

def flag_inside(T):
    b, w = T.pick("b"); c, cw = T.cat(); s, v = T.value(c, 4)
    return [f"What percentage of {T.rows} with {cw} {s} {w}?", f"Of the {T.rows} with {cw} {s}, what percent {w}?", f"For {cw} {s}, what share of {T.rows} {w}?"], \
        f"SELECT 100.0 * COUNT(*) FILTER (WHERE {yes(T, b)}) / COUNT(*) FROM {T.t} WHERE {q(c)} = {v}"

def flag_by(T):
    b, w = T.pick("b"); c, cw = T.cat(40)
    return [f"What percentage of {T.rows} {w} in each {cw}?", f"By {cw}, what percent of {T.rows} {w}?"], \
        f"SELECT {q(c)}, 100.0 * COUNT(*) FILTER (WHERE {yes(T, b)}) / COUNT(*) FROM {T.t} GROUP BY {q(c)}"

def flag_value(T):
    b, w = T.pick("b"); m, mw = T.pick("m"); a, s = agg(T, m)
    return [f"What is the {s} {shown(mw)} of {T.rows} that {w}?", f"{s} {shown(mw)} for {T.rows} that {w}"], f"SELECT {a}({q(m)}) FROM {T.t} WHERE {yes(T, b)}"

def flag_split(T):
    b, w = T.pick("b"); m, mw = T.pick("m")
    return [f"Compare the average {shown(mw)} of {T.rows} that {w} with the rest", f"Average {shown(mw)} for {T.rows} that {w} against all the others"], \
        f"SELECT {q(b)}, AVG({q(m)}) FROM {T.t} GROUP BY {q(b)}"

def percent_by(T):
    a, aw = T.cat(40); b, bw = T.cat(but=(a,)); s, v = T.value(b, 5)
    return [f"What percentage of {T.rows} in each {aw} have the {bw} {s}?", f"For each {aw}, what percent of {T.rows} have {bw} {s}?"], \
        f"SELECT {q(a)}, 100.0 * COUNT(*) FILTER (WHERE {q(b)} = {v}) / COUNT(*) FROM {T.t} GROUP BY {q(a)}"

def percent_over(T):
    m, w = T.pick("m"); x = T.level(m)
    return [f"What percentage of {T.rows} have {an(w)} over {x}?", f"what % of {T.rows} have {an(w)} above {x}"], f"SELECT 100.0 * COUNT(*) FILTER (WHERE {q(m)} > {x}) / COUNT(*) FROM {T.t}"


# ---------- cells that hold a list ----------
def in_list(T):
    found = []
    for c, w in T.role["c"] + T.role["l"]:
        if T.types[c] != "VARCHAR": continue
        cells = [v for v, _ in T.common[c]]
        lists = [v for v in cells if re.search(r"[a-z)], ?[A-Za-z]|; ", v)]
        if len(lists) * 5 < len(cells): continue
        items = {}
        for v in lists:
            for x in re.split(r"[,;] ?", v):
                x = x.strip()
                if re.fullmatch(r"[A-Za-z][A-Za-z ]{3,19}", x): items[x] = items.get(x, 0) + 1
        found += [(c, w, x) for x, n in items.items() if n > 1]
    if not found: raise LookupError
    return T.rng.choice(found)

def list_count(T):
    c, w, x = in_list(T)
    return [f"How many {T.rows} include {x.lower()} in the {w}?", f"How many {T.rows} mention {x.lower()} under {w}?", f"number of {T.rows} with {x.lower()} as one of the {plural(w)}", f"How many {T.rows} involve {x.lower()}?"], \
        f"SELECT COUNT(*) FROM {T.t} WHERE {q(c)} ILIKE {lit('%' + x.lower() + '%')}"

def list_names(T):
    c, w, x = in_list(T); l, lw = T.pick("l", (c,))
    return [f"Which {plural(lw)} include {x.lower()} in the {w}?", f"List the {plural(lw)} that have {x.lower()} among their {plural(w)}"], short_list(T, l, f"{q(c)} ILIKE {lit('%' + x.lower() + '%')}")

def list_average(T):
    c, w, x = in_list(T); m, mw = T.pick("m"); a, s = agg(T, m)
    return [f"What is the {s} {shown(mw)} of {T.rows} that include {x.lower()} in the {w}?"], f"SELECT {a}({q(m)}) FROM {T.t} WHERE {q(c)} ILIKE {lit('%' + x.lower() + '%')}"


# ---------- zero against blank ----------
def zero(T):
    r = [(m, w) for m, w in T.role["m"] if m in T.adds and re.search(r"s$", w) and T.one(f"SELECT count(*) FROM {T.t} WHERE {q(m)} = 0")]
    if not r: raise LookupError
    m, w = T.rng.choice(r)
    if T.role["l"] and T.rng.random() < .4:
        l, lw = T.pick("l"); return [f"Which {plural(lw)} have no {w} at all?", f"{plural(lw)} with zero {w}"], short_list(T, l, f"{q(m)} = 0")
    return [f"How many {T.rows} had no {w}?", f"How many {T.rows} have zero {w}?", f"number of {T.rows} with 0 {w}"], f"SELECT COUNT(*) FROM {T.t} WHERE {q(m)} = 0"


# ---------- two columns together ----------
def two(T):
    a, aw = T.pick("m"); b, bw = T.pick("m", (a,)); return a, aw, b, bw

def pair(T):
    """Two measures of the same thing, such as goals at home and goals away. Others make no sense together."""
    a, aw, b, bw = two(T); same = lambda c: {w for w in re.findall(r"[a-z]{4,}", c.lower())} - {"total", "average", "number", "year", "rank"}
    if not same(aw) & same(bw) or re.search("year|rank|total|percent", aw + bw): raise LookupError
    return a, aw, b, bw

def gap(T):
    a, aw, b, bw = pair(T); d = f"{q(a)} - {q(b)}"
    if T.role["l"] and T.rng.random() < .5:
        l, lw = T.pick("l"); T.no_tie(f"FROM {T.t}", d + " DESC", 1)
        return [f"For which {lw} is {aw} furthest above {bw}?", f"Which {lw} has the biggest gap between {aw} and {bw}, with {aw} higher?"], f"SELECT {q(l)} FROM {T.t} ORDER BY {d} DESC LIMIT 1"
    k = T.role["l"] or T.role["y"]
    if not k: raise LookupError
    l, lw = T.rng.choice(k)
    return [f"Show {aw} minus {bw} for each {lw if k is T.role['l'] else 'year'}", f"Subtract {bw} from {aw} for every {lw if k is T.role['l'] else 'year'}"], f"SELECT {q(l)}, {d} FROM {T.t}"

def both_totals(T):
    a, aw, b, bw = two(T); f = "SUM" if a in T.adds and b in T.adds else "AVG"; s = AGG[f][0]
    return [f"What are the {s} {shown(aw)} and the {s} {shown(bw)}?", f"{s} {shown(aw)} and {s} {shown(bw)}"], f"SELECT {f}({q(a)}), {f}({q(b)}) FROM {T.t}"

def together(T):
    a, aw, b, bw = pair(T)
    if a not in T.adds or b not in T.adds or not T.role["l"] or re.match("total", aw + bw): raise LookupError
    l, lw = T.pick("l"); d = f"{q(a)} + {q(b)}"
    if l not in T.unique: raise LookupError
    if T.rng.random() < .5: return [f"Add up {aw} and {bw} for each {lw}, highest first"], f"SELECT {q(l)}, {d} FROM {T.t} ORDER BY {d} DESC"
    T.no_tie(f"FROM {T.t}", d + " DESC", 1); return [f"Which {lw} has the most {aw} and {bw} combined?"], f"SELECT {q(l)} FROM {T.t} ORDER BY {d} DESC LIMIT 1"

def as_percent(T):
    a, aw, b, bw = two(T)
    if a not in T.adds or b not in T.adds: raise LookupError
    last = lambda x: re.sub(r" (in|of) .*", "", x).split()[-1]          # female workers of workers, but not fires of acres
    if last(aw) != last(bw) and not re.search("total|enrollment", bw): raise LookupError
    if T.one(f"SELECT count(*) FROM {T.t} WHERE {q(a)} > {q(b)}") or T.one(f"SELECT count(*) FROM {T.t} WHERE {q(b)} = 0"): raise LookupError
    y = [x for x in T.role["y"] if x[0] in T.unique]
    if y:
        i = q(y[0][0]); v = T.rng.choice([x[0] for x in T.all(f"SELECT {i} FROM {T.t} WHERE {q(a)} IS NOT NULL AND {q(b)} IS NOT NULL")])
        return [f"What percentage of {bw} were {aw} in {v}?", f"{aw} as a percentage of {bw} in {v}"][1:], f"SELECT 100.0 * {q(a)} / {q(b)} FROM {T.t} WHERE {i} = {v}"
    return [f"What is the total {shown(aw)} as a percentage of the total {shown(bw)}?", f"overall, {aw} as a % of {bw}"], f"SELECT 100.0 * SUM({q(a)}) / SUM({q(b)}) FROM {T.t}"

def best_with(T):
    l, lw = T.pick("l"); c, cw = T.cat(); m, w = T.pick("m"); up = T.rng.random() < .3; o = q(m) + ("" if up else " DESC"); T.no_tie(f"FROM {T.t}", o, 1)
    return [f"Which {lw} has the {'lowest' if up else 'highest'} {w}? Show the {lw} and {cw}", f"{lw} and {cw} with the {'lowest' if up else 'highest'} {w}"], f"SELECT {q(l)}, {q(c)} FROM {T.t} ORDER BY {o} LIMIT 1"

def details(T):
    l, lw = T.pick("l"); c, cw = T.cat(); m, w = T.pick("m"); s, v = T.value(c, 2)
    if not 1 <= T.one(f"SELECT count(*) FROM {T.t} WHERE {q(c)} = {v}") <= 40: raise LookupError
    return [f"List the {plural(lw)} with {cw} {s} and their {w}", f"Show {lw} and {w} for {cw} {s}"], f"SELECT {q(l)}, {q(m)} FROM {T.t} WHERE {q(c)} = {v}"


# ---------- years and dates ----------
def nineties(T):
    if T.role["d"] and T.rng.random() < .6:
        d, _ = T.pick("d"); e = f"year({q(d)})"; verb = "were born" if re.search("birth|dob|born", d) else "were there"
    else:
        y, _ = T.pick("y"); e = q(y); verb = "were there"
        if y in T.unique: raise LookupError
    ds = [x[0] for x in T.all(f"SELECT DISTINCT ({e} // 10 * 10)::INT FROM {T.t} WHERE {e} IS NOT NULL")]
    a = T.rng.choice([x for x in ds if 1900 <= x <= 2020] or [None])
    if a is None or len(ds) < 2: raise LookupError
    return [f"How many {T.rows} {verb} in the {a}s?", f"number of {T.rows} from the {a}s"], f"SELECT COUNT(*) FROM {T.t} WHERE {e} BETWEEN {a} AND {a + 9}"

def date_bits(T):
    d, w = T.pick("d"); i = q(d); born = bool(re.search("birth|dob|born", d)); verb = "were born" if born else "are dated"
    ys = [x[0] for x in T.all(f"SELECT year({i}) FROM {T.t} WHERE {i} IS NOT NULL ORDER BY hash({i}) LIMIT 30")]; y = T.rng.choice(ys); z = T.rng.randrange(8)
    mo = T.rng.randrange(1, 13); day = T.rng.randrange(7); names = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()
    if z == 0: return [f"How many {T.rows} {verb} in {MONTHS[mo - 1]}?", f"number of {T.rows} in {MONTHS[mo - 1]}, any year"], f"SELECT COUNT(*) FROM {T.t} WHERE month({i}) = {mo}"
    if z == 1: return [f"How many {T.rows} {verb.replace(chr(32), chr(32) + 'not ', 1)} in {MONTHS[mo - 1]}?", f"How many {T.rows} {verb} in any month except {MONTHS[mo - 1]}?"], f"SELECT COUNT(*) FROM {T.t} WHERE month({i}) <> {mo}"
    if z == 2: return [f"How many {T.rows} {verb} on a {names[day]}?"], f"SELECT COUNT(*) FROM {T.t} WHERE dayofweek({i}) = {day}"
    if z == 3 and len(set(ys)) > 1: return [f"How many {T.rows} {'were born' if born else 'were there'} per decade?"], f"SELECT year({i}) // 10 * 10 AS decade, COUNT(*) FROM {T.t} WHERE {i} IS NOT NULL GROUP BY 1 ORDER BY 1"
    if z in (4, 5) and T.role["l"]:
        l, lw = T.pick("l"); return ([f"Who was born in {y}?", f"Which {plural(lw)} were born in {y}?"] if born else [f"Which {plural(lw)} were in {y}?", f"{plural(lw)} from {y}", f"What {plural(lw)} are there for {y}?"]), short_list(T, l, f"year({i}) = {y}")
    if z == 6 and T.role["m"] and not born:
        m, mw = T.pick("m"); a, s = agg(T, m); return [f"{s} {shown(mw)} per month in {y}, in order", f"What was the {s} {shown(mw)} each month of {y}?"], \
            f"SELECT date_trunc('month', {i}) AS month, {a}({q(m)}) FROM {T.t} WHERE year({i}) = {y} GROUP BY 1 ORDER BY 1"
    if z == 7 and T.role["m"] and not born:
        m, mw = T.pick("m"); T.no_tie(f"FROM {T.t}", q(m) + " DESC", 1); return [f"On what date was the {mw} highest?", f"when was {mw} at its highest"], f"SELECT {i} FROM {T.t} ORDER BY {q(m)} DESC LIMIT 1"
    raise LookupError

def first_last(T):
    k = "d" if T.role["d"] else "y"; d, _ = T.pick(k); l, lw = T.repeats(); up = T.rng.random() < .6
    if re.search("birth|dob|born", d): raise LookupError
    v = T.rng.choice([v for v, n in T.common[l] if n > 1 and isinstance(v, str)] or [None])
    if v is None: raise LookupError
    return [f"When did {v} {'first' if up else 'last'} appear?", f"What is the {'earliest' if up else 'latest'} {'date' if k == 'd' else 'year'} for {v}?"], f"SELECT {'MIN' if up else 'MAX'}({q(d)}) FROM {T.t} WHERE {q(l)} = {lit(v)}"

def year_most(T):
    y, _ = T.pick("y"); m, w = T.pick("m")
    if m not in T.adds or not w.endswith("s"): raise LookupError
    single = y in T.unique; e = q(m) if single else f"SUM({q(m)})"; tail = f"FROM {T.t}" + ("" if single else f" GROUP BY {q(y)}"); T.no_tie(tail, e + " DESC", 1)
    if T.rng.random() < .5: return [f"In which year were there the most {w}?", f"what year had the most {w}"], f"SELECT {q(y)} {tail} ORDER BY {e} DESC LIMIT 1"
    return [f"Show the number of {w} for each year, in order", f"{w} each year"][:1], f"SELECT {q(y)}, {e} {tail} ORDER BY {q(y)}"

def by_age(T):
    r = [m for m, w in T.role["m"] if w == "age" or w.startswith("age ")]
    if not r: raise LookupError
    l, lw = T.pick("l"); up = T.rng.random() < .5; o = q(r[0]) + ("" if up else " DESC"); T.no_tie(f"FROM {T.t}", o, 1)
    return [f"Who was the {'youngest' if up else 'oldest'}?", f"Which {lw} was the {'youngest' if up else 'oldest'}?"], f"SELECT {q(l)} FROM {T.t} ORDER BY {o} LIMIT 1"


PATTERNS = {things: 3, things_where: 3, things_by: 3, cats_where: 2, thing_total: 3, thing_top: 3, names_where: 2, percent_inside: 5, flag_inside: 3, flag_by: 2, flag_value: 3, flag_split: 2,
            percent_by: 2, percent_over: 1, list_count: 5, list_names: 2, list_average: 1, zero: 3, gap: 3, both_totals: 2, together: 2, as_percent: 3, best_with: 2, details: 2, nineties: 3, date_bits: 8,
            first_last: 3, year_most: 3, by_age: 2}

COMMON = {cats_where, percent_inside, percent_by, percent_over, both_totals, best_with, details}      # possible for nearly every file

YEAR_NAMES = ["review_date", "date", "yr", "release_year", "event_date", "published", "season_year", "year_of_record"]


def rename_year(T, sql):
    """Some files keep a plain year in a column called something else, such as review_date. The type gives it away."""
    y = [c for c, _ in T.role["y"] if re.search(rf"(?<![\w']){re.escape(q(c))}(?![\w'(])", sql)]
    names = [n for n in YEAR_NAMES if n not in T.types and n not in sql]
    if len(y) != 1 or not names or T.types[y[0]] not in ("BIGINT", "INTEGER"): return None
    new, old = T.rng.choice(names), re.escape(q(y[0]))
    schema, n = re.subn(rf"(?<=[(\s]){old} (?=(BIGINT|INTEGER)\b)", new + " ", T.schema, count=1)
    return (schema, re.sub(rf"(?<![\w']){old}(?![\w'(])", new, sql)) if n else None


def casual(s, rng):
    """People leave out capitals and question marks, and ask in a roundabout way."""
    r = rng.random()
    if r < .10: return s[0].lower() + s[1:].rstrip("?")
    if r < .14 and s.endswith("?"): return "I want to know " + re.sub(r"^(what|which|how|who|when) ", lambda m: m[0].lower(), s[0].lower() + s[1:]).rstrip("?") if s.startswith("Which") else s
    if r < .18: return "Please show " + s[5:] if s.startswith("Show ") else s
    return s.replace("percentage", "%", 1) if r < .22 else s


def examples(job):
    line, want = job
    rng = random.Random("targeted " + line.split("|")[0]); T = Table2(line, rng)
    if len(T.schema) > 4000: return []
    out, asked, used = [], set(), {}
    names, weights = list(PATTERNS), list(PATTERNS.values())
    for _ in range(want * 15):
        if len(out) >= want: break
        p = rng.choices(names, weights)[0]
        if used.get(p, 0) >= (3 if p in COMMON else 8): continue
        try:
            wordings, sql = p(T); rows = t2s.run_select(T.con, sql)
        except (LookupError, ValueError): continue
        rows = rows[0] if isinstance(rows, tuple) else rows; first = rows[0] if rows else ()
        if not rows or all(v is None for r in rows for v in r) or (len(rows) == 1 and (first[0] in BLANK or first[0] == 0)): continue
        text = casual(say(rng.choice(wordings), rng), rng)
        if sql in asked or text.lower() in asked: continue
        asked |= {sql, text.lower()}; used[p] = used.get(p, 0) + 1
        schema, name = T.schema, p.__name__
        new = rename_year(T, sql) if rng.random() < .5 else None
        if new: (schema, sql), name = new, name + ", year renamed"
        out.append({"file": T.file, "pattern": name, "schema": schema, "question": text, "sql": sql})
    return out


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    dropped = set(json.load(open(os.path.join(HERE, "dropped.json"))))
    with open(os.path.join(HERE, "describe.txt"), encoding="utf-8") as f:
        lines = [l for l in f if l.strip() and l[0] != "#" and l.split("|")[0].strip() + ".csv" not in dropped]
    with ProcessPoolExecutor(5) as pool:
        out = [e for r in pool.map(examples, [(l, want) for l in lines]) for e in r]
    held_out = {t2s.same_question(l.split(" ||| ")[0]) for f in QUESTIONS + [os.path.join(HERE, "missing_questions.txt")] for l in open(f, encoding="utf-8") if " ||| " in l}
    with open(os.path.join(HERE, "examples.json"), encoding="utf-8") as f:
        have = {(e["file"], t2s.same_question(e["question"])) for e in json.load(f)}
    out = [e for e in out if t2s.same_question(e["question"]) not in held_out and (e["file"], t2s.same_question(e["question"])) not in have]
    t2s.save_json(os.path.join(HERE, "targeted_examples.json"), out)
    import collections
    print(len(out), "examples from", len({e["file"] for e in out}), "files")
    print(collections.Counter(e["pattern"].split(",")[0] for e in out).most_common(), "| year renamed", sum("renamed" in e["pattern"] for e in out))


if __name__ == "__main__":
    main()
