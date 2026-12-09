"""CR4.3 continuous adaptation, five arms, exact action-replay archive."""
import base64, hashlib, itertools, json, random, sys, time
from pathlib import Path
from neurocore.adaptive_reference_v4 import AdaptiveReference, ema_weight
from neurocore.predictive_reference_v3 import PredictiveReference
from experiments.cr4_2 import Table, weights, fixture as fixture_v3

MODES=("EMA","V3","FREEZEP","FREEZEV","TAB")
CASES=list(itertools.product(itertools.permutations(range(3)),(0,1)))
def canon(x): return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x): return hashlib.sha256(x).hexdigest()

class RecencyTable(Table):
    def observe(self,y=None):
        assert self.c is not None
        if y is not None:
            self.pw=tuple(ema_weight(w,255 if i%3==y else 0) if i//3==self.c else w for i,w in enumerate(self.pw))
        self.c=None
    def scores(self): return self.pw[3*self.c:3*self.c+3]

def scores(m):
    if isinstance(m,RecencyTable):return m.scores()
    return tuple(m.p.state.neurons[f"P{i}"].output for i in range(3))

def env(p,a,phase):
    modal=list(p)*2
    if phase>=1:modal[3]=p[1]
    targets={p[0]:a,p[1]:1-a,p[2]:a if phase<2 else 1-a}
    return modal,targets

def tape_for(seed,p,a):
    rng=random.Random(seed); tape=[]
    for phase in range(3):
        modal,targets=env(p,a,phase)
        noise={c:{8*b+rng.randrange(8) for b in range(6)} for c in (3,4)}
        rows=[]
        for r in range(48):
            for c in rng.sample(range(6),6):
                y=({3:p[2],4:p[0]}[c] if c in noise and r in noise[c] else modal[c])
                uv=(rng.random(),rng.random()) if c<3 else None
                rows.append((r,c,y,uv))
        tape.append(rows)
    return tape

def probe(m,p,a,phase):
    modal,targets=env(p,a,phase); before=weights(m)
    pred=[0]*6; act=[0]*6
    for _ in range(4):
        for c in range(6):
            z=m.cue(c); pred[c]+=int(z==modal[c]); act[c]+=int(m.greedy()==targets[modal[c]]); m.observe(None)
    assert weights(m)==before
    return dict(pred=pred,act=act)

def lesion(m,p,a,phase,old):
    saved=m.snapshot(); b=AdaptiveReference(); b.restore(saved)
    sham=probe(b,p,a,phase)
    b.restore(saved)
    if phase==1:
        w=list(b.p.weights); w[9:12]=old[0][9:12]
        b.p.weights=tuple(w); b.p.brain=b.p.build(w)
    else:
        w=list(b.r.weights); k=2*p[2]; w[k:k+2]=old[1][k:k+2]
        b.r.weights=tuple(w); b.r._brain=b.r._rebuild(w)
    result=probe(b,p,a,phase)
    assert m.snapshot()==saved
    return dict(sham=sham,lesion=result)

def fixture():
    fixture_v3()
    m=AdaptiveReference(); t=RecencyTable()
    for c,y in ((4,2),(1,1),(4,None),(0,2),(4,2)):
        assert m.cue(c)==t.cue(c) and scores(m)==scores(t)
        assert m.emit(0.,0.)==t.emit(0.,0.)
        b=AdaptiveReference(); b.restore(m.snapshot()); assert b.snapshot()==m.snapshot()
        old=weights(m)
        for x in (m,t,b):x.observe(y)
        assert all(x==v for i,(x,v) in enumerate(zip(old[0],weights(m)[0])) if i//3!=c or y is None)
        assert m.feedback(1)==t.feedback(1)==b.feedback(1)
        assert m.snapshot()==b.snapshot() and weights(m)==weights(t)
    m.p.fixed=True; old=weights(m)
    m.cue(4);m.observe(0);assert weights(m)==old
    m.cue(0);m.emit(0.,0.);m.observe(None);m.feedback(0);assert weights(m)==old
    assert weights(AdaptiveReference())==((128,)*18,(128,)*6)
    print("CR4.3 fixture PASS",flush=True)

def arm(mode,p,a,tape,forced=None):
    m=RecencyTable() if mode=="TAB" else PredictiveReference() if mode=="V3" else AdaptiveReference()
    raw=[]; probes=[]; snaps=[]; lesions=[]; curves=[]; errs=[]; off=0;k=0; old=None
    for phase,rows in enumerate(tape):
        modal,targets=env(p,a,phase); pc=ac=0
        if mode=="FREEZEP" and phase==1:m.p.fixed=True
        for r,c,y,uv in rows:
            z=m.cue(c); q=scores(m); pc+=int(z==modal[c])
            if r>=32 and c in (3,4):
                alt=p[2] if c==3 else p[0]
                probs=[.875*int(j==modal[c])+.125*int(j==alt) for j in range(3)]
                errs.append(sum(((x/sum(q) if sum(q) else 1/3)-v)**2 for x,v in zip(q,probs)))
            action=reward=mask=None
            if uv is not None:
                action=m.emit(*(uv if forced is None else (0.,float(forced[k]))));k+=1
                reward=1 if action==targets[y] else -1;ac+=int(reward==1)
            before=weights(m);m.observe(y)
            if action is not None:
                wb,wa,mask=m.feedback(0 if mode=="FREEZEV" and phase==2 else reward)
                off+=sum(x!=v and not e for x,v,e in zip(wb,wa,mask))
            after=weights(m)
            assert all(x==v for i,(x,v) in enumerate(zip(before[0],after[0])) if i//3!=c)
            if action is None:assert before[1]==after[1]
            raw.append([c,z,list(q),action,y,reward,list(after[0]),list(after[1]),None if mask is None else list(mask)])
        curves.append([pc,ac])
        if mode=="EMA" and phase>=1:lesions.append(lesion(m,p,a,phase,old))
        probes.append(probe(m,p,a,phase));snaps.append(m.snapshot());old=weights(m)
    before=weights(m)
    for _ in range(16):
        for c in range(6):m.cue(c);m.observe(None)
    assert weights(m)==before
    probes.append(probe(m,p,a,2));snaps.append(m.snapshot())
    F=all(x["pred"]==x["act"]==[4]*6 for x in probes)
    assert k==432 and len(errs)==96
    return dict(F=F,U=sum(errs)/len(errs),off=off,raw=raw,probes=probes,snapshots=snaps,lesions=lesions,curves=curves)

def pack(xs):
    assert len(xs)==432
    return base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(8)) for i in range(0,432,8))).decode()
def unpack(s):
    b=base64.b64decode(s,validate=True);assert len(b)==54
    return [(x>>j)&1 for x in b for j in range(8)]

def case(i,record=None):
    p,a=CASES[i];seed=2026120904300+i;tape=tape_for(seed,p,a)
    th=sha(canon(tape));arms={}
    if record is not None:assert record[2]==th
    for j,mode in enumerate(MODES):
        arms[mode]=arm(mode,p,a,tape,None if record is None else unpack(record[3+(0 if mode=="TAB" else j)]))
    for k in ("raw","probes","F","U","off","curves"):assert arms["EMA"][k]==arms["TAB"][k],k
    return dict(i=i,p=p,a=a,seed=seed,tape_sha256=th,arms=arms)

def summarize(cases):
    counts={m:sum(c["arms"][m]["F"] for c in cases) for m in MODES}
    def les(c,j):
        a=c["arms"]["EMA"];l=a["lesions"][j]
        assert l["sham"]==a["probes"][j+1]
        expected=dict(pred=[4,4,4,0,4,4],act=[4,4,4,0,4,4]) if j==0 else dict(pred=[4]*6,act=[4,4,0,4,4,0])
        return l["lesion"]==expected and l["sham"]["pred"]==l["sham"]["act"]==[4]*6
    lp=sum(les(c,0) for c in cases);lv=sum(les(c,1) for c in cases)
    fp=sum(not c["arms"]["FREEZEP"]["F"] and c["arms"]["FREEZEP"]["probes"][1]["act"][3]==0 for c in cases)
    fv=sum(not c["arms"]["FREEZEV"]["F"] and all(c["arms"]["FREEZEV"]["probes"][2]["act"][j]==0 for j in (2,5)) for c in cases)
    us=[c["arms"]["EMA"]["U"] for c in cases];vs=[c["arms"]["V3"]["U"] for c in cases]
    mu=sum(us)/len(us);mv=sum(vs)/len(vs);up=sum(u<=.04 for u in us);gain=sum(v>u for u,v in zip(us,vs))
    off=sum(c["arms"]["EMA"]["off"] for c in cases)
    F=counts["EMA"]>=11;C=F and min(lp,lv,fp,fv)>=11 and off==0
    U=up>=11 and mv-mu>=.005 and gain>=9 and counts["EMA"]>=counts["V3"]
    return dict(F=F,C=C,U=U,counts=counts,lesion_p=lp,lesion_v=lv,freeze_p=fp,freeze_v=fv,off=off,mean_ema=mu,mean_v3=mv,U_pass_cases=up,U_improved_cases=gain,U_per_case=list(zip(us,vs)),decisions=len(cases)*5*432,events=len(cases)*5*864)

def main():
    start=time.monotonic();mode=sys.argv[1];out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False);fixture()
    old=json.loads(Path(sys.argv[3]).read_bytes()) if mode=="restore" else None
    cases=[];records=[]
    for i in range(12):
        rec=None if old is None else old["records"][i]
        c=case(i,rec);data=canon(c);h=sha(data)
        if rec is not None:assert rec[0]==i and rec[1]==h,(i,h,rec[1])
        (out/f"case_{i:02}.json").write_bytes(data);cases.append(c)
        records.append([i,h,c["tape_sha256"]]+[pack([r[3] for r in c["arms"][m]["raw"] if r[3] is not None]) for m in MODES[:-1]])
        print(i,h,flush=True)
    s=canon(summarize(cases));archive=canon(dict(format="CR4.3-action-replay-v1",records=records,summary_sha256=sha(s)))
    if old is not None:assert canon(old)==archive
    (out/"summary.json").write_bytes(s);(out/"archive.json").write_bytes(archive)
    print(s.decode(),flush=True);print("internal_seconds",time.monotonic()-start,flush=True)
if __name__=="__main__":main()
