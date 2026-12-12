"""Offline consistency check of recorded NC2.2 cases; no learner execution."""
import hashlib,json,random,sys
from pathlib import Path
from nc22 import SEED,block,probe_tape,target,tally,summarize,dump

out=Path(sys.argv[1]);cases=[];decisions=probes=0
for i in range(8):
    c=json.loads((out/f'case{i}.json').read_text());cases.append(c)
    assert c['case']==i and c['seed']==SEED+i
    g=random.Random(c['seed']+1000000);h=hashlib.sha256()
    for phase in range(3):
        relevant=c['g0'] if phase<2 else 1-c['g0'];sb=c['sB'] if phase<2 else -c['sB']
        for j in range(512):
            seq,b,L,d=block(g);q=0 if phase==0 else g.choice((-1,1));delay=[(g.randrange(2),g.randrange(2)) for _ in range(8)];u=g.random()
            h.update(dump([seq,b,L,d,q,delay,u]).encode());y=target(b,relevant,q,c['sA'],sb)
            for k,a in c['arms'].items():
                idx=phase*512+j;act=int(a['a'][idx]);r=int(a['r'][idx]);assert act in (0,1) and r==int(u<(.5 if k=='NULL' else .875 if act==y else .125));decisions+=1
        wash=[(g.randrange(2),g.randrange(2)) for _ in range(64)];tape=probe_tape(g,phase);h.update(dump([wash,tape]).encode())
        for k,a in c['arms'].items():
            z=a['checkpoints'][phase];rs=z['records'];assert len(rs)==len(tape) and z['p_n']==2*len(rs) and z['counts']==tally(rs)
            for r,(_,b,L,d,q) in zip(rs,tape):
                assert r[:3]==[L,int(d!=relevant),q] and r[3] in (0,1) and r[4]==target(b,relevant,q,c['sA'],sb);probes+=1
            if k in ('FIFO8','REACT'):
                assert all(v[0]*2==v[1] for key,v in z['counts'].items() if key.endswith('_long'))
    assert h.hexdigest()==c['tape_sha']
    causal=c['causal'];rs=causal['records'];assert rs[0]==rs[1]
    for k,recs in zip(('base','sham','lesion','swap'),rs):
        assert len(recs)==len(tape)
        for r,(_,b,L,d,q) in zip(recs,tape):assert r[:3]==[L,int(d!=relevant),q] and r[4]==target(b,relevant,q,c['sA'],sb)
        assert causal[k]==sum(r[3]==r[4] for r in recs if r[1])/sum(r[1] for r in recs)
s=json.loads((out/'summary.json').read_text());assert s==summarize(cases)
print(dump({'status':'PASS','cases':len(cases),'decisions_checked':decisions,'probe_records_checked':probes,'tape_hashes':8,'causal_records_checked':8*4*144,'summary_reconstructed':True,'scope':'offline recorded arithmetic and deterministic tape, no learner replay or independent audit'}))
