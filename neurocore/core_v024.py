"""NC2.4 experimental composition with sparse exponential correlation readout."""
from dataclasses import dataclass,asdict
from collections import deque
import base64,hashlib,json,math,random
import numpy as np
from .history_reference import memory,ema
from inherited.experiments.neurolab.kernel import Brain,BrainState,NeuronSpec,SynapseSpec,NeuronState

MODES=('FULL','HIST','REACT','LATE','RAW','RLS')
VERSION='NC2.4-exp'

def dump(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def need(ok,msg='invalid state/event'):
    if not ok:raise ValueError(msg)
def tup(x):return tuple(tup(v) for v in x) if isinstance(x,list) else x
def integer(x,lo,hi):return type(x) is int and lo<=x<=hi

def encode(a):return base64.b64encode(np.asarray(a,dtype='<f8').tobytes()).decode('ascii')
def decode(s,shape):
    need(type(s) is str);b=base64.b64decode(s,validate=True);need(len(b)==math.prod(shape)*8)
    a=np.frombuffer(b,dtype='<f8').reshape(shape).copy();need(np.isfinite(a).all());return a

def rows(d):return [[list(k),list(v)] for k,v in sorted(d.items())]
def readrows(data,keycheck):
    out={};need(type(data) is list)
    for k,v in data:
        need(type(k) is list and keycheck(k) and tuple(k) not in out)
        need(type(v) is list and len(v)==3 and all(integer(x,0,255) for x in v) and sum(v)>0)
        out[tuple(k)]=tuple(v)
    return out

@dataclass(frozen=True)
class Config:
    families:tuple
    cues:tuple
    actions:tuple
    depth:int=8
    def __post_init__(self):
        for v,lo,hi in ((self.families,2,2),(self.cues,1,24),(self.actions,2,2)):
            need(type(v) is tuple and lo<=len(v)<=hi and all(type(x) is str and 0<len(x)<=64 for x in v) and len(set(v))==len(v),'config')
        need(integer(self.depth,2,8),'depth')

def network(d):
    m=memory();ns=list(m.neurons)+[NeuronSpec('DX',kind='input',decay=255)]+[NeuronSpec('D'+str(i),decay=255) for i in range(2*d-1)]
    ss=list(m.synapses)+[SynapseSpec('DX' if i==0 else 'D'+str(i-1),'D'+str(i),255) for i in range(2*d-1)]
    return Brain(ns,ss)

class Core:
    def __init__(self,config,seed,mode='FULL'):
        need(type(config) is Config and type(seed) is int and mode in MODES)
        self.config=config;self.mode=mode;self.C=len(config.cues);self.d=2*config.depth+2;self.lam=.995**(1/self.C)
        self.net=network(config.depth) if mode=='FULL' else None
        self.state=self.net.initial() if self.net else None
        self.tick=0;self.learning=True;self.ready=None;self.pending=None
        self.delay=deque([0]*config.depth,maxlen=config.depth);self.latch=None;self.active=[None,None];self.traces=[None,None]
        self.losses=[1.,1.];self.models={};self.predictor={};self.rng=random.Random(seed)
        n=(self.C+1)*self.d;self.w=np.zeros(n);self.P=np.eye(n)*10 if mode=='RLS' else np.zeros(0)
    @property
    def physical_ticks(self):return 2*self.tick
    def gate(self):return int(self.losses[1]<self.losses[0])
    def _step(self,f=None,b=0):
        if self.net:
            inputs={'DX':255*b}
            if f==self.gate():inputs['X'+str(b)]=255
            self.state=self.net.step(self.net.step(self.state,inputs))
        else:
            self.delay.appendleft(b)
            if f is not None:
                if self.mode=='HIST':self.active[f]=b
                elif self.mode in ('RLS','LATE','RAW') and f==self.gate():self.latch=b
        self.tick+=1
    def memory_values(self):
        if self.mode=='REACT':return (0,)*self.config.depth,0
        if self.net:
            l=tuple(2*(self.state.neurons['D'+str(2*i)].output//255)-1 for i in range(self.config.depth))
            a=[self.state.neurons['H'+str(i)].output for i in (0,1)]
            h=2*int(a[1]>a[0])-1 if any(a) else 0
            return l,h
        b=self.active[self.gate()] if self.mode=='HIST' else self.latch
        return tuple(2*x-1 for x in self.delay),0 if b is None else 2*b-1
    def _v(self):
        l,h=self.memory_values();return [1,*l,h,*(h*x for x in l)]
    def _x(self,c,v):
        v=np.asarray(v,dtype=float);x=np.zeros_like(self.w);x[:self.d]=v/4;x[(c+1)*self.d:(c+2)*self.d]=v;return x
    def _score(self,c,v):
        v=np.asarray(v,dtype=float)
        if self.mode=='RLS':return float(self.w@self._x(c,v))
        i=(c+1)*self.d;j=i+self.d
        def shrink(a):return a if self.mode=='RAW' else np.sign(a)*np.maximum(np.abs(a)-.5,0.)
        return float((shrink(self.w[i:j])+shrink(self.w[:self.d])/16)@v)
    def observe(self,event,tick):
        need(type(tick) is int and tick==self.tick+1 and self.ready is None,'tick/ready')
        need(type(event) is tuple and event and event[0] in ('token','cue'),'event')
        if event[0]=='token':
            need(len(event)==3 and event[1] in self.config.families and integer(event[2],0,1),'token')
            f=self.config.families.index(event[1]);b=event[2]
            if self.learning:self.traces[f]=b
            self._step(f,b)
        else:
            need(len(event)==2 and event[1] in self.config.cues and self.pending is None,'cue/pending')
            c=self.config.cues.index(event[1]);self.ready=[c,self._v(),list(self.traces)];self._step()
    def advance(self,n=1):
        need(self.ready is None and integer(n,0,10000),'advance')
        for _ in range(n):self._step()
    def decide(self):
        need(self.ready is not None and self.pending is None,'decision')
        c,v,tr=self.ready;s=self._score(c,v);need(math.isfinite(s),'score');a=int(s>1e-10)
        if self.learning:
            u,z=self.rng.random(),self.rng.random();explored=u<.5
            if explored:a=int(z>=.5)
            self.pending=[c,a,v,tr,explored,None]
        self.ready=None;return self.config.actions[a]
    def predict(self,cue,action):
        need(cue in self.config.cues and action in self.config.actions,'predict')
        c=self.config.cues.index(cue);a=self.config.actions.index(action);h=self.memory_values()[1]
        r=self.predictor.get((c,h,a),(128,)*3);return tuple(x/sum(r) for x in r)
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[5] is None and integer(y,0,2),'consequence')
        c,a,v,tr,explored,_=self.pending;h=v[self.config.depth+1];k=(c,h,a)
        self.predictor[k]=ema(self.predictor.get(k,(128,)*3),y)
        for f,b in enumerate(tr):
            if b is None:continue
            k=(f,b,c,a);r=self.models.get(k,(128,)*3)
            if explored:
                e=sum((p/sum(r)-int(j==y))**2 for j,p in enumerate(r));self.losses[f]+=(e-self.losses[f])/16
            self.models[k]=ema(r,y)
        self.pending[5]=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,_,_,_=self.pending;v=self._v() if self.mode=='LATE' else v
        y=(2*a-1)*r;i=(c+1)*self.d;j=i+self.d
        if self.mode=='RLS':
            x=self._x(c,v);z=self.P[:,:self.d]@x[:self.d]+self.P[:,i:j]@x[i:j]
            den=self.lam+float(x@z);need(math.isfinite(den) and den>0,'RLS denominator')
            self.w+=z*(y-float(self.w@x))/den;self.P-=np.outer(z,z)/den;self.P/=self.lam
        else:
            v=np.asarray(v,dtype=float)
            self.w[:self.d]+=(y*v-self.w[:self.d])/32
            self.w[i:j]+=(y*v-self.w[i:j])/32
        need(np.isfinite(self.w).all() and np.isfinite(self.P).all(),'finite');self.pending=None
    def finish_without_feedback(self):
        need(self.learning and self.pending is not None,'finish');self.pending=None
    def set_learning(self,b):
        need(type(b) is bool and self.pending is None and self.ready is None,'learning switch');self.learning=b
    def parameters(self):
        h=hashlib.sha256();h.update(self.w.tobytes());h.update(self.P.tobytes());h.update(dump([self.losses,rows(self.models),rows(self.predictor)]).encode());return h.hexdigest()
    def inspect(self):
        l,h=self.memory_values();return dict(tick=self.tick,physical_ticks=self.physical_ticks,gate=self.gate(),lag=l,h=h,learning=self.learning,pending=self.pending is not None,reader_bytes=self.w.nbytes+self.P.nbytes,neurons=len(self.net.neurons) if self.net else 0,synapses=len(self.net.synapses) if self.net else 0)
    def lesion(self,which):
        need(self.mode=='FULL' and not self.learning and self.ready is None and self.pending is None and which in ('latch','delay'),'lesion')
        prefix='H' if which=='latch' else 'D';self.state=BrainState(self.state.tick,{k:NeuronState() if k.startswith(prefix) else v for k,v in self.state.neurons.items()})
    def snapshot(self):
        p=dict(version=VERSION,config=asdict(self.config),mode=self.mode,tick=self.tick,kernel=self.net.checkpoint(self.state) if self.net else None,learning=self.learning,ready=self.ready,pending=self.pending,delay=list(self.delay),latch=self.latch,active=self.active,traces=self.traces,losses=self.losses,models=rows(self.models),predictor=rows(self.predictor),w=encode(self.w),P=encode(self.P),rng=self.rng.getstate())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=8*1024*1024,'snapshot size');d=json.loads(s);p=d['payload'];need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)),'checksum')
        t=Core(self.config,0,self.mode);base=json.loads(t.snapshot())['payload'];need(set(p)==set(base) and p['version']==VERSION and p['mode']==self.mode and p['config']==base['config'],'compatibility')
        need(type(p['tick']) is int and p['tick']>=0 and type(p['learning']) is bool);t.tick=p['tick'];t.learning=p['learning']
        if t.net:t.state=t.net.restore(p['kernel']);need(t.state.tick==2*t.tick,'clock')
        else:need(p['kernel'] is None)
        need(len(p['delay'])==self.config.depth and all(integer(x,0,1) for x in p['delay']));t.delay=deque(p['delay'],maxlen=self.config.depth)
        def bit(x):return x is None or integer(x,0,1)
        need(bit(p['latch']));t.latch=p['latch']
        for k in ('active','traces'):
            need(type(p[k]) is list and len(p[k])==2 and all(bit(x) for x in p[k]));setattr(t,k,list(p[k]))
        need(type(p['losses']) is list and len(p['losses'])==2 and all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=2 for x in p['losses']));t.losses=p['losses']
        t.models=readrows(p['models'],lambda k:len(k)==4 and integer(k[0],0,1) and integer(k[1],0,1) and integer(k[2],0,self.C-1) and integer(k[3],0,1))
        t.predictor=readrows(p['predictor'],lambda k:len(k)==3 and integer(k[0],0,self.C-1) and integer(k[1],-1,1) and integer(k[2],0,1))
        t.w=decode(p['w'],t.w.shape);t.P=decode(p['P'],t.P.shape)
        if t.mode=='RLS':need(np.array_equal(t.P,t.P.T),'symmetric covariance');np.linalg.cholesky(t.P)
        else:need(np.max(np.abs(t.w))<=1,'correlation range')
        def valid(c,v,tr):
            return integer(c,0,self.C-1) and type(v) is list and len(v)==self.d and all(integer(x,-1,1) for x in v) and v[0]==1 and v[-self.config.depth:]==[v[self.config.depth+1]*x for x in v[1:self.config.depth+1]] and type(tr) is list and len(tr)==2 and all(bit(x) for x in tr)
        if p['ready'] is not None:
            c,v,tr=p['ready'];need(valid(c,v,tr) and p['pending'] is None);t.ready=p['ready']
        if p['pending'] is not None:
            c,a,v,tr,e,y=p['pending'];need(t.learning and valid(c,v,tr) and integer(a,0,1) and type(e) is bool and (y is None or integer(y,0,2)));t.pending=p['pending']
        t.rng.setstate(tup(p['rng']));need(t.snapshot()==s,'canonical snapshot');self.__dict__.update(t.__dict__)
