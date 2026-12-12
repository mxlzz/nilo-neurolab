"""Exact NC2.4 / NC3.1 / NC5.0 generator extracts; new development seeds only."""
import itertools,random
from types import SimpleNamespace
from neurocore.api_v1 import Config
POS=tuple((n,q) for n in (2,4,8) for q in range(n));CUES=tuple('cue-'+str(i) for i in range(24))
LABELS=tuple('T%d_%d'%x for x in POS)+tuple('B'+str(i) for i in range(4))+('P0','P1','A','Q-','Q+','M')
LENS=(16,32,64)
def tokens(g,n):return [(g.randrange(2),g.randrange(2)) for _ in range(n)]
def cue_map(g):
    x=list(CUES);g.shuffle(x);return dict(zip(LABELS,x))
def phase_labels(g,i,phase):
    b=112+(i%5)*8;q=448+(i%5)*32
    if phase==0:labels=[l for l in LABELS[:14] for _ in range(64)]+['B0','B1']*b+['P0','P1']*512+['A']*512+['M']*256
    else:labels=['B2','B3']*b if phase==1 else ['B0','B1']*b;labels += [g.choice(('Q-','Q+')) for _ in range(q)]+['M']*256
    g.shuffle(labels);return labels

def truth(i,phase):
    g=i&1 if phase<2 else 1-(i&1);sa=1 if i&2 else -1;sb=(1 if i&4 else -1)*(1 if phase<2 else -1)
    bm=[(i>>j)&1 for j in range(3)]+[i.bit_count()%2]
    if phase==2:bm[0]^=1;bm[1]^=1
    return g,sa,sb,bm

def longseq(g,L=None,d=None,b=None,last=None,suffix=None):
    L=g.choice(LENS) if L is None else L;d=g.randrange(2) if d is None else d;b=[g.randrange(2),g.randrange(2)] if b is None else list(b)
    p=[(0,b[0]),(1,b[1])];g.shuffle(p)
    if suffix is None:suffix=[(d,g.randrange(2)) for _ in range(L-2)]
    last=[g.randrange(2),g.randrange(2)] if last is None else list(last)
    return p+list(suffix)+[(d,x) for x in last],L,d

def target(label,seq,i,phase):
    g,sa,sb,bm=truth(i,phase)
    if label.startswith('T'):
        n,q=map(int,label[1:].split('_'));return seq[-n+q][1]
    if label.startswith('B'):return bm[int(label[1:])]
    if label.startswith('P'):return None
    h=2*next(b for f,b in reversed(seq) if f==g)-1
    if label=='A':x=sa*h
    elif label=='M':x=h*(2*seq[-2][1]-1)
    else:x=sb*h*(1 if label=='Q+' else -1)
    return int(x>0)

def consequence_p(label,i,a):return (i+int(label[1:])+a)%3

def probe_tape(g,i,phase):
    out=[];gs=truth(i,phase)[0]
    for l in LABELS[:14]:
        n=int(l[1:].split('_')[0]);
        for _ in range(8):
            seq=tokens(g,n)
            for s in (seq,[(f,1-b) for f,b in seq]):out.append((l,s,target(l,s,i,phase),0,False))
    for l in ('B0','B1') if phase==0 else ('B0','B1','B2','B3'):
        for _ in range(8):
            seq=tokens(g,8)
            for s in (seq,[(f,1-b) for f,b in seq]):out.append((l,s,target(l,s,i,phase),0,False))
    for l in ('P0','P1'):
        for b in (0,1):out.append((l,[(0,b),(1,b)],None,0,False))
    labels=('A','M') if phase==0 else ('A','Q-','Q+','M')
    for L,d,last in itertools.product(LENS,(0,1),itertools.product((0,1),repeat=2)):
        suff=[(d,g.randrange(2)) for _ in range(L-2)]
        for b in itertools.product((0,1),repeat=2):
            seq,_,_=longseq(g,L,d,b,last,suff)
            for l in labels:out.append((l,seq,target(l,seq,i,phase),L,d!=gs))
    g.shuffle(out);return out

def metrics(records,p):
    counts={}
    def add(key,r):
        if key not in counts:counts[key]=[0,0]
        counts[key][0]+=int(r[3]==r[4]);counts[key][1]+=1
    for r in records:
        l,L,long,_,_=r
        if l.startswith('T'):add('T'+l[1:].split('_')[0],r)
        elif l.startswith('B'):add(l,r)
        else:
            k='Q' if l.startswith('Q') else l
            if k!='M':add(k+'_all',r);add(k+'_'+str(L),r)
            if long:add(k+'_long',r);add(k+'_long_'+str(L),r)
    pe=sum(sum((v[j]-(j==y))**2 for j in range(3)) for _,_,_,y,v in p)/len(p) if p else None
    return counts,dict(brier=pe,argmax=all(max(range(3),key=lambda j:v[j])==y for _,_,_,y,v in p),n=len(p))

