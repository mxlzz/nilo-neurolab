"""Offline audit of NC-C2 archived results; no neuronal replay."""
import base64, gzip, hashlib, json, sys
from pathlib import Path
p=Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(p).hexdigest()=="dcbbed1f0c9ed70e4a949b28a6940e9f73486fd0ad0059d157675fd7cc4ac2bc"
raw=gzip.decompress(base64.b64decode(p,validate=True))
assert hashlib.sha256(raw).hexdigest()=="9c63d83b52ba9cd4586536399e1eaf5c6658c5d51b75a8ab935574e1c0fc5a29"
r=json.loads(raw)
assert len(r['T'])==11 and len(r['P']['rows'])==15 and len(r['F']['rows'])==32
for t in r['T']:
    j=[(i,json.loads(e),json.loads(a)) for i,e,a in t['journal']]
    assert len({x[0] for x in j})==len(j)
    if t['case']!='guards':
        e=next(e for i,e,a in j if e['kind']=='result')
        ans=t['answer']
        l=next(e['enabled'] for i,e,a in j if e['kind']=='learning')
        m=e['status'] in ('verified_success','verified_failure') and bool(e['measurement_id'])
        s=((e['delta']>0)-(e['delta']<0)) if m else None
        assert t['effects']==int(m) and ans==dict(measured=m,consequence=m and l and e['consequence'],reward=s if m and l and e['feedback'] else None)
for p in r['P']['rows']:
    assert p['snapshot']==r['P']['expected_snapshot'] and p['effects']==1
for actor,j in r['F']['journals'].items():
    assert len(j)==128 and len(set(i for i,e,a in j))==128
    rr=[x for x in r['F']['rows'] if x['actor']==actor]
    assert len(rr)==16
    for i,x in enumerate(rr):
        assert x['adapter']==x['direct'] and x['tick']==33*(i+1)
        es=[json.loads(e) for _,e,_ in j[8*i:8*i+8]]
        assert es[6]['op']==x['action'] and es[6]['delta']==(1 if ('rest','wait').index(x['action'])==x['h'] else -1)
        assert es[7]['action_id']==es[6]['action_id']
    assert rr[-1]['direct']==r['F']['final'][actor]
print('AUDIT_PASS',r['environment'],r['wall_seconds'],r['peak_traced_bytes'])
