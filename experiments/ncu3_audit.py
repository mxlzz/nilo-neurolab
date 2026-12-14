"""Independent arithmetic implementation; no runtime or runner imports."""
import itertools,json,hashlib,random,sys
from pathlib import Path
from collections import Counter
import numpy as np
P=tuple(itertools.product((-1,1),repeat=2));A=tuple('a'+str(i) for i in range(3));M=tuple('m'+str(i) for i in range(4));TRAIN=((None,False),(0,False),(1,False),(1,True));HOLD=((None,True),(0,True));POS=tuple(itertools.product(range(3),range(2)));STARTS=tuple((p,g) for g in ((0,0),(2,1)) for p in POS if p!=g)
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def unpack(s):
    d=json.loads(s);assert hashlib.sha256(canonical(d['payload']).encode()).hexdigest()==d['sha256'];return d['payload']
def ctx(o,grid=False):
    if grid:
        p,g=o;b=(p[0]//2,p[0]%2,p[1],g[0]//2,g[0]%2,g[1])
    else:
        v,l=o;b=(int(v is not None),int(v==1),int(l),0,0,0)
    return (int(grid),*[2*x-1 for x in b[::-1]])
def audit(folder):
    z=json.loads((folder/'result.json').read_text());seed=z['seed'];arm=z['arm'];rng=random.Random(seed+1000000);profiles=list(P);rng.shuffle(profiles);goals=list(A);rng.shuffle(goals);directions=[(-1,0),(1,0),(0,-1),(0,1)];rng.shuffle(directions);e=dict(zip(A,profiles));gmap=dict(zip((None,0,1),goals));dirs=dict(zip(M,directions));effects={};mass={};utility={};support=set();coverage=Counter();success=Counter();trace=[];events=[json.loads(l) for l in (folder/'journal.jsonl').read_text().splitlines()];assert len(events)==z['events']
    checkpoints={stage:json.loads((folder/(stage+'.json')).read_text()) for stage in ('sense','joint','retain','final')};assert checkpoints['sense']['events']==512 and checkpoints['joint']['events']==checkpoints['retain']['events']==checkpoints['final']['events']==len(events)
    def update_effect(k,y):
        p=tuple(float(i==y) for i in range(4));old=effects.get(k);effects[k]=p if old is None else tuple(.875*a+.125*b for a,b in zip(old,p))
    def update_mass(k,r,alpha):
        s,l=mass.get(k,(0.,1.));mass[k]=((1-alpha)*s+alpha*r,(1-alpha)*l)
    def predict(rows,k,default):
        if not rows:return np.asarray(default,dtype=float)
        x=np.asarray([[1,*h[1:]] for h,y in rows]);y=np.asarray([y for h,y in rows]);reg=.1*np.eye(x.shape[1]);zero=np.zeros((x.shape[1],)+y.shape[1:]);return np.asarray([1,*k[1:]])@np.linalg.lstsq(np.concatenate([x,reg]),np.concatenate([y,zero]),rcond=None)[0]
    def score(k,a):
        ka=(*k,a);s,l=mass.get(ka,(0.,1.));
        if l!=1:return s/(1-l)
        p=effects.get(ka);u=utility.get(k,(0.,)*4)
        if arm=='T':return 0. if p is None else sum(x*y for x,y in zip(p,u))
        if p is None:
            t=np.maximum(0,predict([(h[:-1],v) for h,v in sorted(effects.items()) if h[0]==k[0] and h[-1]==a],k,[.25]*4));p=t/t.sum() if t.sum()>0 else (.25,)*4
        u=tuple(u[j] if (*k,j) in support else float(np.clip(predict([(h,v[j]) for h,v in sorted(utility.items()) if h[0]==k[0] and (*h,j) in support],k,0.),-1,1)) for j in range(4))
        return float(sum(x*y for x,y in zip(p,u)))
    def scores(k,ids,got,a):
        want={i:score(k,i) for i in ids};assert set(got)==set(want) and all(abs(want[i]-got[i])<1e-10 for i in want);assert a==max(sorted(got),key=got.get);return all(got[a]>v for i,v in got.items() if i!=a)
    def step(p,g,a):
        dx,dy=dirs[a];q=(min(2,max(0,p[0]+dx)),min(1,max(0,p[1]+dy)));return q,(2*int(q!=p)-1,2*int(q==g)-1)
    result_s={};result_g={}
    def check(stage):
        c=checkpoints[stage];t=c['tables'];assert {tuple(k):tuple(v) for k,v in t['effects']}==effects and {tuple(k):tuple(v) for k,v in t['mass']}==mass and {tuple(k):tuple(v) for k,v in t['utility']}==utility and {tuple(k) for k in t['support']}==support
        if arm=='U':
            p=unpack(c['snapshot']);assert p['trace']==[];b=unpack(p['base']);assert b['receipt'] is None and b['tables']==t;d=unpack(b['base']);assert d['ready'] is None and d['pending'] is None;unpack(d['shared'])
        else:assert json.loads(c['snapshot'])['tables']==t
        if stage=='final':return
        probes=[x for x in c['probes'] if x['stage']==stage];sense=[x for x in probes if x['kind']=='sense'];assert [tuple(x['obs']) for x in sense]==list(TRAIN+HOLD);r=[]
        for x in sense:
            o=tuple(x['obs']);a=x['a'];strict=scores(ctx(o),A,x['scores'],a);correct=a==gmap[o[0]];assert x['strict']==strict and x['correct']==correct;r.append(strict and correct)
            if arm=='T' and o in HOLD:assert len(set(x['scores'].values()))==1
        result_s[stage]=[sum(r[:4]),sum(r[4:])]
        if stage=='sense':assert len(probes)==6;return
        nav=[x for x in probes if x['kind']=='move'];assert [(tuple(x['start']),tuple(x['goal'])) for x in nav]==list(STARTS);s=0
        for x in nav:
            p=tuple(x['start']);g=tuple(x['goal']);assert 1<=len(x['path'])<=4
            for i,v in enumerate(x['path']):
                assert p==tuple(v['p']) and p!=g;scores(ctx((p,g),True),M,v['scores'],v['a']);p,_=step(p,g,v['a']);assert p==tuple(v['q'])
            assert x['success']==(p==g) and (p==g or len(x['path'])==4);s+=int(p==g)
        result_g[stage]=s
    lasttick=-1
    for n,ev in enumerate(events[:512]):
        _,o,a,y,r,tick=ev;o=tuple(o);assert ev[0]=='sense' and o==TRAIN[n%4] and a in A and tuple(y)==e[a] and r==(1 if a==gmap[o[0]] else -1) and tick>lasttick;lasttick=tick;k=ctx(o);ka=(*k,a);j=P.index(tuple(y));update_effect(ka,j);update_mass(ka,r,.125);u=list(utility.get(k,(0.,)*4));u[j]=.875*u[j]+.125*r;utility[k]=tuple(u);support.add((*k,j));coverage[o,a]+=1
    check('sense');n=512;decisions=512
    for ep in range(640):
        start,g=STARTS[ep%10];p=start;trace=[]
        for j in range(4):
            ev=events[n];n+=1;ph,st,go,jj,pos,a,q,y,tick=ev;assert ph=='move' and tuple(st)==start and tuple(go)==g and jj==j and tuple(pos)==p and a in M and tick>lasttick;lasttick=tick;nextp,effect=step(p,g,a);assert tuple(q)==nextp and tuple(y)==effect;k=(*ctx((p,g),True),a);update_effect(k,P.index(effect));trace.append(k);p=nextp;decisions+=1
            if p==g:break
        ph,st,go,r,tick=events[n];n+=1;assert ph=='settle' and tuple(st)==start and tuple(go)==g and r==(1 if p==g else -1) and tick>lasttick;lasttick=tick
        for k in trace:update_mass(k,r,1/32)
        success[start,g]+=int(p==g)
    assert n==len(events);check('joint');check('retain');check('final');assert checkpoints['joint']['digest']==checkpoints['retain']['digest']==checkpoints['final']['digest'];assert not any(k[:7] in {ctx(o) for o in HOLD} for k in effects) and not any(k in {ctx(o) for o in HOLD} for k in utility)
    mc=min(coverage[o,a] for o in TRAIN for a in A);ms=min(success[p,g] for p,g in STARTS);passed=all(x==[4,2 if arm=='U' else 0] for x in result_s.values()) and mc>=4 and ms>=1 and min(result_g.values())>=(10 if arm=='U' else 8);assert z['sense']==result_s and z['grid']==result_g and z['coverage']==mc and z['minsuccess']==ms and z['passed']==passed
    return dict(**z,decisions=decisions,episodes=640)
if __name__=='__main__':
    p=Path(sys.argv[1]);r=[audit(f.parent) for f in sorted(p.glob('*/result.json'))];assert len(r)==8;print(canonical(dict(audit='PASS',results=r,total_decisions=sum(x['decisions'] for x in r),episodes=sum(x['episodes'] for x in r))))
