"""CR5.0 preregistered joint campaign and deterministic archive decoder."""
import base64, hashlib, itertools, json, math, random, sys, time
from pathlib import Path
from neurocore.unified_reference import UnifiedReference, choose
from neurocore.credit_reference_v5 import CreditReference, projected
from neurocore.adaptive_reference_v4 import ema_weight

MODES=("FULL","MODAL","FIX","TAB")
CASES=list(itertools.product(((0,1,2),(2,0,1)),(0,1),range(2)))
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(b):return hashlib.sha256(b).hexdigest()

class Table:
    def __init__(self):
        self.pw=(128,)*18;self.beta=(0.,)*9;self.queue=[];self.c=None
    def cue(self,c):
        self.c=c;return max(range(3),key=lambda j:self.scores()[j])
    def scores(self):return self.pw[3*self.c:3*self.c+3]
    def greedy(self):return choose(self.beta,self.scores())
    def emit(self,u,v):
        a=int(v>=.5) if u<.5 else self.greedy()
        self.queue.append((max(range(3),key=lambda j:self.scores()[j]),2*a-1));return a
    def observe(self,y=None):
        if y is not None:self.pw=tuple(ema_weight(w,255 if i%3==y else 0) if i//3==self.c else w for i,w in enumerate(self.pw))
        self.c=None
    def advance(self,n):pass
    def feedback(self,r):
        pairs=[(3*j+c,s) for j,(c,s) in enumerate(self.queue)]
        pred=sum(self.beta[i]*s for i,s in pairs);b=list(self.beta)
        for i,s in pairs:b[i]+=(r-pred)*s/16
        self.beta=tuple(b);self.queue=[]
        return pred,tuple(i for i,s in pairs)
    def snapshot(self):return canon(dict(pw=self.pw,beta=self.beta,queue=self.queue,c=self.c)).decode()

def state(m):
    return (m.pw,projected(m.beta),m.beta) if isinstance(m,Table) else (m.p.weights,m.r.weights,m.beta)

def reject(f,m):
    old=m.snapshot()
    try:f()
    except (ValueError,TypeError,KeyError):pass
    else:raise AssertionError("guard accepted invalid event")
    assert m.snapshot()==old

def fixture():
    m=UnifiedReference();t=Table();v=CreditReference()
    reject(lambda:m.feedback(1),m);reject(m.emit,m)
    for n in (1,2,3):
        for c in range(n):
            for x in (m,t):x.cue(c)
            reject(lambda:m.cue(2),m);reject(m.advance,m);reject(lambda:m.feedback(0),m)
            assert m.emit(0,0)==t.emit(0,0)
            reject(m.emit,m)
            b=UnifiedReference();b.restore(m.snapshot());assert b.snapshot()==m.snapshot()
            for x in (m,t,b):x.observe(c)
            assert b.snapshot()==m.snapshot()
        old=m.snapshot();m.feedback(None);assert m.snapshot()==old
        if n==3:
            v.beta=m.beta;v.sync();v.queue=list(m.queue)
            a=m.feedback(0);assert a==v.feedback(0) and m.beta==v.beta
        else:a=m.feedback(1)
        assert a==t.feedback(0 if n==3 else 1) and state(m)==state(t)
    old=m.snapshot();m.inspect()["credit"][0]=99;assert old==m.snapshot()
    d=json.loads(old);d["beta"][0]=9;reject(lambda:m.restore(canon(d).decode()),m)
    reject(lambda:m.restore("bad"),m)
    for c in (0,1,2):
        m.cue(c);m.emit(0,1);m.observe(c)
    m.cue(4);reject(m.emit,m);m.observe(None);m.feedback(0)
    assert state(UnifiedReference())==((128,)*18,(128,)*6,(0.,)*9)
    print("CR5.0 fixture PASS",flush=True)

def tape_for(seed):
    rng=random.Random(seed)
    pre=[(c,0 if rng.random()<.6 else 1) if c==3 else (c,c%3) for _ in range(16) for c in range(6)]
    phases=[]
    for phase in range(2):
        rows=[]
        for _ in range(384):
            n=rng.randrange(1,4)
            rows.append(([(c,rng.random(),rng.random()) for c in rng.sample(range(3),n)],0 if rng.random()<.6 else 1,rng.randrange(4)))
        phases.append(rows)
    return pre,phases

def probe(m,p,a,phase):
    old=state(m);pr=[];ac=[]
    targets=(a,1-a,a if phase==0 else 1-a)
    for c in (0,1,2,4,5):
        y=0 if c==4 and phase else c%3
        goodp=gooda=0
        for _ in range(4):
            goodp+=int(m.cue(c)==p[y]);gooda+=int(m.greedy()==targets[y]);m.observe(None)
        pr.append(goodp);ac.append(gooda)
    assert state(m)==old and not m.queue
    return dict(pred=pr,act=ac)

def arm(mode,p,a,tape,forced=None):
    m=Table() if mode=="TAB" else UnifiedReference(mode)
    pre,phases=tape;raw=[];probes=[];snaps=[];errs=[];U=[];curves=[];off=0;ix=0;oldbeta=None;lesion=None
    for c,y in pre:m.cue(c);m.observe(p[y])
    for phase,blocks in enumerate(phases):
        targets=(a,1-a,a if phase==0 else 1-a);mag=(.25,1.,1.);k=(2,1,0)
        opt=1-a;uncertain=correct=0;total=0.
        for j,(events,y,ticks) in enumerate(blocks):
            acts=[];zs=[];r=0.
            for s,(c,u,v) in enumerate(events):
                z=m.cue(c);action=m.emit(*( (u,v) if forced is None else (0.,float(forced[ix])) ));ix+=1
                acts.append(action);zs.append(z);correct+=int(action==targets[c])
                r+=k[s]*mag[c]*(2*action-1)*(2*targets[c]-1)/3;m.observe(p[c])
            old=m.beta;pred,mask=m.feedback(r);total+=r
            off+=sum(x!=v and i not in mask for i,(x,v) in enumerate(zip(old,m.beta)))
            z3=m.cue(3);q=list(m.scores());d3=m.greedy()
            if j>=256:uncertain+=int(d3==opt)
            m.observe(p[y]);m.cue(4);m.observe(p[0 if phase else 1]);m.cue(5);m.observe(p[2]);m.advance(ticks)
            raw.append([acts,zs,r,pred,list(m.beta),list(state(m)[0]),list(state(m)[1]),list(mask),z3,q,d3])
        U.append(uncertain/128);curves.append([correct,total])
        theta={p[c]:mag[c]*(2*targets[c]-1) for c in range(3)}
        truth=[k[s]*theta[c]/3 for s in range(3) for c in range(3)]
        errs.append([math.sqrt(sum((x-v)**2 for x,v in zip(m.beta,truth))/9),max(abs(x) for x in m.beta[6:9])])
        if mode=="FULL" and phase==1:
            saved=m.snapshot();b=UnifiedReference();b.restore(saved);sham=probe(b,p,a,phase);b.restore(saved)
            beta=list(b.beta)
            for s in range(3):beta[3*s+p[2]]=oldbeta[3*s+p[2]]
            b.beta=tuple(beta);b.sync();lesion=dict(sham=sham,lesion=probe(b,p,a,phase));assert m.snapshot()==saved
        probes.append(probe(m,p,a,phase));snaps.append(m.snapshot());oldbeta=m.beta
        before=state(m)
        for _ in range(16):
            for c in range(6):m.cue(c);m.observe(None)
        assert state(m)==before
        probes.append(probe(m,p,a,phase));snaps.append(m.snapshot())
    F=all(x["pred"]==x["act"]==[4]*5 for x in probes)
    A=all(x<=.12 and y<=.15 for x,y in errs)
    return dict(F=F,A=A,U=U,raw=raw,probes=probes,snapshots=snaps,errors=errs,curves=curves,off=off,lesion=lesion)

def pack(xs):
    n=len(xs);return [n,base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(min(8,n-i))) for i in range(0,n,8))).decode()]
def unpack(rec):
    n,s=rec;b=base64.b64decode(s,validate=True);assert len(b)==(n+7)//8
    return [(b[i//8]>>(i%8))&1 for i in range(n)]

def case(i,record=None):
    p,a,rep=CASES[i];seed=2026121005000+i;tape=tape_for(seed);th=sha(canon(tape));arms={}
    if record is not None:assert record[2]==th
    for j,mode in enumerate(MODES):
        arms[mode]=arm(mode,p,a,tape,None if record is None else unpack(record[3+(0 if mode=="TAB" else j)]))
    for x in ("raw","probes","F","A","U","errors","curves","off"):assert arms["FULL"][x]==arms["TAB"][x],x
    return dict(i=i,p=p,a=a,rep=rep,seed=seed,tape_sha256=th,arms=arms)

def summary(cases):
    F={m:sum(c["arms"][m]["F"] for c in cases) for m in MODES}
    A={m:sum(c["arms"][m]["A"] for c in cases) for m in MODES}
    U={m:sum(sum(c["arms"][m]["U"]) for c in cases)/16 for m in MODES}
    uc=sum(min(c["arms"]["FULL"]["U"])>=.75 for c in cases)
    les=0
    for c in cases:
        l=c["arms"]["FULL"]["lesion"];assert l["sham"]==c["arms"]["FULL"]["probes"][2]
        les+=int(l["sham"]["act"]==[4]*5 and l["lesion"]==dict(pred=[4]*5,act=[4,4,0,4,0]))
    off=sum(c["arms"]["FULL"]["off"] for c in cases)
    fp=F["FULL"]>=7;ap=A["FULL"]>=7;up=uc>=7 and U["FULL"]-U["MODAL"]>=.25
    cp=fp and ap and up and F["FIX"]==0 and les>=7 and off==0
    return dict(F=fp,A=ap,U=up,C=cp,counts=F,attribution=A,uncertainty=U,uncertainty_cases=uc,lesions=les,off=off,decisions=sum(len(r[0]) for c in cases for m in MODES for r in c["arms"][m]["raw"]),feedback_events=len(cases)*len(MODES)*768,per_case=[{m:{k:r[k] for k in ("F","A","U","errors","curves")} for m,r in c["arms"].items()} for c in cases])

def main():
    start=time.monotonic();out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False);fixture()
    old=json.loads(Path(sys.argv[3]).read_bytes()) if sys.argv[1]=="restore" else None
    cases=[];records=[]
    for i in range(8):
        rec=None if old is None else old["records"][i];c=case(i,rec);data=canon(c);h=sha(data)
        if rec is not None:assert rec[0]==i and rec[1]==h
        (out/f"case_{i:02}.json").write_bytes(data);cases.append(c)
        records.append([i,h,c["tape_sha256"]]+[pack([a for r in c["arms"][m]["raw"] for a in r[0]]) for m in MODES[:-1]])
        print(i,h,flush=True)
    s=canon(summary(cases));archive=canon(dict(format="CR5.0-action-replay-v1",records=records,summary_sha256=sha(s)))
    if old is not None:assert canon(old)==archive
    (out/"summary.json").write_bytes(s);(out/"archive.json").write_bytes(archive)
    print(json.dumps({k:v for k,v in json.loads(s).items() if k!="per_case"},sort_keys=True),flush=True);print("internal_seconds",time.monotonic()-start,flush=True)
if __name__=="__main__":main()
