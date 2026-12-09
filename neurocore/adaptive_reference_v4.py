"""CR4.3: recency predictor on the v3 neural substrate."""
import json
from .predictive_reference_v3 import Predictor, PredictiveReference, reader

def ema_weight(w,target):
    d=target-w
    return w+(1 if d>=0 else -1)*((abs(d)+4)//8)

class RecencyPredictor(Predictor):
    def observe(self,y=None):
        if self.trace is None or (y is not None and (type(y) is not int or not 0<=y<3)):
            raise ValueError("invalid sensory event")
        w=self.weights
        if y is not None and not self.fixed:
            w=tuple(ema_weight(x,255 if i%3==y else 0) if e else x for i,(x,e) in enumerate(zip(w,self.trace)))
        if w!=self.weights: self.brain=self.build(w)
        self.weights=w
        self.trace=None

class AdaptiveReference(PredictiveReference):
    def __init__(self):
        super().__init__("FULL")
        self.p=RecencyPredictor()
    def scores(self):
        return tuple(self.p.state.neurons[f"P{i}"].output for i in range(3))
    def snapshot(self):
        return json.dumps(dict(version="CR4.3-v4",p=self.p.snapshot(),r=self.r.snapshot()),sort_keys=True,separators=(",",":"))
    def restore(self,s):
        d=json.loads(s)
        if d["version"]!="CR4.3-v4": raise ValueError("incompatible snapshot")
        p=RecencyPredictor(json.loads(d["p"])["fixed"]); r=reader(3)
        p.restore(d["p"]); r.restore(d["r"])
        self.p,self.r=p,r
