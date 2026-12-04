import hashlib,json,urllib.request
from pathlib import Path
root=Path(__file__).resolve().parents[2]
def get(path):
    with urllib.request.urlopen('http://127.0.0.1:8765'+path) as r:return r.read()
assets={}
for name in ('style.css','learn.js','index.html'):
    local=(root/'static'/name).read_bytes()
    remote=get('/' if name=='index.html' else '/static/'+name+'?v=desktop-20261203c')
    assets[name]={'matches':local==remote,'sha256':hashlib.sha256(local).hexdigest()}
before=json.loads((root/'benchmarks/desktop-ui/db.before.json').read_text())
current={}
for name in before:
    p=root/'data'/name
    current[name]=[hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_mtime_ns] if p.exists() else None
st=json.loads(get('/api/siwc/status'))
report={'assets':assets,'real_db_unchanged':before==current,'health':json.loads(get('/api/health')),'siwc':{k:st.get(k) for k in ('connected','plan_scope','login_pending')},'model_configured':bool(st.get('model')),'restart':'Blocked: listener 28716 is verified Study_Poc server.py, parent 13772 venv launcher; original parent 9228 exited; no managed server terminal or graceful shutdown endpoint. No force kill attempted.'}
print(json.dumps(report,indent=2))
(root/'benchmarks/desktop-ui/live-verification.json').write_text(json.dumps(report,indent=2))
assert all(x['matches'] for x in assets.values())
assert report['real_db_unchanged']
