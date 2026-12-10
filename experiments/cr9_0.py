"""CR9.0 prospective grouped experiment and exact action archive."""
import base64, hashlib, itertools, json, math, random, sys, time
from pathlib import Path
from neurocore.synaptic_history import SynapticHistory, MODES, plastic
CASES=list(itertools.product(range(3),range(2)))
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def params(m):return dict(rows=[[list(k),list(v)] for k,v in sorted(m.rows.items())],models=[[list(k),list(v)] for k,v in sorted(m.models.items())],beta=m.beta,weights=m.weights)
def reject(m,f):
    s=m.snapshot()
    try:f()
    except ValueError:pass
    else:raise AssertionError('expected rejection')
    assert m.snapshot()==s

def prefix(m,bits,order,delay,lesion=False):
    for j,seq in enumerate((order,order[::-1])):
        for f in seq:m.token(2*f+(bits[f] if j else 1-bits[f]));m.advance(delay)
    if lesion:m.lesion_activity()
    m.cue(3)

def fixture():
    m=SynapticHistory();t=SynapticHistory('TAB')
    reject(m,lambda:m.write(0));reject(m,lambda:m.cue(3));reject(m,m.emit)
    for x in (m,t):
        x._set_weights((70,200,120));prefix(x,(0,1,0),(2,0,1),2)
        assert x.bits()==(0,1,0) and x.read()==(1,1)
    reject(m,lambda:m.token(0));s=m.snapshot();b=SynapticHistory();b.restore(s);assert b.snapshot()==s
    for x in (m,t,b):assert x.emit(0.,1.)==1
    reject(m,m.emit);s=m.snapshot();b.restore(s);assert b.snapshot()==s
    for x in (m,t,b):x.observe(0);assert x.bits()==(None,)*3
    assert m.snapshot()==b.snapshot() and params(m)==params(t)
    old=m.snapshot();m.feedback(None);assert m.snapshot()==old
    assert m.feedback(0)==t.feedback(0);reject(m,lambda:m.feedback(1))
    for j in range(3):m.cue(j);m.emit(0.,0.);m.observe(j)
    m.cue(4);reject(m,m.emit);m.observe(None);m.feedback(0)
    m._set_weights((220,120,60));s=m.snapshot();b.restore(s);b.swap_gate();prefix(b,(0,1,1),(0,1,2),0);assert b.read()==(2,1);b.observe(None)
    b.restore(s);prefix(b,(0,1,1),(0,1,2),0,True);assert b.read()==(-1,None);b.observe(None)
    assert m.snapshot()==s and plastic(128,255)==135 and plastic(128,0)==120
    print('CR9.0 fixture PASS',flush=True)

def R(phase):return ((.875,.75),(-.75,-.875),(-.25,.25) if phase<2 else (.25,-.25))
def optimal(y,phase,f):return int(R(phase)[y][1]>R(phase)[y][0])^f
def passive(c,phase,u):return c if c<3 else 2 if c==4 or (c==5 and phase==0) else 0 if c==5 or u<.6 else 2

def tape_for(seed):
    rng=random.Random(seed)
    pre=[(c,rng.random()) for _ in range(32) for c in (0,1,2,4,5,6)]
    phases=[]
    for phase in range(3):
        blocks=[]
        for _ in range(512):
            events=[]
            for _ in range(rng.randrange(1,4)):
                c=3 if rng.random()<.5 else rng.randrange(3)
                bits=[[rng.randrange(2) for _ in range(3)] for j in range(2)]
                tokens=[(2*f+bits[j][f],rng.randrange(3)) for j in range(2) for f in rng.sample(range(3),3)]
                events.append((c,bits[1],tokens,rng.random(),rng.random(),rng.random()))
            blocks.append((events,rng.random()))
        phases.append(blocks)
    return pre,phases

def open_event(m,c,tokens):
    if c==3:
        for t,d in tokens:m.token(t);m.advance(d)
    m.cue(c)

def probe(m,p,f,phase,g,lesion=False):
    old=params(m);pr=[];ac=[];hist=[];gates=[];errs=[]
    for c in (0,1,2,4,5):
        y=passive(c,phase,0);m.cue(c)
        pr.append(int(max(range(3),key=lambda j:m.scores()[j])==p[y]));ac.append(int(m.greedy()==optimal(y,phase,f)));m.observe(None)
    for bits in itertools.product(range(2),repeat=3):
        for order,d in (((0,1,2),0),((2,1,0),2)):
            prefix(m,bits,order,d,lesion);b=bits[g]
            gates.append(m.read()[0]);hist.append(int(m.greedy()==(b^f)))
            if d==0:
                for a in (0,1):
                    prob=.9375 if a^f==b else .0625;target=[0.]*3;target[p[0]]=prob;target[p[1]]=1-prob
                    q=m.scores(a);errs.append(sum((x/sum(q)-y)**2 for x,y in zip(q,target)))
            m.observe(None)
    assert params(m)==old and not m.queue
    return dict(pred=pr,act=ac,hist=hist,P=sum(errs)/len(errs),gates=gates)

def arm(mode,p,g0,f,tape,forced=None):
    m=SynapticHistory(mode);pre,phases=tape;raw=[];probes=[];snaps=[];checkpoints=[];curves=[];err=[];U=[];off=0;ix=0;lesions=None
    for c,u in pre:m.cue(c);m.observe(p[passive(c,0,u)])
    for phase,blocks in enumerate(phases):
        g=(g0+phase)%3;correct=uncertain=0;total=0.;counts=[0]*3
        for j,(events,pu) in enumerate(blocks):
            records=[];r=0.;counts[len(events)-1]+=1
            for s,(c,bits,tokens,u,v,uy) in enumerate(events):
                open_event(m,c,tokens);q=[list(m.scores(a)) for a in (0,1)];read=m.read();before=m.weights
                if forced is None:a=m.emit(u,v)
                else:
                    a=m.emit(0.,float(forced[ix]));m.explored=u<.5
                    if u<.5:assert a==int(v>=.5)
                ix+=1;y=c if c<3 else int(uy>=(.9375 if a^f==bits[g] else .0625))
                correct+=int(a==(optimal(y,phase,f) if c<3 else bits[g]^f));r+=(2,1,0)[s]*R(phase)[y][a^f]/3
                m.observe(p[y]);updates=[[list(k),list(m.models[k])] for k in sorted(m.models) if c==3 and k[2] in (a,2) and ((k[0]<3 and k[1]==bits[k[0]]) or (k[0]==3 and k[1]==4*bits[0]+2*bits[1]+bits[2]))]
                records.append([c,a,p[y],q,read,before,m.weights,list(m.rows[2,c,2]),list(m.rows[2,c,a]),updates])
            old=m.beta;pred,mask=m.feedback(r);total+=r;off+=sum(x!=y and i not in mask for i,(x,y) in enumerate(zip(old,m.beta)))
            obs=[]
            for c in (4,5,6):
                y=passive(c,phase,pu);m.cue(c);a=m.greedy()
                if c==6 and j>=384:uncertain+=int(a==((1 if phase<2 else 0)^f))
                m.observe(p[y]);obs.append([c,p[y],a,list(m.rows[2,c,2])])
            raw.append([records,r,pred,list(m.beta),list(mask),obs])
        U.append(uncertain/128);curves.append([correct,total,counts])
        truth=[(2,1,0)[s]*R(phase)[p.index(y)][a^f]/3 for s in range(3) for y in range(3) for a in range(2)]
        err.append([math.sqrt(sum((x-y)**2 for x,y in zip(m.beta,truth))/18),max(abs(x) for x in m.beta[12:])])
        if mode=='FULL' and phase==2:
            saved=m.snapshot();b=SynapticHistory();b.restore(saved);b.advance(2);sham=probe(b,p,f,phase,g)
            b.restore(saved);b.advance(2);mem=probe(b,p,f,phase,g,True)
            b.restore(saved);b.swap_gate();gate=probe(b,p,f,phase,g)
            lesions=dict(sham=sham,memory=mem,gate=gate);assert m.snapshot()==saved
        probes.append(probe(m,p,f,phase,g));snaps.append(m.snapshot());checkpoints.append(params(m));old=params(m)
        for j in range(64):
            if j%7==3:prefix(m,(j%2,(j//2)%2,(j//4)%2),(0,1,2),j%3)
            else:m.advance(j%3);m.cue(j%7)
            m.observe(None)
        assert params(m)==old
        probes.append(probe(m,p,f,phase,g));snaps.append(m.snapshot());checkpoints.append(params(m))
    F=all(x['pred']==x['act']==[1]*5 for x in probes);H=all(sum(x['hist'])>=15 for x in probes)
    G=all(x['gates']==[(g0+i//2)%3]*16 for i,x in enumerate(probes));P=all(probes[i]['P']<=.12 for i in (0,2,4));A=all(x<=.12 and y<=.15 for x,y in err)
    return dict(F=F,H=H,G=G,P=P,A=A,U=min(U)>=.75,U_values=U,raw=raw,probes=probes,snapshots=snaps,checkpoints=checkpoints,curves=curves,errors=err,off=off,lesions=lesions)

def pack(xs):
    n=len(xs);return [n,base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(min(8,n-i))) for i in range(0,n,8))).decode()]
def unpack(rec):
    n,s=rec;b=base64.b64decode(s,validate=True);assert len(b)==(n+7)//8
    return [(b[i//8]>>(i%8))&1 for i in range(n)]

def case(i,archive=None):
    g,f=CASES[i];p=(0,1,2) if f==0 else (2,0,1);seed=2026121009000+i;tape=tape_for(seed);th=sha(canon(tape))
    uv=[(ev[3],ev[4]) for blocks in tape[1] for events,_ in blocks for ev in events];arms={};packed={}
    if archive is not None:assert archive['i']==i and archive['tape_sha256']==th
    for mode in MODES:
        forced=None
        if archive is not None:
            bits=iter(unpack(archive['actions']['FULL' if mode=='TAB' else mode]));forced=[int(v>=.5) if u<.5 else next(bits) for u,v in uv];assert next(bits,None) is None
        a=arm(mode,p,g,f,tape,forced);arms[mode]=a;xs=[ev[1] for row in a['raw'] for ev in row[0]]
        assert len(xs)==len(uv) and all(x==int(v>=.5) for x,(u,v) in zip(xs,uv) if u<.5)
        if mode!='TAB':packed[mode]=pack([x for x,(u,v) in zip(xs,uv) if u>=.5])
        print('arm',i,mode,{k:a[k] for k in 'FHGPAU'},flush=True)
    for k in ('raw','probes','F','H','G','A','P','U','U_values','errors','curves','off','checkpoints'):assert arms['FULL'][k]==arms['TAB'][k],k
    data=canon(dict(i=i,g=g,f=f,p=p,seed=seed,tape=tape,tape_sha256=th,arms=arms));summary={m:{k:a[k] for k in ('F','H','G','A','P','U','U_values','probes','errors','curves','off','lesions')} for m,a in arms.items()}
    rec=dict(format='CR9.0-observed-exploit-actions-v1',i=i,tape_sha256=th,raw_sha256=sha(data),raw_bytes=len(data),actions=packed,decisions=len(uv)*len(MODES),feedbacks=1536*len(MODES),summary=summary)
    compact={k:rec[k] for k in ('format','i','tape_sha256','raw_sha256','raw_bytes','actions','decisions','feedbacks')};compact['archive_sha256']=sha(canon(rec))
    if archive is not None:assert compact==archive
    return data,rec,compact

def main():
    start=time.monotonic();mode=sys.argv[1];i=int(sys.argv[2]);out=Path(sys.argv[3]);out.mkdir(parents=True,exist_ok=False);fixture()
    old=json.loads(Path(sys.argv[4]).read_bytes()) if mode=='restore' else None
    data,rec,compact=case(i,old)
    for name,value in [('raw',data),('archive',canon(rec)),('compact',canon(compact))]:(out/(name+'.json')).write_bytes(value)
    print(json.dumps(dict(i=i,raw_sha256=rec['raw_sha256'],archive_sha256=compact['archive_sha256'],decisions=rec['decisions'],feedbacks=rec['feedbacks'],lesion={k:sum(v['hist']) for k,v in rec['summary']['FULL']['lesions'].items()}),sort_keys=True),flush=True)
    print('internal_seconds',time.monotonic()-start,flush=True)
if __name__=='__main__':main()
