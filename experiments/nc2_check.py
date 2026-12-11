"""Offline audit of recorded actions/rewards, not training-policy evaluation."""
from collections import deque
import hashlib,json,random,sys
from pathlib import Path
import numpy as np
A=tuple((n,q) for n in (2,4,8) for q in range(n))
MODES=('FULL','BUF','REACT','LATE','FIX','NULL')
def dump(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(x):return hashlib.sha256(dump(x).encode()).hexdigest()
def unpack(s):return [v>>(7-i)&1 for v in bytes.fromhex(s) for i in range(8)]
def check(root):
    root=Path(root);ds=[];records=0
    for i in range(8):
        d=json.loads((root/f'case{i}.json').read_text());seed=20261211020100+i;assert d['case']==i and d['seed']==seed
        g=random.Random(seed+1000000);target=[(i>>j)&1 for j in range(3)]+[i.bit_count()%2];t=0;checkpoint=0
        a=d['arms'];assert a['BUF']['actions']==a['BUF']['rewards']=='=FULL'
        acts={k:unpack(a['FULL' if k=='BUF' else k]['actions']) for k in MODES};rews={k:unpack(a['FULL' if k=='BUF' else k]['rewards']) for k in MODES}
        assert all(len(acts[k])==len(rews[k])==2432 for k in MODES)
        rng=random.Random(seed);hist=deque([0]*9,maxlen=9);w={k:np.zeros((18,9)) for k in MODES};P={k:np.tile(np.eye(9)*10,(18,1,1)) for k in MODES}
        def bits(n):return [g.randrange(2) for _ in range(n)]
        def feat(k):return np.array([1.]+([0.]*8 if k=='REACT' else [float(2*v-1) for v in reversed(list(hist)[:-1])]))
        def event(c,s,y,stochastic):
            nonlocal t,records
            distract=bits(8);u=g.random();explore,v=rng.random(),rng.random();hist.extend(s);hist.append(0);old={k:feat(k) for k in MODES};hist.extend(distract)
            for k in MODES:
                act,r=acts[k][t],rews[k][t];assert explore>=.25 or act==int(v>=.5)
                assert r==int(u<(.5 if k=='NULL' else (.875 if act==y else .125) if stochastic else float(act==y)))
                if k!='FIX':
                    x=feat(k) if k=='LATE' else old[k];ww,pp=w[k][c],P[k][c];z=pp@x;kvec=z/(.995+x@z)
                    w[k][c]=ww+kvec*((2*act-1)*(2*r-1)-ww@x);pnext=(pp-np.outer(kvec,z))/.995;P[k][c]=(pnext+pnext.T)*.5
                records+=1
            t+=1
        def probe(app,final=False):
            nonlocal checkpoint
            hist.extend(bits(64));ac=[]
            for c,(n,q) in enumerate(A):
                for _ in range(8):
                    s=bits(n)
                    for seq in (s,[1-v for v in s]):ac.append((c,seq,seq[q]))
            bc=[(14+c,bits(8),target[c]) for c in app for _ in range(16)]
            ah={k:[0]*14 for k in MODES};bh={k:[0]*len(app) for k in MODES};les=0
            for c,s,y in ac:
                hist.extend(s);hist.append(0)
                for k in MODES:ah[k][c]+=int(float(w[k][c]@feat(k))>1e-10)==y
                les+=int(float(w['FULL'][c]@np.array([1.]+[-1.]*8))>1e-10)==y
            for j,(c,s,y) in enumerate(bc):
                hist.extend(s);hist.append(0)
                for k in MODES:bh[k][j//16]+=int(float(w[k][c]@feat(k))>1e-10)==y
            for k in MODES:
                assert ah[k]==a[k]['A'][checkpoint] and bh[k]==a[k]['B'][checkpoint]
                assert digest([w[k].tolist(),P[k].tolist()])==a[k]['hashes'][checkpoint],(i,k,checkpoint)
            if final:assert d['lesion']==[sum(ah['FULL']),les]
            checkpoint+=1
        for _ in range(64):
            order=list(range(14));g.shuffle(order)
            for c in order:
                n,q=A[c];s=bits(n);event(c,s,s[q],False)
        probe(())
        for phase,cues in enumerate(((0,1),(2,3),(0,1))):
            if phase==2:
                for c in cues:target[c]^=1
            for j in range(512):
                c=cues[j%2];event(14+c,bits(8),target[c],True)
            probe((0,1) if phase==0 else (0,1,2,3),phase==2)
        assert t==d['paired']==2432 and checkpoint==4
        for k in MODES:
            fa=all(sum(p[j] for j,(n,q) in enumerate(A) if n==n0)>=.95*16*n0 for p in a[k]['A'] for n0 in (2,4,8));fb=all(v>=14 for p in a[k]['B'] for v in p)
            assert d['F_A'][k]==fa and d['F_B'][k]==fb and d['final_A'][k]==sum(a[k]['A'][-1])/224
        assert d['C_gap']==(d['lesion'][0]-d['lesion'][1])/224 and d['D_gap']==(sum(a['FULL']['A'][-1])-sum(a['LATE']['A'][-1]))/224
        ds.append(d)
    s=json.loads((root/'summary.json').read_text());assert s['cases']==8 and s['train_decisions']==records and s['paired']==sum(d['paired'] for d in ds)
    for metric in ('F_A','F_B'):assert s[metric]=={k:sum(d[metric][k] for d in ds) for k in MODES}
    assert s['C']==sum(d['C_gap']>=.30 for d in ds) and s['D']==sum(d['D_gap']>=.30 for d in ds)
    assert s['mean_final_A']=={k:sum(d['final_A'][k] for d in ds)/8 for k in MODES}
    return {'status':'PASS_arithmetic_recorded_actions_not_independent','records':records,'cases':8,'checkpoints':8*6*4,'F_A':s['F_A'],'F_B':s['F_B'],'C':s['C'],'D':s['D']}
if __name__=='__main__':print(dump(check(sys.argv[1])))
