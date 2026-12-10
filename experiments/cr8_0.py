"""CR8.0 grouped validation; per-case exact observed-action archive."""
import base64, hashlib, itertools, json, math, random, sys, time
from pathlib import Path
from neurocore.selective_history_reference import SelectiveHistory, MODES
from neurocore.history_reference import ema
CASES=list(itertools.product((0,1),(0,1),range(2)))
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def weights(m):return dict(m.rows),dict(m.models),m.beta,m.losses
def reject(m,f):
    s=m.snapshot()
    try:f()
    except ValueError:pass
    else:raise AssertionError("expected rejection")
    assert m.snapshot()==s
def fixture():
    m=SelectiveHistory();t=SelectiveHistory("TAB")
    reject(m,lambda:m.write(0));reject(m,m.emit);reject(m,lambda:m.cue(3))
    for order in ((0,1),(1,0)):
        for x in (m,t):
            x.token(2*order[0]+int(order[0]==0));x.advance(4)
            x.token(2*order[1]+int(order[1]==0));x.cue(3)
            assert x.open==(1,3)
        assert weights(m)==weights(t)
        saved=m.snapshot();b=SelectiveHistory();b.restore(saved);assert b.snapshot()==saved
        reject(m,lambda:m.token(0))
        for x in (m,t,b):assert x.emit(0.,1.)==1
        reject(m,m.emit)
        for x in (m,t,b):x.observe(0)
        assert m.snapshot()==b.snapshot() and weights(m)==weights(t)
    m.cue(0);t.cue(0)
    for x in (m,t):x.emit(0.,0.);x.observe(0)
    m.cue(1);reject(m,m.emit);m.observe(None)
    s=m.snapshot();m.feedback(None);assert s==m.snapshot()
    assert m.feedback(1)==t.feedback(1) and m.beta==t.beta
    reject(m,lambda:m.feedback(0))
    m.cue(0);m.emit(0.,1.);m.observe(0);m.feedback(0)
    assert ema((128,128,128),1)==(112,144,112)
    m.token(1);m.token(2);old=weights(m);m.lesion_memory();m.cue(3)
    assert m.open[0]==2;m.observe(None);assert weights(m)==old
    print("CR8.0 fixture PASS",flush=True)
def R(phase):return ((.875,.75),(-.75,-.875),(-.25,.25) if phase<2 else (.25,-.25))
def optimal(y,phase,f):return int(R(phase)[y][1]>R(phase)[y][0])^f
def passive(c,phase,u):return c if c<3 else 2 if c==4 or (c==5 and phase==0) else 0 if c==5 or u<.6 else 2
def tape_for(seed):
    rng=random.Random(seed)
    pre=[(c,rng.random()) for _ in range(32) for c in (0,1,2,4,5,6)]
    phases=[]
    for _ in range(3):
        blocks=[]
        for j in range(640):
            ev=[]
            for _ in range(rng.randrange(1,4)):
                c=3 if rng.random()<.5 else rng.randrange(3)
                ev.append((c,rng.randrange(2),rng.randrange(2),rng.randrange(2),rng.randrange(5),rng.random(),rng.random(),rng.random()))
            blocks.append((ev,rng.random()))
        phases.append(blocks)
    return pre,phases
def open_query(m,b0,b1,order,d,lesion=False):
    bits=(b0,b1)
    for i,f in enumerate((order,1-order)):
        m.token(2*f+bits[f]);m.advance(d//2 if i==0 else d-d//2)
    if lesion:m.lesion_memory()
    m.cue(3)
def norm(q):return [x/sum(q) for x in q]
def probe(m,p,f,phase,g,lesion=False):
    old=weights(m);pr=[];ac=[];hist=[];errs=[]
    for c in (0,1,2,4,5):
        y=passive(c,phase,0);m.cue(c)
        pr.append(int(max(range(3),key=lambda j:m.scores()[j])==p[y]))
        ac.append(int(m.greedy()==optimal(y,phase,f)));m.observe(None)
    for b0,b1,order,d in itertools.product(range(2),range(2),range(2),(0,4)):
        b=(b0,b1)[g]
        open_query(m,b0,b1,order,d,lesion)
        hist.append(int(m.greedy()==(b^f)))
        if order==d==0:
            for a in (0,1):
                prob=.9375 if a^f==b else .0625
                target=[0.]*3;target[p[0]]=prob;target[p[1]]=1-prob
                errs.append(sum((x-y)**2 for x,y in zip(norm(m.scores(a)),target)))
        m.observe(None)
    assert weights(m)==old and not m.queue
    return dict(pred=pr,act=ac,hist=hist,P=sum(errs)/len(errs),gate=m.gate())
def arm(mode,p,g0,f,tape,forced=None):
    m=SelectiveHistory(mode);pre,phases=tape
    raw=[];probes=[];snaps=[];curves=[];err=[];U=[];off=0;ix=0;lesions=None
    for c,u in pre:m.cue(c);m.observe(p[passive(c,0,u)])
    for phase,blocks in enumerate(phases):
        g=g0 if phase==0 else 1-g0
        correct=uncertain=0;reward_sum=0.;counts=[0]*3
        for j,(events,pu) in enumerate(blocks):
            rows=[];r=0.;counts[len(events)-1]+=1
            for s,(c,b0,b1,order,d,u,v,uy) in enumerate(events):
                if c==3:open_query(m,b0,b1,order,d)
                else:m.advance(d);m.cue(c)
                q=[list(m.scores(a)) for a in (0,1)]
                if forced is None:a=m.emit(u,v)
                else:
                    a=m.emit(0.,float(forced[ix]));m.explored=u<.5
                    if u<.5:assert a==int(v>=.5)
                ix+=1
                b=(b0,b1)[g]
                y=c if c<3 else int(uy>=(.9375 if a^f==b else .0625))
                correct+=int(a==(optimal(y,phase,f) if c<3 else b^f))
                r+=(2,1,0)[s]*R(phase)[y][a^f]/3
                key=m.open;chosen=m.chosen;m.observe(p[y])
                updates=[[list(k),list(m.models[k])] for k in sorted(m.models) if c==3 and k[2] in (a,2) and ((k[0]==0 and k[1]==b0) or (k[0]==1 and k[1]==b1) or (k[0]==2 and k[1]==2*b0+b1))]
                rows.append([c,b0,b1,order,d,q,a,p[y],list(key),chosen,list(m.rows[(*key,2)]),list(m.rows[(*key,a)]),updates,list(m.losses)])
            old=m.beta;pred,mask=m.feedback(r);reward_sum+=r
            off+=sum(x!=z and i not in mask for i,(x,z) in enumerate(zip(old,m.beta)))
            obs=[]
            for c in (4,5,6):
                y=passive(c,phase,pu);m.cue(c);a=m.greedy()
                if c==6 and j>=512:uncertain+=int(a==((1 if phase<2 else 0)^f))
                m.observe(p[y]);obs.append([c,p[y],a,list(m.rows[(2,c,2)])])
            raw.append([rows,r,pred,list(m.beta),list(mask),obs])
        U.append(uncertain/128);curves.append([correct,reward_sum,counts])
        truth=[(2,1,0)[s]*R(phase)[p.index(y)][a^f]/3 for s in range(3) for y in range(3) for a in range(2)]
        err.append([math.sqrt(sum((x-y)**2 for x,y in zip(m.beta,truth))/18),max(abs(x) for x in m.beta[12:])])
        if mode=="FULL" and phase==2:
            saved=m.snapshot();b=SelectiveHistory();b.restore(saved);sham=probe(b,p,f,phase,g)
            b.restore(saved);mem=probe(b,p,f,phase,g,True)
            b.restore(saved);b.losses=(0.,1.) if b.gate()==1 else (1.,0.)
            gate=probe(b,p,f,phase,g)
            lesions=dict(sham=sham,memory=mem,gate=gate);assert m.snapshot()==saved
        probes.append(probe(m,p,f,phase,g));snaps.append(m.snapshot())
        old=weights(m)
        for j in range(64):
            if j%7==3:open_query(m,j%2,(j//2)%2,j%2,j%5)
            else:m.advance(j%5);m.cue(j%7)
            m.observe(None)
        assert weights(m)==old
        probes.append(probe(m,p,f,phase,g));snaps.append(m.snapshot())
    F=all(x["pred"]==x["act"]==[1]*5 for x in probes)
    H=all(sum(x["hist"])>=15 for x in probes)
    G=all(x["gate"]==(g0 if i<2 else 1-g0) for i,x in enumerate(probes))
    A=all(x<=.12 and y<=.15 for x,y in err)
    P=all(probes[i]["P"]<=.12 for i in (0,2,4))
    return dict(F=F,H=H,G=G,A=A,P=P,U=min(U)>=.75,U_values=U,raw=raw,probes=probes,snapshots=snaps,errors=err,curves=curves,off=off,lesions=lesions)
def pack(xs):
    n=len(xs);return [n,base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(min(8,n-i))) for i in range(0,n,8))).decode()]
def unpack(rec):
    n,s=rec;b=base64.b64decode(s,validate=True);assert len(b)==(n+7)//8
    return [(b[i//8]>>(i%8))&1 for i in range(n)]
def case(i,archive=None):
    g,f,rep=CASES[i];p=(0,1,2) if rep==0 else (2,0,1)
    seed=2026121008000+i;tape=tape_for(seed);th=sha(canon(tape))
    uv=[(ev[5],ev[6]) for blocks in tape[1] for events,_ in blocks for ev in events]
    if archive is not None:assert archive["i"]==i and archive["tape_sha256"]==th
    arms={};packed={}
    for mode in MODES:
        forced=None
        if archive is not None:
            bits=iter(unpack(archive["actions"]["FULL" if mode=="TAB" else mode]))
            forced=[int(v>=.5) if u<.5 else next(bits) for u,v in uv];assert next(bits,None) is None
        a=arm(mode,p,g,f,tape,forced);arms[mode]=a
        xs=[ev[6] for row in a["raw"] for ev in row[0]]
        assert len(xs)==len(uv) and all(x==int(v>=.5) for x,(u,v) in zip(xs,uv) if u<.5)
        if mode!="TAB":packed[mode]=pack([x for x,(u,v) in zip(xs,uv) if u>=.5])
    for k in ("raw","probes","F","H","G","A","P","U","U_values","errors","curves","off"):assert arms["FULL"][k]==arms["TAB"][k],k
    data=canon(dict(i=i,g=g,f=f,rep=rep,p=p,seed=seed,tape_sha256=th,arms=arms))
    summary={m:{k:a[k] for k in ("F","H","G","A","P","U","U_values","probes","errors","curves","off","lesions")} for m,a in arms.items()}
    rec=dict(format="CR8.0-observed-exploit-actions-v1",i=i,tape_sha256=th,raw_sha256=sha(data),raw_bytes=len(data),actions=packed,summary=summary,decisions=len(uv)*len(MODES),feedbacks=1920*len(MODES))
    if archive is not None:
        if "summary" in archive:assert canon(archive)==canon(rec)
        else:assert archive["archive_sha256"]==sha(canon(rec)) and archive["raw_sha256"]==rec["raw_sha256"]
    return data,rec
def main():
    start=time.monotonic();mode=sys.argv[1];i=int(sys.argv[2]);out=Path(sys.argv[3]);out.mkdir(parents=True,exist_ok=False)
    fixture()
    old=json.loads(Path(sys.argv[4]).read_bytes()) if mode=="restore" else None
    data,rec=case(i,old);(out/"raw.json").write_bytes(data);(out/"archive.json").write_bytes(canon(rec))
    compact={k:rec[k] for k in ("format","i","tape_sha256","raw_sha256","raw_bytes","actions","decisions","feedbacks")}
    compact["archive_sha256"]=sha(canon(rec));(out/"compact.json").write_bytes(canon(compact))
    print(json.dumps(dict(i=i,raw_sha256=rec["raw_sha256"],archive_sha256=sha(canon(rec)),decisions=rec["decisions"],feedbacks=rec["feedbacks"],gates={m:{k:a[k] for k in ("F","H","G","A","P","U")} for m,a in rec["summary"].items()},lesion={k:sum(v["hist"]) for k,v in rec["summary"]["FULL"]["lesions"].items()}),sort_keys=True),flush=True)
    print("internal_seconds",time.monotonic()-start,flush=True)
if __name__=="__main__":main()
