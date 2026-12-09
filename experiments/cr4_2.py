"""CR4.2 development and exact archive recovery; contract CR4.2_contract.md."""
import base64, hashlib, itertools, json, random, sys, time
from pathlib import Path
from neurocore.predictive_reference_v3 import PredictiveReference, reader

MODES=("FULL","FIXP","FIXV","PERM","DIRECT","TAB")
CASES=list(itertools.product(itertools.permutations(range(3)),(0,1)))
PHASES=(64,64,64,96)

class Table:
    def __init__(self):
        self.pw=(128,)*18; self.vw=(128,)*6
        self.c=None; self.z=None; self.pending=None; self.t=0
    def cue(self,c):
        assert self.c is None
        self.c=c
        self.z=max(range(3),key=lambda j:self.pw[3*c+j])
        self.t+=1
        return self.z
    def greedy(self):
        return int(self.vw[2*self.z+1]>self.vw[2*self.z])
    def emit(self,u,v):
        assert self.pending is None
        a=int(v>=.5) if u<.25 else self.greedy()
        self.pending=2*self.z+a
        return a
    def observe(self,y=None):
        assert self.c is not None
        if y is not None:
            self.pw=tuple(max(0,min(255,w+32*(1 if i%3==y else -1))) if i//3==self.c else w for i,w in enumerate(self.pw))
        self.c=None
    def feedback(self,r):
        assert self.pending is not None
        before=self.vw
        mask=tuple(int(i==self.pending) for i in range(6))
        self.vw=tuple(max(0,min(255,w+16*r*e)) for w,e in zip(before,mask))
        self.pending=None
        return before,self.vw,mask
    def snapshot(self):
        return json.dumps(dict(pw=self.pw,vw=self.vw,c=self.c,z=self.z,pending=self.pending,t=self.t),sort_keys=True,separators=(",",":"))

def weights(m):
    return (m.pw,m.vw) if isinstance(m,Table) else (m.p.weights,m.r.weights)

def probe(m,p,targets):
    before=weights(m); pred=[0]*6; act=[0]*6
    for _ in range(4):
        for c in range(6):
            z=m.cue(c); a=m.greedy(); m.observe(None)
            pred[c]+=int(z==p[c%3]); act[c]+=int(a==targets[c%3])
    assert before==weights(m)
    return dict(pred=pred,act=act)

def lesion(m,p,targets):
    saved=m.snapshot(); result={}
    for kind in ("sham","predictor","value"):
        b=PredictiveReference("FULL"); b.restore(saved)
        assert b.snapshot()==saved
        if kind=="predictor":
            b.p.weights=(128,)*18; b.p.brain=b.p.build(b.p.weights)
        if kind=="value":
            b.r.weights=(128,)*6; b.r._brain=b.r._rebuild(b.r.weights)
        result[kind]=probe(b,p,targets)
    assert m.snapshot()==saved
    return result

def fixture():
    m=PredictiveReference(); t=Table()
    assert m.cue(4)==t.cue(4)==0
    before=weights(m)
    m.observe(None); t.observe(None); assert before==weights(m)
    for c,y in ((4,2),(1,1),(0,0),(4,2)):
        assert m.cue(c)==t.cue(c)
        old=weights(m)
        m.observe(y); t.observe(y)
        assert weights(m)==weights(t)
        assert all(x==z for i,(x,z) in enumerate(zip(old[0],weights(m)[0])) if i//3!=c)
    for c in (4,1,0,4):
        assert m.cue(c)==t.cue(c)
        assert m.emit(0,0)==t.emit(0,0)
        b=PredictiveReference(); b.restore(m.snapshot())
        assert m.snapshot()==b.snapshot()
        for x in (m,b,t): x.observe(c%3 if c!=4 else 2)
        assert m.feedback(1)==b.feedback(1)==t.feedback(1)
        assert m.snapshot()==b.snapshot() and weights(m)==weights(t)
    r=reader(3)
    for i in (0,1,2,0,2):
        r.tick({f"X{i}":255})
        for _ in range(3): r.tick()
        assert tuple(r.inspect()["neurons"][f"H{j}"]["output"] for j in range(3))==tuple(255*int(i==j) for j in range(3))
    assert weights(PredictiveReference())==((128,)*18,(128,)*6)
    print("fixture PASS",flush=True)

def arm(mode,p,a,tape,forced=None):
    m=Table() if mode=="TAB" else PredictiveReference(mode)
    raw=[]; pre=[]; snaps=[]; probes={}; lesions={}; curves=[]; off=0
    initial=(a,1-a,a); final=(1-a,1-a,a)
    for j in range(9):
        for c in range(6):
            z=m.cue(c); y=(p[c%3]+j%3)%3 if mode=="PERM" else p[c%3]
            before=weights(m); m.observe(y); after=weights(m)
            assert before[1]==after[1]
            assert all(x==v for i,(x,v) in enumerate(zip(before[0],after[0])) if i//3!=c)
            pre.append([c,z,y,list(after[0])])
    probes["pre"]=probe(m,p,initial); snaps.append(m.snapshot())
    k=0; seen=[9]*6
    for phase,(c,n) in enumerate(zip((0,1,2,0),PHASES)):
        targets=initial if phase<3 else final; correct=[]
        for _ in range(n):
            z=m.cue(c); u,v=tape[k] if forced is None else (0.,float(forced[k]))
            action=m.emit(u,v); reward=1 if action==targets[c] else -1
            y=(p[c]+seen[c]%3)%3 if mode=="PERM" else p[c]
            seen[c]+=1; before=weights(m)
            m.observe(y); wb,wa,e=m.feedback(reward); after=weights(m)
            assert wb==before[1] and wa==after[1]
            assert all(x==v for i,(x,v) in enumerate(zip(before[0],after[0])) if i//3!=c)
            off+=sum(x!=v and not mask for x,v,mask in zip(wb,wa,e))
            raw.append([c,z,action,reward,y,list(after[0]),list(after[1]),list(e)])
            correct.append(int(reward==1)); k+=1
        curves.append([sum(correct[j:j+n//4]) for j in range(0,n,n//4)])
        label=("A","B","C","REV")[phase]
        if mode=="FULL" and phase>=2: lesions[label]=lesion(m,p,targets)
        probes[label]=probe(m,p,targets); snaps.append(m.snapshot())
        if phase==2:
            before=weights(m)
            for _ in range(16):
                for cc in range(6): m.cue(cc); m.observe(None)
            assert before==weights(m)
            probes["wash"]=probe(m,p,targets); snaps.append(m.snapshot())
    F=all(probes[k]["pred"]==[4]*6 for k in ("pre","C","wash","REV")) and all(probes[k]["act"]==[4]*6 for k in ("C","wash","REV"))
    return dict(F=F,off=off,pre=pre,raw=raw,probes=probes,lesions=lesions,curves=curves,snapshots=snaps)

def canon(x): return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x): return hashlib.sha256(x).hexdigest()
def pack(xs):
    assert len(xs)==288 and all(x in (0,1) for x in xs)
    return base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(8)) for i in range(0,288,8))).decode()
def unpack(s):
    b=base64.b64decode(s,validate=True); assert len(b)==36
    return [(x>>j)&1 for x in b for j in range(8)]

def case(i,record=None):
    p,a=CASES[i]; seed=2026120904200+i
    rng=random.Random(seed); tape=[(rng.random(),rng.random()) for _ in range(288)]
    arms={}
    for j,mode in enumerate(MODES):
        forced=None if record is None else unpack(record[2+(0 if mode=="TAB" else j)])
        arms[mode]=arm(mode,p,a,tape,forced)
    for k in ("pre","raw","probes","F","off","curves"): assert arms["FULL"][k]==arms["TAB"][k],k
    return dict(i=i,p=p,a=a,seed=seed,arms=arms)

def summarize(cases):
    counts={m:sum(c["arms"][m]["F"] for c in cases) for m in MODES}
    def les(c,kind):
        arm=c["arms"]["FULL"]
        for k in ("C","REV"):
            l=arm["lesions"][k]
            assert l["sham"]==arm["probes"][k]
            if sum(l["sham"]["act"])-sum(l[kind]["act"])<8:return False
        return True
    lp=sum(les(c,"predictor") for c in cases); lv=sum(les(c,"value") for c in cases)
    off=sum(c["arms"]["FULL"]["off"] for c in cases)
    F=counts["FULL"]>=11
    C=F and counts["FIXP"]==counts["FIXV"]==counts["DIRECT"]==0 and counts["PERM"]<11 and lp>=11 and lv>=11 and off==0
    return dict(F=F,C=C,counts=counts,lesion_predictor=lp,lesion_value=lv,off=off,cases=len(cases),decisions=len(cases)*6*288,heldout={k:sum(sum(c["arms"]["FULL"]["probes"][k]["act"][3:]) for c in cases) for k in ("C","wash","REV")},prediction={k:sum(sum(c["arms"]["FULL"]["probes"][k]["pred"]) for c in cases) for k in ("pre","C","wash","REV")})

def main():
    mode=sys.argv[1]; out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic(); fixture()
    old=json.loads(Path(sys.argv[3]).read_bytes()) if mode=="restore" else None
    records=[]; cases=[]
    for i in range(12):
        rec=None if old is None else old["records"][i]
        c=case(i,rec); data=canon(c); h=sha(data)
        if rec is not None: assert rec[0]==i and rec[1]==h
        (out/f"case_{i:02}.json").write_bytes(data); cases.append(c)
        records.append([i,h]+[pack([x[2] for x in c["arms"][m]["raw"]]) for m in MODES[:-1]])
        print(i,h,flush=True)
    s=canon(summarize(cases))
    if old is not None: assert old["summary_sha256"]==sha(s) and old["records"]==records
    (out/"summary.json").write_bytes(s)
    (out/"archive.json").write_bytes(canon(dict(format="CR4.2-action-replay-v1",records=records,summary_sha256=sha(s))))
    print(s.decode()); print("internal_seconds",time.monotonic()-start,flush=True)

if __name__=="__main__":main()
