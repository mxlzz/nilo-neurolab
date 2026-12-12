"""NC2.2 grouped development campaign, no confirmation seeds."""
import hashlib,itertools,json,random,sys,time
from pathlib import Path
import numpy as np
from neurocore.persistent_profile import PersistentProfile,MODES,dump,sha

SEED=20261211022000
LENS=(16,32,64)
def clone(m):
    n=PersistentProfile(m.mode,0);n.restore(m.snapshot());return n

def fixture():
    m=PersistentProfile('FULL',3);m.observe((0,1),1);assert m.h()==1
    m.set_learning(False);p=m.parameters();tr=list(m.traces);t=m.physical_ticks
    for i in range(64):m.observe((1,i%2),m.tick+1)
    assert m.h()==1 and m.parameters()==p and m.traces==tr and m.physical_ticks==t+128
    m.observe((0,0));assert m.h()==-1
    m.query(0);m.decide();assert m.pending is None and m.parameters()==p
    m.set_learning(True);m.query(1);m.decide();m.consequence(1);m.observe((0,1))
    s=m.snapshot();n=clone(m);assert n.snapshot()==s;m.feedback(None);assert m.snapshot()==s
    try:m.query(0)
    except ValueError:pass
    else:raise AssertionError('second pending')
    assert m.snapshot()==s
    for a in (m,n):a.observe((1,0));a.feedback(0)
    assert m.snapshot()==n.snapshot() and m.pending is None and m.seen==1
    s=m.snapshot();n=clone(m);assert n.snapshot()==s
    try:n.restore(s[:-1]+'!')
    except (ValueError,KeyError,TypeError):pass
    else:raise AssertionError('corrupt snapshot')
    assert n.snapshot()==s
    m.query(0);m.decide();p=m.parameters();m.finish_without_feedback();assert m.parameters()==p and m.pending is None
    assert n.snapshot()==s and m.snapshot()!=s
    m.set_learning(False);m.query(0);n=clone(m);assert n.snapshot()==m.snapshot();p=n.parameters();n.lesion_memory();assert n.h()==0 and n.parameters()==p and m.h()!=0
    return {'status':'PASS','active_ignored_tokens':64,'physical_ticks':m.physical_ticks,'snapshot_bytes':len(s.encode()),'reader_numeric_bytes':m.w.nbytes+m.P.nbytes,'neurons':6,'synapses':12}

def block(g,L=None,d=None,bits=None,last=None):
    L=g.choice(LENS) if L is None else L;d=g.randrange(2) if d is None else d
    b=[g.randrange(2),g.randrange(2)] if bits is None else list(bits)
    pref=[(0,b[0]),(1,b[1])];g.shuffle(pref)
    suf=[(d,g.randrange(2)) for _ in range(L)]
    if last is not None:suf[-1]=(d,last)
    b[d]=suf[-1][1]
    return pref+suf,b,L,d

def probe_tape(g,phase):
    tape=[]
    for L,d,last,q in itertools.product(LENS,(0,1),(0,1),(0,) if phase==0 else (-1,0,1)):
        suf=[(d,g.randrange(2)) for _ in range(L-1)]+[(d,last)]
        for b0,b1 in itertools.product((0,1),repeat=2):
            pref=[(0,b0),(1,b1)];g.shuffle(pref);b=[b0,b1];b[d]=last
            tape.append((pref+suf,b,L,d,q))
    g.shuffle(tape);return tape

def play(m,seq,q,lesion=False):
    for v in seq:m.observe(v)
    m.query(q)
    if lesion:m.lesion_memory()
    return m.decide()

def target(bits,g,q,sA,sB):return int((2*bits[g]-1)*(sA if q==0 else sB*q)>0)
def tally(records):
    out={}
    for task in ('A','B'):
        rs=[r for r in records if (r[2]==0)==(task=='A')]
        if not rs:continue
        for name,sub in [('all',rs),('long',[r for r in rs if r[1]])]+[(str(L),[r for r in rs if r[0]==L]) for L in LENS]:
            out[task+'_'+name]=[sum(r[3]==r[4] for r in sub),len(sub)]
    return out

def probes(m,tape,g,sA,sB,lesion=False):
    out=[];err=[]
    for seq,b,L,d,q in tape:
        a=play(m,seq,q,lesion);y=target(b,g,q,sA,sB)
        out.append([L,int(d!=g),q,a,y])
        for act in (0,1):
            p=.875 if act==y else .125;v=m.predict(q,act);err.append(sum((x-z)**2 for x,z in zip(v,(1-p,p,0))))
    return out,err

def frac(x):return x[0]/x[1]
def run_case(i):
    seed=SEED+i;g=random.Random(seed+1000000);g0=i&1;sA=1 if i&2 else -1;sB=1 if i&4 else -1
    models={k:PersistentProfile(k,seed) for k in MODES};raw={k:{'a':[],'r':[],'checkpoints':[]} for k in MODES};tape_hash=hashlib.sha256()
    for phase in range(3):
        relevant=g0 if phase<2 else 1-g0;sb=sB if phase<2 else -sB
        for _ in range(512):
            seq,b,L,d=block(g);q=0 if phase==0 else g.choice((-1,1));delay=[(g.randrange(2),g.randrange(2)) for _ in range(8)];u=g.random()
            tape_hash.update(dump([seq,b,L,d,q,delay,u]).encode())
            y=target(b,relevant,q,sA,sb)
            for k,m in models.items():
                a=play(m,seq,q);r=int(u<(.5 if k=='NULL' else .875 if a==y else .125))
                for v in delay:m.observe(v)
                m.consequence(r);m.feedback(2*r-1);raw[k]['a'].append(a);raw[k]['r'].append(r)
        wash=[(g.randrange(2),g.randrange(2)) for _ in range(64)];tape=probe_tape(g,phase);tape_hash.update(dump([wash,tape]).encode())
        for k,m in models.items():
            m.set_learning(False);p=m.parameters();tr=list(m.traces);tick=m.tick;rr=m.rng.getstate();pr=m.replay_rng.getstate();sr=m.store_rng.getstate()
            for v in wash:m.observe(v)
            records,err=probes(m,tape,relevant,sA,sb)
            assert m.parameters()==p and m.traces==tr and m.rng.getstate()==rr and m.replay_rng.getstate()==pr and m.store_rng.getstate()==sr and m.tick>tick+64
            raw[k]['checkpoints'].append(dict(gate=m.gate(),losses=list(m.losses),counts=tally(records),records=records,p_error=sum(err),p_n=len(err),parameters=p,snapshot_sha=hashlib.sha256(m.snapshot().encode()).hexdigest(),tick=m.tick,physical_ticks=m.physical_ticks,replay_A=sum(z[2]==0 for z in m.reservoir),w=m.w.tolist(),P=m.P.tolist(),snapshot_bytes=len(m.snapshot().encode())))
            if phase<2:m.set_learning(True)
    m=models['FULL'];orig=m.snapshot();p=m.parameters();base,sham,les,swap=[clone(m) for _ in range(4)];swap.losses=list(reversed(swap.losses));sp=swap.parameters()
    r0,_=probes(base,tape,relevant,sA,sb);rs,_=probes(sham,tape,relevant,sA,sb);rl,_=probes(les,tape,relevant,sA,sb,True);rw,_=probes(swap,tape,relevant,sA,sb)
    assert r0==rs and base.snapshot()==sham.snapshot() and m.snapshot()==orig and les.parameters()==p and swap.parameters()==sp
    def longacc(r):return sum(z[3]==z[4] for z in r if z[1])/sum(z[1] for z in r)
    causal={'base':longacc(r0),'sham':longacc(rs),'lesion':longacc(rl),'swap':longacc(rw),'records':[r0,rs,rl,rw]}
    for k,r in raw.items():
        for field in ('a','r'):r[field]=''.join(map(str,r[field]))
    return dict(case=i,seed=seed,g0=g0,sA=sA,sB=sB,tape_sha=tape_hash.hexdigest(),arms=raw,causal=causal)

def summarize(cases):
    results=[]
    for c in cases:
        a=c['arms'];f=a['FULL']['checkpoints'];g0=c['g0'];gates=[g0,g0,1-g0]
        def fpass(z):return all(frac(x)>=.90 for t in z for x in t['counts'].values())
        def ac(z,phase,task):return frac(z[phase]['counts'][task+'_all'])
        err=sum(z['p_error'] for z in f)/sum(z['p_n'] for z in f)
        ca=c['causal'];delta=min(ac(f,ph,'A')-ac(a['NOREPLAY']['checkpoints'],ph,'A') for ph in (1,2))
        results.append(dict(case=c['case'],F=fpass(f),G=[z['gate'] for z in f]==gates,C=ca['base']-ca['lesion']>=.30 and ca['base']-ca['swap']>=.30 and ca['base']==ca['sham'],D=delta>=.20,D_min=delta,P=err<=.15 and .28125-err>=.08,p_error=err,causal={k:v for k,v in ca.items() if k!='records'},arms={k:{'F':fpass(v['checkpoints']),'gates':[z['gate'] for z in v['checkpoints']],'counts':[z['counts'] for z in v['checkpoints']],'replay_A':[z['replay_A'] for z in v['checkpoints']]} for k,v in a.items()}))
    return dict(cases=len(cases),arms=list(MODES),decisions=len(cases)*len(MODES)*1536,gates={k:sum(r[k] for r in results) for k in ('F','G','C','D','P')},results=results)

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic();f=fixture();(out/'fixture.json').write_text(dump(f)+'\n');print(dump(f),flush=True)
    cases=[]
    for i in range(8):
        c=run_case(i);(out/f'case{i}.json').write_text(dump(c)+'\n');cases.append(c);print('case',i,'wall',round(time.monotonic()-start,3),flush=True)
    (out/'summary.json').write_text(dump(summarize(cases))+'\n')
    print('gates',summarize(cases)['gates'],flush=True)
if __name__=='__main__':main()
