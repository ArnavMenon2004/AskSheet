import os

import duckdb
import pytest

import t2s


@pytest.mark.parametrize("got,gold,expected", [
    ([(1, "a"), (2, "b")], [("b", 2), ("a", 1)], True),              # order of rows and columns
    ([("a", 1, "x")], [("a", 1)], True),                             # extra column
    ([(1.0001,)], [(1,)], True),                                     # rounding
    ([(0.12,)], [(0.13,)], False),
    ([("a", 2), ("b", 1)], [("a", 1), ("b", 2)], False),             # values swapped between rows
    ([("a",)], [("a", 1)], False),                                   # missing column
    ([(1,), (1,)], [(1,)], False),                                   # duplicate rows
    ([], [(1,)], False),
    ([(None,)], [(0,)], False),
    ([(5, 5)], [(5, 5)], True),                                      # repeated values need two columns
    ([(5,)], [(5, 5)], False),
])
def test_same_answer(got, gold, expected):
    assert t2s.same_answer(got, gold) is expected


@pytest.mark.parametrize("text,sql", [
    ("SELECT 1;", "SELECT 1"),
    ("Here:\n```sql\nSELECT 1;\n```\nDone", "SELECT 1"),
    ("```sql\nSELECT 1", "SELECT 1"),
    ("<think>hmm</think>SELECT 2", "SELECT 2"),
])
def test_extract_sql(text, sql):
    assert t2s.extract_sql(text) == sql


def test_unsafe_or_slow_sql_is_blocked(tmp_path):
    con = t2s.connect()
    with pytest.raises(ValueError):
        t2s.run_select(con, "DROP TABLE x")
    f = tmp_path / "a.csv"
    f.write_text("a\n1\n")
    with pytest.raises(duckdb.Error):
        t2s.run_select(con, f"SELECT * FROM '{f.as_posix()}'")
    with pytest.raises(duckdb.Error):
        t2s.run_select(con, "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range*b.range=7", seconds=1)


def test_schema_quotes_odd_names():
    con = t2s.connect()
    con.execute('CREATE TABLE "my sales"("Unit Price" DOUBLE, city VARCHAR, "show" INTEGER)')
    assert t2s.schema_text(con) == 'CREATE TABLE "my sales"("Unit Price" DOUBLE, city VARCHAR, "show" INTEGER);'


def test_mysql_functions_are_translated():
    ex = t2s.check_example(("aggregation", "Orders in 2024?", "CREATE TABLE o(d DATE); INSERT INTO o VALUES ('2024-05-01')",
                            "SELECT DATE_FORMAT(d, '%Y-%m'), COUNT(*) FROM o GROUP BY 1", "shop"))
    assert ex and "DATE_FORMAT" not in ex["sql"]


def _dies_once(batch):
    flag = batch[0][0]
    if batch[0][1] == 3 and not os.path.exists(flag):
        open(flag, "w").close()
        os._exit(1)
    return [r[1] for r in batch]


def test_a_crashed_worker_is_retried(tmp_path):
    rows = [(str(tmp_path / "flag"), i) for i in range(12)]
    assert t2s.check_all(rows, workers=2, size=3, work=_dies_once) == list(range(12))
    assert (tmp_path / "flag").exists()


def _example(i, domain="shop"):
    return {"kind": "x", "domain": domain, "schema": f"CREATE TABLE t{i}(id INTEGER);", "question": "?", "sql": f"SELECT id FROM t{i}"}


def test_other_tables_are_added_safely():
    examples = [_example(i) for i in range(200)] + [_example(i, "farm") for i in range(900, 903)]
    mixed = t2s.add_other_tables(examples)
    assert t2s.unneeded_share(examples) == 0
    assert 0.75 < t2s.unneeded_share(mixed) < 0.95
    for before, after in zip(examples, mixed, strict=True):
        tables = after["schema"].split("\n")
        assert before["schema"] in tables                       # the needed table is still there
        assert len({t2s._table_name(x) for x in tables}) == len(tables) <= 6
        assert after["sql"] == before["sql"]
    assert all("t9" in x for e in mixed[-3:] for x in e["schema"].split("\n"))   # same subject only
    assert t2s.add_other_tables(examples) == mixed              # repeatable
    assert any(e["schema"].split("\n")[0] != b["schema"] for e, b in zip(mixed, examples))


def test_practice_questions_never_use_a_test_database():
    items = [{"db_id": f"d{i % 10}", "n": i} for i in range(100)]
    got = t2s.practice_items(items, {"d1", "d2"}, dbs=5, per_db=4)
    assert len(got) == 20
    assert not {g["db_id"] for g in got} & {"d1", "d2"}


def test_sample_values_are_short_common_text():
    con = t2s.connect()
    con.execute("CREATE TABLE p(id INTEGER, sex VARCHAR, note VARCHAR)")
    con.execute("INSERT INTO p VALUES (1,'M',repeat('x',40)), (2,'F','a*/b'), (3,'F',NULL), (4,NULL,'two\nlines')")
    assert t2s.schema_text(con, values=True) == "CREATE TABLE p(id INTEGER, sex VARCHAR /* F, M */, note VARCHAR);"
    assert t2s.schema_text(con) == "CREATE TABLE p(id INTEGER, sex VARCHAR, note VARCHAR);"


def test_values_can_be_hidden():
    e = {"schema": "CREATE TABLE p(sex VARCHAR /* F, M */, city VARCHAR /* Pune */);"}
    assert t2s.hide_some_values([e], share=1)[0]["schema"] == "CREATE TABLE p(sex VARCHAR, city VARCHAR);"
    assert t2s.hide_some_values([e], share=0) == [e]


def test_training_never_uses_test_or_practice_questions():
    q = lambda db, text, kind="original": {"db_id": db, "question": text, "type": kind, "query": "SELECT 1"}
    keep_out = [q("test_db", "How many singers are there?"), q("practice_db", "List all cities.")]
    items = [q("test_db", "Anything"), q("practice_db", "Something"), q("a", "how many singers are there"),
             q("a", "Reworded test question", "dk"), q("a", "Good one"), q("b", "good one?"), q("soccer_1", "Too big")]
    assert [i["question"] for i in t2s.spider_training_items(items, keep_out)] == ["Good one"]


def test_reward():
    con = duckdb.connect()
    con.execute("CREATE TABLE t(a VARCHAR, b INT); INSERT INTO t VALUES ('x', 1), ('y', 3)")
    r = lambda text, gold="SELECT sum(b) FROM t": t2s.reward(con, text, gold)
    assert r("```sql\nSELECT 1 + 3\n```") == 1
    assert r("SELECT max(b) FROM t") == 0.1
    assert r("SELECT sum(c) FROM t") == r("DROP TABLE t") == r("") == 0
    assert r(t2s.NOT_HERE) == 0                       # giving up must not pay when the answer is there
    assert r(t2s.NOT_HERE, t2s.NOT_HERE) == 1
    assert r("SELECT sum(b) FROM t", t2s.NOT_HERE) == 0


def test_same_facts():
    sql = "SELECT count(*) FROM t WHERE city = 'New York' AND b > 50"
    ok = lambda new: t2s.same_facts("How many rows have the city New York and b over 50?", new, sql)
    assert ok("Count the rows from New York where b is more than 50")
    assert not ok("Count the rows from York where b is more than 50")
    assert not ok("Count the rows from New York where b is more than 500")
    assert not ok("Count the first 10 rows from New York where b is more than 50")
    assert not ok("How many rows have the city New York and b over 50")


def test_not_here_reply_matches_the_website():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "web", "src", "lib", "used.ts"), encoding="utf-8") as f:
        assert f'NOT_HERE = "{t2s.NOT_HERE}"' in f.read()


def test_second_try_matches_the_website():
    chat = t2s.second_try([], "SELECT x", "no such column")
    with open(os.path.join(os.path.dirname(__file__), "..", "web", "src", "lib", "model.ts"), encoding="utf-8") as f:
        site = f.read()
    assert "`That query failed: ${failed.error}\\nWrite a corrected query.`" in site
    assert chat[1]["content"] == "That query failed: no such column\nWrite a corrected query."


def test_tidy_spaces_leaves_quoted_text_alone():
    assert t2s.tidy_spaces("SELECT  a\n FROM t WHERE b  =  'x  y'") == "SELECT a FROM t WHERE b = 'x  y'"


def _sales():
    con = t2s.connect()
    con.execute("CREATE TABLE s(city VARCHAR, n INT, d DATE); INSERT INTO s VALUES ('A',3,'2024-01-05'),('B',5,'2024-02-01'),('C',3,'2024-02-09'),('D',1,'2024-03-02')")
    return con


def test_grade_checks_order_only_when_the_reference_sorts():
    con = _sales()
    g = lambda sql, gold: t2s.grade(con, sql, con, gold)
    assert g("SELECT city, n FROM s ORDER BY n DESC, city DESC", "SELECT city, n FROM s ORDER BY n DESC") == (True, False)
    assert g("SELECT city, n FROM s ORDER BY n", "SELECT city, n FROM s ORDER BY n DESC")[0] is False
    assert g("SELECT n, city, d FROM s ORDER BY n", "SELECT city, n FROM s") == (True, True)


def test_grade_accepts_ties_but_not_wrong_winners():
    con = _sales()
    g = lambda sql, gold: t2s.grade(con, sql, con, gold)[0]
    top2 = "SELECT city FROM s ORDER BY n DESC LIMIT 2"
    assert g("SELECT city FROM s WHERE city IN ('B','A')", top2) and g("SELECT city FROM s WHERE city IN ('B','C')", top2)
    assert g("SELECT city FROM s WHERE city IN ('A','B','C')", top2)
    assert not g("SELECT city FROM s WHERE city IN ('A','C')", top2)
    assert not g("SELECT city FROM s WHERE city IN ('B','D')", top2)
    assert not g("SELECT city FROM s WHERE city = 'B'", top2)


def test_grade_accepts_repeats_only_in_a_plain_list():
    con = duckdb.connect()
    con.execute("CREATE TABLE t(a VARCHAR, b INT); INSERT INTO t VALUES ('x', 1), ('x', 2), ('y', 3)")
    g = lambda sql, gold: t2s.grade(con, sql, con, gold)[0]
    assert g("SELECT a FROM t", "SELECT DISTINCT a FROM t")
    assert not g("SELECT a FROM t WHERE b < 3", "SELECT DISTINCT a FROM t")       # an answer is missing
    assert not g("SELECT a FROM t", "SELECT DISTINCT a FROM t WHERE b < 3")       # an answer too many
    assert not g("SELECT count(a) FROM t", "SELECT count(DISTINCT a) FROM t")     # counts must not repeat
    assert not g("SELECT DISTINCT a FROM t", "SELECT a FROM t")                   # the repeats were wanted


def test_grade_accepts_months_written_differently():
    con = _sales()
    gold = "SELECT date_trunc('month', d) AS m, count(*) FROM s GROUP BY m ORDER BY m"
    for m in ("month(d)", "strftime(d, '%Y-%m')", "monthname(d)", "date_trunc('month', d)"):
        assert t2s.grade(con, f"SELECT {m} AS m, count(*) FROM s GROUP BY m ORDER BY min(d)", con, gold)[0], m


def test_prompt_matches_the_website():
    """web/src/lib/clean.test.ts checks the site against the same file."""
    import os
    con = t2s.connect()
    con.execute("CREATE TABLE t(order_id BIGINT, city VARCHAR); INSERT INTO t VALUES (1,'Pune'),(2,'Pune'),(3,'Delhi')")
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompt_example.txt"), encoding="utf-8") as f:
        assert t2s.schema_text(con, values=True).strip() == f.read().strip()
