"""Shared code: prompts, safe SQL execution, answer scoring and data preparation.

The notebook contains a copy of this file. Edit here, then run build_notebook.py.
"""
import itertools
import json
import logging
import random
import re
import sqlite3
import threading
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool

import duckdb

SYSTEM = "You write DuckDB SQL. Reply with one SQL query and nothing else."


# ---------- prompt (the website must build exactly the same text) ----------
RESERVED = {r[0] for r in duckdb.connect().execute(
    "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category <> 'unreserved'").fetchall()}


def ident(name):
    plain = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) and name.lower() not in RESERVED
    return name if plain else '"' + name.replace('"', '""') + '"'


def sample_values(con, table, column, most=3, longest=25):
    """The commonest short text values in a column, such as F and M, or [] if none are short."""
    found = con.execute(
        f'SELECT v FROM (SELECT CAST("{column.replace(chr(34), chr(34) * 2)}" AS VARCHAR) AS v FROM "{table.replace(chr(34), chr(34) * 2)}") '
        "WHERE length(trim(v)) BETWEEN 1 AND ? AND NOT regexp_matches(v, '[\\n\\r]|\\*/') "
        "GROUP BY v ORDER BY count(*) DESC, v LIMIT ?", [longest, most]).fetchall()
    return [r[0] for r in found]


def schema_text(con, values=False):
    """Describe every table by its columns and types.

    With values=True, text columns also list a few of their values. Otherwise the model has to
    guess whether a column says 'F' or 'Female'.
    """
    tables = {}
    for t, c, d in con.execute(
        "SELECT table_name, column_name, data_type FROM duckdb_columns() "
        "WHERE NOT internal ORDER BY table_oid, column_index"
    ).fetchall():
        shown = sample_values(con, t, c) if values and d == "VARCHAR" else []
        note = f" /* {', '.join(shown)} */" if shown else ""
        tables.setdefault(t, []).append(f"{ident(c)} {d}{note}")
    return "\n".join(f"CREATE TABLE {ident(t)}({', '.join(cols)});" for t, cols in tables.items())


def messages(schema, question):
    return [
        {"role": "system", "content": f"{SYSTEM}\n\n{schema}"},
        {"role": "user", "content": question},
    ]


# The reply to learn when the tables don't hold the answer. The website must look for the same text (web/src/lib/used.ts).
NOT_HERE = "SELECT 'not in this file' AS answer"


def second_try(chat, sql, error):
    """What the website sends when a query fails. The wording must match web/src/lib/model.ts."""
    return chat + [{"role": "assistant", "content": sql},
                   {"role": "user", "content": f"That query failed: {error}\nWrite a corrected query."}]


def extract_sql(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"```(?:sql|duckdb)?\s*(.*?)(?:```|$)", text, re.S | re.I)
    return (m.group(1) if m else text).strip().split(";")[0].strip()


def tidy_spaces(sql):
    """Collapse repeated spaces, except inside quotes. Spider's queries are full of them."""
    parts = re.split(r"""('(?:[^']|'')*'|"(?:[^"]|"")*")""", sql)
    return "".join(p if i % 2 else re.sub(r"\s+", " ", p) for i, p in enumerate(parts)).strip()


# ---------- running SQL ----------
def connect():
    """In-memory database that cannot touch files or the network."""
    return duckdb.connect(config={"enable_external_access": "false", "threads": "1", "memory_limit": "2GB"})


def run_select(con, sql, seconds=10, max_rows=20000):
    """Run one read-only query. Stops it if it takes too long or returns too much."""
    if not re.match(r"\s*(select|with)\b", sql, re.I):
        raise ValueError("not a SELECT")
    timer = threading.Timer(seconds, con.interrupt)
    timer.start()
    try:
        rows = con.execute(sql).fetchmany(max_rows + 1)
    finally:
        timer.cancel()
    if len(rows) > max_rows:
        raise ValueError("too many rows")
    return rows


# ---------- comparing answers ----------
def _cell(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return str(v)
    try:
        return f"{float(v):.4g}" if abs(float(v)) < 1 else f"{float(v):.2f}"
    except (TypeError, ValueError):
        return str(v)


def same_answer(got, gold):
    """True if `got` has the same rows as `gold`.

    Extra columns, column order and row order are ignored.
    """
    if len(got) != len(gold):
        return False
    if not gold:
        return True
    n_got, n_gold = len(got[0]), len(gold[0])
    if n_got < n_gold or n_got > 40:
        return False
    a = [[_cell(v) for v in r] for r in got]
    b = [[_cell(v) for v in r] for r in gold]
    want = sorted(map(tuple, b))
    # A column can only stand in for another if it holds the same values.
    col_a = [sorted(r[i] for r in a) for i in range(n_got)]
    col_b = [sorted(r[j] for r in b) for j in range(n_gold)]
    options = [[i for i in range(n_got) if col_a[i] == col_b[j]] for j in range(n_gold)]
    for pick in itertools.islice(itertools.product(*options), 2000):
        if len(set(pick)) == n_gold and sorted(tuple(r[i] for i in pick) for r in a) == want:
            return True
    return False


def _variants(gold):
    """The gold rows, plus fair alternatives: months written another way, or no row for blanks."""
    out = [gold]
    for j in range(len(gold[0])):
        days = [r[j] for r in gold if r[j] is not None]
        if days and all(hasattr(d, "day") and d.day == 1 for d in days) and len(days) > 1:
            forms = ["%Y-%m"] + (["%m", "%B", "%b"] if len({d.year for d in days}) == 1 else [])
            for f in forms:
                out.append([tuple(v if i != j or v is None else v.strftime(f) for i, v in enumerate(r)) for r in gold])
    if len(gold) > 2 and sum(r[0] is None for r in gold) == 1:
        out += [[r for r in g if r[0] is not None] for g in list(out)]
    return out


def _day(v):
    """A date and the same date at midnight count as equal."""
    return v.date() if hasattr(v, "hour") and hasattr(v, "date") and not (v.hour or v.minute or v.second) else v


def grade(con, sql, gold_con, gold_sql):
    """Stricter and fairer than same_answer. Returns (correct, has extra columns).

    Checks row order when the reference sorts a list, and accepts any choice among ties in a top N.
    A list with repeated rows is right if the reference only removed the repeats.
    """
    import sqlglot
    from sqlglot import exp

    got = [tuple(map(_day, r)) for r in run_select(con, sql)]
    tree = sqlglot.parse_one(gold_sql, read="duckdb")
    order, limit = tree.args.get("order"), tree.args.get("limit")
    plain = [tuple(map(_day, r)) for r in run_select(gold_con, gold_sql)]
    if not plain or not got:
        return got == plain, False
    width = len(plain[0])
    extra = len(got[0]) > width
    cells = lambda rows: [tuple(_cell(v) for v in r) for r in rows]
    if not order or not isinstance(tree, exp.Select) or tree.args.get("distinct"):
        if tree.args.get("distinct") and not limit and not extra and len(got) > len(plain):
            got = list(dict.fromkeys(tuple(map(_cell, r)) for r in got))
        return any(same_answer(got, g) for g in _variants(plain)), extra
    n = int(limit.expression.name) if limit else None
    full = tree.copy()
    full.set("limit", None)
    for i, o in enumerate(order.expressions):
        full.append("expressions", exp.alias_(o.this.copy(), f"sort_key_{i}"))
    rows = [tuple(map(_day, r)) for r in run_select(gold_con, full.sql("duckdb"))]
    for variant in _variants(rows) if n is None else [rows]:
        want = cells([r[:width] for r in variant])
        rank = cells([r[width:] for r in variant])
        have = cells(got)
        for pick in itertools.islice(itertools.permutations(range(min(len(got[0]), 8)), width), 5000):
            mine = [tuple(r[i] for i in pick) for r in have]
            if n is None:
                keys = {}
                for w, k in zip(want, rank):
                    keys.setdefault(w, k)
                if sorted(mine) == sorted(want) and [keys[m] for m in mine] == [keys[w] for w in want]:
                    return True, extra
            else:
                last = rank[min(n, len(rank)) - 1]
                must = [w for w, k in zip(want[:n], rank[:n]) if k != last]
                tied = [w for w, k in zip(want, rank) if k == last]
                left = list(mine)
                try:
                    for m in must:
                        left.remove(m)
                except ValueError:
                    continue
                if (len(mine) == min(n, len(want)) or len(left) == len(tied)) and left:
                    pool = list(tied)
                    if all(x in pool and (pool.remove(x) or True) for x in left):
                        return True, extra
    return False, extra


def has_values(rows):
    return any(v is not None for r in rows for v in r)


# ---------- training data: Gretel synthetic_text_to_sql ----------
def _to_duckdb(sql, dialect):
    import sqlglot

    return sqlglot.transpile(sql, read=dialect, write="duckdb")[0]


def check_example(row):
    """Keep an example only if its SQL runs in DuckDB and returns a real answer."""
    kind, question, context, sql, domain = row
    logging.getLogger("sqlglot").setLevel(logging.ERROR)
    con = connect()
    try:
        con.execute(context)
        sql = sql.strip().rstrip(";").strip()
        try:
            rows = run_select(con, sql, 3)
        except duckdb.Error:  # often MySQL-only functions, so translate and retry
            sql = _to_duckdb(sql, "mysql")
            rows = run_select(con, sql, 3)
        if not has_values(rows) or ";" in sql:
            return None
        if re.search(r"information_schema", sql, re.I) or re.search(r"\bspecific\b", question, re.I):
            return None  # asks about the database itself, or doesn't say what it wants
        return {"kind": kind, "schema": schema_text(con, values=True), "question": question.strip(), "sql": sql, "setup": context, "domain": domain}
    except Exception:
        return None
    finally:
        con.close()


def _check_batch(batch):
    return [check_example(r) for r in batch]


def check_all(rows, workers=4, size=250, work=_check_batch):
    """Check examples in parallel. If a worker process dies, retry its batch, then skip it."""
    batches = [rows[i:i + size] for i in range(0, len(rows), size)]
    done = {}
    for attempt in range(4):
        todo = [i for i in range(len(batches)) if i not in done]
        if not todo:
            break
        with ProcessPoolExecutor(workers if attempt < 2 else 1) as pool:
            jobs = {pool.submit(work, batches[i]): i for i in todo}
            for job in as_completed(jobs):
                try:
                    done[jobs[job]] = job.result()
                except BrokenProcessPool:
                    pass
    skipped = len(batches) - len(done)
    if skipped:
        print(f"Skipped {skipped} of {len(batches)} batches because their worker crashed")
    return [ex for i in sorted(done) for ex in done[i]]


def load_gretel(path, n_hard, n_simple, seed=0, workers=4, exclude=()):
    """Check up to n_hard harder and n_simple very simple examples; return those that work.

    Joins, subqueries and window functions come first because small models struggle with them.
    """
    rows = duckdb.connect().execute(
        """WITH r AS (
             SELECT *, sql_complexity = 'basic SQL' AS simple,
                    sql_complexity IN ('multiple_joins', 'subqueries', 'window functions', 'set operations') AS hardest,
                    hash(id + ?) AS h
             FROM read_parquet(?)
             WHERE sql_task_type IN ('analytics and reporting', 'data retrieval')),
           n AS (SELECT *, row_number() OVER (PARTITION BY simple ORDER BY hardest DESC, h) AS k FROM r)
           SELECT sql_complexity, sql_prompt, sql_context, sql, domain FROM n
           WHERE k <= CASE WHEN simple THEN ? ELSE ? END ORDER BY h""",
        [seed, path, n_simple, n_hard]).fetchall()
    out, seen = [], {q.lower() for q in exclude}
    for ex in check_all(rows, workers):
        if ex and ex["question"].lower() not in seen:
            seen.add(ex["question"].lower())
            out.append(ex)
    return out, len(rows)


def _table_name(line):
    return re.match(r'CREATE TABLE ("(?:[^"]|"")+"|\w+)', line).group(1).strip('"').lower()


def add_other_tables(examples, share=0.85, most=5, seed=0):
    """Show tables the answer doesn't need, as real databases do.

    In the raw data only 2% of examples have one, against 93% of Spider questions, so a model
    trained on it learns to join every table it sees. The extra tables come from other examples
    on the same subject, which makes them believable. Table order is shuffled.
    """
    rng = random.Random(seed)
    pool = {}
    for e in examples:
        pool.setdefault(e["domain"], []).extend(e["schema"].split("\n"))
    out = []
    for e in examples:
        tables = e["schema"].split("\n")
        if rng.random() < share:
            names = {_table_name(t) for t in tables}
            sql = e["sql"].lower()
            wanted = len(tables) + rng.randint(1, most)
            for t in rng.sample(pool[e["domain"]], min(30, len(pool[e["domain"]]))):
                name = _table_name(t)
                if len(tables) >= wanted:
                    break
                if name not in names and not re.search(rf"\b{re.escape(name)}\b", sql):
                    names.add(name)
                    tables.append(t)
        rng.shuffle(tables)
        out.append({**e, "schema": "\n".join(tables)})
    return out


def hide_some_values(examples, share=0.15, seed=0):
    """Remove the sample values from some examples, because pasted table structures have none."""
    rng = random.Random(seed)
    return [{**e, "schema": re.sub(r" /\* .*? \*/", "", e["schema"])} if rng.random() < share else e for e in examples]


def unneeded_share(examples):
    """Share of examples showing at least one table the reference query doesn't use."""
    def extra(e):
        return any(not re.search(rf"\b{re.escape(_table_name(t))}\b", e["sql"], re.I) for t in e["schema"].split("\n"))
    return sum(map(extra, examples)) / len(examples)


# ---------- test data: Spider ----------
def _duck_type(declared):
    d = (declared or "").upper()
    if "INT" in d:
        return "BIGINT"
    if any(k in d for k in ("REAL", "FLOA", "DOUB", "NUMERIC", "DECIMAL", "NUMBER")):
        return "DOUBLE"
    if "DATETIME" in d or "TIMESTAMP" in d:
        return "TIMESTAMP"
    if d == "DATE":
        return "DATE"
    if "BOOL" in d:
        return "BOOLEAN"
    return "VARCHAR"


def sqlite_to_duckdb(path):
    """Copy a SQLite file into DuckDB. A column stays text if its values don't fit its type."""
    import pandas as pd

    lite = sqlite3.connect(path)
    lite.text_factory = lambda b: b.decode("utf-8", "replace")
    con = duckdb.connect()
    names = [r[0] for r in lite.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for t in names:
        cols = [(r[1], _duck_type(r[2])) for r in lite.execute(f'PRAGMA table_info("{t}")')]
        data = lite.execute(f'SELECT * FROM "{t}"').fetchall()
        text = [[None if v is None else str(v) for v in r] for r in data]
        frame = pd.DataFrame(text, columns=[f"c{i}" for i in range(len(cols))], dtype=object)
        con.register("frame", frame)
        parts = []
        for i, (c, ty) in enumerate(cols):
            src = f"CAST(c{i} AS VARCHAR)"
            if ty != "VARCHAR":
                src = f"nullif(trim({src}), '')"
                lost = con.execute(f"SELECT count(*) FROM frame WHERE {src} IS NOT NULL AND TRY_CAST({src} AS {ty}) IS NULL").fetchone()[0]
                src = f"CAST(c{i} AS VARCHAR)" if lost else f"TRY_CAST({src} AS {ty})"
            parts.append(f'{src} AS {ident(c)}')
        con.execute(f"CREATE TABLE {ident(t)} AS SELECT {', '.join(parts)} FROM frame")
        con.unregister("frame")
    con.execute("SET enable_external_access=false")
    return con, lite


def spider_gold(con, lite, sql):
    """Return the reference SQL in DuckDB form, or None if it can't be trusted there."""
    sql = sql.strip().rstrip(";")
    try:
        reference = lite.execute(sql).fetchall()
    except sqlite3.Error:
        return None
    if not has_values(reference):
        return None  # an empty answer would let wrong queries pass
    quoted = re.sub(r'"([^"]*)"', lambda m: "'" + m.group(1).replace("'", "''") + "'", sql)
    for candidate in (sql, quoted):
        for translate in (False, True):
            try:
                c = _to_duckdb(candidate, "sqlite") if translate else candidate
                if same_answer(run_select(con, c), reference):
                    return c
            except Exception:
                continue
    return None


def practice_items(items, test_dbs, dbs=40, per_db=20, skip=("soccer_1", "baseball_1")):
    """Questions for comparing versions. Never uses a test database. Two very large ones are skipped."""
    by_db = {}
    for it in items:
        if it["db_id"] not in test_dbs and it["db_id"] not in skip:
            by_db.setdefault(it["db_id"], []).append(it)
    rng = random.Random(0)
    chosen = rng.sample(sorted(by_db), min(dbs, len(by_db)))
    return [it for db in chosen for it in rng.sample(by_db[db], min(per_db, len(by_db[db])))]


def same_question(text):
    """A form of a question for spotting copies of it."""
    return " ".join(re.findall(r"\w+", text.lower()))


def spider_training_items(items, keep_out, per_db=150, dbs=None, skip=("soccer_1", "baseball_1")):
    """Spider questions that are safe to train on.

    keep_out: the test and practice questions. The training file includes reworded copies of
    test questions ("dk" and "realistic"), so those types, every database in keep_out and any
    question with the same words are left out.
    """
    blocked_dbs = {it["db_id"] for it in keep_out} | set(skip)
    seen = {same_question(it["question"]) for it in keep_out}
    by_db = {}
    for it in items:
        words = same_question(it["question"])
        if it["type"] in ("original", "others") and it["db_id"] not in blocked_dbs and words not in seen:
            seen.add(words)
            by_db.setdefault(it["db_id"], []).append(it)
    rng = random.Random(0)
    return [it for db in sorted(by_db)[:dbs] for it in rng.sample(by_db[db], min(per_db, len(by_db[db])))]


def load_spider(items, db_path, limit=None):
    """items: dicts with db_id, question, query. Returns (examples, connections, total)."""
    cons, schemas, out = {}, {}, []
    if limit:
        items = items[:: max(1, len(items) // limit)][:limit]
    for it in items:
        db = it["db_id"]
        if db not in cons:
            cons[db] = sqlite_to_duckdb(db_path(db))
        con, lite = cons[db]
        gold = spider_gold(con, lite, it["query"])
        if gold:
            joins = len(re.findall(r"\bjoin\b|\bselect\b", gold, re.I)) > 1
            if db not in schemas:
                schemas[db] = schema_text(con, values=True)
            out.append({"db": db, "schema": schemas[db], "question": it["question"], "sql": gold,
                        "kind": "several tables or steps" if joins else "one table"})
    return out, {k: v[0] for k, v in cons.items()}, len(items)


# ---------- scoring ----------
def score(examples, outputs, cons=None):
    """Run each generated query and compare its answer with the reference answer."""
    results = []
    for ex, text in zip(examples, outputs, strict=True):
        sql, error, ok = extract_sql(text), None, False
        if cons:
            con = cons[ex["db"]]
        else:
            con = connect()
            con.execute(ex["setup"])
        try:
            ok = same_answer(run_select(con, sql), run_select(con, ex["sql"]))
        except Exception as e:
            error = (str(e).splitlines() or [type(e).__name__])[0][:200]
        results.append({"question": ex["question"], "kind": ex["kind"], "gold": ex["sql"], "sql": sql, "ok": ok, "error": error})
    return results


def summary(results):
    n = len(results)
    p = sum(r["ok"] for r in results) / n
    out = {"questions": n, "correct_pct": round(100 * p, 1),
           "margin_pct": round(196 * (p * (1 - p) / n) ** 0.5, 1),
           "failed_to_run_pct": round(100 * sum(r["error"] is not None for r in results) / n, 1)}
    for kind in sorted({r["kind"] for r in results}):
        part = [r["ok"] for r in results if r["kind"] == kind]
        out[f"correct_pct: {kind}"] = round(100 * sum(part) / len(part), 1)
    return out


def make_database(tables):
    """A database holding spreadsheets as the website prepared them (web/src/lib/prepare.bench.ts)."""
    con = connect()
    for t in tables:
        cols = [(ident(c["name"]), c["type"]) for c in t["columns"]]
        con.execute(f"CREATE TABLE {ident(t['name'])}({', '.join(f'{n} {k}' for n, k in cols)})")
        con.execute(f"INSERT INTO {ident(t['name'])} SELECT " + ", ".join(f"CAST(r[{i + 1}] AS {k})" for i, (_, k) in enumerate(cols))
                    + " FROM (SELECT unnest(from_json(?, '[[\"VARCHAR\"]]')) AS r)", [json.dumps(t["rows"])])
    return con


def by_row(table):
    """Undo the notebook's packing, which stores a table column by column because that is smaller."""
    return {**table, "rows": [list(r) for r in zip(*table["rows"])]}


def reward(con, text, gold):
    """What reward training pays for a reply: 1 for the right answer, a little for a query that runs, 0 otherwise."""
    sql = extract_sql(text)
    says_not_here = tidy_spaces(sql).lower() == NOT_HERE.lower()
    if gold == NOT_HERE or says_not_here:
        return float(gold == NOT_HERE and says_not_here)
    try:
        return 1.0 if grade(con, sql, con, gold)[0] else 0.1
    except Exception:
        return 0.0


def same_facts(old, new, sql):
    """Is a reworded question safe to use? Every name and number the query needs must still be there."""
    low = new.lower()
    needed = [v.strip("%").lower() for v in re.findall(r"'((?:[^']|'')*)'", sql)] + re.findall(r"\d+(?:\.\d+)?", old)
    needed = [v.replace("''", "'") for v in needed if v.replace("''", "'") in old.lower()]
    return (3 <= len(new.split()) <= 45 and "\n" not in new and same_question(new) != same_question(old)
            and all(re.search(rf"(?<![\w.]){re.escape(v)}(?!\w)", low) for v in needed)
            and set(re.findall(r"\d+(?:\.\d+)?", new)) <= set(re.findall(r"\d+(?:\.\d+)?", old)))


def score_sheets(examples, outputs, cons):
    """Grade answers about spreadsheets. Unlike score(), row order counts when a sorted list was asked for."""
    results = []
    for e, text in zip(examples, outputs):
        row = {"question": e["question"], "gold": e["sql"], "sql": extract_sql(text), "kind": e["kind"], "ok": False, "error": None}
        con = cons[e["db"]]
        try:
            row["ok"] = grade(con, row["sql"], con, e["sql"])[0]
        except Exception as err:
            row["error"] = str(err)[:300]
        results.append(row)
    return results


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, default=str)
