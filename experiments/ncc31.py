"""Frozen NC-C3.1 development campaign. No Nilo imports or new gates."""
import hashlib,json,random,time,sys,platform,resource
from pathlib import Path
import numpy as np
from neurocore.dynamic_actions import DynamicConfig,DynamicCore
from neurocore.api_v1 import Config,NeuroCore
from neurocore.core_v024 import dump,digest

IDS=tuple('a'+str(i) for i in range(6)); C=DynamicConfig(('ext','int'),('choice',),8,64)
SEED=20261212073100

def add(b,ids):
    for a in ids:b.register(a,'semantic:'+a)
def active(b,a,flag):b.set_active(a,flag,'semantic:'+a)
def new(seed,ids=IDS[:4],cap=64):
    b=DynamicCore(DynamicConfig(C.families,C.cues,C.depth,cap),seed);add(b,ids);return b

def event(b,t):b.observe(t,b.tick+1)
def input_(b,c,binary=False):
    event(b,('token','int',0))
    for bit in ([c] if binary else [int(i==c) for i in range(6)]):event(b,('token','ext',bit))
    event(b,('cue','choice'))
def choice(b,c,mask,binary=False,legacy=False):
    input_(b,c,binary);return b.decide() if legacy else b.decide(mask)
def error(b,fn):
    before=b.snapshot()
    try:fn()
    except ValueError:assert b.snapshot()==before
    else:raise AssertionError('accepted invalid input')

def tech():
    b=new(SEED+90,());r=[];checks=0
    for k in (0,1,2,4,8,26,64):
        previous=b.active();shared=b.shared.snapshot();rng=b.rng.getstate();readers={i:b.readers[i].copy() for i in previous};scores=b.scores('choice')
        add(b,tuple('k'+str(i) for i in range(len(previous),k)))
        assert b.shared.snapshot()==shared and b.rng.getstate()==rng and all(np.array_equal(readers[i],b.readers[i]) for i in previous)
        assert all(b.scores('choice')[i]==scores[i] for i in previous)
        state=b.rng.getstate();event(b,('cue','choice'));a=b.decide();assert (a is None)==(k==0)
        if k<2:assert b.rng.getstate()==state
        if a is not None:assert a in b.active();b.finish_without_feedback()
        r.append(dict(k=k,bytes=len(b.snapshot().encode()),action=a,tick=b.tick));checks+=1
    for f in (lambda:b.register('overflow','s'),lambda:b.register('k0','semantic:k0'),lambda:b.set_active('k0',False,'different'),lambda:b.set_active('missing',False,'x'),lambda:b.register('', 'x'),lambda:b.advance(-1),lambda:b.observe(('token','ext',1),b.tick),lambda:b.set_learning(1),lambda:b.feedback(1)):
        error(b,f);checks+=1
    before=b.shared.snapshot();rng=b.rng.getstate();w=b.readers['k0'].copy();active(b,'k0',False);assert 'k0' not in b.active() and b.shared.snapshot()==before and b.rng.getstate()==rng and np.array_equal(w,b.readers['k0']);checks+=1
    event(b,('cue','choice'))
    for f in (lambda:b.decide(('k0',)),lambda:b.decide(('k1','k1')),lambda:b.decide(('missing',)),lambda:b.decide(['k1']),lambda:b.register('new','s'),lambda:active(b,'k1',False),lambda:b.set_learning(False)):
        error(b,f);checks+=1
    a=b.decide(('k1',));assert a=='k1'
    for f in (lambda:active(b,'k1',False),lambda:b.register('new','s'),lambda:b.decide(),lambda:b.feedback(True),lambda:b.consequence(3)):
        error(b,f);checks+=1
    b.consequence(2);error(b,lambda:b.consequence(2));checks+=1;b.feedback(1);active(b,'k0',True);assert np.array_equal(w,b.readers['k0']);checks+=1
    x=new(SEED+90,(),3);add(x,('x','y','z'));active(x,'x',False);error(x,lambda:x.register('u','s'));checks+=1
    x.set_learning(False);p=x.parameter_digest();rng=x.rng.getstate();a=choice(x,0,x.active());assert x.pending is None and x.parameter_digest()==p and x.rng.getstate()==rng;checks+=1
    # Order invariance and restored states across phases, including one real update.
    p_rows=[]
    for phase in ('idle','ready','pending','consequence','retired'):
        x=new(SEED+90);y=new(SEED+91)
        if phase=='retired':active(x,'a0',False)
        if phase in ('ready','pending','consequence'):input_(x,0)
        if phase in ('pending','consequence'):x.decide()
        if phase=='consequence':x.consequence(2)
        s=x.snapshot();y.restore(s);assert y.snapshot()==s
        if x.ready is not None:assert x.decide(x.active())==y.decide(tuple(reversed(y.active())))
        if x.pending is not None:
            if x.pending[5] is None:x.consequence(1);y.consequence(1)
            x.feedback(-1);y.feedback(-1)
        else:assert choice(x,1,x.active())==choice(y,1,tuple(reversed(y.active())));x.finish_without_feedback();y.finish_without_feedback()
        assert x.snapshot()==y.snapshot();p_rows.append(dict(phase=phase,sha=digest(x.snapshot())))
        bad=json.loads(x.snapshot());bad['payload']['revision']=-1;bad['sha256']=digest(dump(bad['payload']));error(x,lambda:x.restore(dump(bad)))
        error(x,lambda:x.restore(s[:-1]));z=new(SEED+92,(),3);error(z,lambda:z.restore(s))
    x=new(SEED+90);y=new(SEED+91);z=new(SEED+90);orig=y.snapshot()
    for c in (0,1,2,3):
        assert choice(x,c,x.active())==choice(z,c,z.active());x.consequence(2);z.consequence(2);x.feedback(1);z.feedback(1)
        assert y.snapshot()==orig and x.snapshot()==z.snapshot()
    return dict(checks=checks,sizes=r,P=p_rows,isolation=True)

def opportunity():
    b=new(SEED+90);v=[]
    for c in range(6):
        input_(b,c);v.append(b.ready[1][1:7]);b.decide(());assert b.pending is None
    rank=int(np.linalg.matrix_rank(np.column_stack((np.ones(6),v))))
    assert rank==6 and len({tuple(x) for x in v})==6
    return dict(vectors=v,rank=rank,HIST=1,REACT_initial=.25,REACT_expanded=1/6,NULL_gap=0)

class Table:
    def __init__(self,seed,hist):self.rng=random.Random(seed);self.hist=hist;self.q={};self.learning=True
    def choose(self,c,ids):
        key=c if self.hist else 0;ids=sorted(ids);a=max(ids,key=lambda a:self.q.get((key,a),0))
        if self.learning and len(ids)>1:
            u,v=self.rng.random(),self.rng.random()
            if u<.5:a=ids[int(v*len(ids))]
        self.pending=(key,a);return a
    def feedback(self,r):
        k=self.pending;old=self.q.get(k,0);self.q[k]=old+.5*(r-old)

def tape(rng,k,n):
    out=[]
    for _ in range(n):
        block=list(range(k));rng.shuffle(block);out+=block
    return out

def case(seed):
    rng=random.Random(seed+1);a=list(IDS[:4]);b=list(IDS[4:]);rng.shuffle(a);rng.shuffle(b);target=a+b
    train1=tape(rng,4,256);train2=tape(rng,6,256);probe1=tape(rng,4,32);probe2=tape(rng,4,32);probe3=tape(rng,6,32);probe4=tape(rng,6,32);probe5=tape(rng,6,32)
    results={}
    for arm in ('FULL','TAB','REACT'):
        n=new(seed) if arm=='FULL' else Table(seed,arm=='TAB');trace=[]
        def run(t,ids,train,phase):
            if arm=='FULL':n.set_learning(train)
            else:n.learning=train
            counts=[0]*6;hits=[0]*6
            for c in t:
                act=choice(n,c,ids) if arm=='FULL' else n.choose(c,ids);assert act in ids
                r=1 if act==target[c] else -1
                if train:
                    if arm=='FULL':n.consequence(2 if r==1 else 0)
                    n.feedback(r)
                counts[c]+=1;hits[c]+=r==1;trace.append([phase,c,act,r if train else None])
            return [hits[i]/counts[i] if counts[i] else None for i in range(6)]
        run(train1,IDS[:4],True,'train1');initial=run(probe1,IDS[:4],False,'initial')
        if arm=='FULL':add(n,IDS[4:])
        run(train2,IDS,True,'train2');common=run(probe2,IDS[:4],False,'common');joint=run(probe3,IDS,False,'joint')
        if arm=='FULL':active(n,target[0],False)
        retired=run(probe4,tuple(i for i in IDS if i!=target[0]),False,'retired')
        if arm=='FULL':active(n,target[0],True)
        returned=run(probe5,IDS,False,'returned')
        avg=lambda s:sum(s)/len(s)
        ini=avg(initial[:4]);co=avg(common[:4]);jo=avg(joint);ne=avg(joint[4:]);ok=ini>=.85 and co>=.85 and ini-co<=.10 and jo>=.85 and ne>=.85 and returned[0]>=.85 and min(initial[:4]+common[:4]+joint+returned)>=.75
        results[arm]=dict(initial=initial,common=common,joint=joint,retired=retired,returned=returned,gate=ok,trace=trace,snapshot_bytes=len(n.snapshot()) if arm=='FULL' else None,model_rows=len(n.models) if arm=='FULL' else None,predictor_rows=len(n.predictor) if arm=='FULL' else None,final_digest=n.parameter_digest() if arm=='FULL' else None)
    return dict(seed=seed,target=target,arms=results)

def regression(seed):
    rng=random.Random(seed+1);target=list(IDS[:2]);rng.shuffle(target);train=tape(rng,2,256);probe=tape(rng,2,32);out={}
    for arm in ('FULL','V1'):
        b=new(seed,IDS[:2]) if arm=='FULL' else NeuroCore(Config(C.families,C.cues,IDS[:2],8),seed);trace=[]
        for c in train:
            a=choice(b,c,IDS[:2],True,arm=='V1');r=1 if a==target[c] else -1;b.consequence(2 if r==1 else 0);b.feedback(r);trace.append([c,a,r])
        b.set_learning(False);h=[0,0]
        for c in probe:
            a=choice(b,c,IDS[:2],True,arm=='V1');h[c]+=a==target[c];trace.append([c,a,None])
        out[arm]=dict(acc=[v/32 for v in h],trace=trace)
    f=out['FULL']['acc'];v=out['V1']['acc'];gate=min(f+v)>=.75 and sum(f)/2>=.85 and sum(v)/2>=.85 and (sum(v)-sum(f))/2<=.10
    return dict(seed=seed,target=target,arms=out,gate=gate)

def main():
    p=Path(sys.argv[1]);start=time.perf_counter();r=dict(environment=dict(python=platform.python_version(),numpy=np.__version__,platform=platform.platform()),F=[],R=[])
    def save():
        r['wall_seconds']=time.perf_counter()-start;r['maxrss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;p.write_text(dump(r)+'\n');print('checkpoint',len(r['F']),len(r['R']),round(r['wall_seconds'],2),flush=True)
    r['O']=opportunity();save();r['T']=tech();save()
    for seed in range(SEED,SEED+8):r['F'].append(case(seed));save()
    for seed in range(SEED+20,SEED+24):r['R'].append(regression(seed));save()
    r['gate_F']=sum(c['arms']['FULL']['gate'] for c in r['F']);r['gate_R']=sum(c['gate'] for c in r['R']);save()
if __name__=='__main__':main()
