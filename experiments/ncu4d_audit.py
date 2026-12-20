"""Offline arithmetic audit for NC-U4-D; intentionally no candidate or runner imports."""
import itertools,json,random,sys,hashlib,math
from pathlib import Path
from collections import Counter
import numpy as np
SEEDS=range(202612200200,202612200204)
TRAIN=[(None,False),(0,False),(1,False),(1,True)];HOLD=[(None,True),(0,True)]
COMB=list(itertools.product(range(2),repeat=4));TTRAIN=[x for x in COMB if not (x[1] and x[3])];THOLD=[x for x in COMB if x[1] and x[3]]
POS=list(itertools.product(range(3),range(2)));GOALS=((0,0),(2,1));STARTS=[(p,g) for g in GOALS for p in POS if p!=g]
IDS=('a0','a1','a2');TEMP=('t0','t1');MOV=('m0','m1','m2','m3')
MASKS={'sense':IDS,'temporal':TEMP,'move':MOV};CUES=tuple(MASKS);PROFILES=list(itertools.product((-1,1),repeat=2))
def world(seed):
    rng=random.Random(seed+1000000);e=PROFILES.copy();rng.shuffle(e);g=list(IDS);rng.shuffle(g);dirs=[(-1,0),(1,0),(0,-1),(0,1)];rng.shuffle(dirs)
    r=random.Random(seed+2000000);t=list(TEMP);r.shuffle(t);p=PROFILES.copy();r.shuffle(p)
    return dict(effects=dict(zip(IDS,e)),goals=dict(zip((None,0,1),g)),dirs=dict(zip(MOV,dirs)),temporal_targets=t,temporal_effects=dict(zip(TEMP,p[:2])))
def target(e,c,x):return e['goals'][x[0]] if c=='sense' else e['temporal_targets'][x[0]]
def effect(e,c,a):return e['effects' if c=='sense' else 'temporal_effects'][a]
def key(c,x):
    if c=='sense':
        s,n=x;raw=(int(s is not None),0 if s is None else s,int(n),0,0,0)
    elif c=='temporal':raw=(1,*x,0)
    else:
        p,g=x;raw=(p[0]//2,p[0]%2,p[1],g[0]//2,g[0]%2,g[1])
    return CUES.index(c),*(2*b-1 for b in raw[::-1])
def move(e,p,g,a):
    d=e['dirs'][a];q=(max(0,min(2,p[0]+d[0])),max(0,min(1,p[1]+d[1])))
    return q,(1 if q!=p else -1,1 if q==g else -1)
def estimate(rows,k,default):
    if not rows:return np.asarray(default,dtype=float)
    X=np.asarray([[1,*h[1:]] for h,_ in rows],float);Y=np.asarray([v for _,v in rows],float)
    Y=np.concatenate((Y,np.zeros((X.shape[1],)+Y.shape[1:])),axis=0);X=np.vstack((X,.1*np.eye(X.shape[1])))
    return np.asarray([1,*k[1:]])@np.linalg.lstsq(X,Y,rcond=None)[0]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit(root,seed,mode):
    r=json.loads((root/'result.json').read_text());assert (r['seed'],r['mode'])==(seed,mode)
    e=world(seed)
    expected_env={**e,'goals':[[k,v] for k,v in e['goals'].items()]}
    assert json.loads(json.dumps(expected_env))==r['env']
    journal=[json.loads(x) for x in (root/'journal.jsonl').read_text().splitlines()];i=0;last=-1
    E={};U={};M={};S=set();cov=Counter();successes=Counter();probes={};digests={}
    def take():
        nonlocal i,last
        z=journal[i];i+=1;assert z[-1]>last;last=z[-1];return z
    def update_effect(k,a,y):
        j=PROFILES.index(y);p=tuple(float(h==j) for h in range(4));ka=(*k,a)
        E[ka]=p if ka not in E else tuple(.875*v+.125*w for v,w in zip(E[ka],p));return j
    def mass(ka,v,alpha):
        s,l=M.get(ka,(0.,1.));M[ka]=((1-alpha)*s+alpha*v,(1-alpha)*l)
    def direct(c,x):
        z=take();assert z[0]==c and tuple(z[1])==x and z[2] in MASKS[c]
        a=z[2];y=effect(e,c,a);v=1 if a==target(e,c,x) else -1;assert tuple(z[3])==y and z[4]==v
        k=key(c,x);j=update_effect(k,a,y);mass((*k,a),v,.125)
        u=list(U.get(k,(0.,)*4));u[j]=.875*u[j]+.125*v;U[k]=tuple(u);S.add((*k,j));cov[c,x,a]+=1
    def ps(k,a):
        if (*k,a) in E:return E[(*k,a)]
        if mode=='T':return (.25,)*4
        z=np.maximum(0,estimate([(h[:-1],v) for h,v in sorted(E.items()) if h[0]==k[0] and h[-1]==a],k,[.25]*4))
        return tuple(z/z.sum()) if z.sum()>0 else (.25,)*4
    def util(k):
        v=U.get(k,(0.,)*4)
        if mode=='T':return v
        return tuple(v[j] if (*k,j) in S else float(np.clip(estimate([(h,w[j]) for h,w in sorted(U.items()) if h[0]==k[0] and (*h,j) in S],k,0.),-1,1)) for j in range(4))
    def query(k,ids,logged):
        u=util(k);p={a:ps(k,a) for a in ids};s={}
        for a in ids:
            v,l=M.get((*k,a),(0.,1.));s[a]=v/(1-l) if l!=1 else (0. if mode=='T' and (*k,a) not in E else sum(x*y for x,y in zip(p[a],u)))
        assert set(logged)==set(ids) and all(math.isclose(s[a],logged[a],rel_tol=0,abs_tol=1e-9) for a in ids)
        return s,p,u
    def probe(phase,cues):
        record=json.loads((root/(phase+'.json')).read_text());assert record['events']==i;digests[phase]=record['digest'];rows=record['rows']
        specs=[]
        for c in cues:
            specs.extend((c,x) for x in (TRAIN+HOLD if c=='sense' else COMB if c=='temporal' else STARTS))
        assert len(rows)==len(specs)
        out=dict(sense=[0,0],temporal=[0,0],temporal_effects=0,move=0)
        for row,(c,x) in zip(rows,specs):
            assert row['kind']==c
            if c!='move':
                assert tuple(row['obs'])==x;k=key(c,x);s,p,u=query(k,MASKS[c],row['scores']);a=row['action'];q=target(e,c,x)
                assert row['target']==q and a in MASKS[c] and s[a]>=max(s.values())-1e-9
                assert row['correct']==(a==q);strict=bool(s[q]>max(v for z,v in s.items() if z!=q)+1e-10);assert row['strict']==strict
                h=HOLD if c=='sense' else THOLD;out[c][int(x in h)]+=int(strict)
                assert np.allclose(u,row['utility'],rtol=0,atol=1e-9)
                for z in MASKS[c]:
                    assert np.allclose(p[z],row['profiles'][z],rtol=0,atol=1e-9)
                    j=PROFILES.index(effect(e,c,z));strictp=bool(p[z][j]>max(v for k0,v in enumerate(p[z]) if k0!=j)+1e-10)
                    assert strictp==row['effect_strict'][z]
                    if c=='temporal' and x in h:out['temporal_effects']+=int(strictp)
                    if x in h:assert (*k,z) not in E and (*k,z) not in M and k not in U
            else:
                p,g=x;assert tuple(row['start'])==p and tuple(row['goal'])==g and 1<=len(row['path'])<=4
                for step in row['path']:
                    assert tuple(step['p'])==p and p!=g;s,_,_=query(key('move',(p,g)),MOV,step['scores'])
                    a=step['action'];assert a in MOV and s[a]>=max(s.values())-1e-9
                    p,y=move(e,p,g,a);assert tuple(step['q'])==p
                assert row['success']==(p==g);out['move']+=int(p==g)
        probes[phase]=out
    for _ in range(128):
        for x in TRAIN:direct('sense',x)
    probe('sense',('sense',))
    for _ in range(64):
        for x in TTRAIN:direct('temporal',x)
    probe('temporal',('sense','temporal'))
    for _ in range(64):
        for start,g in STARTS:
            p=start;trace=[]
            for j in range(4):
                z=take();assert z[0]=='move' and tuple(z[1])==start and tuple(z[2])==g and z[3]==j and tuple(z[4])==p
                a=z[5];assert a in MOV;k=key('move',(p,g));q,y=move(e,p,g,a)
                assert tuple(z[6])==q and tuple(z[7])==y;update_effect(k,a,y);trace.append((*k,a));p=q
                if p==g:break
            v=1 if p==g else -1;z=take();assert z[0]=='settle' and tuple(z[1])==start and tuple(z[2])==g and z[3]==v
            for ka in trace:mass(ka,v,1/32)
            successes[start,g]+=int(v==1)
    probe('joint',CUES);probe('retain',CUES);assert i==len(journal)==r['events']
    rows=lambda d:[[list(k),list(v)] for k,v in sorted(d.items())]
    assert r['tables']==dict(effects=rows(E),utility=rows(U),mass=rows(M),support=[list(k) for k in sorted(S)])
    coverage={c:min(cov[c,x,a] for x in xs for a in MASKS[c]) for c,xs in [('sense',TRAIN),('temporal',TTRAIN)]};ms=min(successes[p,g] for p,g in STARTS)
    assert r['summary']==probes and r['digests']==digests and digests['joint']==digests['retain'] and r['coverage']==coverage and r['min_move_success']==ms
    want=mode=='U';passed=min(coverage.values())>=4 and ms>=1 and all(probes[p]['sense']==[4,2 if want else 0] for p in probes) and all(probes[p]['temporal']==[12,4 if want else 0] for p in ('temporal','joint','retain')) and all(probes[p]['move']>=(10 if want else 8) for p in ('joint','retain'))
    if want:
        assert sha(root/'checkpoint.json')==r['snapshot_sha256'] and (root/'checkpoint.json').stat().st_size==r['snapshot_bytes']
        passed=passed and r['restore'] is True and all(probes[p]['temporal_effects']==8 for p in ('temporal','joint','retain'))
    assert bool(passed)==r['passed']
    return dict(seed=seed,mode=mode,passed=bool(passed),coverage=coverage,move_train_min=ms,summary=probes,events=i,train_decisions=sum(z[0]!='settle' for z in journal),hashes={p.name:sha(p) for p in sorted(root.iterdir())})
if __name__=='__main__':
    root=Path(sys.argv[1]);ledger=[json.loads(x) for x in (root/'ledger.jsonl').read_text().splitlines()]
    assert [(x['seed'],x['mode'],x['status']) for x in ledger]==[(s,m,v) for s in SEEDS for m in ('U','T') for v in ('START','COMPLETE')]
    rows=[audit(root/f'{s}_{m}',s,m) for s in SEEDS for m in ('U','T')]
    data=dict(passed=all(x['passed'] for x in rows),cases=rows,events=sum(x['events'] for x in rows),train_decisions=sum(x['train_decisions'] for x in rows))
    p=root/'audit.json';assert not p.exists();p.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n');print(json.dumps({k:v for k,v in data.items() if k!='cases'}))
