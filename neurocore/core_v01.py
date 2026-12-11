"""NeuroCore 0.1 candidate: engineering adapter over E01/CR3 and CR7 EMA."""
from dataclasses import asdict, dataclass
import hashlib, json, random
from .plastic_reference import PlasticReference, NeuronSpec, SynapseSpec
from .history_reference import ema

VERSION="NC1-0.1"
def dump(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x):
    return hashlib.sha256(dump(x).encode()).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def ints(x,n,lo,hi):
    return isinstance(x,(tuple,list)) and len(x)==n and all(type(v) is int and lo<=v<=hi for v in x)
def tuples(x):
    return tuple(tuples(v) for v in x) if isinstance(x,list) else x

@dataclass(frozen=True)
class Config:
    neurons: tuple
    synapses: tuple
    actions: tuple
    plastic: tuple
    predictor: bool=True
    exploration: str="cr3"
    def __post_init__(self):
        require(all(type(v) is tuple for v in (self.neurons,self.synapses,self.actions,self.plastic)),"immutable config")
        require(0<len(self.neurons)<=128 and 0<len(self.synapses)<=512,"topology limit")
        require(all(type(v) is NeuronSpec for v in self.neurons) and all(type(v) is SynapseSpec for v in self.synapses),"specs")
        require(len(self.actions)==2 and len(set(self.actions))==2 and all(type(v) is str for v in self.actions),"actions")
        require(type(self.predictor) is bool and self.exploration in ("cr3","uniform"),"mode")
    @property
    def channels(self):
        return tuple(n.id for n in self.neurons if n.kind=="input")

class Core:
    def __init__(self,config,seed):
        require(type(config) is Config and type(seed) is int,"config/seed")
        self._config=config
        self._core=PlasticReference(config.neurons,config.synapses,config.actions,config.plastic)
        require(bool(config.channels),"inputs")
        self._rng=random.Random(seed)
        self._config_hash=digest(asdict(config))
        self._learning=True
        self._obs=None
        self._ready=False
        self._key=None
        self._consequence=False
        self._rows={}
    @property
    def config(self): return self._config
    @property
    def tick(self): return self._core._state.tick
    @property
    def weights(self): return self._core.weights
    def _vector(self,event):
        require(type(event) is dict and set(event)<=set(self.config.channels),"channels")
        require(all(type(v) is int and 0<=v<=255 for v in event.values()),"byte input")
        return tuple(event.get(c,0) for c in self.config.channels)
    def observe(self,event,tick):
        require(type(tick) is int and tick==self.tick+1,"tick order")
        v=self._vector(event)
        self._core.tick(event)
        self._obs=v
        self._ready=True
    def advance(self,n=1):
        require(type(n) is int and 0<=n<=10000,"advance")
        for _ in range(n): self._core.tick()
    def decide(self):
        require(self._ready and self._core.pending is None,"decision order")
        if self._learning:
            u,v=self._rng.random(),self._rng.random()
            a=self._core.emit(0. if self.config.exploration=="uniform" else u,v)
            self._key=(self._obs,a)
            self._consequence=False
        else: a=self._core.greedy()
        self._ready=False
        return a
    def consequence(self,y):
        require(self.config.predictor and self._core.pending is not None and not self._consequence,"consequence order")
        require(type(y) is int and 0<=y<3,"outcome")
        require(self._key in self._rows or len(self._rows)<256,"predictor capacity")
        self._rows[self._key]=ema(self._rows.get(self._key,(128,)*3),y)
        self._consequence=True
    def predict(self,event,action):
        require(self.config.predictor and action in self.config.actions,"prediction")
        row=self._rows.get((self._vector(event),action),(128,)*3)
        return tuple(x/sum(row) for x in row)
    def feedback(self,r=None):
        if r is None:return
        require(self._learning and self._core.pending is not None and type(r) is int and r in (-1,0,1),"feedback")
        self._core.feedback(r)
        self._key=None
        self._consequence=False
    def finish_without_feedback(self):
        require(self._learning and self._core.pending is not None,"no pending")
        self._core.e=(0,)*len(self._core.e)
        self._core.pending=None
        self._key=None
        self._consequence=False
    def set_learning(self,enabled):
        require(type(enabled) is bool and self._core.pending is None,"learning switch")
        self._learning=enabled
    def inspect(self):
        return dict(activity=self._core.inspect(),weights=list(self.weights),rows=[[list(v),a,list(w)] for (v,a),w in sorted(self._rows.items())],pending=self._core.pending,learning=self._learning)
    def snapshot(self):
        p=dict(version=VERSION,config=asdict(self.config),config_hash=self._config_hash,core=json.loads(self._core.snapshot()),rng=self._rng.getstate(),learning=self._learning,obs=self._obs,ready=self._ready,key=self._key,consequence=self._consequence,rows=self.inspect()["rows"])
        return dump(dict(payload=p,sha256=digest(p)))
    def restore(self,text):
        require(type(text) is str and len(text.encode())<=262144,"snapshot size")
        d=json.loads(text)
        require(type(d) is dict and set(d)=={"payload","sha256"},"envelope")
        p=d["payload"]
        require(digest(p)==d["sha256"] and type(p) is dict and set(p)=={"version","config","config_hash","core","rng","learning","obs","ready","key","consequence","rows"},"snapshot checksum/fields")
        require(p["version"]==VERSION and p["config_hash"]==self._config_hash and digest(p["config"])==self._config_hash,"snapshot config")
        tmp=Core(self.config,0)
        require(all(type(p[k]) is bool for k in ("learning","ready","consequence")),"flags")
        n=len(self.config.channels)
        require(p["obs"] is None or ints(p["obs"],n,0,255),"obs")
        require(not p["ready"] or p["obs"] is not None,"ready")
        c=p["core"]
        require(type(c) is dict and type(c.get("kernel")) is dict,"core")
        k=c["kernel"]
        require(set(k)=={"version","configuration_hash","tick","neurons"} and type(k["version"]) is int and type(k["tick"]) is int and k["tick"]>=0 and type(k["neurons"]) is dict,"kernel")
        require(all(type(v) is dict and set(v)=={"state","output"} and ints(list(v.values()),2,0,255) for v in k["neurons"].values()),"neurons")
        tmp._core.restore(dump(c))
        a=tmp._core.pending
        key=p["key"]
        if a is None: require(key is None and not p["consequence"],"pending key")
        else:
            require(p["learning"] and type(key) is list and len(key)==2 and ints(key[0],n,0,255) and key[1]==a,"pending key")
            require(all(not e or tmp._core._base[i].target==a for i,e in zip(tmp._core._indices,tmp._core.e)),"eligibility target")
        require(not p["consequence"] or self.config.predictor,"predictor flag")
        rows=p["rows"]
        require(type(rows) is list and len(rows)<=256 and (self.config.predictor or not rows),"rows")
        for row in rows:
            require(type(row) is list and len(row)==3 and ints(row[0],n,0,255) and row[1] in self.config.actions and ints(row[2],3,0,255) and sum(row[2])>0,"row")
            kk=(tuple(row[0]),row[1])
            require(kk not in tmp._rows,"duplicate row")
            tmp._rows[kk]=tuple(row[2])
        require(not p["consequence"] or (tuple(key[0]),key[1]) in tmp._rows,"missing consequence")
        rng=p["rng"]
        require(type(rng) is list and len(rng)==3 and type(rng[0]) is int and rng[0]==3 and ints(rng[1],625,0,2**32-1) and rng[1][-1]<=624 and rng[2] is None,"rng")
        tmp._rng.setstate(tuples(rng))
        tmp._learning=p["learning"]
        tmp._ready=p["ready"]
        tmp._obs=None if p["obs"] is None else tuple(p["obs"])
        tmp._key=None if key is None else (tuple(key[0]),key[1])
        tmp._consequence=p["consequence"]
        require(tmp.snapshot()==dump(d),"noncanonical state")
        self.__dict__.update(tmp.__dict__)

def demo_config(n=4,exploration="cr3"):
    ns=tuple(NeuronSpec("X"+str(i),kind="input",decay=255) for i in range(n))+tuple(NeuronSpec(x,decay=255) for x in ("D0","D1","R","S"))
    ss=tuple(SynapseSpec("X"+str(i),a,128) for i in range(n) for a in ("D0","D1"))+(SynapseSpec("X0","R",255),SynapseSpec("R","S",255),SynapseSpec("S","R",255))
    return Config(ns,ss,("D0","D1"),tuple(range(2*n)),True,exploration)

def demo():
    c=Core(demo_config(),7)
    for _ in range(32):
        c.observe({"X0":255},c.tick+1);c.advance()
        a=c.decide();c.consequence(int(a[-1]));c.feedback(1 if a=="D1" else -1)
    c.set_learning(False);c.observe({"X0":255},c.tick+1);c.advance()
    a=c.decide();peer=Core(c.config,0);peer.restore(c.snapshot())
    assert peer.snapshot()==c.snapshot()
    print(dump(dict(action=a,prediction=c.predict({"X0":255},a),tick=c.tick,weights=c.weights)))
if __name__=="__main__":demo()
