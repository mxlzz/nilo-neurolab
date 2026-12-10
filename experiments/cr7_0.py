"""CR7.0 preregistered grouped validation and observed-action archive."""
import base64, hashlib, itertools, json, math, random, sys, time
from pathlib import Path
from neurocore.history_reference import HistoryReference, ema
MODES=("FULL","TAB","REACT","MARG","FIX")
CASES=list(itertools.product(((0,1,2),(2,0,1)),(0,1),range(2)))
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def weights(m):return dict(m.rows),m.beta
def require_reject(m,f):
    old=m.snapshot()
    try:f()
    except ValueError:pass
    else:raise AssertionError("expected rejection")
    assert old==m.snapshot()
def fixture():
    m=HistoryReference();t=HistoryReference("TAB")
    for b in (0,1,2,0,1):
        for x in (m,t):
            x.write(b);x.advance(8);x.cue(3)
        assert m.open==t.open==(b,3)
        require_reject(m,lambda:m.write(2));require_reject(m,lambda:m.cue(4))
        before=weights(m)
        for x in (m,t):x.observe(None)
        assert weights(m)==before==weights(t)
    for j in range(3):
        for x in (m,t):x.write(j);x.cue(j);assert x.emit(0.,float(j%2))==j%2
        require_reject(m,m.emit)
        b=HistoryReference();b.restore(m.snapshot());assert b.snapshot()==m.snapshot()
        for x in (m,t,b):x.observe(j)
        assert m.snapshot()==b.snapshot() and weights(m)==weights(t)
    m.cue(4);require_reject(m,m.emit);m.observe(None)
    old=m.snapshot();m.feedback(None);assert m.snapshot()==old
    assert m.feedback(1)==t.feedback(1)
    assert m.beta[0]==m.beta[9]==m.beta[16]==1/16 and sum(m.beta)==3/16
    require_reject(m,lambda:m.feedback(0))
    assert ema((128,128,128),1)==(112,144,112)
    print("CR7.0 fixture PASS",flush=True)
def reward_matrix(phase):
    return ((.875,.75),(-.75,-.875),(-.25,.25) if phase<2 else (.25,-.25))
def optimal(y,phase,flip):
    r=reward_matrix(phase)[y];return int(r[1]>r[0])^flip
def passive(c,phase,u):
    return c if c<3 else 2 if c==4 or (c==5 and phase==0) else 0 if c==5 or u<.6 else 2
def tape_for(seed):
    rng=random.Random(seed)
    pre=[(c,rng.random()) for _ in range(32) for c in (0,1,2,4,5,6)]
    phases=[]
    for _ in range(3):
        blocks=[]
        for _ in range(512):
            events=[]
            for j in range(rng.randrange(1,4)):
                c=rng.randrange(4);b=rng.randrange(2) if c==3 else 2
                events.append((c,b,rng.randrange(5),rng.random(),rng.random(),rng.random()))
            blocks.append((events,rng.random()))
        phases.append(blocks)
    return pre,phases
def open_cue(m,c,b,d=0,lesion=False):
    m.write(b);m.advance(d)
    if lesion:m.lesion_memory()
    m.cue(c)
def norm(q):return [x/sum(q) for x in q]
def probe(m,p,flip,phase,lesion=False):
    old=weights(m);pred=[];act=[];hist=[];errors=[]
    for c in (0,1,2,4,5):
        y=passive(c,phase,0)
        open_cue(m,c,2)
        pred.append(int(max(range(3),key=lambda j:m.scores()[j])==p[y]))
        act.append(int(m.greedy()==optimal(y,phase,flip)))
        m.observe(None)
    for d in (0,1,4,8):
        for b in (0,1):
            open_cue(m,3,b,d,lesion)
            hist.append(int(m.greedy()==(b^flip)))
            if d==0:
                for a in (0,1):
                    prob=.875 if a^flip==b else .125
                    target=[0.]*3;target[p[0]]=prob;target[p[1]]=1-prob
                    errors.append(sum((x-y)**2 for x,y in zip(norm(m.scores(a)),target)))
            m.observe(None)
    assert weights(m)==old and not m.queue
    return dict(pred=pred,act=act,hist=hist,P=sum(errors)/len(errors))
def arm(mode,p,flip,tape,forced=None):
    m=HistoryReference(mode);pre,phases=tape;raw=[];probes=[];snapshots=[];curves=[];err=[];U=[];off=0;ix=0;lesion=None
    for c,u in pre:open_cue(m,c,2);m.observe(p[passive(c,0,u)])
    for phase,blocks in enumerate(phases):
        R=reward_matrix(phase);uncertain=0;correct=0;reward_sum=0.;counts=[0]*3
        for j,(events,pu) in enumerate(blocks):
            records=[];r=0.;counts[len(events)-1]+=1
            for s,(c,b,d,u,v,uy) in enumerate(events):
                open_cue(m,c,b,d)
                q=[list(m.scores(a)) for a in (0,1)]
                a=m.emit(*( (u,v) if forced is None else (0.,float(forced[ix])) ));ix+=1
                y=c if c<3 else int(uy>=(.875 if (a^flip)==b else .125))
                correct+=int(a==(optimal(y,phase,flip) if c<3 else b^flip))
                r+=(2,1,0)[s]*R[y][a^flip]/3
                key=m.open;m.observe(p[y]);records.append([c,b,d,q,a,p[y],list(m.rows[(*key,2)]),list(m.rows[(*key,a)])])
            before=m.beta;pred,mask=m.feedback(r);reward_sum+=r
            off+=sum(x!=y and i not in mask for i,(x,y) in enumerate(zip(before,m.beta)))
            obs=[]
            for c in (4,5,6):
                y=passive(c,phase,pu);open_cue(m,c,2);a=m.greedy()
                if c==6 and j>=384:uncertain+=int(a==((1 if phase<2 else 0)^flip))
                m.observe(p[y]);obs.append([c,p[y],a,list(m.rows[(2,c,2)])])
            raw.append([records,r,pred,list(m.beta),list(mask),obs])
        U.append(uncertain/128);curves.append([correct,reward_sum,counts])
        truth=[(2,1,0)[s]*R[p.index(y)][a^flip]/3 for s in range(3) for y in range(3) for a in range(2)]
        err.append([math.sqrt(sum((x-y)**2 for x,y in zip(m.beta,truth))/18),max(abs(x) for x in m.beta[12:])])
        if mode=="FULL" and phase==2:
            saved=m.snapshot();b=HistoryReference();b.restore(saved);sham=probe(b,p,flip,phase);b.restore(saved)
            lesion=dict(sham=sham,lesion=probe(b,p,flip,phase,True));assert m.snapshot()==saved
        probes.append(probe(m,p,flip,phase));snapshots.append(m.snapshot())
        before=weights(m)
        for i in range(64):open_cue(m,i%7,i%3,i%5);m.observe(None)
        assert weights(m)==before
        probes.append(probe(m,p,flip,phase));snapshots.append(m.snapshot())
    F=all(x["pred"]==x["act"]==[1]*5 for x in probes)
    H=all(x["hist"]==[1]*8 for x in probes)
    A=all(x<=.12 and y<=.15 for x,y in err)
    P=all(probes[i]["P"]<=.12 for i in (0,2,4))
    return dict(F=F,H=H,A=A,P=P,U=U,raw=raw,probes=probes,snapshots=snapshots,errors=err,curves=curves,off=off,lesion=lesion)
def pack(xs):
    n=len(xs);return [n,base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(min(8,n-i))) for i in range(0,n,8))).decode()]
def unpack(rec):
    n,s=rec;b=base64.b64decode(s,validate=True);assert len(b)==(n+7)//8
    return [(b[i//8]>>(i%8))&1 for i in range(n)]
def case(i,rec=None):
    p,flip,rep=CASES[i];seed=2026121007000+i;tape=tape_for(seed);th=sha(canon(tape));arms={}
    if rec is not None:assert rec[2]==th
    for j,mode in enumerate(MODES):
        index=(0,0,1,2,3)[j]
        arms[mode]=arm(mode,p,flip,tape,None if rec is None else unpack(rec[3+index]))
    for k in ("raw","probes","F","H","A","P","U","errors","curves","off"):assert arms["FULL"][k]==arms["TAB"][k],k
    return dict(i=i,p=p,flip=flip,rep=rep,seed=seed,tape_sha256=th,arms=arms)
def summarize(cases):
    counts={k:{m:sum(c["arms"][m][k] for c in cases) for m in MODES} for k in ("F","H","A","P")}
    U={m:sum(min(c["arms"][m]["U"])>=.75 for c in cases) for m in MODES}
    P={m:sum(c["arms"][m]["probes"][i]["P"] for c in cases for i in (0,2,4))/24 for m in MODES}
    les=0
    for c in cases:
        r=c["arms"]["FULL"];l=r["lesion"];assert l["sham"]==r["probes"][4]
        les+=int(sum(l["sham"]["hist"])==8 and sum(l["lesion"]["hist"])==4)
    off=sum(c["arms"]["FULL"]["off"] for c in cases)
    gates={k:counts[k]["FULL"]>=7 for k in ("F","H","A","P")}
    gates["P"]=gates["P"] and P["MARG"]-P["FULL"]>=.05
    gates["U"]=U["FULL"]>=7
    gates["C"]=all(gates.values()) and counts["H"]["REACT"]==counts["H"]["MARG"]==counts["F"]["FIX"]==0 and les>=7 and off==0
    return dict(gates=gates,counts=counts,U_pass_cases=U,mean_P=P,lesions=les,off=off,
        decisions=sum(len(r[0]) for c in cases for m in MODES for r in c["arms"][m]["raw"]),
        feedback_events=len(cases)*len(MODES)*1536,
        per_case=[{m:{k:r[k] for k in ("F","H","A","P","U","errors","curves","probes","lesion")} for m,r in c["arms"].items()} for c in cases])
def main():
    start=time.monotonic();out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False);fixture()
    old=json.loads(Path(sys.argv[3]).read_bytes()) if sys.argv[1]=="restore" else None
    cases=[];records=[]
    for i in range(8):
        rec=None if old is None else old["records"][i];c=case(i,rec);data=canon(c);h=sha(data)
        if rec is not None:assert rec[0]==i and rec[1]==h,(i,h,rec[1])
        (out/f"case_{i:02}.json").write_bytes(data);cases.append(c)
        records.append([i,h,c["tape_sha256"]]+[pack([ev[4] for r in c["arms"][m]["raw"] for ev in r[0]]) for m in ("FULL","REACT","MARG","FIX")])
        print(i,h,flush=True)
    s=canon(summarize(cases));a=canon(dict(format="CR7.0-action-replay-v1",records=records,summary_sha256=sha(s)))
    if old is not None:assert canon(old)==a
    (out/"summary.json").write_bytes(s);(out/"archive.json").write_bytes(a)
    print(json.dumps({k:v for k,v in json.loads(s).items() if k!="per_case"},sort_keys=True),flush=True)
    print("internal_seconds",time.monotonic()-start,flush=True)
if __name__=="__main__":main()
