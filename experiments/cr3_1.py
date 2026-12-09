"""CR3.1: fixed recurrent memory and plastic readout on v1; no new kernel."""
import base64, hashlib, itertools, json, random, sys, time
from pathlib import Path
from neurocore.brain_reference import NeuronSpec, SynapseSpec
from neurocore.plastic_reference import PlasticReference
from inherited.experiments.neurolab.kernel import NeuronState

N=[NeuronSpec(x,kind="input" if x in ("X0","X1","Q") else "compute",decay=255) for x in ("X0","X1","Q","H0","H1","D0","D1")]
S=[SynapseSpec(f"H{i}",f"D{j}",128) for i in range(2) for j in range(2)]
for i in range(2):
    S.extend((SynapseSpec(f"H{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{1-i}",255,"inh")))
D=("D0","D1")
MODES=("ACT","FIX","PERM","TAB","REACT")
PHASES=(64,64,96)
CASES=list(itertools.product((0,1),(2,4),range(4)))


def make(mode):
    return PlasticReference(N,S,D,range(4),mode=mode)


class Table:
    def __init__(self,react=False):
        self.react=react
        self.weights=(128,)*4
        self.cue=0
        self.t=0
        self.pending=None
    def tick(self,stimuli=None):
        if stimuli and ("X0" in stimuli or "X1" in stimuli):
            self.cue=0 if self.react else int("X1" in stimuli)
        self.t+=1
    def greedy(self):
        i=2*self.cue
        return D[int(self.weights[i+1]>self.weights[i])]
    def emit(self,u,v):
        assert self.pending is None
        a=D[int(v>=.5)] if u<.25 else self.greedy()
        self.pending=2*self.cue+D.index(a)
        return a
    def feedback(self,r):
        before=self.weights
        mask=tuple(int(i==self.pending) for i in range(4))
        self.weights=tuple(max(0,min(255,w+16*r*e)) for w,e in zip(before,mask))
        self.pending=None
        return before,self.weights,mask
    def snapshot(self):
        return json.dumps(dict(weights=self.weights,cue=self.cue,t=self.t,pending=self.pending),sort_keys=True)


def pulse(m,c):
    m.tick({f"X{c}":255}); m.tick()


def history(m,c,d,lesion=False):
    pulse(m,c)
    for _ in range(d): m.tick()
    m.tick({"Q":255})
    if lesion:
        for k in ("H0","H1"): m._state.neurons[k]=NeuronState()
    m.tick()


def bits(m):
    return tuple(m.inspect()["neurons"][f"H{i}"]["output"] for i in range(2))


def fixture():
    a=make("ACT")
    a.weights=(240,16,16,240); a._brain=a._rebuild(a.weights)
    for d in (2,4,8):
        for c in (0,1):
            history(a,c,d)
            assert bits(a)==tuple(255*int(i==c) for i in range(2))
            assert a.greedy()==D[c]
            history(a,c,d,True)
            assert a.greedy()=="D0"
    history(a,1,2); a.emit()
    assert a.e==(0,0,0,1)
    pulse(a,0)
    b=make("ACT"); b.restore(a.snapshot())
    pulse(a,0); pulse(b,0)
    assert a.snapshot()==b.snapshot() and a.e==(0,0,0,1)
    assert a.feedback(1)==b.feedback(1) and a.snapshot()==b.snapshot()
    assert not any(a.e) and a.pending is None
    return "PASS"


def probe(m,targets,d,lesion=False):
    w=m.weights; result=[0,0]
    for _ in range(4):
        for c in (0,1):
            history(m,c,d,lesion)
            result[c]+=int(m.greedy()==D[targets[c]])
    assert m.weights==w and m.pending is None
    return result


def interventions(m,targets,d):
    saved=m.snapshot()
    results={}
    for kind in ("sham","activity","weights"):
        clone=make("ACT"); clone.restore(saved)
        assert clone.snapshot()==saved
        if kind=="weights":
            clone.weights=(128,)*4; clone._brain=clone._rebuild(clone.weights)
        results[kind]=probe(clone,targets,d,kind=="activity")
    assert saved==m.snapshot()
    return results


def run_arm(mode,a,d,tape,perm=None):
    b=1-a
    m=Table(mode=="REACT") if mode in ("TAB","REACT") else make(mode)
    raw=[]; snapshots=[]; curves=[]; off=0; wash=0; k=0
    probes=[probe(m,(a,b),d)]; snapshots.append(m.snapshot())
    general=[]; lesions=None
    for phase,(c,target,n) in enumerate(zip((0,1,0),(a,b,1-a),PHASES)):
        correct=[]
        for _ in range(n):
            history(m,c,d)
            action=D.index(m.emit(*tape[k]))
            reward=1 if action==target else -1
            delivered=reward if perm is None else perm[k]
            pulse(m,1-c); pulse(m,1-c)
            before,after,mask=m.feedback(delivered)
            off+=sum(x!=y and i//2!=c for i,(x,y) in enumerate(zip(before,after)))
            raw.append([action,reward,delivered,*after,sum(e<<i for i,e in enumerate(mask))])
            correct.append(int(reward==1)); k+=1
        curves.append([sum(correct[j:j+n//4]) for j in range(0,n,n//4)])
        targets=(a if phase<2 else 1-a,b)
        probes.append(probe(m,targets,d)); snapshots.append(m.snapshot())
        if phase==0:
            before=m.weights
            for i in range(64):
                pulse(m,i%2)
                if mode not in ("TAB","REACT"): wash+=int(any(bits(m)))
            assert m.weights==before and m.pending is None
            probes.append(probe(m,targets,d)); snapshots.append(m.snapshot())
        else:
            if phase==1 and mode=="ACT": lesions=interventions(m,targets,d)
            general.append(probe(m,targets,8)); snapshots.append(m.snapshot())
    F=all(x==4 for x in (probes[1][0],probes[2][0],*probes[3],*probes[4]))
    G=all(x==4 for p in general for x in p)
    return dict(F=F,G=G,probes=probes,general=general,lesions=lesions,off=off,wash=wash,curves=curves,raw=raw,snapshots=snapshots)


def canon(x): return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x): return hashlib.sha256(x).hexdigest()
def pack(xs):
    assert len(xs)==224 and all(x in (0,1) for x in xs)
    return base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(8)) for i in range(0,224,8))).decode()
def unpack(s):
    b=base64.b64decode(s,validate=True); assert len(b)==28
    return [(x>>j)&1 for x in b for j in range(8)]


def case(i,record=None):
    a,d,rep=CASES[i]; seed=2026120904100+i
    rng=random.Random(seed); tape=[(rng.random(),rng.random()) for _ in range(224)]
    def stream(mode):
        if record is None:return tape
        j=("ACT","FIX","PERM","REACT").index("ACT" if mode=="TAB" else mode)
        return [(0.,float(x)) for x in unpack(record[2+j])]
    arms={"ACT":run_arm("ACT",a,d,stream("ACT"))}
    if record is None:
        pr=random.Random(seed+1000000); perm=[]; k=0
        for n in PHASES:
            part=[r[1] for r in arms["ACT"]["raw"][k:k+n]]
            pr.shuffle(part); perm.extend(part); k+=n
    else: perm=[2*x-1 for x in unpack(record[6])]
    for m in MODES[1:]:
        arms[m]=run_arm(m,a,d,stream(m),perm if m=="PERM" else None)
    assert arms["ACT"]["raw"]==arms["TAB"]["raw"]
    for key in ("probes","general","F","G"): assert arms["ACT"][key]==arms["TAB"][key]
    return dict(i=i,a=a,d=d,rep=rep,seed=seed,arms=arms)


def summary(cases):
    counts={m:sum(c["arms"][m]["F"] for c in cases) for m in MODES}
    by_d={str(d):sum(c["arms"]["ACT"]["F"] for c in cases if c["d"]==d) for d in (2,4)}
    def lesion_pass(c,k):
        l=c["arms"]["ACT"]["lesions"]
        assert l["sham"]==c["arms"]["ACT"]["probes"][3]
        return sum(l["sham"])-sum(l[k])>=4
    act_les=sum(lesion_pass(c,"activity") for c in cases)
    w_les=sum(lesion_pass(c,"weights") for c in cases)
    react=sum(sum(c["arms"]["REACT"]["probes"][3])<=4 for c in cases)
    off=sum(c["arms"]["ACT"]["off"] for c in cases)
    wash=sum(c["arms"]["ACT"]["wash"]==64 for c in cases)
    g=sum(c["arms"]["ACT"]["G"] for c in cases)
    F=counts["ACT"]>=14 and min(by_d.values())>=7
    C=F and counts["FIX"]==0 and counts["PERM"]<14 and react==16 and min(act_les,w_les)>=14 and off==0 and wash==16
    return dict(counts=counts,by_d=by_d,activity_lesion=act_les,weight_lesion=w_les,react_ceiling=react,off=off,wash=wash,G_count=g,F=F,C=C,G=g>=14,decisions=16*5*224)


def main():
    mode=sys.argv[1]; out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic(); print("fixture",fixture(),flush=True)
    old=json.loads(Path(sys.argv[3]).read_bytes()) if mode=="restore" else None
    records=[]; cases=[]
    for i in range(16):
        rec=None if old is None else old["records"][i]
        c=case(i,rec); data=canon(c); h=sha(data)
        if rec is not None: assert rec[0]==i and rec[1]==h,(i,h,rec[1])
        (out/f"case_{i:02}.json").write_bytes(data); cases.append(c)
        r=[i,h]+[pack([x[0] for x in c["arms"][m]["raw"]]) for m in ("ACT","FIX","PERM","REACT")]+[pack([int(x[2]==1) for x in c["arms"]["PERM"]["raw"]])]
        records.append(r); print(i,h,flush=True)
    s=summary(cases); b=canon(s)
    if old is not None: assert old["summary_sha256"]==sha(b) and old["records"]==records
    (out/"summary.json").write_bytes(b)
    (out/"archive.json").write_bytes(canon(dict(format="CR3.1-action-replay-v1",records=records,summary_sha256=sha(b))))
    print(b.decode()); print("internal_seconds",time.monotonic()-start,flush=True)


if __name__=="__main__": main()
