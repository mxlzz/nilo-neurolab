"""CR4.2: sensory predictor + recurrent plastic reader, unchanged E01/v1."""
import json
from dataclasses import replace
from .brain_reference import Brain, NeuronSpec, SynapseSpec
from .plastic_reference import PlasticReference
from inherited.experiments.neurolab.circuit import choose_action

def reader(n, fixed=False):
    ns=[NeuronSpec(f"X{i}",kind="input",decay=255) for i in range(n)]
    ns += [NeuronSpec(f"H{i}",decay=255) for i in range(n)]
    ns += [NeuronSpec(f"D{i}",decay=255) for i in range(2)]
    ss=[SynapseSpec(f"H{i}",f"D{j}",128) for i in range(n) for j in range(2)]
    for i in range(n):
        ss += [SynapseSpec(f"H{i}",f"H{i}",255),SynapseSpec(f"X{i}",f"H{i}",255)]
        ss += [SynapseSpec(f"X{i}",f"H{j}",255,"inh") for j in range(n) if j!=i]
    return PlasticReference(ns,ss,("D0","D1"),range(2*n),mode="FIX" if fixed else "ACT")

class Predictor:
    def __init__(self,fixed=False):
        self.fixed=fixed
        self.ns=[NeuronSpec(f"X{i}",kind="input",decay=255) for i in range(6)]
        self.ns += [NeuronSpec(f"P{i}",decay=255) for i in range(3)]
        self.ss=[SynapseSpec(f"X{i}",f"P{j}",128) for i in range(6) for j in range(3)]
        self.weights=(128,)*18
        self.brain=self.build(self.weights)
        self.state=self.brain.initial()
        self.trace=None
    def build(self,w):
        return Brain(self.ns,[replace(s,weight=x) for s,x in zip(self.ss,w)])
    def predict(self,c):
        if self.trace is not None or type(c) is not int or not 0<=c<6:
            raise ValueError("invalid cue or unresolved sensory event")
        self.state=self.brain.step(self.state,{f"X{c}":255})
        self.trace=tuple(int(self.state.neurons[s.source].output>0) for s in self.ss)
        self.state=self.brain.step(self.state)
        return int((choose_action(self.state,("P0","P1","P2"),"first").action or "P0")[1:])
    def observe(self,y=None):
        if self.trace is None or (y is not None and (type(y) is not int or not 0<=y<3)):
            raise ValueError("invalid sensory event")
        w=self.weights
        if y is not None and not self.fixed:
            w=tuple(max(0,min(255,x+32*e*(1 if i%3==y else -1))) for i,(x,e) in enumerate(zip(w,self.trace)))
        if w!=self.weights: self.brain=self.build(w)
        self.weights=w
        self.trace=None
    def snapshot(self):
        return json.dumps(dict(fixed=self.fixed,weights=self.weights,trace=self.trace,state=json.loads(self.brain.checkpoint(self.state))),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if d["fixed"]!=self.fixed or len(d["weights"])!=18 or any(type(x) is not int or not 0<=x<=255 for x in d["weights"]):
            raise ValueError("incompatible predictor snapshot")
        t=d["trace"]
        if t is not None and (len(t)!=18 or any(type(x) is not int or x not in (0,1) for x in t) or sum(t)!=3):
            raise ValueError("invalid sensory trace")
        brain=self.build(d["weights"]); state=brain.restore(json.dumps(d["state"]))
        self.brain,self.state,self.weights,self.trace=brain,state,tuple(d["weights"]),None if t is None else tuple(t)

class PredictiveReference:
    def __init__(self,mode="FULL"):
        if mode not in ("FULL","FIXP","FIXV","PERM","DIRECT"): raise ValueError("invalid mode")
        self.mode=mode
        self.p=Predictor(mode=="FIXP")
        self.r=reader(6 if mode=="DIRECT" else 3,mode=="FIXV")
    def cue(self,c):
        z=self.p.predict(c)
        self.r.tick({f"X{c if self.mode=='DIRECT' else z}":255})
        for _ in range(3): self.r.tick()
        return z
    def greedy(self): return int(self.r.greedy()[1:])
    def emit(self,u,v): return int(self.r.emit(u,v)[1:])
    def observe(self,y=None): self.p.observe(y)
    def feedback(self,r): return self.r.feedback(r)
    def snapshot(self):
        return json.dumps(dict(version="CR4.2-v3",mode=self.mode,p=self.p.snapshot(),r=self.r.snapshot()),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if d["version"]!="CR4.2-v3" or d["mode"]!=self.mode: raise ValueError("incompatible snapshot")
        p=Predictor(self.mode=="FIXP"); r=reader(6 if self.mode=="DIRECT" else 3,self.mode=="FIXV")
        p.restore(d["p"]); r.restore(d["r"])
        self.p,self.r=p,r
