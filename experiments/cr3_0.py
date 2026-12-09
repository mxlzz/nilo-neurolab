"""Grouped CR3.0 development campaign; contract protocols/CR2.1_CR3.0.md."""
import hashlib
import itertools
import json
import random
import sys
import time
from pathlib import Path
from neurocore.brain_reference import BrainReference, NeuronSpec, SynapseSpec
from neurocore.plastic_reference import PlasticReference

N = [NeuronSpec(x, kind="input" if x.startswith("X") else "compute", decay=255)
     for x in ("X0", "X1", "D0", "D1", "R", "S")]
S = [SynapseSpec(f"X{i}", f"D{j}", 128) for i in range(2) for j in range(2)] + [
    SynapseSpec("X0", "R", 255), SynapseSpec("R", "S", 255), SynapseSpec("S", "R", 255)]
D = ("D0", "D1")
PHASES = (64, 64, 96)


def make(mode):
    return PlasticReference(N, S, D, range(4), mode=mode)


def pulse(m, c):
    m.tick({f"X{c}": 255})
    m.tick()


def expect_error(f):
    try:
        f()
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def fixture():
    f, v0 = make("FIX"), BrainReference(N, S, D, tie_policy="first")
    for inp in ({"X0": 255}, {}, {"X1": 255}, {}, {}):
        assert f.tick(inp) == v0.tick(inp)
        assert f.decide() == v0.decide()
    assert f.weights == (128,) * 4
    a, co = make("ACT"), make("COACT")
    for m in (a, co):
        expect_error(lambda: m.feedback(1))
        pulse(m, 0)
        assert dict(m.decide().scores) == {"D0": 128, "D1": 128}
        assert m.emit() == "D0"
        expect_error(m.emit)
        before = m.snapshot()
        m.feedback(None)
        m.inspect()["neurons"]["D0"]["output"] = 0
        assert before == m.snapshot()
        pulse(m, 1)
        clone = make(m.mode)
        clone.restore(m.snapshot())
        pulse(m, 1)
        pulse(clone, 1)
        assert clone.snapshot() == m.snapshot()
        assert clone.feedback(1) == m.feedback(1)
        assert clone.snapshot() == m.snapshot()
        assert m.pending is None and not any(m.e)
    assert a.weights == (144, 128, 128, 128)
    assert co.weights == (144,) * 4
    pulse(a, 0)
    a.emit()
    assert a.feedback(0)[0] == a.weights and a.pending is None
    b = make("ACT")
    for _ in range(20):
        pulse(a, 0)
        a.emit()
        a.feedback(1)
    assert a.weights[0] == 255 and b.weights == (128,) * 4
    for _ in range(20):
        pulse(a, 0)
        a.emit(0, 0)
        a.feedback(-1)
    assert a.weights[0] == 0
    saved = a.snapshot()
    expect_error(lambda: a.restore(co.snapshot()))
    assert a.snapshot() == saved
    for i in range(16):
        pulse(b, i % 2)
        b.greedy()
        b.feedback(None)
    assert b.weights == (128,) * 4
    return "PASS"


class Table:
    """Four integer values; identical visible cue and exploration budget."""
    def __init__(self):
        self.weights = (128,) * 4
        self.cue = 0
        self.pending = None
        self.t = 0

    def tick(self, stimuli=None):
        if stimuli:
            self.cue = int("X1" in stimuli)
        self.t += 1
        return {"tick": self.t}

    def greedy(self):
        return D[int(self.weights[2*self.cue+1] > self.weights[2*self.cue])]

    def emit(self, u, v):
        assert self.pending is None
        a = D[int(v >= .5)] if u < .25 else self.greedy()
        self.pending = 2*self.cue + D.index(a)
        return a

    def feedback(self, reward):
        before = self.weights
        mask = tuple(int(i == self.pending) for i in range(4))
        self.weights = tuple(max(0, min(255, w + 16*reward*e)) for w,e in zip(before,mask))
        self.pending = None
        return before, self.weights, mask

    def snapshot(self):
        return json.dumps(dict(weights=self.weights, cue=self.cue, t=self.t, pending=self.pending), sort_keys=True)


def probe(m, targets):
    w = m.weights
    result = []
    for c in (0, 1):
        result.append(sum((pulse(m, c), int(m.greedy() == D[targets[c]]))[1] for _ in range(8)))
    assert m.weights == w and m.pending is None
    return result


def run_arm(mode, a, b, delay, tape, perm=None):
    m = Table() if mode == "TAB" else make(mode)
    raw, checkpoints, curves = [], [], []
    pr = [probe(m, (a,b))]
    checkpoints.append(m.snapshot())
    off = total = wash_active = 0
    k = 0
    for phase, (cue, target, n) in enumerate(zip((0,1,0), (a,b,1-a), PHASES)):
        correct = []
        for _ in range(n):
            pulse(m, cue)
            action = D.index(m.emit(*tape[k]))
            reward = 1 if action == target else -1
            delivered = reward if perm is None else perm[k]
            for _ in range(delay//2):
                pulse(m, 1-cue)
            before, after, mask = m.feedback(delivered)
            changes = [i for i,(x,y) in enumerate(zip(before,after)) if x != y]
            off += sum(i//2 != cue for i in changes)
            total += len(changes)
            raw.append([action,reward,delivered,*after,sum(e<<i for i,e in enumerate(mask))])
            correct.append(int(reward==1))
            k += 1
        curves.append([sum(correct[j:j+n//4]) for j in range(0,n,n//4)])
        pr.append(probe(m, (a if phase<2 else 1-a,b)))
        checkpoints.append(m.snapshot())
        if phase == 0:
            before = m.weights
            for i in range(64):
                pulse(m, i%2)
                if mode != "TAB":
                    wash_active += int(any(m.inspect()["neurons"][x]["output"] for x in ("R","S")))
            assert m.weights == before and m.pending is None
            pr.append(probe(m,(a,b)))
            checkpoints.append(m.snapshot())
    # initial, A, wash, B, REV
    functional = all(x>=7 for x in (pr[1][0],pr[2][0],*pr[3],*pr[4]))
    lesion = None
    if mode == "ACT":
        saved = m.snapshot()
        sham = make(mode)
        sham.restore(saved)
        assert sham.snapshot() == saved
        sham_pr = probe(sham,(1-a,b))
        assert sham_pr == pr[-1]
        clone = make(mode)
        clone.restore(saved)
        clone.weights = (128,) * 4
        clone._brain = clone._rebuild(clone.weights)
        les_pr = probe(clone,(1-a,b))
        assert m.snapshot() == saved
        lesion = (sum(sham_pr)-sum(les_pr))/16
    return dict(F=functional, probes=pr, curves=curves, off=off, updates=total,
                wash_active=wash_active, lesion=lesion, raw=raw, snapshots=checkpoints)


def run_case(idx,a,b,delay,rep):
    seed=2026120903100+idx
    rng=random.Random(seed)
    tape=[(rng.random(),rng.random()) for _ in range(sum(PHASES))]
    arms={"ACT":run_arm("ACT",a,b,delay,tape)}
    rewards=[row[1] for row in arms["ACT"]["raw"]]
    perm=[]
    prng=random.Random(seed+1000000)
    k=0
    for n in PHASES:
        part=rewards[k:k+n]
        prng.shuffle(part)
        perm.extend(part)
        k+=n
    for mode in ("COACT","FIX","PERM","TAB"):
        arms[mode]=run_arm(mode,a,b,delay,tape,perm if mode=="PERM" else None)
    assert arms["ACT"]["raw"] == arms["TAB"]["raw"]
    assert arms["ACT"]["probes"] == arms["TAB"]["probes"]
    assert arms["ACT"]["F"] == arms["TAB"]["F"]
    return dict(idx=idx,seed=seed,a=a,b=b,delay=delay,rep=rep,arms=arms)


def summarize(cases):
    modes=("ACT","COACT","FIX","PERM","TAB")
    counts={m:sum(c["arms"][m]["F"] for c in cases) for m in modes}
    delayed=[c for c in cases if c["delay"]==4]
    by_delay={str(d):sum(c["arms"]["ACT"]["F"] for c in cases if c["delay"]==d) for d in (0,4)}
    co_op=sum(c["arms"]["COACT"]["off"]>0 for c in delayed)
    act_off=sum(c["arms"]["ACT"]["off"] for c in delayed)
    def frac(c,m):
        r=c["arms"][m]
        return r["off"]/max(1,r["updates"])
    gap=sum(frac(c,"COACT")-frac(c,"ACT") for c in delayed)/len(delayed)
    les=sum(c["arms"]["ACT"]["lesion"]>=.25 for c in cases)
    wash=sum(c["arms"]["ACT"]["wash_active"]>0 for c in cases)
    F=counts["ACT"]>=14 and min(by_delay.values())>=7
    C=F and les>=12 and wash==16 and act_off==0 and co_op>=6 and gap>=.1 and counts["PERM"]<14 and counts["FIX"]==0
    slim=[{**{k:v for k,v in c.items() if k!="arms"}, "arms":{m:{k:v for k,v in r.items() if k not in ("raw","snapshots")} for m,r in c["arms"].items()}} for c in cases]
    return dict(cases=len(cases), decisions=len(cases)*len(modes)*sum(PHASES),counts=counts,act_by_delay=by_delay,co_op=co_op,act_off=act_off,off_gap=gap,lesion_pass=les,wash_pass=wash,F=F,C=C,parity=True,per_case=slim)


def main():
    start=time.monotonic()
    out=Path(sys.argv[1]); out.mkdir(parents=True,exist_ok=False)
    print("fixture",fixture(),flush=True)
    cases=[]
    for i,(a,b,d,r) in enumerate(itertools.product((0,1),(0,1),(0,4),(0,1))):
        case=run_case(i,a,b,d,r)
        data=json.dumps(case,separators=(",",":"),sort_keys=True).encode()
        (out/f"case_{i:02}.json").write_bytes(data)
        cases.append(case)
        print(i,hashlib.sha256(data).hexdigest(),flush=True)
    summary=summarize(cases)
    summary["internal_seconds"]=time.monotonic()-start
    (out/"summary.json").write_text(json.dumps(summary,sort_keys=True,separators=(",",":")))
    print(json.dumps({k:v for k,v in summary.items() if k!="per_case"},sort_keys=True))


if __name__=="__main__":
    main()
