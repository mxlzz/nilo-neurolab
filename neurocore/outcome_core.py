"""NC-B1 separate internal outcome-value component; no API1 changes."""
import json, random, math
from dataclasses import asdict
from .dynamic_actions import DynamicCore, DynamicConfig, name
from .core_v024 import need, integer, dump, digest, rows, readrows, tup
from .history_reference import ema

VERSION = 'NC-B1'
PRIOR = (128,)*3

class Values:
    def _init_values(self,arm):
        need(arm in ('F','T','I','D'),'arm')
        self.arm=arm;self.u=[0.,0.,0.];self.by_id={};self.q={}
    def _register_value(self,a):
        if self.arm=='I':self.by_id[a]=[0.,0.,0.]
    def _value(self,c,h,a):
        if self.arm=='D':return self.q.get((c,h,a),0.)
        p=self.predictor.get((c,h,a),PRIOR)
        u=self.by_id[a] if self.arm=='I' else self.u
        return sum(x*v for x,v in zip(p,u))/sum(p)
    def _scores(self,c,h,ids):
        return {a:self._value(c,h,a) for a in ids}
    def _choose(self,c,h,ids):
        a=max(ids,key=lambda k:self._value(c,h,k));e=False
        if self.learning and len(ids)>1:
            x,b=self.rng.random(),self.rng.random();e=x<.5
            if e:a=ids[int(b*len(ids))]
        return a,e
    def _learn(self,c,h,a,y,r):
        if self.arm=='D':
            k=(c,h,a);v=self.q.get(k,0.);self.q[k]=v+(r-v)/8
        elif y is not None:
            u=self.by_id[a] if self.arm=='I' else self.u
            u[y]+=(r-u[y])/8
    def _values(self):
        return dict(u=self.u,by_id=self.by_id,q=[[list(k),v] for k,v in sorted(self.q.items())])
    def _read_values(self,p):
        def valid(x):return type(x) in (int,float) and math.isfinite(x) and -1<=x<=1
        def triple(x):return type(x) is list and len(x)==3 and all(valid(v) for v in x)
        need(set(p)=={'u','by_id','q'} and triple(p['u']),'values')
        need(type(p['by_id']) is dict and set(p['by_id'])==(set(self.registry) if self.arm=='I' else set()),'by_id')
        need(all(triple(u) for u in p['by_id'].values()),'utility')
        need(type(p['q']) is list and (self.arm=='D' or not p['q']),'q')
        q={}
        for k,v in p['q']:
            need(type(k) is list and len(k)==3 and integer(k[0],0,len(self.config.cues)-1) and integer(k[1],-1,1) and name(k[2]) and k[2] in self.registry and valid(v) and tuple(k) not in q,'q row')
            q[tuple(k)]=v
        if self.arm in ('I','D'):need(p['u']==[0.,0.,0.],'unused utility')
        self.u=p['u'];self.by_id=p['by_id'];self.q=q
    def predict_at(self,c,h,a):
        p=self.predictor.get((c,h,a),PRIOR);return tuple(x/sum(p) for x in p)

class OutcomeCore(Values,DynamicCore):
    def __init__(self,config,seed,arm='F'):
        need(arm in ('F','I'),'neural arm')
        DynamicCore.__init__(self,config,seed);self._init_values(arm)
    def register(self,a,semantic):
        super().register(a,semantic);self._register_value(a)
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue')
        return self._scores(self.config.cues.index(cue),self.memory_values()[1],self._available(available))
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None,'decide')
        ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;a,e=self._choose(c,v[self.config.depth+1],ids)
        if self.learning:self.pending=[c,a,v,tr,e,None,self.shared._z(v).tolist()]
        self.ready=None;return a
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,tr,e,y,z=self.pending;self._learn(c,v[self.config.depth+1],a,y,r);self.pending=None
    def parameter_digest(self):
        return digest(dump([DynamicCore.parameter_digest(self),self.arm,self._values()]))
    def snapshot(self):
        p=dict(version=VERSION,arm=self.arm,base=DynamicCore.snapshot(self),values=self._values())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=16*1024*1024,'snapshot size')
            d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','arm','base','values'} and p['version']==VERSION and p['arm']==self.arm,'snapshot')
            t=OutcomeCore(self.config,self.seed,self.arm);DynamicCore.restore(t,p['base'])
            need(not any(v.any() for v in t.readers.values()),'unused reader')
            t._read_values(p['values']);need(t.snapshot()==s,'canonical')
            self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid outcome snapshot') from exc

class TabularCore(Values):
    def __init__(self,config,seed,arm='T'):
        need(type(config) is DynamicConfig and type(seed) is int and seed>=0 and arm in ('T','D'),'table config')
        self.config=config;self.seed=seed;self._init_values(arm)
        self.rng=random.Random(seed);self.registry={};self.revision=0;self.predictor={}
        self.h=0;self.tick=0;self.ready=None;self.pending=None;self.learning=True
    idle=DynamicCore.idle
    active=DynamicCore.active
    _available=DynamicCore._available
    set_active=DynamicCore.set_active
    def register(self,a,semantic):
        need(self.idle() and name(a) and name(semantic) and a not in self.registry and len(self.registry)<self.config.capacity,'register')
        self.registry[a]=(semantic,True);self.revision+=1
    def observe(self,event,tick):
        need(type(event) is tuple and len(event) in (2,3) and self.ready is None and type(tick) is int and tick==self.tick+1,'observe')
        if event[0]=='token':
            need(len(event)==3 and event[1] in self.config.families and integer(event[2],0,1),'token')
            self.h=2*event[2]-1
        else:
            need(event[0]=='cue' and len(event)==2 and event[1] in self.config.cues and self.pending is None,'cue')
            self.ready=[self.config.cues.index(event[1]),self.h]
        self.tick=tick
    def advance(self,n=1):
        need(self.ready is None and integer(n,0,10000),'advance');self.tick+=n
    def memory_values(self):return (),self.h
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue')
        return self._scores(self.config.cues.index(cue),self.h,self._available(available))
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None,'decide')
        ids=self._available(available)
        if not ids:self.ready=None;return None
        c,h=self.ready;a,e=self._choose(c,h,ids)
        if self.learning:self.pending=[c,h,a,e,None]
        self.ready=None;return a
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[4] is None and integer(y,0,2),'consequence')
        c,h,a,e,_=self.pending;k=(c,h,a)
        self.predictor[k]=ema(self.predictor.get(k,PRIOR),y);self.pending[4]=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,h,a,e,y=self.pending;self._learn(c,h,a,y,r);self.pending=None
    finish_without_feedback=DynamicCore.finish_without_feedback
    def parameter_digest(self):return digest(dump([self.arm,rows(self.predictor),self._values()]))
    def snapshot(self):
        p=dict(version=VERSION,arm=self.arm,config=asdict(self.config),seed=self.seed,rng=self.rng.getstate(),registry=self.registry,revision=self.revision,predictor=rows(self.predictor),h=self.h,tick=self.tick,ready=self.ready,pending=self.pending,learning=self.learning,values=self._values())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=16*1024*1024,'snapshot size')
            d=json.loads(s);p=d['payload'];t=TabularCore(self.config,p['seed'],self.arm)
            b=json.loads(t.snapshot())['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)==set(b) and p['config']==b['config'] and p['version']==VERSION and p['arm']==self.arm,'snapshot')
            reg=p['registry'];need(type(reg) is dict and len(reg)<=self.config.capacity,'registry')
            for a,v in reg.items():
                need(name(a) and type(v) is list and len(v)==2 and name(v[0]) and type(v[1]) is bool,'identity');t.registry[a]=tuple(v)
            need(type(p['revision']) is int and p['revision']>=len(reg) and integer(p['h'],-1,1) and type(p['tick']) is int and p['tick']>=0 and type(p['learning']) is bool,'state')
            t.revision=p['revision'];t.h=p['h'];t.tick=p['tick'];t.learning=p['learning']
            def key(k):return len(k)==3 and integer(k[0],0,len(self.config.cues)-1) and integer(k[1],-1,1) and name(k[2]) and k[2] in reg
            t.predictor=readrows(p['predictor'],key);t._read_values(p['values'])
            if p['ready'] is not None:
                c,h=p['ready'];need(integer(c,0,len(self.config.cues)-1) and integer(h,-1,1) and p['pending'] is None,'ready');t.ready=p['ready']
            if p['pending'] is not None:
                c,h,a,e,y=p['pending'];need(t.learning and key((c,h,a)) and reg[a][1] and type(e) is bool and (y is None or integer(y,0,2)),'pending');t.pending=p['pending']
            t.rng.setstate(tup(p['rng']));need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid table snapshot') from exc
