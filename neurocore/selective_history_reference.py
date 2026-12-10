"""CR8.0: learned predictive write gate on the CR7.0 recurrent memory."""
import json, math
from .history_reference import HistoryReference, ema

MODES=("FULL","TAB","LAST","FIXG","FIXVAL","HIST")

class SelectiveHistory(HistoryReference):
    def __init__(self,variant="FULL"):
        if variant not in MODES:raise ValueError("variant")
        super().__init__("TAB" if variant in ("TAB","HIST") else "FIX" if variant=="FIXVAL" else "FULL")
        self.variant=variant
        self.models={}
        self.losses=(1.,1.)
        self.traces=[None,None]
        self.last=None
        self.chosen=None
        self.explored=False
    def gate(self):
        return 0 if self.variant=="FIXG" else int(self.losses[1]<self.losses[0])
    def write(self,b):
        raise ValueError("external write unavailable")
    def token(self,t):
        if self.open is not None or type(t) is not int or t not in range(4):raise ValueError("token")
        f,b=divmod(t,2)
        if self.traces[f] is not None:raise ValueError("duplicate family")
        self.traces[f]=b;self.last=f
        if self.variant=="LAST" or f==self.gate():super().write(b)
        else:super().advance(2)
    def cue(self,c):
        if self.open is not None or type(c) is not int or c not in range(7):raise ValueError("cue")
        if c==3:
            if None in self.traces:raise ValueError("missing prefix")
            self.chosen=self.last if self.variant=="LAST" else self.gate()
        else:
            if self.last is not None:raise ValueError("unfinished prefix")
            super().write(2);self.chosen=None
        super().cue(c)
    def _row(self,f,b,a=None):
        m=self.models.get((f,b,2),(128,)*3)
        return m if a is None else self.models.get((f,b,a),m)
    def scores(self,a=None):
        if self.open is None or (a is not None and a not in (0,1)):raise ValueError("scores")
        if self.open[1]!=3:return super().scores(a)
        if self.variant=="HIST":return self._row(2,2*self.traces[0]+self.traces[1],a)
        return self._row(self.chosen,self.open[0],a)
    def emit(self,u=1.,v=0.):
        a=super().emit(u,v);self.explored=u<.5;return a
    def observe(self,y=None):
        if self.open is None or (y is not None and (type(y) is not int or y not in range(3))) or (self.action is not None and y is None):raise ValueError("observe")
        if self.open[1]==3 and y is not None and self.action is not None:
            a=self.action;loss=list(self.losses)
            for f,b in enumerate(self.traces):
                q=self._row(f,b,a)
                if self.explored:
                    e=sum((x/sum(q)-int(j==y))**2 for j,x in enumerate(q))
                    loss[f]+=(e-loss[f])/16
                for k in (2,a):self.models[(f,b,k)]=ema(self.models.get((f,b,k),(128,)*3),y)
            if self.variant=="HIST":
                b=2*self.traces[0]+self.traces[1]
                for k in (2,a):self.models[(2,b,k)]=ema(self.models.get((2,b,k),(128,)*3),y)
            self.losses=tuple(loss)
        super().observe(y)
        self.traces=[None,None];self.last=None;self.chosen=None;self.explored=False
    def snapshot(self):
        return json.dumps(dict(version="CR8.0",variant=self.variant,base=super().snapshot(),models=[[list(k),list(v)] for k,v in sorted(self.models.items())],losses=self.losses,traces=self.traces,last=self.last,chosen=self.chosen,explored=self.explored),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if set(d)!={"version","variant","base","models","losses","traces","last","chosen","explored"} or d["version"]!="CR8.0" or d["variant"]!=self.variant:raise ValueError("snapshot")
        tmp=SelectiveHistory(self.variant);HistoryReference.restore(tmp,d["base"])
        if len(d["losses"])!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=2 for x in d["losses"]):raise ValueError("losses")
        if len(d["traces"])!=2 or any(x is not None and (type(x) is not int or x not in (0,1)) for x in d["traces"]) or d["last"] not in (None,0,1) or d["chosen"] not in (None,0,1) or type(d["explored"]) is not bool:raise ValueError("trace")
        for k,v in d["models"]:
            if len(k)!=3 or any(type(x) is not int for x in k) or k[0] not in range(3) or k[1] not in range(4 if k[0]==2 else 2) or k[2] not in range(3) or len(v)!=3 or any(type(x) is not int or not 0<=x<=255 for x in v) or not sum(v) or tuple(k) in tmp.models:raise ValueError("model")
            tmp.models[tuple(k)]=tuple(v)
        tmp.losses=tuple(d["losses"]);tmp.traces=list(d["traces"]);tmp.last=d["last"];tmp.chosen=d["chosen"];tmp.explored=d["explored"]
        self.__dict__.update(tmp.__dict__)
