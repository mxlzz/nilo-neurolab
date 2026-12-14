"""NC-U3: same brain, two discrete environments; no labels to core."""
import itertools,json,random,sys,os,time,resource
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import numpy as np
from neurocore.sensor_frame import Frame,Field
from neurocore.dynamic_actions import DynamicConfig,dump,digest
from neurocore.sequential_core import SequentialCore
SEEDS=range(20261214040100,20261214040104)
A=Frame((Field('level','int',(0,1),True),Field('load','bool',(False,True))),6)
B=Frame((Field('x','int',(0,1,2)),Field('y','int',(0,1)),Field('gx','int',(0,1,2)),Field('gy','int',(0,1))),6)
TRAIN=((None,False),(0,False),(1,False),(1,True));HOLD=((None,True),(0,True))
POS=tuple(itertools.product(range(3),range(2)));GOALS=((0,0),(2,1));STARTS=tuple((p,g) for g in GOALS for p in POS if p!=g)
IDS=tuple('a'+str(i) for i in range(3));MOV=tuple('m'+str(i) for i in range(4));PROFILES=tuple(itertools.product((-1,1),repeat=2))
CONFIG=DynamicConfig(('x','y'),('sense','move'),6,7)
def env(seed):
    rng=random.Random(seed+1000000);p=list(PROFILES);rng.shuffle(p);g=list(IDS);rng.shuffle(g);dirs=[(-1,0),(1,0),(0,-1),(0,1)];rng.shuffle(dirs)
    return dict(effects=dict(zip(IDS,p)),goals=dict(zip((None,0,1),g)),dirs=dict(zip(MOV,dirs)))
def obsA(o):return dict(level=o[0],load=o[1])
def obsB(p,g):return dict(x=p[0],y=p[1],gx=g[0],gy=g[1])
def key(frame,obs,c):return (c,*[2*b-1 for b in reversed(frame.encode(obs))])
def move(e,p,g,a):
    d=e['dirs'][a];q=(max(0,min(2,p[0]+d[0])),max(0,min(1,p[1]+d[1])));return q,(1 if q!=p else -1,1 if q==g else -1)
def tblrows(d):return [[list(k),list(v)] for k,v in sorted(d.items())]
class Tabular:
    """Independent exact-state MC control; same EMA and exploration."""
    def __init__(self,seed):
        self.rng=random.Random(seed);self.effects={};self.mass={};self.utility={};self.support=set();self.ids=set();self.trace=[];self.pending=None;self.receipt=None;self.learning=True;self.tick=0
    def register(self,a,s):self.ids.add(a)
    def frame(self,frame,o,c):self.k=key(frame,o,('sense','move').index(c));self.tick+=7
    def scores(self,ids):
        def value(a):
            s,l=self.mass.get((*self.k,a),(0.,1.))
            if l!=1:return s/(1-l)
            p=self.effects.get((*self.k,a));return 0. if p is None else sum(x*y for x,y in zip(p,self.utility.get(self.k,(0.,)*4)))
        return {a:value(a) for a in sorted(ids)}
    def decide(self,ids):
        ids=tuple(sorted(ids));a=max(ids,key=self.scores(ids).get)
        if self.learning:
            u,b=self.rng.random(),self.rng.random()
            if u<.5:a=ids[int(b*len(ids))]
            self.pending=(*self.k,a)
        return a
    def consequence(self,x):
        y=PROFILES.index(tuple(x));k=self.pending;p=tuple(float(i==y) for i in range(4));old=self.effects.get(k);self.effects[k]=p if old is None else tuple(.875*z+.125*w for z,w in zip(old,p));self.receipt=y
    def _mass(self,k,r,alpha):
        s,l=self.mass.get(k,(0.,1.));self.mass[k]=((1-alpha)*s+alpha*r,(1-alpha)*l)
    def feedback(self,r):
        k=self.pending;self._mass(k,r,.125);ctx=k[:-1];y=self.receipt;u=list(self.utility.get(ctx,(0.,)*4));u[y]=.875*u[y]+.125*r;self.utility[ctx]=tuple(u);self.support.add((*ctx,y));self.pending=None;self.receipt=None
    def defer(self):self.trace.append(self.pending);self.pending=None;self.receipt=None
    def settle(self,r):
        for k in self.trace:self._mass(k,r,1/32)
        self.trace=[]
    def advance(self,n):self.tick+=n
    def set_learning(self,b):self.learning=b
    def tables(self):return dict(effects=tblrows(self.effects),mass=tblrows(self.mass),utility=tblrows(self.utility),support=[list(k) for k in sorted(self.support)])
    def parameter_digest(self):return digest(dump(self.tables()))
    def snapshot(self):return dump(dict(tables=self.tables(),tick=self.tick,ids=sorted(self.ids),rng=self.rng.getstate()))

def make(seed,arm):return SequentialCore(CONFIG,seed,((-1,1),(-1,1)),4,'MC') if arm=='U' else Tabular(seed)
def prepare(m,frame,o,c,ids,arm):
    if arm=='U':
        # capture scores at the exact pre-cue frame; apply has already captured it
        frame.apply(m,o,c);k=m.context(m.ready[0],m.ready[1]);scores={a:m.value(k,a) for a in ids}
    else:m.frame(frame,o,c);scores=m.scores(ids)
    return scores

def atomic(p,v):
    p=Path(p);assert not p.exists();tmp=p.with_suffix('.tmp')
    with tmp.open('x') as f:f.write(dump(v));f.flush();os.fsync(f.fileno())
    os.rename(tmp,p)
def fixture(ref):
    # exhaust all encoded configurations and test rejected inputs before any mutation
    m=make(7,'U');m.register('a0','a0');checks=0
    for f,oset in ((A,[obsA(o) for o in TRAIN+HOLD]),(B,[obsB(p,g) for p in POS for g in POS])):
        codes=set()
        for o in oset:
            b=f.encode(o);assert f.decode(b)==o and b not in codes;codes.add(b);f.apply(m,o,'sense');assert m.decide(()) is None;checks+=1
        for b in itertools.product((0,1),repeat=6):
            try:o=f.decode(b)
            except ValueError:continue
            assert f.encode(o)==b and b in codes
    for bad in (dict(level=False,load=False),dict(level=2,load=False),dict(level=0),dict(level=None,load=0)):
        s=m.snapshot()
        try:A.apply(m,bad,'sense')
        except ValueError:assert s==m.snapshot();checks+=1
        else:raise AssertionError('accepted invalid')
    assert A.encode(obsA((None,False)))!=A.encode(obsA((0,False)))
    # Reuse original technical fixture (prefix U2, pending/trace restore and continuation).
    from experiments.ncu2s_recovery import fixture as previous
    old=previous(ref);return dict(frame_checks=checks,prior=old)

def preflight(seed):
    e=env(seed);X=np.array([[1,*key(A,obsA(o),0)[1:]] for o in TRAIN],float);assert np.linalg.matrix_rank(X)==4
    P={a:np.array([[float(i==PROFILES.index(e['effects'][a])) for i in range(4)] for o in TRAIN]) for a in IDS}
    V=np.array([[1. if profile==e['effects'][e['goals'][o[0]]] else -1. if profile in e['effects'].values() else 0. for profile in PROFILES] for o in TRAIN]);fit=lambda Y,x:x@np.linalg.solve(X.T@X+.01*np.eye(7),X.T@Y)
    gaps=[]
    for o in HOLD:
        x=np.array([1,*key(A,obsA(o),0)[1:]]);u=np.clip(fit(V,x),-1,1);s={}
        for a in IDS:
            p=np.maximum(0,fit(P[a],x));s[a]=float(p@u/p.sum())
        a=e['goals'][o[0]];gaps.append(s[a]-max(v for k,v in s.items() if k!=a));assert gaps[-1]>0
    def random_success(p,g,n):
        if p==g:return 1.
        if n==0:return 0.
        return sum(random_success(move(e,p,g,a)[0],g,n-1) for a in MOV)/4
    for p,g in STARTS:
        assert sum(abs(x-y) for x,y in zip(p,g))<=3
        ds=[sum(abs(x-y) for x,y in zip(move(e,p,g,a)[0],g)) for a in MOV];assert min(ds)<max(ds)
    return dict(seed=seed,rank=4,ideal_gaps=gaps,random_success=[random_success(p,g,4) for p,g in STARTS])

def run(seed,arm,out):
    e=env(seed);m=make(seed,arm);out=Path(out);out.mkdir(exist_ok=False);probes=[];cov=Counter();success=Counter();events=0
    jf=(out/'journal.jsonl').open('x')
    def emit(v):
        nonlocal events
        jf.write(dump(v)+'\n');jf.flush();events+=1
    def checkpoint(stage):
        jf.flush();os.fsync(jf.fileno());atomic(out/(stage+'.json'),dict(snapshot=m.snapshot(),probes=probes,events=events,tables=m.tables(),digest=m.parameter_digest()))
    def sense(o,training,stage):
        scores=prepare(m,A,obsA(o),'sense',IDS,arm);a=m.decide(IDS);r=1 if a==e['goals'][o[0]] else -1
        if training:
            m.consequence(e['effects'][a]);m.advance(8);m.feedback(r);cov[(o,a)]+=1;emit(['sense',o,a,e['effects'][a],r,m.tick])
        else:probes.append(dict(stage=stage,kind='sense',obs=o,scores=scores,a=a,correct=r==1,strict=all(scores[a]>v for k,v in scores.items() if k!=a)))
    def grid(p,g,training,stage):
        start=p;path=[]
        for j in range(4):
            scores=prepare(m,B,obsB(p,g),'move',MOV,arm);a=m.decide(MOV);q,y=move(e,p,g,a);path.append(dict(p=p,a=a,q=q,scores=scores))
            if training:m.consequence(y);m.defer();emit(['move',start,g,j,p,a,q,y,m.tick])
            p=q
            if p==g:break
        r=1 if p==g else -1
        if training:m.advance(8);m.settle(r);emit(['settle',start,g,r,m.tick]);success[(start,g)]+=int(r==1)
        else:probes.append(dict(stage=stage,kind='move',start=start,goal=g,path=path,success=r==1))
    def probe(stage,grid_too):
        d=m.parameter_digest();m.set_learning(False)
        for o in TRAIN+HOLD:sense(o,False,stage)
        if grid_too:
            for p,g in STARTS:grid(p,g,False,stage)
        m.set_learning(True);assert d==m.parameter_digest();checkpoint(stage)
    for a in IDS:m.register(a,a)
    for _ in range(128):
        for o in TRAIN:sense(o,True,'train')
    probe('sense',False);tabA=m.tables()
    for a in MOV:m.register(a,a)
    for _ in range(64):
        for p,g in STARTS:grid(p,g,True,'train')
    probe('joint',True);d=m.parameter_digest();m.advance(64);assert d==m.parameter_digest();probe('retain',True)
    table=m.tables();assert all(tabA[k]==[x for x in table[k] if (x[0] if k=='support' else x[0][0])==0] for k in tabA)
    if arm=='U':
        m.set_active(IDS[0],False,IDS[0]);assert IDS[0] not in m.active();m.set_active(IDS[0],True,IDS[0]);assert d==m.parameter_digest();s=m.snapshot();clone=make(0,'U');clone.restore(s);assert clone.snapshot()==s
    checkpoint('final');jf.close();mincov=min(cov[o,a] for o in TRAIN for a in IDS);minsuccess=min(success[p,g] for p,g in STARTS)
    ss={stage:[x for x in probes if x['kind']=='sense' and x['stage']==stage] for stage in ('sense','joint','retain')};gs={stage:sum(x['success'] for x in probes if x['kind']=='move' and x['stage']==stage) for stage in ('joint','retain')}
    aok=all(sum(x['correct'] and x['strict'] for x in ps[:4])==4 and sum(x['correct'] and x['strict'] for x in ps[4:])==(2 if arm=='U' else 0) for ps in ss.values());passed=aok and mincov>=4 and minsuccess>=1 and min(gs.values())>=(10 if arm=='U' else 8)
    result=dict(seed=seed,arm=arm,events=events,coverage=mincov,minsuccess=minsuccess,sense={k:[sum(x['correct'] and x['strict'] for x in v[:4]),sum(x['correct'] and x['strict'] for x in v[4:])] for k,v in ss.items()},grid=gs,passed=passed);atomic(out/'result.json',result);return result
if __name__=='__main__':
    if sys.argv[1]=='preflight':
        print(dump(dict(schemas=[asdict(A),asdict(B)],schema_hash=digest(dump([asdict(A),asdict(B)])),opportunity=[preflight(s) for s in SEEDS],fixture=fixture(sys.argv[2]))))
    else:
        t=time.monotonic();r=run(int(sys.argv[1]),sys.argv[2],sys.argv[3]);print(dump(dict(result=r,seconds=time.monotonic()-t,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))
