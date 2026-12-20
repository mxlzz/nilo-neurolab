"""NC-U4-D internal delivery regression; unchanged TemporalBrain, U3/ U4-C tasks."""
import itertools, json, random, time, os, sys, platform, resource
from pathlib import Path
from collections import Counter
import numpy as np
from neurocore.temporal_port import TemporalBrain, TemporalConfig, TemporalSchema
from neurocore.sensor_frame import Field, Frame
from neurocore.optimized_predictor import OptimizedUnifiedBrain
from neurocore.dynamic_actions import dump, digest
from experiments.ncu3 import (A,B,TRAIN,HOLD,STARTS,IDS,MOV,PROFILES,Tabular,env,obsA,obsB,move,preflight as u3_preflight)
from experiments.ncu4c import config_guard

SEEDS=range(202612200200,202612200204)
TEMP=('t0','t1')
TF=Frame((Field('s','bool',(False,True)),Field('n','bool',(False,True))),2)
COMB=list(itertools.product(range(2),repeat=4))
TTRAIN=[x for x in COMB if not (x[1] and x[3])]
THOLD=[x for x in COMB if x[1] and x[3]]
CUES=('sense','temporal','move')
MASKS={'sense':IDS,'temporal':TEMP,'move':MOV}
CONFIG=TemporalConfig(tuple((cue,TemporalSchema(f,remember)) for cue,f,remember in [('sense',A,False),('temporal',TF,True),('move',B,False)]),((-1,1),(-1,1)),6,9,4)

def raw(a,b):return {'s':bool(a),'n':bool(b)}
def environment(seed):
    e=env(seed);r=random.Random(seed+2000000);ids=list(TEMP);r.shuffle(ids);profiles=list(PROFILES);r.shuffle(profiles)
    e.update(temporal_targets=ids,temporal_effects=dict(zip(TEMP,profiles[:2])))
    return e
def packed(c,x):
    if c=='sense':return A.encode(obsA(x))
    if c=='move':return B.encode(obsB(*x))
    return (1,*x,0)
def key(c,x):return (CUES.index(c),*(2*b-1 for b in packed(c,x)[::-1]))
def encode_input(c,x):
    if c=='sense':return obsA(x)
    if c=='move':return obsB(*x)
    return raw(*x[2:])
def json_file(p,data):
    p=Path(p);assert not p.exists()
    with p.open('x') as f:f.write(dump(data)+'\n');f.flush();os.fsync(f.fileno())
def emit(p,data):
    with p.open('a') as f:f.write(dump(data)+'\n');f.flush();os.fsync(f.fileno())
def env_json(e):
    return {**e,'goals':[[k,v] for k,v in e['goals'].items()]}
class Reference(Tabular):
    """Exact table, independent buffer and context, same information."""
    def __init__(self,seed):
        super().__init__(seed);self.prev=None
    def observe_frame(self,c,values):
        assert c=='temporal';self.prev=TF.encode(values);self.tick+=1
    def prepare(self,c,values):
        if c=='temporal':
            b=TF.encode(values);bits=(0,0,0,*b,0) if self.prev is None else (1,*self.prev,*b,0);self.prev=b
        else:bits=(A if c=='sense' else B).encode(values)
        self.k=(CUES.index(c),*(2*b-1 for b in bits[::-1]));self.tick+=7
    def diagnostic(self,ids):
        p={a:self.effects.get((*self.k,a),(.25,)*4) for a in ids};u=self.utility.get(self.k,(0.,)*4)
        return self.scores(ids),p,u

class Actor:
    def __init__(self,seed,mode='U'):
        self.mode=mode;self.b=TemporalBrain(CONFIG,seed) if mode=='U' else Reference(seed)
        self.latencies=[]
    def register_cue(self,c):
        for a in MASKS[c]:self.b.register(a,a)
    def step(self,c,x,delay=2,diagnostic=False):
        b=self.b
        if c=='temporal':b.observe_frame(c,raw(*x[:2]));b.advance(delay)
        v=encode_input(c,x);k=key(c,x);ids=MASKS[c];s=p=u=None
        if self.mode=='U':
            m=b._brain._core
            assert b._bits(c,v)[1]==packed(c,x)
            if diagnostic:
                with m._scope():
                    s={a:m.value(k,a) for a in ids};p={a:m._p(k,a) for a in ids};u=m._u(k)
            t=time.perf_counter_ns();a=b.choose(c,v,ids);self.latencies.append((time.perf_counter_ns()-t)/1e6)
            if m.pending is not None:assert m.context(m.pending[0],m.pending[2])==k
        else:
            b.prepare(c,v);assert b.k==k
            if diagnostic:s,p,u=b.diagnostic(ids)
            t=time.perf_counter_ns();a=b.decide(ids);self.latencies.append((time.perf_counter_ns()-t)/1e6)
        if diagnostic:assert a==max(ids,key=lambda z:s[z])
        return a,s,p,u
    def tables(self):return self.b._brain._core.tables() if self.mode=='U' else self.b.tables()
    def digest(self):return self.b.parameter_digest()
    def snapshot(self):return self.b.snapshot()
    def restore(self,s):assert self.mode=='U';self.b.restore(s)

def op_preflight():
    U=[u3_preflight(seed) for seed in SEEDS]
    X=np.asarray([[1,*key('temporal',x)[1:]] for x in TTRAIN],float);Y=np.asarray([2*x[0]-1 for x in TTRAIN],float)
    beta=np.linalg.solve(X.T@X+.01*np.eye(X.shape[1]),X.T@Y)
    gaps=[float((2*x[0]-1)*2*np.asarray([1,*key('temporal',x)[1:]])@beta) for x in THOLD]
    assert len({packed('temporal',x) for x in COMB})==16 and min(gaps)>.5
    checks=config_guard()
    b=TemporalBrain(CONFIG,18);q=OptimizedUnifiedBrain(CONFIG.inner(),18)
    for m in (b,q):
        for a in IDS:m.register(a,a)
    for x in TRAIN[:2]:
        vals=obsA(x);_,bits=b._bits('sense',vals);k=key('sense',x)
        x1={a:b._brain._core.value(k,a) for a in IDS};x2={a:q._core.value(k,a) for a in IDS};assert x1==x2
        a=b.choose('sense',vals,IDS);z=q.choose('sense',{'b'+str(i):bool(v) for i,v in enumerate(bits)},IDS)
        assert a==z
        for m in (b,q):m.consequence(PROFILES[0]);m.feedback(1)
        assert b._brain.snapshot()==q.snapshot()
        checks.append('depth6 static exact parity')
    return dict(u3=U,temporal_ideal_gaps=gaps,reactive_ceiling=.5,guards=checks)

def slice_tables(tab,cue):
    ci=CUES.index(cue)
    return {f:[r for r in rows if (r[0] if f=='support' else r[0][0])==ci] for f,rows in tab.items()}

def target(e,c,x):
    return e['goals'][x[0]] if c=='sense' else e['temporal_targets'][x[0]]
def effect(e,c,a):
    return e['effects'][a] if c=='sense' else e['temporal_effects'][a]
def choice_record(actor,e,c,x,delay=2):
    a,s,p,u=actor.step(c,x,delay,True);q=target(e,c,x);strict=s[q]>max(v for k,v in s.items() if k!=q)+1e-10
    pred={k:bool(p[k][PROFILES.index(effect(e,c,k))]>max(z for j,z in enumerate(p[k]) if j!=PROFILES.index(effect(e,c,k)))+1e-10) for k in MASKS[c]}
    return dict(kind=c,obs=x,action=a,target=q,scores=s,profiles=p,utility=u,correct=a==q,strict=bool(strict),effect_strict=pred,tick=actor.b.tick)
def route_record(actor,e,start,g):
    p=start;path=[]
    for j in range(4):
        a,s,_,_=actor.step('move',(p,g),diagnostic=True);q,y=move(e,p,g,a);path.append(dict(p=p,q=q,action=a,scores=s));p=q
        if p==g:break
    return dict(kind='move',start=start,goal=g,path=path,success=p==g,tick=actor.b.tick)

def collect(actor,e,groups):
    before=actor.digest();actor.b.set_learning(False);out=[]
    for c in groups:
        if c=='sense':
            out.extend(choice_record(actor,e,c,x) for x in TRAIN+HOLD)
        elif c=='temporal':
            out.extend(choice_record(actor,e,c,x,2 if i%2==0 else 5) for i,x in enumerate(COMB))
        else:out.extend(route_record(actor,e,p,g) for p,g in STARTS)
    assert before==actor.digest()
    return out,before
def summarize(rows):
    sense=[r for r in rows if r['kind']=='sense'];temp=[r for r in rows if r['kind']=='temporal'];nav=[r for r in rows if r['kind']=='move']
    return dict(sense=[sum(r['strict'] for r in sense if tuple(r['obs']) in xs) for xs in (TRAIN,HOLD)],temporal=[sum(r['strict'] for r in temp if tuple(r['obs']) in xs) for xs in (TTRAIN,THOLD)],temporal_effects=sum(sum(r['effect_strict'].values()) for r in temp if tuple(r['obs']) in THOLD),move=sum(r['success'] for r in nav))

def run(seed,mode,root):
    root=Path(root);root.mkdir();a=Actor(seed,mode);b=a.b;e=environment(seed);cov=Counter();successes=Counter();events=[];probes={};digests={};st=time.monotonic()
    j=(root/'journal.jsonl').open('x')
    def log(z):
        j.write(dump(z)+'\n');events.append(z)
    def sync():
        j.flush();os.fsync(j.fileno())
    def probe(phase,groups):
        rows,d=collect(a,e,groups);probes[phase]=rows;digests[phase]=d;sync();json_file(root/(phase+'.json'),{'rows':rows,'digest':d,'events':len(events)})
    def train_direct(c,x,i):
        delay=2 if i%2==0 else 5
        z,_,_,_=a.step(c,x,delay);y=effect(e,c,z);r=1 if z==target(e,c,x) else -1
        b.consequence(y);b.advance(8 if c=='sense' else 1);b.feedback(r);cov[c,x,z]+=1
        log([c,x,z,y,r,b.tick])
    a.register_cue('sense')
    for i in range(128):
        for x in TRAIN:train_direct('sense',x,i)
    probe('sense',('sense',));static=slice_tables(a.tables(),'sense');b.set_learning(True);a.register_cue('temporal')
    for i in range(64):
        for k,x in enumerate(TTRAIN):train_direct('temporal',x,i*len(TTRAIN)+k)
    probe('temporal',('sense','temporal'));assert static==slice_tables(a.tables(),'sense');temp=slice_tables(a.tables(),'temporal')
    b.set_learning(True);a.register_cue('move')
    for _ in range(64):
        for start,g in STARTS:
            p=start
            for i in range(4):
                z,_,_,_=a.step('move',(p,g));q,y=move(e,p,g,z);b.consequence(y);b.defer();log(['move',start,g,i,p,z,q,y,b.tick]);p=q
                if p==g:break
            r=1 if p==g else -1;b.advance(8);b.settle(r);log(['settle',start,g,r,b.tick]);successes[start,g]+=int(r==1)
        sync()
    probe('joint',CUES);d=a.digest();b.advance(64);assert d==a.digest();probe('retain',CUES);assert d==a.digest()
    assert static==slice_tables(a.tables(),'sense') and temp==slice_tables(a.tables(),'temporal')
    t=a.tables()
    for c,hold in [('sense',HOLD),('temporal',THOLD)]:
        keys={key(c,x) for x in hold}
        for f,rows in t.items():
            assert all((tuple(r[:-1]) if f=='support' else tuple(r[0][:-1] if f in ('effects','mass') else r[0])) not in keys for r in rows)
    snap=a.snapshot();restore=None
    if mode=='U':
        clone=Actor(0);clone.restore(snap);assert clone.snapshot()==snap
        for z in (a,clone):
            z.b.set_active(TEMP[0],False,TEMP[0]);z.b.set_active(TEMP[0],True,TEMP[0])
            z.b.observe_frame('temporal',raw(0,1));z.b.advance(3);z.step('sense',TRAIN[0])
        assert a.snapshot()==clone.snapshot();restore=True
        (root/'checkpoint.json').write_text(snap)
    j.close()
    sc={p:summarize(rows) for p,rows in probes.items()}
    minima={c:min(cov[c,x,z] for x in xs for z in MASKS[c]) for c,xs in [('sense',TRAIN),('temporal',TTRAIN)]}
    mins=min(successes[p,g] for p,g in STARTS)
    want=mode=='U'
    passed=all(v>=4 for v in minima.values()) and mins>=1 and all(sc[p]['sense']==[4,2 if want else 0] for p in sc)
    passed=passed and all(sc[p]['temporal']==[12,4 if want else 0] for p in ('temporal','joint','retain')) and all(sc[p]['move']>=(10 if want else 8) for p in ('joint','retain'))
    if want:passed=passed and restore and all(sc[p]['temporal_effects']==8 for p in ('temporal','joint','retain'))
    result=dict(seed=seed,mode=mode,env=env_json(e),summary=sc,digests=digests,tables=t,coverage=minima,min_move_success=mins,passed=bool(passed),restore=restore,snapshot_bytes=len(snap.encode()),snapshot_sha256=digest(snap),events=len(events),train_decisions=sum(z[0]!='settle' for z in events),seconds=time.monotonic()-st,choose_ms={'n':len(a.latencies),'median':float(np.median(a.latencies)),'max':max(a.latencies)})
    json_file(root/'result.json',result);return result

if __name__=='__main__':
    root=Path(sys.argv[1]);root.mkdir();start=time.monotonic();json_file(root/'preflight.json',op_preflight());rows=[]
    for seed in SEEDS:
        for mode in ('U','T'):
            emit(root/'ledger.jsonl',dict(seed=seed,mode=mode,status='START'))
            r=run(seed,mode,root/f'{seed}_{mode}');rows.append({k:v for k,v in r.items() if k not in ('tables','env','digests')})
            emit(root/'ledger.jsonl',dict(seed=seed,mode=mode,status='COMPLETE'));print(dump(rows[-1]),flush=True)
    json_file(root/'summary.json',dict(cases=rows,passed=all(r['passed'] for r in rows),wall_inside=time.monotonic()-start,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,python=platform.python_version(),numpy=np.__version__,platform=platform.system()))
