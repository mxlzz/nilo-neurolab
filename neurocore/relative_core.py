"""NC3.1: bounded relative Brier evidence, unchanged NC3.0 encoder and value."""
import json,math,hashlib
from collections import deque
from .predictive_core import PredictiveCore,Config,dump,digest,need,integer

VERSION='NC3.1-exp'
ARMS=('FULL','OLD','DIRECT','RESET','WINDOW')

def difference(losses):return losses[0]-losses[1]
def update(losses,delta):
    if delta is None or delta==0:return list(losses)
    d=max(-1.,min(1.,difference(losses)+delta/16))
    return [1+d/2,1-d/2]
def errors(m,y):
    c,a,v,tr,explored,_=m.pending
    if not explored or any(b is None for b in tr):return None
    out=[]
    for f,b in enumerate(tr):
        r=m.models.get((f,b,c,a),(128,)*3)
        out.append(sum((p/sum(r)-int(j==y))**2 for j,p in enumerate(r)))
    return out[0]-out[1]

class RelativeCore(PredictiveCore):
    def __init__(self,config,seed,arm='FULL'):
        need(arm in ARMS)
        super().__init__(config,seed,'FULL' if arm=='FULL' else 'DIRECT' if arm=='DIRECT' else 'RESET')
        self.arm=arm;self.window=deque(maxlen=32)
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[5] is None and integer(y,0,2),'consequence')
        before=self.losses[:];delta=errors(self,y)
        super().consequence(y)
        if self.arm=='OLD':return
        if self.arm=='WINDOW':
            if delta is not None and delta!=0:
                self.window.append(delta);d=math.fsum(self.window)/64
                self.losses=[1+d/2,1-d/2]
            else:self.losses=before
        else:self.losses=update(before,delta)
    def parameters(self):
        return digest(dump([super().parameters(),self.arm,list(self.window)]))
    def snapshot(self):
        p=dict(version=VERSION,arm=self.arm,base=super().snapshot(),window=list(self.window))
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=8*1024*1024);d=json.loads(s);p=d['payload']
        need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','arm','base','window'} and p['version']==VERSION and p['arm']==self.arm)
        w=p['window'];need(type(w) is list and len(w)<=32 and all(type(x) in (int,float) and math.isfinite(x) and 0<abs(x)<=2 for x in w) and (self.arm=='WINDOW' or not w))
        t=PredictiveCore(self.config,0,self.kind);t.restore(p['base'])
        z=RelativeCore(self.config,t.seed,self.arm);z.__dict__.update(t.__dict__);z.arm=self.arm;z.window=deque(w,maxlen=32)
        if self.arm!='OLD':need(.5<=z.losses[0]<=1.5 and .5<=z.losses[1]<=1.5 and abs(sum(z.losses)-2)<1e-12)
        if self.arm=='WINDOW':need(abs(difference(z.losses)-math.fsum(w)/64)<1e-12)
        need(z.snapshot()==s,'canonical relative snapshot');self.__dict__.update(z.__dict__)
