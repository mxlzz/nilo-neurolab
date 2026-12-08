"""R3.5 learners. No evaluator truth, tape generator or environment imports."""
import copy
import hashlib
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

TIE=1e-10
EPS=.25

def require(x,msg):
    if not x: raise ValueError(msg)

def choose(v,u=None):
    v=np.asarray(v);require(np.isfinite(v).all(),'score nonfinite')
    a=(v[...,0]-v[...,1]<=TIE).astype(np.int64)
    return a if u is None else np.where(u[...,0]<EPS,u[...,1]>=.5,a).astype(np.int64)

def inputs(x,a):
    # x includes initial observation; a holds only preceding actions.
    require(x.ndim==2 and a.shape==(x.shape[0],x.shape[1]-1),'input shape')
    b=torch.zeros((*x.shape,3),dtype=torch.float32)
    b[:,:,0]=torch.from_numpy(2*x.astype(np.float32)-1)
    b[:,1:,1:]=F.one_hot(torch.from_numpy(a.astype(np.int64)),2).float()
    return b

class PredictiveValue(nn.Module):
    def __init__(self,direct=False):
        super().__init__(); self.direct=direct
        self.gru=nn.GRU(3,16,batch_first=True);self.o=nn.Linear(16,2)
        d=16 if direct else 2
        self.roots=nn.ModuleList(nn.Linear(d,2) for _ in range(2))
        self.relays=nn.ModuleList(nn.Linear(2*d,2) for _ in range(4))
        for h in (*self.roots,*self.relays):nn.init.zeros_(h.weight);nn.init.zeros_(h.bias)
    def encode(self,x,a,lesion=False):
        b=inputs(x,a)
        if lesion:
            h,_=self.gru(b.reshape(-1,1,3));h=h.reshape(len(x),x.shape[1],16)
        else:h,_=self.gru(b)
        return h,self.o(h)
    def feature(self,h,o):return h if self.direct else 2*torch.sigmoid(o)-1
    def root(self,x,a,c,lesion=False):
        h,o=self.encode(x,a,lesion);z=self.feature(h[:,-1],o[:,-1]);return torch.sigmoid(self.roots[c](z)),z,h,o
    def relay(self,z,h,ar,xr,c,lesion=False):
        # xr only received after root choice; ar is emitted action.
        b=torch.zeros((len(ar),1,3),dtype=torch.float32);b[:,0,0]=torch.from_numpy(2*xr.astype(np.float32)-1);b[:,0,1:]=F.one_hot(torch.from_numpy(ar.astype(np.int64)),2).float()
        hh,_=self.gru(b,None if lesion else h[:,-1].unsqueeze(0).contiguous());zz=self.feature(hh[:,0],self.o(hh[:,0]));f=torch.cat((z,zz),1)
        # No forward for heads absent in batch (Adam momentum).
        out=torch.empty((len(ar),2),dtype=torch.float32)
        for aa in (0,1):
            ix=np.flatnonzero(ar==aa)
            if len(ix):out[ix]=torch.sigmoid(self.relays[2*c+aa](f[ix]))
        return out,f
    def opt(self):return torch.optim.Adam(self.parameters(),lr=.01,betas=(.9,.999),eps=1e-8,weight_decay=0,foreach=False)
    def update(self,opt,loss):
        require(bool(torch.isfinite(loss)),'nonfinite loss');opt.zero_grad(set_to_none=True);loss.backward()
        gn=nn.utils.clip_grad_norm_(self.parameters(),1.,error_if_nonfinite=True)
        g=sum(float(p.grad.detach().square().sum()) for p in self.gru.parameters() if p.grad is not None)**.5
        opt.step();require(all(bool(torch.isfinite(p).all()) for p in self.parameters()),'nonfinite param');return float(loss.detach()),float(gn),g
    def pretrain(self,x,a,opt,perm_rng=None):
        _,o=self.encode(x,a);act=torch.from_numpy(a.astype(np.int64));v=o[:,:-1].gather(2,act[:,:,None]).squeeze(2);y=x[:,1:].astype(np.float32).copy()
        if perm_rng is not None:
            for aa in (0,1):
                ix=np.where(a==aa);y[ix]=perm_rng.permutation(y[ix])
        return self.update(opt,F.binary_cross_entropy_with_logits(v,torch.from_numpy(y)))
    def train_batch(self,x,a,c,u,transition,opt):
        # callback accepts only emitted root and relay action, returns observed relay and terminal feedback.
        vr,z,h,o=self.root(x,a,c);ar=choose(vr.detach().numpy(),u[:,:2]);xr=transition(ar,None)
        vj,_=self.relay(z,h,ar,xr,c);aj=choose(vj.detach().numpy(),u[:,2:]);r=transition(ar,aj)
        rows=torch.arange(len(x));target=vj.detach().max(1).values
        pred=torch.cat((o[:,:-1].gather(2,torch.from_numpy(a.astype(np.int64))[:,:,None]).squeeze(2),o[:,-1].gather(1,torch.from_numpy(ar)[:,None])),1)
        yy=torch.from_numpy(np.column_stack((x[:,1:],xr)).astype(np.float32))
        loss=F.binary_cross_entropy_with_logits(pred,yy)+.5*(F.mse_loss(vr[rows,ar],target)+F.mse_loss(vj[rows,aj],torch.from_numpy(r.astype(np.float32))))
        stats=self.update(opt,loss);return ar,xr,aj,r,stats

def state_hash(m,only=None):
    d=hashlib.sha256()
    for n,p in m.state_dict().items():
        if only is None or n.startswith(only):d.update(n.encode());d.update(p.detach().numpy().tobytes())
    return d.hexdigest()

def snapshot(m,opt=None):
    # JSON arrays with dtype and shape implied by model; never executable serialization.
    d=dict(weights={k:v.detach().numpy().tolist() for k,v in m.state_dict().items()},hash=state_hash(m),gru_hash=state_hash(m,'gru.'))
    if opt is not None:
        d['optimizer']={n:{k:(v.detach().numpy().tolist() if torch.is_tensor(v) else v) for k,v in opt.state.get(p,{}).items()} for n,p in m.named_parameters()}
    return d

class HistoryTD:
    def __init__(self):self.q={}
    def keys(self,x,a,c,stage,ar=-1):
        # causal suffix, encode x first, then interleaved preceding action/observation.
        k=int(x[-1]);out=[(c,stage,ar,1,k)]
        for i in range(2,len(x)+1):
            k|=(int(a[-i+1])<<(2*i-3))|(int(x[-i])<<(2*i-2));out.append((c,stage,ar,i,k))
        return out
    def scores(self,keys):
        for k in reversed(keys):
            row=self.q.get(k)
            if row is not None and min(row[2:])>=4:return np.array(row[:2])
        return np.array(self.q.get(keys[0],[.5,.5,0,0])[:2])
    def update(self,keys,a,y):
        for k in keys:
            row=self.q.setdefault(k,[.5,.5,0,0]);row[a]+=.25*(y-row[a]);row[2+a]+=1
    def train_batch(self,x,a,c,u,transition):
        ks=[self.keys(xx,aa,c,0) for xx,aa in zip(x,a)];ar=choose(np.stack([self.scores(k) for k in ks]),u[:,:2]);xr=transition(ar,None)
        js=[self.keys(np.r_[xx,rr],np.r_[aa,b],c,1,int(b)) for xx,aa,b,rr in zip(x,a,ar,xr)];v=np.stack([self.scores(k) for k in js]);aj=choose(v,u[:,2:]);r=transition(ar,aj)
        for i in range(len(ar)):
            self.update(ks[i],ar[i],v[i].max());self.update(js[i],aj[i],r[i])
        return ar,xr,aj,r,None
    def snapshot(self):return [[*k,*v] for k,v in sorted(self.q.items())]

class RidgeReadout:
    def __init__(self):self.parts={}
    def fit(self,key,x,y):
        if not len(x):self.parts[key]=None;return
        x=x.astype(np.float64);mu=x.mean(0);sd=np.maximum(x.std(0),1e-6);z=(x-mu)/sd;center=y.mean();b=np.linalg.solve(z.T@z/len(y)+.01*np.eye(x.shape[1]),z.T@(y-center)/len(y));self.parts[key]=(mu,sd,b,center)
    def predict(self,key,x):
        p=self.parts[key]
        if p is None:return np.full(len(x),.5)
        mu,sd,b,center=p;return np.clip((x.astype(np.float64)-mu)/sd@b+center,0,1)
