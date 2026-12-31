import json,os,re,statistics as st,sys
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
ROOT=sys.argv[1]
src=open(ROOT+'/bench/bench.py',encoding='utf-8').read().split('proc = subprocess.Popen')[0]
argv=sys.argv; sys.argv=['x','','','0','0','']; ns={}; exec(src,ns); sys.argv=argv
SYSTEM="You write DuckDB SQL. Reply with one SQL query and nothing else.\n\n"+ns['SCHEMA']
class H(SimpleHTTPRequestHandler):
    def __init__(s,*a,**k): super().__init__(*a,directory=ROOT+'/web',**k)
    def end_headers(s):
        for k,v in (('Cross-Origin-Opener-Policy','same-origin'),('Cross-Origin-Embedder-Policy','require-corp'),('Cache-Control','no-store')): s.send_header(k,v)
        super().end_headers()
    def translate_path(s,p):
        m=re.fullmatch(r'/models/([\w.-]+\.gguf)',p.split('?')[0])
        return f'{ROOT}/models/{m[1]}' if m else super().translate_path(p)
    def js(s,o):
        b=json.dumps(o).encode(); s.send_response(200); s.send_header('Content-Type','application/json'); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_GET(s):
        if s.path=='/questions': return s.js({'system':SYSTEM,'questions':[q for q,_ in ns['Q']]})
        super().do_GET()
    def do_POST(s):
        d=json.loads(s.rfile.read(int(s.headers['Content-Length'])))
        for r,(q,g) in zip(d['res'],ns['Q']):
            m=re.search(r'```(?:sql|duckdb)?\s*(.*?)```',r['text'],re.S|re.I); sql=(m[1] if m else r['text']).strip().split(';')[0]; r['sql']=sql
            try: r['ok']=ns['same'](ns['run'](sql),ns['run'](g)); r['err']=None
            except Exception as e: r['ok']=False; r['err']=str(e)[:140]
        w=[r['wall'] for r in d['res']]
        json.dump(d,open(f"{ROOT}/bench/web-{d['model']}-{d['mode']}.json",'w'),indent=1)
        s.js(dict(correct=sum(r['ok'] for r in d['res']),n=len(w),first=round(w[0],2),median=round(st.median(w[1:]),2),max=round(max(w),2)))
ThreadingHTTPServer(('127.0.0.1',8092),H).serve_forever()
