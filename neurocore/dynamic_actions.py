"""NC-C3.1 candidate. One recurrent state, dynamic identity-keyed action readers.
No dependency on Nilo or modification of API 1.0. Experimental internal API.
"""
import json, math, hashlib, random
from dataclasses import dataclass, asdict
import numpy as np
from .relative_core import RelativeCore, update
from .core_v024 import Config as BinaryConfig, dump, digest, need, integer, encode, decode, rows, readrows, tup
from .history_reference import ema

VERSION = 'NC-C3.1-dynamic'

def name(x):
    return type(x) is str and 0 < len(x) <= 128

@dataclass(frozen=True)
class DynamicConfig:
    families: tuple
    cues: tuple
    depth: int = 8
    capacity: int = 64
    def __post_init__(self):
        BinaryConfig(self.families,self.cues,('unused0','unused1'),self.depth)
        need(type(self.capacity) is int and self.capacity > 0,'capacity')

class DynamicCore:
    def __init__(self,config,seed):
        need(type(config) is DynamicConfig and type(seed) is int and seed>=0)
        self.config=config
        self.seed=seed
        # The binary policy is never invoked: this object supplies only dynamics,
        # features and encoder; its original value/predictor rows remain empty.
        self.shared=RelativeCore(BinaryConfig(config.families,config.cues,('unused0','unused1'),config.depth),seed,'FULL')
        self.rng=random.Random(seed)
        self.registry={};self.readers={};self.models={};self.predictor={}
        self.ready=None;self.pending=None;self.learning=True;self.revision=0
        self.d=self.shared.d+3;self.C=len(config.cues)
    @property
    def tick(self):return self.shared.tick
    def idle(self):return self.ready is None and self.pending is None
    def register(self,action_id,semantic):
        need(self.idle() and name(action_id) and name(semantic),'register')
        need(action_id not in self.registry and len(self.registry)<self.config.capacity,'identity/capacity')
        self.registry[action_id]=(semantic,True);self.readers[action_id]=np.zeros((self.C+1,self.d));self.revision+=1
    def set_active(self,action_id,active,semantic=None):
        need(self.idle() and type(active) is bool and name(action_id) and action_id in self.registry,'activation')
        old=self.registry[action_id];need(semantic==old[0],'semantic identity')
        if active!=old[1]:self.registry[action_id]=(old[0],active);self.revision+=1
    def active(self):return tuple(sorted(k for k,v in self.registry.items() if v[1]))
    def _x(self,c,v,z):
        f=np.asarray([*v,*(np.asarray(z,dtype=float)/3)],dtype=float)
        x=np.zeros((self.C+1,self.d));x[0]=f/4;x[c+1]=f;return x
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue');a=self._available(available);v=self.shared._v();z=self.shared._z(v)
        x=self._x(self.config.cues.index(cue),v,z)
        return {k:float(np.sum(self.readers[k]*x)) for k in a}
    def _available(self,available):
        if available is None:return self.active()
        need(type(available) is tuple and all(name(x) for x in available) and len(set(available))==len(available),'mask')
        need(all(x in self.registry and self.registry[x][1] for x in available),'unavailable')
        return tuple(sorted(available))
    def observe(self,event,tick):
        need(type(event) is tuple and len(event) in (2,3) and self.ready is None and type(tick) is int and tick==self.tick+1,'observe')
        if event[0]=='token':
            self.shared.observe(event,tick)
        else:
            need(event[0]=='cue' and len(event)==2 and event[1] in self.config.cues and self.pending is None,'cue')
            self.ready=[self.config.cues.index(event[1]),self.shared._v(),list(self.shared.traces)]
            self.shared.advance(1)
    def advance(self,n=1):
        need(self.ready is None,'ready');self.shared.advance(n)
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None,'decide');ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;z=self.shared._z(v).tolist();x=self._x(c,v,z)
        explored=False
        if len(ids)==1:a=ids[0]
        else:
            a=max(ids,key=lambda k:float(np.sum(self.readers[k]*x)))
            if self.learning:
                u,b=self.rng.random(),self.rng.random();explored=u<.5
                if explored:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,explored,None,z]
        self.ready=None;return a
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[5] is None and integer(y,0,2),'consequence')
        c,a,v,tr,explored,_,z=self.pending
        key=(c,v[self.config.depth+1],a);self.predictor[key]=ema(self.predictor.get(key,(128,)*3),y)
        errors=[]
        for f,b in enumerate(tr):
            if b is None:continue
            key=(f,b,c,a);r=self.models.get(key,(128,)*3)
            if explored:errors.append(sum((p/sum(r)-int(j==y))**2 for j,p in enumerate(r)))
            self.models[key]=ema(r,y)
        delta=errors[0]-errors[1] if len(errors)==2 else None
        self.shared.losses=update(self.shared.losses,delta)
        # Same predictive encoder SGD as PredictiveCore.consequence, on captured v.
        x,h,p=self.shared._encode(v);e=p.copy();e[y]-=1
        dh=(self.shared.V.T@e)*(1-h*h)
        self.shared.V-=.05*np.outer(e,h);self.shared.c-=.05*e
        self.shared.W-=.05*np.outer(dh,x);self.shared.b-=.05*dh
        need(all(np.isfinite(q).all() for q in (self.shared.W,self.shared.V,self.shared.b,self.shared.c)),'finite')
        self.pending[5]=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,tr,explored,y,z=self.pending;x=self._x(c,v,z);w=self.readers[a]
        w+=.5*(r-float(np.sum(w*x)))*x/float(np.sum(x*x));need(np.isfinite(w).all(),'finite')
        self.pending=None
    def finish_without_feedback(self):
        need(self.learning and self.pending is not None,'finish');self.pending=None
    def set_learning(self,enabled):
        need(self.idle() and type(enabled) is bool,'learning');self.shared.set_learning(enabled);self.learning=enabled
    def representation(self):return tuple(map(float,self.shared.representation()))
    def memory_values(self):return self.shared.memory_values()
    def predict(self,cue,action):
        need(cue in self.config.cues and name(action) and action in self.registry,'predict')
        r=self.predictor.get((self.config.cues.index(cue),self.memory_values()[1],action),(128,)*3);return tuple(x/sum(r) for x in r)
    def parameter_digest(self):
        return digest(dump([self.shared.parameters(),{k:encode(v) for k,v in self.readers.items()},rows(self.models),rows(self.predictor)]))
    def snapshot(self):
        p=dict(version=VERSION,config=asdict(self.config),seed=self.seed,shared=self.shared.snapshot(),rng=self.rng.getstate(),registry=self.registry,revision=self.revision,readers={k:encode(v) for k,v in self.readers.items()},models=rows(self.models),predictor=rows(self.predictor),ready=self.ready,pending=self.pending,learning=self.learning)
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=8*1024*1024,'snapshot size');d=json.loads(s);p=d['payload'];need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)))
            t=DynamicCore(self.config,p['seed']);base=json.loads(t.snapshot())['payload']
            need(set(p)==set(base) and p['version']==VERSION and p['config']==base['config'])
            t.shared.restore(p['shared']);need(t.shared.seed==t.seed and t.shared.ready is None and t.shared.pending is None and not t.shared.models and not t.shared.predictor and not np.any(t.shared.w) and not np.any(t.shared.extra),'shared policy')
            need(type(p['learning']) is bool and p['learning']==t.shared.learning);t.learning=p['learning']
            reg=p['registry'];need(type(reg) is dict and len(reg)<=self.config.capacity and set(reg)==set(p['readers']))
            for k,v in reg.items():
                need(name(k) and type(v) is list and len(v)==2 and name(v[0]) and type(v[1]) is bool,'registry');t.registry[k]=tuple(v);t.readers[k]=decode(p['readers'][k],(t.C+1,t.d))
            need(type(p['revision']) is int and p['revision']>=len(reg));t.revision=p['revision']
            def action(a):return name(a) and a in reg
            t.models=readrows(p['models'],lambda k:len(k)==4 and integer(k[0],0,1) and integer(k[1],0,1) and integer(k[2],0,t.C-1) and action(k[3]))
            t.predictor=readrows(p['predictor'],lambda k:len(k)==3 and integer(k[0],0,t.C-1) and integer(k[1],-1,1) and action(k[2]))
            def valid(c,v,tr):
                n=t.config.depth
                return integer(c,0,t.C-1) and type(v) is list and len(v)==t.shared.d and all(integer(x,-1,1) for x in v) and v[0]==1 and v[-n:]==[v[n+1]*x for x in v[1:n+1]] and type(tr) is list and len(tr)==2 and all(x is None or integer(x,0,1) for x in tr)
            if p['ready'] is not None:
                c,v,tr=p['ready'];need(valid(c,v,tr) and p['pending'] is None);t.ready=p['ready']
            if p['pending'] is not None:
                c,a,v,tr,e,y,z=p['pending'];need(t.learning and valid(c,v,tr) and action(a) and reg[a][1] and type(e) is bool and (y is None or integer(y,0,2)) and type(z) is list and all(integer(x,-1,1) for x in z) and sorted(z)==[-1,-1,1]);t.pending=p['pending']
            t.rng.setstate(tup(p['rng']));need(t.snapshot()==s,'canonical snapshot');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid snapshot') from exc
