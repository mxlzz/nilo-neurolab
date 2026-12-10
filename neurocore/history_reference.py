"""CR7.0 hybrid: E01 recurrent latch, conditional recency model, aggregate LMS."""
import json, math
from inherited.experiments.neurolab.kernel import Brain, NeuronSpec, SynapseSpec, NeuronState

def ema(w,y):
    out=[]
    for j,x in enumerate(w):
        d=255*(j==y)-x
        out.append(x+(1 if d>=0 else -1)*((abs(d)+4)//8))
    return tuple(out)

def memory():
    ns=[NeuronSpec(f"X{i}",kind="input",decay=255) for i in range(3)]
    ns += [NeuronSpec(f"H{i}",decay=255) for i in range(3)]
    ss=[]
    for i in range(3):
        ss.extend((SynapseSpec(f"H{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{i}",255)))
        ss.extend(SynapseSpec(f"X{i}",f"H{j}",255,"inh") for j in range(3) if i!=j)
    return Brain(ns,ss)

class HistoryReference:
    def __init__(self,mode="FULL"):
        if mode not in ("FULL","TAB","REACT","MARG","FIX"):raise ValueError("mode")
        self.mode=mode
        self.brain=memory() if mode!="TAB" else None
        self.state=self.brain.initial() if self.brain else None
        self.context=2
        self.rows={}
        self.beta=(0.,)*18
        self.open=None
        self.action=None
        self.queue=[]
    def _tick(self,inputs=None):
        if self.brain:self.state=self.brain.step(self.state,inputs)
    def _h(self):
        if self.mode=="REACT":return 2
        if self.brain is None:return self.context
        bits=[self.state.neurons[f"H{i}"].output for i in range(3)]
        return max(range(3),key=lambda i:bits[i]) if any(bits) else 2
    def write(self,b):
        if self.open is not None or type(b) is not int or b not in range(3):raise ValueError("write")
        if self.brain:
            self._tick({f"X{b}":255});self._tick()
        else:self.context=b
    def advance(self,n=1):
        if self.open is not None or type(n) is not int or not 0<=n<=1024:raise ValueError("advance")
        for _ in range(n):self._tick()
    def cue(self,c):
        if self.open is not None or type(c) is not int or c not in range(7):raise ValueError("cue")
        self._tick()
        self.open=(self._h(),c)
        self.action=None
    def scores(self,a=None):
        if self.open is None or (a is not None and a not in (0,1)):raise ValueError("scores")
        h,c=self.open
        marginal=self.rows.get((h,c,2),(128,)*3)
        if a is None or self.mode=="MARG":return marginal
        return self.rows.get((h,c,a),marginal)
    def greedy(self):
        v=[]
        for a in (0,1):
            q=self.scores(a)
            v.append(sum(q[y]*sum(self.beta[6*s+2*y+a] for s in range(3)) for y in range(3))/sum(q))
        return int(v[1]>v[0])
    def emit(self,u=1.,v=0.):
        if self.open is None or self.action is not None or len(self.queue)>=3 or not 0<=u<=1 or not 0<=v<=1:
            raise ValueError("emit")
        self.action=int(v>=.5) if u<.5 else self.greedy()
        return self.action
    def observe(self,y=None):
        if self.open is None or (y is not None and (type(y) is not int or y not in range(3))) or (self.action is not None and y is None):
            raise ValueError("observe")
        h,c=self.open
        if y is not None:
            keys=[(h,c,2)]
            if self.action is not None:keys.append((h,c,self.action))
            for key in keys:self.rows[key]=ema(self.rows.get(key,(128,)*3),y)
            if self.action is not None:self.queue.append((y,self.action))
        self._tick();self.open=None;self.action=None
    def feedback(self,r=None):
        if r is None:return None
        if self.open is not None or not self.queue or type(r) not in (int,float) or not math.isfinite(r) or not -1<=r<=1:raise ValueError("feedback")
        pairs=tuple(6*s+2*y+a for s,(y,a) in enumerate(self.queue))
        pred=sum(self.beta[i] for i in pairs);b=list(self.beta)
        if self.mode!="FIX":
            for i in pairs:b[i]+=(r-pred)/16
        self.beta=tuple(b);self.queue=[]
        return pred,pairs
    def snapshot(self):
        return json.dumps(dict(version="CR7.0",mode=self.mode,memory=self.brain.checkpoint(self.state) if self.brain else None,
            context=self.context,rows=[[list(k),list(v)] for k,v in sorted(self.rows.items())],beta=self.beta,
            open=self.open,action=self.action,queue=self.queue),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if set(d)!={"version","mode","memory","context","rows","beta","open","action","queue"} or d["version"]!="CR7.0" or d["mode"]!=self.mode:raise ValueError("snapshot")
        tmp=HistoryReference(self.mode)
        if type(d["context"]) is not int or d["context"] not in range(3):raise ValueError("context")
        if len(d["beta"])!=18 or any(type(x) not in (float,int) or not math.isfinite(x) or abs(x)>16 for x in d["beta"]):raise ValueError("beta")
        if len(d["queue"])>3 or any(len(x)!=2 or type(x[0]) is not int or x[0] not in range(3) or type(x[1]) is not int or x[1] not in (0,1) for x in d["queue"]):raise ValueError("queue")
        if d["open"] is not None and (len(d["open"])!=2 or any(type(x) is not int for x in d["open"]) or d["open"][0] not in range(3) or d["open"][1] not in range(7)):raise ValueError("open")
        if d["action"] not in (None,0,1) or (d["action"] is not None and (d["open"] is None or len(d["queue"])==3)):raise ValueError("action")
        for k,v in d["rows"]:
            if len(k)!=3 or any(type(x) is not int for x in k) or k[0] not in range(3) or k[1] not in range(7) or k[2] not in range(3) or len(v)!=3 or any(type(x) is not int or not 0<=x<=255 for x in v) or not sum(v) or tuple(k) in tmp.rows:raise ValueError("row")
            tmp.rows[tuple(k)]=tuple(v)
        if tmp.brain:tmp.state=tmp.brain.restore(d["memory"])
        elif d["memory"] is not None:raise ValueError("memory")
        tmp.context=d["context"];tmp.beta=tuple(d["beta"]);tmp.queue=[tuple(x) for x in d["queue"]]
        tmp.open=None if d["open"] is None else tuple(d["open"]);tmp.action=d["action"]
        self.__dict__.update(tmp.__dict__)
    def lesion_memory(self):
        """Diagnostic clone only; no weight changes."""
        if not self.brain or self.open is not None:raise ValueError("lesion")
        for k in self.state.neurons:self.state.neurons[k]=NeuronState()
