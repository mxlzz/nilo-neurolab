"""NC5.0 generator reused, with new seed and same cases/quotas."""
import itertools,random
from neurocore.api_v1 import Config
from experiments import ncc40_old as old
SEED=20261212084000
POS=old.LABELS[:14];OLD=POS+('B0','B1','P0','A','Q-','Q+','M');LABELS=OLD+('S','U','V');assert len(LABELS)==24
CONF=Config(('left','right'),old.CUES,('a','b'))
PATTERNS=tuple(itertools.product((0,1),repeat=8));TRAIN=tuple(x for x in PATTERNS if x[0] or x[7]);TEST=tuple(x for x in PATTERNS if not(x[0] or x[7]))
def prefix(x):return [(1,x[0])]+[(0,b) for b in reversed(x)]
def latent(x,ids,polarity):
    if len(ids)==2:y=int(x[ids[0]]==x[ids[1]])
    else:y=x[ids[1]] if x[ids[0]] else x[ids[2]]
    return y^polarity

def target(l,seq,i,phase):
    if l=='B1':return old.truth(i,0)[3][1]
    return old.target(l,seq,i,phase)
def oldprobe(rng,i,phase):
    return [(l,s,target(l,s,i,phase),L,long) for l,s,y,L,long in old.probe_tape(rng,i,phase) if l in OLD and not(l=='B1' and phase==0)]
def build(i):
    rng=random.Random(SEED+i+1000000);names=list(CONF.cues);rng.shuffle(names);mp=dict(zip(LABELS,names));ev=[]
    for phase in range(3):
        b=112+(i%5)*8;q=448+(i%5)*32
        labs=([l for l in POS for _ in range(64)]+['B0']*b+['P0']*512+['A']*512+['M']*256 if phase==0 else ['B1' if phase==1 else 'B0']*b+[rng.choice(('Q-','Q+')) for _ in range(q)]+['M']*256)
        rng.shuffle(labs)
        for l in labs:
            seq=old.tokens(rng,int(l[1:].split('_')[0])) if l.startswith('T') else old.tokens(rng,8) if l.startswith(('B','P')) else old.longseq(rng)[0]
            noise=l.startswith('B') or l=='A' or l.startswith('Q');zm='p' if l=='P0' else 'r' if l=='A' or l.startswith('Q') else 'n'
            ev.append(('t','old'+str(phase),l,seq,target(l,seq,i,phase),old.tokens(rng,8),rng.random(),int(noise),zm,None))
        ev.append(('o',phase,old.tokens(rng,64),oldprobe(rng,i,phase)))
    perm=list(range(1,7));rng.shuffle(perm);k=2 if i<4 else 3;inds=(perm[:k],perm[k:2*k]);pol=i&1;orient=(i>>1)&1
    def tgt(l,x,phase):
        y=latent(x,inds[phase],pol);return y if l=='S' else y^orient^int(l=='V')
    def event(l,x,phase,stage):
        y=tgt(l,x,phase);return ('t',stage,l,prefix(x),None if l=='S' else y,[(0,rng.randrange(2)) for _ in range(8)],rng.random(),int(l!='S'),'c' if l=='S' else 'n',y if l=='S' else None)
    def source(phase):
        for _ in range(12):
            pats=list(TRAIN);rng.shuffle(pats)
            for x in pats:ev.append(event('S',x,phase,'S'+str(phase)))
    def probe(tag,phase,labels):
        tape=[(l,prefix(x),tgt(l,x,phase)) for x in TEST for l in labels];rng.shuffle(tape);ev.append(('p',tag,old.tokens(rng,64),tape))
    nr=random.Random(SEED+i+3000000)
    for _ in range(512):
        x=nr.choice(TRAIN);seq=[(1,nr.randrange(2))]+[(0,b) for b in reversed(x)];ev.append(('t','noise','V',seq,None,old.tokens(nr,8),nr.random(),0,'c',nr.randrange(2)))
    ev.append(('g','noise_end'));source(0);probe('S0',0,('S',));ev.append(('reset',))
    for x in rng.sample(TRAIN,128):ev.append(event('U',x,0,'U'))
    probe('U',0,('S','U'))
    for j,x in enumerate(rng.sample(TRAIN,128),1):
        ev.append(event('V',x,0,'V'))
        if j in (16,32,64,128):probe('V'+str(j),0,('S','U','V'))
    source(1);probe('S1',1,('S','U','V'));ev.append(('o',2,old.tokens(rng,64),oldprobe(rng,i,2)))
    return mp,inds,ev

def reward_out(e,i,a):
    _,stage,l,seq,y,delay,u,noise,zm,z=e
    r=None if y is None else 2*int(u<(.875 if a==y else .125))-1 if noise else 2*int(a==y)-1
    v=(i+a)%3 if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
    return r,v

