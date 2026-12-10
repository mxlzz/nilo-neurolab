"""CR5.0 hybrid consolidated reference; bounded feedback windows."""
import json, math
from .adaptive_reference_v4 import AdaptiveReference
from .credit_reference_v5 import projected

def choose(beta,q,modal=False):
    s=[sum(beta[3*j+c] for j in range(3)) for c in range(3)]
    return int((s[max(range(3),key=lambda c:q[c])] if modal else sum(x*y for x,y in zip(s,q)))>0)

class UnifiedReference(AdaptiveReference):
    def __init__(self,mode="FULL"):
        super().__init__()
        if mode not in ("FULL","MODAL","FIX"):raise ValueError("invalid mode")
        self.policy_mode=mode
        self.beta=(0.,)*9
        self.queue=[]
        self.emitted=False
    def cue(self,c):
        z=super().cue(c)
        self.emitted=False
        return z
    def greedy(self):
        if self.p.trace is None:raise ValueError("no open cue")
        return choose(self.beta,self.scores(),self.policy_mode=="MODAL")
    def emit(self,u=1.,v=0.):
        if self.p.trace is None or self.emitted or len(self.queue)>=3 or not 0<=u<=1 or not 0<=v<=1:
            raise ValueError("invalid emission")
        a=int(v>=.5) if u<.5 else self.greedy()
        active=[i for i,x in enumerate(self.r.last_pre) if x and i%2==a]
        if len(active)!=1:raise ValueError("expected one active channel")
        self.queue.append((active[0]//2,2*a-1));self.emitted=True
        return a
    def observe(self,y=None):
        super().observe(y)
        self.emitted=False
    def advance(self,n=1):
        if self.p.trace is not None or type(n) is not int or not 0<=n<=1024:
            raise ValueError("invalid advance")
        for _ in range(n):
            self.p.state=self.p.brain.step(self.p.state)
            self.r.tick()
    def sync(self):
        w=projected(self.beta)
        if w!=self.r.weights:
            self.r._brain=self.r._rebuild(w);self.r.weights=w
    def feedback(self,r=None):
        if r is None:return None
        if self.p.trace is not None or not self.queue or type(r) not in (int,float) or not math.isfinite(r) or not -1<=r<=1:
            raise ValueError("invalid feedback")
        pairs=[(3*j+c,s) for j,(c,s) in enumerate(self.queue)]
        pred=sum(self.beta[i]*s for i,s in pairs)
        b=list(self.beta)
        if self.policy_mode!="FIX":
            for i,s in pairs:b[i]+=(r-pred)*s/16
        self.beta=tuple(b);self.queue=[];self.sync()
        return pred,tuple(i for i,s in pairs)
    def inspect(self):
        return dict(predictor=list(self.p.weights),reader=list(self.r.weights),credit=list(self.beta),
                    queue=[list(x) for x in self.queue],cue_open=self.p.trace is not None,emitted=self.emitted,
                    predictor_tick=self.p.state.tick,reader_tick=self.r._state.tick)
    def snapshot(self):
        return json.dumps(dict(version="CR5.0",mode=self.policy_mode,beta=self.beta,queue=self.queue,
                               emitted=self.emitted,core=super().snapshot()),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if set(d)!={"version","mode","beta","queue","emitted","core"} or d["version"]!="CR5.0" or d["mode"]!=self.policy_mode:
            raise ValueError("incompatible snapshot")
        b=d["beta"];q=d["queue"]
        if len(b)!=9 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>16 for x in b) or len(q)>3 or any(len(x)!=2 or type(x[0]) is not int or x[0] not in range(3) or type(x[1]) is not int or x[1] not in (-1,1) for x in q) or type(d["emitted"]) is not bool:
            raise ValueError("invalid credit state")
        tmp=UnifiedReference(self.policy_mode)
        AdaptiveReference.restore(tmp,d["core"])
        if tmp.r.weights!=projected(b) or (d["emitted"] and (not q or tmp.p.trace is None)):
            raise ValueError("inconsistent state")
        self.p,self.r=tmp.p,tmp.r
        self.beta=tuple(b);self.queue=[tuple(x) for x in q];self.emitted=d["emitted"]
