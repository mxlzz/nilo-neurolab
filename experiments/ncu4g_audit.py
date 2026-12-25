"""Offline journal and checkpoint arithmetic audit (no candidate imports)."""
import json,sys,itertools,hashlib,math
from collections import Counter
from pathlib import Path
B=list(itertools.product(range(2),repeat=3));O=list(itertools.permutations(range(3)));A=('t0','t1')
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def unwrap(s):return json.loads(s)['payload']
def tables(s):
    p=unwrap(s);p=unwrap(p['brain']);p=unwrap(p['core']);return unwrap(p['base'])['tables']
def keep(k):return k[0]!=1 or k[1]==-1
def old(t):return {f:[r for r in rows if keep(r if f=='support' else r[0])] for f,rows in t.items()}
def summary(rows):
    return [sum(r['strict'] for r in rows if r['kind']=='sense'),sum(r['strict'] for r in rows if r['kind']=='temporal'),sum(sum(r['effect_strict'].values()) for r in rows if r['kind']=='temporal' and r['obs'][1] and r['obs'][3]),sum(r['success'] for r in rows if r['kind']=='move')]
def main(root,base):
    original=old(tables(base.read_text()));report={}
    for rel,mode in itertools.product((0,2),('SELECT','FIX','FULL')):
        n=f'{rel}_{mode}';p=root/n;rec=read(p/'summary.json');pr=read(p/'probes.json');snap=read(p/'checkpoint.json')['payload']
        losses=[0.,0.,0.];models={};cnt=Counter();exp=Counter();last=-1;num=0
        raw=[json.loads(s) for s in (p/'train.jsonl').read_text().splitlines()]
        expected=[(B[(i+j)%8],o) for j in range(128) for o in (O[0],O[-1]) for i in range(8)];assert len(raw)==len(expected)
        for r,(x,o) in zip(raw,expected):
            gate=0 if mode=='FIX' else min(range(3),key=lambda i:losses[i]);assert tuple(r['x'])==x and tuple(r['order'])==o and r['gate']==gate
            b=(*x,0,0,1) if mode=='FULL' else (gate//2,gate%2,x[gate],0,0,1)
            assert tuple(r['bits'])==b and r['target']==A[x[rel]] and r['action'] in A and r['tick']>last;last=r['tick']
            ok=r['action']==r['target'];y=3 if ok else 0;assert r['effect']==y and r['reward']==(1 if ok else -1)
            cnt[b,r['action']]+=1
            assert type(r['explored']) is bool
            if r['explored']:
                num+=1
                for i,v in enumerate(x):
                    k=(i,v,r['action']);exp[k]+=1;q=models.setdefault(k,[1]*4);total=sum(q);losses[i]+=sum((w/total-int(j==y))**2 for j,w in enumerate(q));q[y]+=1
        state=snap['gate'];assert state['n']==num and state['errors']==losses and state['models']==[[list(k),v] for k,v in sorted(models.items())]
        g=0 if mode=='FIX' else min(range(3),key=lambda i:losses[i]);assert g==rec['gate']
        for phase in ('hold','retained','active'):
            rows=pr[phase];spec=[(B[i%8],O[i%6]) for i in range(64)] if phase=='active' else [(x,o) for o in O[1:-1] for x in B]
            assert len(rows)==len(spec)
            for r,(x,o) in zip(rows,spec):
                assert tuple(r['x'])==x and tuple(r['order'])==o and r['gate']==g and r['effect'] is None and r['reward'] is None
                b=(*x,0,0,1) if mode=='FULL' else (g//2,g%2,x[g],0,0,1)
                assert tuple(r['bits'])==b and r['target']==A[x[rel]] and r['strict']==(r['scores'][r['target']]>max(v for k,v in r['scores'].items() if k!=r['target'])+1e-10)
                if phase!='active':assert r['explored'] is None and r['action']==max(A,key=lambda a:r['scores'][a])
            if phase!='active':assert sum(r['strict'] for r in rows)==rec['hits' if phase=='hold' else 'retained']
        keys={tuple(r['bits']) for r in pr['hold']};assert rec['key_min']==min(cnt[k,a] for k in keys for a in A) and rec['exploration_min']==min(exp[i,v,a] for i in range(3) for v in (0,1) for a in A)
        assert original==old(tables(snap['brain'])) and summary(pr['regression'])==[6,16,8,10] and rec['checkpoint_sha256']==sha(p/'checkpoint.json')
        assert rec['passed'] and rec['hits']==(16 if rel==2 and mode=='FIX' else 32) and (mode!='SELECT' or g==rel)
        report[n]=dict(train=len(raw),explored=num,gate=g,hits=rec['hits'],old_rows_exact=True,regression=summary(pr['regression']),losses=losses)
    out=dict(passed=True,arms=report,train=sum(v['train'] for v in report.values()),holdout_and_retention_probes=6*64,active_no_feedback=6*64)
    (root/'audit.json').write_text(json.dumps(out,sort_keys=True,indent=2)+'\n');print(json.dumps(out))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
