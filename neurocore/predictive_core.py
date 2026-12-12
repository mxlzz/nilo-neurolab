"""NC3.0 experimental predictive representation extension of frozen NC2.4.
No task dispatch. Consequence supervision is from public events, not reward.
"""
import hashlib,itertools,json,math
import numpy as np
from .core_v024 import Core as Base,Config,dump,digest,need,decode,encode,integer

KINDS=('FULL','DIRECT','RANDOM','RESET','POLY')
VERSION='NC3.0-exp'

def shrink(x):return np.sign(x)*np.maximum(np.abs(x)-.5,0.)

class PredictiveCore(Base):
    def __init__(self,config,seed,kind='FULL'):
        need(kind in KINDS and type(seed) is int and seed>=0)
        super().__init__(config,seed,'FULL' if kind=='FULL' else 'RAW')
        self.kind=kind;self.seed=seed;self.rep_pending=None;self.ablate=False
        self.monomials=tuple(t for k in range(1,min(3,config.depth)+1) for t in itertools.combinations(range(config.depth),k))
        self.poly_ids=tuple(np.asarray([t for t in self.monomials if len(t)==k],dtype=int) for k in range(1,min(3,config.depth)+1))
        self._init_encoder();self.extra=np.zeros((self.C+1,3))
    def _init_encoder(self):
        rng=np.random.default_rng(self.seed+2000000);d=self.config.depth
        if self.kind=='POLY':
            self.W=np.zeros((0,d));self.b=np.zeros(0);n=len(self.monomials)
        else:
            n=16;self.W=rng.normal(0,1/math.sqrt(d),(n,d));self.b=np.zeros(n)
        self.V=rng.normal(0,1/math.sqrt(n),(3,n));self.c=np.zeros(3)
    def _encode(self,v):
        x=np.asarray(v[1:1+self.config.depth],dtype=float)
        h=np.concatenate([np.prod(x[ids],axis=1) for ids in self.poly_ids]) if self.kind=='POLY' else np.tanh(self.W@x+self.b)
        a=self.V@h+self.c;a-=a.max();p=np.exp(a);p/=p.sum();need(np.isfinite(p).all())
        return x,h,p
    def representation(self):return self._encode(self._v())[2].copy()
    def _z(self,v):
        if self.kind=='DIRECT':return np.zeros(3,dtype=int)
        p=self._encode(v)[2];z=np.full(3,-1);z[int(np.argmax(p))]=1;return z
    def _score(self,c,v):
        i=(c+1)*self.d;j=i+self.d
        s=float((shrink(self.w[i:j])+shrink(self.w[:self.d])/16)@np.asarray(v,dtype=float))
        if not self.ablate:s+=float((shrink(self.extra[c+1])+shrink(self.extra[0])/16)@self._z(v))/3
        return s
    def decide(self):
        need(self.ready is not None and self.pending is None)
        z=self._z(self.ready[1]).tolist();a=super().decide()
        self.rep_pending=z if self.learning else None;return a
    def consequence(self,y):
        # Validate and update original predictor/gate before the additional encoder.
        super().consequence(y)
        x,h,p=self._encode(self.pending[2]);e=p.copy();e[y]-=1
        dh=(self.V.T@e)*(1-h*h) if self.kind not in ('POLY','RANDOM') else None
        self.V-=.05*np.outer(e,h);self.c-=.05*e
        if dh is not None:self.W-=.05*np.outer(dh,x);self.b-=.05*dh
        need(all(np.isfinite(a).all() for a in (self.W,self.b,self.V,self.c)))
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and self.rep_pending is not None and integer(r,-1,1))
        c,a,*_=self.pending;z=np.asarray(self.rep_pending,dtype=float);super().feedback(r)
        y=(2*a-1)*r;self.extra[0]+=(y*z-self.extra[0])/32;self.extra[c+1]+=(y*z-self.extra[c+1])/32;self.rep_pending=None
    def finish_without_feedback(self):
        super().finish_without_feedback();self.rep_pending=None
    def reset_encoder_control(self):
        need(self.kind=='RESET' and self.pending is None and self.ready is None)
        self._init_encoder()
    def parameters(self):
        h=hashlib.sha256(super().parameters().encode())
        for a in (self.W,self.b,self.V,self.c,self.extra):h.update(a.tobytes())
        return h.hexdigest()
    def inspect(self):
        x=super().inspect();x.update(kind=self.kind,encoder_bytes=sum(a.nbytes for a in (self.W,self.b,self.V,self.c)),additional_reader_bytes=self.extra.nbytes);return x
    def snapshot(self):
        p=dict(version=VERSION,kind=self.kind,seed=self.seed,base=super().snapshot(),rep_pending=self.rep_pending,arrays={k:encode(getattr(self,k)) for k in ('W','b','V','c','extra')})
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=8*1024*1024);d=json.loads(s);p=d['payload']
        need(set(d)=={'payload','sha256'} and digest(dump(p))==d['sha256'] and set(p)=={'version','kind','seed','base','rep_pending','arrays'} and p['version']==VERSION and p['kind']==self.kind and type(p['seed']) is int and p['seed']>=0)
        t=PredictiveCore(self.config,p['seed'],self.kind);Base.restore(t,p['base'])
        need(set(p['arrays'])=={'W','b','V','c','extra'})
        for k in p['arrays']:setattr(t,k,decode(p['arrays'][k],getattr(t,k).shape))
        need(np.max(np.abs(t.extra))<=1)
        z=p['rep_pending'];need((z is None)==(t.pending is None))
        if z is not None:
            need(type(z) is list and len(z)==3 and all(integer(x,-1,1) for x in z))
            need(z==[0,0,0] if t.kind=='DIRECT' else sorted(z)==[-1,-1,1])
        t.rep_pending=z;need(t.snapshot()==s,'canonical representation snapshot');self.__dict__.update(t.__dict__)
