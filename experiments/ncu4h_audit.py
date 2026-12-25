"""Independent arithmetic comparison of persisted probes/checkpoint payloads."""
import json,hashlib,sys
from pathlib import Path
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def compare(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        return max((compare(a[k],b[k]) for k in a if k!='tick'),default=0.)
    if isinstance(a,list):
        assert len(a)==len(b)
        return max((compare(x,y) for x,y in zip(a,b)),default=0.)
    if isinstance(a,float):return abs(a-b)
    assert a==b;return 0.
def payload(x):return json.loads(x)['payload']
def tables(g):
    p=payload(g);p=payload(p['brain']);p=payload(p['brain']);p=payload(p['core']);return payload(p['base'])['tables']
def main(h,g):
    d=read(h/'baseline.json');audit={}
    for p in sorted(h.glob('*_*/summary.json')):
        arm=p.parent.name;z=read(p);x=read(p.parent/'probes.json');orig=g/arm;before=read(orig/'probes.json')['hold']
        dd=compare(x['d'],d);gg=compare(x['g'],before);assert max(dd,gg)<=1e-12
        snap=p.parent/'checkpoint.json';orig_snap=orig/'checkpoint.json';assert sha(snap)==z['checkpoint_sha256'] and sha(orig_snap)==z['original_sha256']
        a=payload(snap.read_text())['g'];b=orig_snap.read_text();assert tables(a)==tables(b) and payload(a)['gate']==payload(b)['gate']
        assert sum(r['strict'] for r in x['g'])==z['hold']
        audit[arm]=dict(d_max_delta=dd,g_max_delta=gg,rows_exact=True,gate_exact=True,hold=z['hold'])
    assert len(audit)==6
    report=dict(passed=True,arms=audit);(h/'audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
