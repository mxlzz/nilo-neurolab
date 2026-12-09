"""CR4.4 aggregate reward and replay. No source label enters the learner."""
import base64, hashlib, itertools, json, math, random, sys, time
from pathlib import Path
from neurocore.credit_reference_v5 import CreditReference, projected
from experiments.cr4_3 import RecencyTable, fixture as fixture_v4

MODES=("LMS","TRACE","FIX","TAB")
CASES=list(itertools.product(((0,1,2),(2,0,1)),((2,1,0),(0,1,2)),(0,1)))
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x):return hashlib.sha256(x).hexdigest()

class CreditTable(RecencyTable):
    def __init__(self):
        super().__init__()
        self.beta=(0.,)*9;self.queue=[]
    def emit(self,u,v):
        a=int(v>=.5) if u<.5 else self.greedy()
        self.queue.append((self.z,2*a-1));return a
    def feedback(self,r):
        if r is None:return None
        pairs=[(3*j+c,s) for j,(c,s) in enumerate(self.queue)]
        pred=sum(self.beta[i]*s for i,s in pairs)
        b=list(self.beta)
        for i,s in pairs:b[i]+=(r-pred)*s/16
        self.beta=tuple(b);self.queue=[];self.vw=projected(b)
        return pred,tuple(i for i,s in pairs)
    def snapshot(self):
        return json.dumps(dict(core=super().snapshot(),beta=self.beta,queue=self.queue),sort_keys=True,separators=(",",":"))

def state(m):
    if isinstance(m,CreditTable):return m.pw,m.vw,m.beta
    return m.p.weights,m.r.weights,m.beta

def distract(m,c,t):
    m.cue(c);m.observe(None)
    if not isinstance(m,CreditTable):
        for _ in range(t):m.r.tick()

def probe(m,p,targets):
    old=state(m);pr=[0]*6;ac=[0]*6
    for _ in range(4):
        for c in range(6):
            pr[c]+=int(m.cue(c)==p[c%3])
            ac[c]+=int(m.greedy()==targets[c%3]);m.observe(None)
    assert state(m)==old and not m.queue
    return dict(pred=pr,act=ac)

def fixture():
    fixture_v4()
    m=CreditReference();t=CreditTable()
    def bad(f):
        try:f()
        except ValueError:return
        raise AssertionError("expected ValueError")
    bad(lambda:m.feedback(1))
    for _ in range(16):
        for c in range(6):
            for x in (m,t):x.cue(c);x.observe(c%3)
    for c in range(3):
        assert m.cue(c)==t.cue(c)==c
        assert m.emit(0.,float(c%2))==t.emit(0.,float(c%2))
        for x in (m,t):x.observe(c)
        b=CreditReference();b.restore(m.snapshot());assert b.snapshot()==m.snapshot()
        old=m.snapshot();m.feedback(None);assert m.snapshot()==old
        for x in (m,t,b):distract(x,3+c,2)
        assert m.snapshot()==b.snapshot()
    bad(lambda:m.emit(0.,0.))
    old=m.beta
    assert m.feedback(1/3)==t.feedback(1/3)==b.feedback(1/3)
    assert m.snapshot()==b.snapshot() and state(m)==state(t)
    assert all(x==v for i,(x,v) in enumerate(zip(old,m.beta)) if i not in (0,4,8))
    print("CR4.4 fixture PASS",flush=True)

def tape_for(seed):
    rng=random.Random(seed)
    return [[[(c,rng.random(),rng.random(),rng.randrange(3,6),rng.randrange(4)) for c in rng.sample(range(3),3)] for _ in range(256)] for _ in range(2)]

def arm(mode,p,k,a,tape,forced=None):
    m=CreditTable() if mode=="TAB" else CreditReference(mode)
    raw=[];probes=[];snaps=[];errors=[];curves=[];off=0;index=0;lesion=None;oldbeta=None
    for _ in range(16):
        for c in range(6):m.cue(c);m.observe(p[c%3])
    for phase,blocks in enumerate(tape):
        targets=(a if phase==0 else 1-a,1-a,a)
        theta={p[c]:2*targets[c]-1 for c in range(3)}
        correct=0;total_reward=0.
        for block in blocks:
            acts=[];zs=[];numer=0
            for j,(c,u,v,dc,ticks) in enumerate(block):
                z=m.cue(c); action=m.emit(*( (u,v) if forced is None else (0.,float(forced[index])) ));index+=1
                acts.append(action);zs.append(z);correct+=int(action==targets[c])
                numer+=k[j]*(2*action-1)*(2*targets[c]-1)
                m.observe(p[c]);distract(m,dc,ticks)
            r=numer/3;total_reward+=r
            old=m.beta;queued=list(m.queue);pred,mask=m.feedback(r)
            assert queued==[(z,2*x-1) for z,x in zip(zs,acts)]
            off+=sum(x!=v and i not in mask for i,(x,v) in enumerate(zip(old,m.beta)))
            raw.append([acts,zs,numer,pred,list(m.beta),list(state(m)[0]),list(state(m)[1]),list(mask)])
        curves.append([correct,total_reward])
        target=[k[j]*theta[c]/3 for j in range(3) for c in range(3)]
        errors.append([math.sqrt(sum((x-v)**2 for x,v in zip(m.beta,target))/9),max(abs(m.beta[3*k.index(0)+c]) for c in range(3))])
        if mode=="LMS" and phase==1:
            saved=m.snapshot();b=CreditReference();b.restore(saved);sham=probe(b,p,targets);b.restore(saved)
            beta=list(b.beta)
            for j in range(3):beta[3*j+p[0]]=oldbeta[3*j+p[0]]
            b.beta=tuple(beta);b.sync();lesion=dict(sham=sham,lesion=probe(b,p,targets));assert m.snapshot()==saved
        probes.append(probe(m,p,targets));snaps.append(m.snapshot());oldbeta=m.beta
        before=state(m)
        for _ in range(16):
            for c in range(6):distract(m,c,0)
        assert state(m)==before
        probes.append(probe(m,p,targets));snaps.append(m.snapshot())
    F=all(x["pred"]==x["act"]==[4]*6 for x in probes)
    A=all(x<=.12 and y<=.15 for x,y in errors)
    return dict(F=F,A=A,raw=raw,probes=probes,snapshots=snaps,errors=errors,curves=curves,off=off,lesion=lesion)

def pack(xs):
    assert len(xs)==1536
    return base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(8)) for i in range(0,len(xs),8))).decode()
def unpack(s):
    b=base64.b64decode(s,validate=True);assert len(b)==192
    return [(x>>j)&1 for x in b for j in range(8)]

def case(i,rec=None):
    p,k,a=CASES[i];seed=2026120904400+i;tape=tape_for(seed);th=sha(canon(tape));arms={}
    if rec is not None:assert rec[2]==th
    for j,mode in enumerate(MODES):
        arms[mode]=arm(mode,p,k,a,tape,None if rec is None else unpack(rec[3+(0 if mode=="TAB" else j)]))
    for x in ("raw","probes","F","A","errors","curves","off"):assert arms["LMS"][x]==arms["TAB"][x],x
    return dict(i=i,p=p,k=k,a=a,seed=seed,tape_sha256=th,arms=arms)

def summarize(cases):
    counts={m:sum(c["arms"][m]["F"] for c in cases) for m in MODES}
    attribution={m:sum(c["arms"][m]["A"] for c in cases) for m in MODES}
    errors={m:sum(e[0] for c in cases for e in c["arms"][m]["errors"])/16 for m in MODES}
    lesions=0
    for c in cases:
        l=c["arms"]["LMS"]["lesion"];assert l["sham"]==c["arms"]["LMS"]["probes"][2]
        lesions+=int(l["sham"]["act"]==[4]*6 and l["lesion"]==dict(pred=[4]*6,act=[0,4,4,0,4,4]))
    F=counts["LMS"]>=7;A=attribution["LMS"]>=7 and errors["TRACE"]-errors["LMS"]>=.03
    off=sum(c["arms"]["LMS"]["off"] for c in cases)
    C=F and A and counts["FIX"]==0 and lesions>=7 and off==0
    return dict(F=F,A=A,C=C,counts=counts,attribution=attribution,mean_rmse=errors,lesions=lesions,off=off,decisions=len(cases)*4*1536,feedback_events=len(cases)*4*512,per_case=[{m:dict(F=r["F"],A=r["A"],errors=r["errors"],curves=r["curves"]) for m,r in c["arms"].items()} for c in cases])

def main():
    start=time.monotonic();out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False);fixture()
    old=json.loads(Path(sys.argv[3]).read_bytes()) if sys.argv[1]=="restore" else None
    cases=[];records=[]
    for i in range(8):
        rec=None if old is None else old["records"][i]
        c=case(i,rec);data=canon(c);h=sha(data)
        if rec is not None:assert rec[0]==i and rec[1]==h,(i,h,rec[1])
        (out/f"case_{i:02}.json").write_bytes(data);cases.append(c)
        records.append([i,h,c["tape_sha256"]]+[pack([a for row in c["arms"][m]["raw"] for a in row[0]]) for m in MODES[:-1]])
        print(i,h,flush=True)
    s=canon(summarize(cases));archive=canon(dict(format="CR4.4-action-replay-v1",records=records,summary_sha256=sha(s)))
    if old is not None:assert canon(old)==archive
    (out/"summary.json").write_bytes(s);(out/"archive.json").write_bytes(archive)
    print(json.dumps({k:v for k,v in json.loads(s).items() if k!="per_case"},sort_keys=True),flush=True);print("internal_seconds",time.monotonic()-start,flush=True)
if __name__=="__main__":main()
