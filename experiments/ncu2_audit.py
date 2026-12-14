"""Offline audit of NC-U2 arithmetic; no imports from the candidate or runner."""
import itertools,json,math,hashlib,random,sys
from collections import Counter
from pathlib import Path
import numpy as np

def check_snapshot(s):
    p=json.loads(s);assert hashlib.sha256(json.dumps(p['payload'],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()==p['sha256'];return p['payload']

def run(path):
    z=json.loads(path.read_text());seed=z['seed'];mode=z['mode'];A=seed<20261214020102;d=3 if A else 4;alph=((-1,1),(-1,1)) if A else ((-1,0,1),(-1,1));p=tuple(itertools.product(*alph));K=len(p);bit=0 if A else 1
    old=tuple(f'a{i}' for i in range(K));new=tuple(f'b{i}' for i in range(K));rng=random.Random(seed+1000000);p0=list(p);p1=list(p);tar=list(p);rng.shuffle(p0);rng.shuffle(p1);rng.shuffle(tar);mapping=dict(zip(old+new,p0+p1));allc=tuple(itertools.product((0,1),repeat=d));train=allc[1:-1];held=(allc[0],allc[-1]);expected=[]
    def eff(c,a):
        v=mapping[a];return v if A else (v[0],v[1]*(2*c[0]-1))
    def goal(c,rev):return tar[0 if not c[bit] else 2 if rev else 1]
    def ctx(c):return (0,*[2*v-1 for v in c[::-1]])
    for phase,cs,ids in [('acquire',train,old),('expand',train,new),('reverse',tuple(c for c in train if c[bit]),old)]:
        for _ in range(160):
            for c in cs:expected.append((phase,c,ids))
    assert len(expected)==len(z['events']);E={};U={};M={};S=set();cov=Counter();j=0;counts={};seen=hold=predok=0;nt=nh=0
    def ridge(rows,k,default):
        if not rows:return np.asarray(default,float)
        x=np.array([[1,*h[1:]] for h,y in rows],float);y=np.array([y for h,y in rows],float);a=np.concatenate([x,.1*np.eye(x.shape[1])]);b=np.concatenate([y,np.zeros((x.shape[1],*y.shape[1:]))]);return np.array([1,*k[1:]])@np.linalg.lstsq(a,b,rcond=None)[0]
    def predict(k,a):
        if (*k,a) in E:return E[(*k,a)]
        if mode=='T':return (1/K,)*K
        q=np.maximum(ridge([(h[:-1],v) for h,v in sorted(E.items()) if h[-1]==a],k,[1/K]*K),0);return tuple(q/q.sum()) if q.sum()>0 else (1/K,)*K
    def value(k,a):
        x,l=M.get((*k,a),(0.,1.))
        if l!=1:return x/(1-l)
        if mode=='T' and (*k,a) not in E:return 0.
        u=U.get(k,(0.,)*K)
        if mode=='U':u=tuple(u[i] if (*k,i) in S else float(np.clip(ridge([(h,v[i]) for h,v in sorted(U.items()) if (*h,i) in S],k,0.),-1,1)) for i in range(K))
        return sum(x*y for x,y in zip(predict(k,a),u))
    def tab():return dict(effects=[[list(k),list(v)] for k,v in sorted(E.items())],utility=[[list(k),list(v)] for k,v in sorted(U.items())],mass=[[list(k),list(v)] for k,v in sorted(M.items())],support=[list(k) for k in sorted(S)])
    prev_tick=-1;cursor=0;mincov=99999
    for phase,stages,cs,ids in [('acquire',['acquire'],train,old),('expand',['expand'],train,new),('reverse',['reverse','retain'],tuple(c for c in train if c[bit]),old)]:
        for _ in range(160*len(cs)):
            ph,c,a,y,r,tick=z['events'][cursor];ex,xc,avail=expected[cursor];c=tuple(c);y=tuple(y);assert ph==ex==phase and c==xc and a in avail and y==eff(c,a) and tick>prev_tick;prev_tick=tick;cursor+=1
            assert r==(None if phase=='expand' else 1 if y==goal(c,phase=='reverse') else -1);k=ctx(c);ka=(*k,a);i=p.index(y);one=tuple(float(j==i) for j in range(K));E[ka]=tuple(.875*v+.125*w for v,w in zip(E[ka],one)) if ka in E else one;cov[phase,c,a]+=1
            if r is not None:
                s,l=M.get(ka,(0.,1.));M[ka]=(.875*s+.125*r,.875*l);u=list(U.get(k,(0.,)*K));u[i]=.875*u[i]+.125*r;U[k]=tuple(u);S.add((*k,i))
        mincov=min(mincov,min(cov[phase,c,a] for c in cs for a in ids))
        for stage in stages:
            pp=check_snapshot(z['checkpoints'][stage]);assert pp['tables']==tab();check_snapshot(pp['base']);pr=[x for x in z['probes'] if x['stage']==stage];catalogs=(old,) if stage=='acquire' else (old,new);assert len(pr)==len(catalogs)*len(allc)
            for x,(ids,c) in zip(pr,itertools.product(catalogs,allc)):
                assert tuple(x['context'])==c and tuple(x['ids'])==ids;k=ctx(c);s={a:value(k,a) for a in ids};a=x['selected'];assert a in ids and math.isclose(s[a],max(s.values()),abs_tol=1e-10);strict=all(x['scores'][a]>v for b,v in x['scores'].items() if b!=a);correct=strict and eff(c,a)==goal(c,stage in ('reverse','retain'));assert x['strict']==strict and x['correct']==correct
                assert set(s)==set(x['scores']) and all(abs(s[a]-x['scores'][a])<1e-10 for a in ids);prr={a:predict(k,a) for a in ids};assert all(np.max(np.abs(np.asarray(prr[a])-x['pred'][a]))<1e-10 for a in ids)
                ok=all(x['pred'][a].index(max(x['pred'][a]))==p.index(eff(c,a)) for a in ids);assert ok==x['predok']
                if c in held:hold+=correct;nh+=1;predok+=ok
                else:seen+=correct;nt+=1
    assert cursor==len(expected) and mincov==z['min_coverage'];assert not any(k[:-1] in {ctx(c) for c in held} for k in E) and not any(k[-1].startswith('b') for k in M)
    assert check_snapshot(z['checkpoints']['final'])['tables']==tab();assert (seen,nt,hold,nh,predok)==(z['seen_correct'],z['seen_total'],z['held_correct'],z['held_total'],z['held_predok'])
    passed=mincov>=4 and seen==nt and (hold==nh and predok==nh if mode=='U' else not any(x['strict'] for x in z['probes'] if tuple(x['context']) in held));assert passed==z['passed'];return dict(seed=seed,mode=mode,events=cursor,seen=[seen,nt],held=[hold,nh],held_predok=predok,min_coverage=mincov,passed=passed,rows=z['rows'])
if __name__=='__main__':
    p=Path(sys.argv[1]);cases=[run(x) for x in sorted(p.glob('2026*.json'))];assert len(cases)==8 and sum(x['events'] for x in cases)==32000;print(json.dumps(dict(audit='PASS',cases=cases),indent=2))
