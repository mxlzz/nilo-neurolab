"""R3.3 finite Bayesian belief and causal action values; no evaluator truth."""
import itertools
import numpy as np
TH=np.array(list(itertools.product((0,1),(.02,.06),(.02,.06),(0,1),(0,1))),dtype=float)
H=len(TH); PRIOR=np.full(H,1/H); TIE=1e-10; HAZARD=.01
S=np.arange(2)
T=np.empty((2,H,2,2))
for a in range(2):
    p=TH[:,1+a]; flip=np.where(TH[:,0]==a,1-p,p)
    T[a,:,0,0]=T[a,:,1,1]=1-flip; T[a,:,0,1]=T[a,:,1,0]=flip
PERM=np.arange(H)[:,None] ^ np.array([2,1])[None,:]
def require(x,msg):
    if not x: raise ValueError(msg)
def norm(m):
    z=m.sum()
    require(np.isfinite(m).all() and (m>=0).all() and z>0,'mass')
    return m/z
def emit(x,e=.25): return np.where(S==x,1-e,e)
def start(w,x,e=.25): return norm(w[:,None]*.5*emit(x,e))
def advance(m,a,x,e=.25): return norm(np.einsum('hs,hst->ht',m,T[a])*emit(x,e))
def hazard(w,c): return (1-HAZARD)*w+HAZARD*w[PERM[:,c]]
def weights(c,e=.25):
    # coefficients for J[a,x,j] and P(x_next=1|a)
    j=np.zeros((H,2,2,2,2)); d=np.zeros((H,2,2))
    for a in range(2):
        for x in range(2):
            for k in range(2):
                j[:,:,a,x,k]=T[a,:,:,k]*emit(x,e)[k]*(S[None,:]==(a^TH[:,3+c].astype(int))[:,None])
        d[:,:,a]=T[a]@emit(1,e)
    return j.reshape(H*2,8),d.reshape(H*2,2)
COEFF=[weights(c) for c in range(2)]
def jvals(m,c): return (m.reshape(-1,H*2)@COEFF[c][0]).reshape(-1,2,2,2)
def choose(v): return (v[...,0]-v[...,1]<=TIE).astype(np.int8)
def explore(v,u):
    a=int(choose(v)); return int(u[1]>=.5) if u is not None and u[0]<.25 else a
def root_scores(m,c): return jvals(m,c)[0].max(axis=-1).sum(axis=-1)
def pair(m,a,x,e=.25): return m[:,:,None]*T[a]*emit(x,e)[None,None,:]
def success_mask(c,a,j): return (S[None,:,None]==(a^TH[:,3+c].astype(int))[:,None,None]) & (S[None,None,:]==j)
def relay_scores(m,c,a,x):
    v=pair(m,a,x); z=v.sum(); require(z>0,'relay mass')
    return np.array([(v*success_mask(c,a,j)).sum()/z for j in range(2)])
class Belief:
    def __init__(self,last=False): self.w=PRIOR.copy(); self.last=last; self.phase='READY'
    def begin(self,x,c=None,training=False):
        require(self.phase=='READY' and x in (0,1),'begin'); self.c=c; self.training=training
        self.base=hazard(self.w,c) if training and c is not None else self.w.copy()
        self.m=start(self.base,x); self.x=x; self.phase='PREFIX'; self.n=0
    def prefix(self,a,x):
        require(self.phase=='PREFIX' and self.n<6 and a in (0,1) and x in (0,1),'prefix')
        self.m=advance(self.m,a,x); self.x=x; self.n+=1
    def prediction(self,a): return float((self.m.reshape(-1)@COEFF[0][1])[a])
    def end_prefix(self):
        require(self.phase=='PREFIX' and self.n==6 and self.c is None,'P')
        if self.training: self.w=self.m.sum(axis=1)
        self.phase='READY'
    def root(self,u=None):
        require(self.phase=='PREFIX' and self.n==6 and self.c in (0,1),'root')
        self.pm=start(self.base,self.x) if self.last else self.m.copy()
        self.a=explore(root_scores(self.pm,self.c),u); self.phase='ROOT'; return self.a
    def relay(self,x,u=None):
        require(self.phase=='ROOT' and x in (0,1),'relay'); self.j=explore(relay_scores(self.pm,self.c,self.a,x),u)
        self.joint=pair(self.m,self.a,x); self.phase='RELAY'; return self.j
    def finish(self,r):
        require(self.phase=='RELAY' and ((r is None and not self.training) or (self.training and r in (0.,.8))),'finish')
        if self.training:
            mask=success_mask(self.c,self.a,self.j); m=self.joint*(mask if r==.8 else ~mask)
            self.w=norm(m.sum(axis=(1,2)))
        self.phase='READY'
    def snapshot(self):
        require(self.phase=='READY','snapshot boundary'); return self.w.copy()
    def restore(self,w):
        require(self.phase=='READY' and w.shape==(H,) and abs(w.sum()-1)<1e-12,'restore'); self.w=norm(w.copy())
