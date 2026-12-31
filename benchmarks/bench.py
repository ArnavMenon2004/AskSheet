"""Speed + correctness smoke test for small text-to-SQL models on CPU (llama.cpp server)."""
import json, random, re, statistics as st, subprocess, sys, time, urllib.request
from datetime import date, timedelta
import duckdb

SERVER, MODEL, THREADS, PORT, OUT = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]

# --- synthetic data, fixed seed ---
random.seed(7)
con = duckdb.connect()
con.execute("CREATE TABLE sales(order_id INTEGER, order_date DATE, customer VARCHAR, city VARCHAR, product VARCHAR, category VARCHAR, quantity INTEGER, unit_price DOUBLE, discount_pct DOUBLE, returned BOOLEAN)")
prods = [("Laptop","Electronics",55000),("Phone","Electronics",22000),("Headphones","Electronics",2500),("Desk","Furniture",8000),("Chair","Furniture",4500),("Lamp","Furniture",1200),("Notebook","Stationery",80),("Pen Set","Stationery",250)]
cities = ["Mumbai","Delhi","Bengaluru","Chennai","Pune"]
rows = []
for i in range(1, 601):
    p, c, pr = random.choice(prods)
    rows.append((i, date(2025,1,1)+timedelta(days=random.randrange(540)), f"Customer {random.randrange(1,61)}", random.choice(cities), p, c, random.randrange(1,9), pr*random.uniform(.9,1.1), random.choice([0,0,5,10,15]), random.random()<.12))
con.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
SCHEMA = "CREATE TABLE sales(order_id INTEGER, order_date DATE, customer VARCHAR, city VARCHAR, product VARCHAR, category VARCHAR, quantity INTEGER, unit_price DOUBLE, discount_pct DOUBLE, returned BOOLEAN);"

Q = [
 ("How many orders are there?", "SELECT count(*) FROM sales"),
 ("How many orders came from Pune?", "SELECT count(*) FROM sales WHERE city='Pune'"),
 ("What is the total quantity sold for each product?", "SELECT product,sum(quantity) FROM sales GROUP BY 1"),
 ("Which 5 products have the highest revenue, where revenue is quantity times unit price? Show product and revenue.", "SELECT product,sum(quantity*unit_price) r FROM sales GROUP BY 1 ORDER BY r DESC LIMIT 5"),
 ("What is the average unit price in each category?", "SELECT category,avg(unit_price) FROM sales GROUP BY 1"),
 ("How many orders were returned in each city?", "SELECT city,count(*) FROM sales WHERE returned GROUP BY 1"),
 ("Show the number of orders per month in 2025. Show month number and count.", "SELECT month(order_date),count(*) FROM sales WHERE year(order_date)=2025 GROUP BY 1"),
 ("Which customer placed the most orders? Show the customer and the number of orders.", "SELECT customer,count(*) c FROM sales GROUP BY 1 HAVING count(*)=(SELECT max(c) FROM (SELECT count(*) c FROM sales GROUP BY customer))"),
 ("What percentage of all orders were returned?", "SELECT 100.0*count(*) FILTER (returned)/count(*) FROM sales"),
 ("What is the total revenue after discount, where revenue is quantity times unit price and discount_pct is a percentage?", "SELECT sum(quantity*unit_price*(1-discount_pct/100)) FROM sales"),
 ("List the cities with more than 120 orders.", "SELECT city FROM sales GROUP BY 1 HAVING count(*)>120"),
 ("How many different customers bought a Laptop?", "SELECT count(DISTINCT customer) FROM sales WHERE product='Laptop'"),
 ("For each category, which product sold the highest total quantity? Show category and product.", "SELECT category,product FROM (SELECT category,product,rank() OVER (PARTITION BY category ORDER BY sum(quantity) DESC) k FROM sales GROUP BY 1,2) WHERE k=1"),
 ("How many more orders were there in March 2026 than in March 2025?", "SELECT count(*) FILTER (year(order_date)=2026)-count(*) FILTER (year(order_date)=2025) FROM sales WHERE month(order_date)=3"),
 ("Which customers have never returned an order?", "SELECT customer FROM sales GROUP BY 1 HAVING NOT bool_or(returned)"),
]

def norm(rs):
    f = lambda v: round(float(v),2) if isinstance(v,(int,float)) and not isinstance(v,bool) or type(v).__name__=="Decimal" else str(v)
    return sorted((tuple(sorted((f(v) for v in r), key=str)) for r in rs), key=str)

def same(got, gold):
    # extra columns are allowed; the needed columns must match exactly, with the same rows
    from itertools import combinations
    if len(got)!=len(gold) or not gold: return len(got)==len(gold)
    k=len(gold[0]); g=norm(gold)
    return any(norm([tuple(r[i] for i in c) for r in got])==g for c in combinations(range(len(got[0])),k))

def run(sql):
    # model SQL is untrusted: single read-only statement on an in-memory db with file access off
    if not re.match(r"\s*(select|with)\b", sql, re.I): raise ValueError("not a SELECT")
    return con.execute(sql).fetchall()
con.execute("SET enable_external_access=false")

proc = subprocess.Popen([SERVER,"-m",MODEL,"-t",THREADS,"-tb",THREADS,"-c","4096","-np","1","--host","127.0.0.1","--port",str(PORT),"--jinja","--reasoning-budget","0"], stdout=subprocess.DEVNULL, stderr=open(OUT+".log","w"))
base = f"http://127.0.0.1:{PORT}"
def post(path, body):
    r = urllib.request.Request(base+path, json.dumps(body).encode(), {"Content-Type":"application/json"})
    return json.load(urllib.request.urlopen(r, timeout=300))
def ask(q):
    return post("/v1/chat/completions", {"messages":[
        {"role":"system","content":"You write DuckDB SQL. Reply with one SQL query and nothing else.\n\n"+SCHEMA},
        {"role":"user","content":q}], "temperature":0, "max_tokens":300, "cache_prompt":True,
        "chat_template_kwargs":{"enable_thinking":False}})
try:
    t=time.time()
    while True:
        try:
            urllib.request.urlopen(base+"/health", timeout=2); break
        except Exception:
            if proc.poll() is not None: raise SystemExit("server exited; see log")
            if time.time()-t>180: raise SystemExit("server timeout")
            time.sleep(.3)
    load=time.time()-t
    res=[]
    for q,gold in Q:
        t=time.time(); d=ask(q); wall=time.time()-t
        txt=d["choices"][0]["message"].get("content") or ""
        txt=re.sub(r"<think>.*?</think>","",txt,flags=re.S)
        m=re.search(r"```(?:sql|duckdb)?\s*(.*?)```",txt,re.S|re.I)
        sql=(m.group(1) if m else txt).strip().split(";")[0]
        try: got=run(sql); ok=same(got,run(gold)); err=None
        except Exception as e: ok=False; err=str(e).splitlines()[0][:140]
        tm=d.get("timings",{})
        res.append(dict(q=q,sql=sql,ok=ok,err=err,wall=wall,out_tok=tm.get("predicted_n"),tps=tm.get("predicted_per_second"),pps=tm.get("prompt_per_second"),prompt_n=tm.get("prompt_n")))
finally:
    proc.terminate(); proc.wait()
json.dump(dict(model=MODEL,threads=THREADS,load=load,res=res),open(OUT,"w"),indent=1)
w=[r["wall"] for r in res]
print(f"{MODEL.split('/')[-1]:16} t={THREADS:>2} load={load:4.1f}s first={w[0]:5.2f}s median={st.median(w[1:]):5.2f}s max={max(w):5.2f}s tok/s={st.median(r['tps'] for r in res):6.1f} runs={sum(r['err'] is None for r in res)}/{len(res)} correct={sum(r['ok'] for r in res)}/{len(res)}")
