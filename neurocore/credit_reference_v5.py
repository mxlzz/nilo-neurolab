"""CR4.4: explicit signed action eligibility bank, v4 predictor and E01 reader."""
import json, math
from .adaptive_reference_v4 import AdaptiveReference

def projected(beta):
    out=[]
    for c in range(3):
        d=round(63*sum(beta[3*j+c] for j in range(3)))
        out.extend((max(0,min(255,128-d)),max(0,min(255,128+d))))
    return tuple(out)

class CreditReference(AdaptiveReference):
    def __init__(self,mode="LMS"):
        super().__init__()
        if mode not in ("LMS","TRACE","FIX"):raise ValueError("invalid mode")
        self.credit_mode=mode
        self.beta=(0.,)*9
        self.queue=[]
    def sync(self):
        w=projected(self.beta)
        if w!=self.r.weights:
            self.r._brain=self.r._rebuild(w)
            self.r.weights=w
    def emit(self,u,v):
        if len(self.queue)>=3 or not 0<=u<=1 or not 0<=v<=1:
            raise ValueError("invalid emission")
        a=int(v>=.5) if u<.5 else self.greedy()
        active=[i for i,x in enumerate(self.r.last_pre) if x and i%2==a]
        if len(active)!=1:raise ValueError("expected one active reader channel")
        self.queue.append((active[0]//2,2*a-1))
        return a
    def feedback(self,r=None):
        if r is None:return None
        if len(self.queue)!=3 or type(r) not in (int,float) or r not in (-1,-1/3,0,1/3,1):
            raise ValueError("invalid aggregate feedback")
        old=self.beta
        pairs=[(3*j+c,s) for j,(c,s) in enumerate(self.queue)]
        pred=sum(old[i]*s for i,s in pairs)
        b=list(old)
        for j,(i,s) in enumerate(pairs):
            if self.credit_mode=="LMS":b[i]+=(r-pred)*s/16
            elif self.credit_mode=="TRACE":b[i]+=(.75**(2-j))*(r*s-b[i])/16
        self.beta=tuple(b);self.queue=[];self.sync()
        return pred,tuple(i for i,s in pairs)
    def snapshot(self):
        return json.dumps(dict(version="CR4.4-v5",mode=self.credit_mode,beta=self.beta,queue=self.queue,
                               core=super().snapshot()),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if d["version"]!="CR4.4-v5" or d["mode"]!=self.credit_mode:
            raise ValueError("incompatible snapshot")
        b=d["beta"];q=d["queue"]
        if len(b)!=9 or any(type(x) not in (int,float) or not math.isfinite(x) for x in b) or len(q)>3 or any(len(x)!=2 or type(x[0]) is not int or x[0] not in range(3) or x[1] not in (-1,1) for x in q):
            raise ValueError("invalid credit state")
        super().restore(d["core"])
        if self.r.weights!=projected(b):raise ValueError("inconsistent reader")
        self.beta=tuple(b);self.queue=[tuple(x) for x in q]
