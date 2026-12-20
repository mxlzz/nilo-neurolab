"""Offline arithmetic verification; no candidate/runner import. Not independent personnel."""
import json, itertools, sys, math, hashlib, random
from pathlib import Path
from collections import Counter
import numpy as np
ST=[(0,0),(1,0)]
ALL=list(itertools.product(range(2),repeat=4))
TR=[x for x in ALL if not (x[1] and x[3])]
HO=[x for x in ALL if x[1] and x[3]]
IDS={'static':('a0','a1'),'temporal':('b0','b1')}
def key(c,x):
    raw=(x[0],x[1],0,0,0) if c=='static' else (1,*x)
    return (int(c=='temporal'),*(2*b-1 for b in raw[::-1]))
def estimate(rows,k,default):
    if not rows:return np.asarray(default)
    X=np.asarray([[1,*h[1:]] for h,_ in rows],float)
    Y=np.asarray([v for _,v in rows],float)
    Y=np.concatenate((Y,np.zeros((X.shape[1],)+Y.shape[1:])),axis=0)
    X=np.vstack((X,.1*np.eye(X.shape[1])))
    return np.asarray([1,*k[1:]])@np.linalg.lstsq(X,Y,rcond=None)[0]
def audit(obj):
    mode=obj['mode'];seed=obj['seed'];rng=random.Random(seed+1000000)
    target={};effects_map={}
    for c in IDS:
        a=list(IDS[c]);rng.shuffle(a);target[c]=a;p=[-1,1];rng.shuffle(p);effects_map[c]=dict(zip(IDS[c],p))
    assert obj['mapping']=={'targets':target,'effects':effects_map}
    expected=[('static',x) for _ in range(64) for x in ST]+[('temporal',x) for _ in range(64) for x in TR]
    assert len(obj['events'])==len(expected)
    E={};U={};M={};S=set();cov=Counter();prefix=None
    def probs(k,a):
        if (*k,a) in E:return E[(*k,a)]
        if mode=='T':return (.5,.5)
        p=np.maximum(0,estimate([(h[:-1],v) for h,v in sorted(E.items()) if h[0]==k[0] and h[-1]==a],k,[.5,.5]))
        return tuple(p/p.sum()) if p.sum()>0 else (.5,.5)
    def util(k):
        v=U.get(k,(0.,0.))
        if mode=='T':return v
        return tuple(v[i] if (*k,i) in S else float(np.clip(estimate([(h,u[i]) for h,u in sorted(U.items()) if h[0]==k[0] and (*h,i) in S],k,0.),-1,1)) for i in range(2))
    counts={}
    def probes(label):
        count=[0,0,0];hits=[0,0,0];pr=0;rows=obj['sondes'][label]
        spec=[('static',x) for x in ST]+([] if label=='static' else [('temporal',x) for x in ALL])
        assert len(rows)==len(spec)
        for z,(c,x) in zip(rows,spec):
            assert (z['c'],tuple(z['x']))==(c,x)
            k=key(c,x);u=util(k);ps={a:probs(k,a) for a in IDS[c]}
            scores={}
            for a in IDS[c]:
                s,l=M.get((*k,a),(0.,1.))
                scores[a]=s/(1-l) if l!=1 else (0. if mode=='T' and (*k,a) not in E else sum(p*v for p,v in zip(ps[a],u)))
                assert np.allclose(ps[a],z['p'][a],rtol=0,atol=1e-9)
                assert math.isclose(scores[a],z['scores'][a],abs_tol=1e-9,rel_tol=0)
            assert np.allclose(u,z['u'],rtol=0,atol=1e-9)
            t=target[c][x[0]];other=next(a for a in IDS[c] if a!=t)
            strict=scores[t]>scores[other]+1e-10
            assert z['target']==t and z['strict']==strict and z['a'] in IDS[c]
            assert scores[z['a']] >= max(scores.values())-1e-9
            group=0 if c=='static' else 2 if x in HO else 1
            count[group]+=strict;hits[group]+=z['a']==t
            if group==2:
                for a in IDS[c]:
                    i=int(effects_map[c][a]==1);pr+=ps[a][i]>ps[a][1-i]+1e-10
                assert k not in U and all((*k,a) not in M and (*k,a) not in E for a in IDS[c])
        counts[label]={'strict':count,'hits':hits,'holdout_effect_strict':pr}
    last=-1
    for i,(z,(c,x)) in enumerate(zip(obj['events'],expected)):
        if i==128:probes('static')
        assert z[0]==c and tuple(z[1])==x and z[2] in IDS[c] and z[5]>last
        last=z[5];a=z[2];y=effects_map[c][a];r=1 if a==target[c][x[0]] else -1
        assert z[3:5]==[y,r];j=int(y==1);k=key(c,x);ka=(*k,a)
        p=tuple(float(h==j) for h in range(2))
        E[ka]=p if ka not in E else tuple(.875*v+.125*w for v,w in zip(E[ka],p))
        v=list(U.get(k,(0.,0.)));v[j]=.875*v[j]+.125*r;U[k]=tuple(v);S.add((*k,j))
        s,l=M.get(ka,(0.,1.));M[ka]=(.875*s+.125*r,.875*l)
        cov[(c,x,a)]+=1
    for phase in ('joint','retain'):probes(phase)
    expected_tables={'effects':[[list(k),list(v)] for k,v in sorted(E.items())],'utility':[[list(k),list(v)] for k,v in sorted(U.items())],'mass':[[list(k),list(v)] for k,v in sorted(M.items())],'support':[list(k) for k in sorted(S)]}
    assert obj['tables']==expected_tables
    minimum=min(cov[(c,x,a)] for c,xs in [('static',ST),('temporal',TR)] for x in xs for a in IDS[c])
    assert minimum==obj['coverage_min'] and obj['digests'][1]==obj['digests'][2]
    passed=minimum>=4 and counts['static']['strict']==[2,0,0] and all(counts[p]['strict']==([2,12,4] if mode=='U' else [2,12,0]) for p in ('joint','retain'))
    if mode=='U':passed=passed and obj['restore'] is True and all(counts[p]['holdout_effect_strict']==8 for p in ('joint','retain'))
    return dict(seed=seed,mode=mode,coverage_min=minimum,sondes=counts,passed=passed,rows={k:len(v) for k,v in expected_tables.items()})
if __name__=='__main__':
    p=Path(sys.argv[1]);rows=[json.loads(x) for x in (p/'events.jsonl').read_text().splitlines()]
    expected=[(s,m) for s in range(202612200100,202612200104) for m in ('U','T')]
    assert [(x['seed'],x['mode']) for x in rows]==expected
    ledger=[json.loads(x) for x in (p/'ledger.jsonl').read_text().splitlines()]
    assert [(x['seed'],x['mode'],x['status']) for x in ledger]==[(s,m,v) for s,m in expected for v in ('START','COMPLETE')]
    results=[audit(x) for x in rows]
    out=dict(cases=results,passed=all(x['passed'] for x in results),events=sum(len(x['events']) for x in rows),files={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted(p.iterdir()) if x.is_file()})
    (p/'audit.json').write_text(json.dumps(out,sort_keys=True,separators=(',',':'))+'\n')
    print(json.dumps(out))
