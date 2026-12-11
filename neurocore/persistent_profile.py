"""NC2.2 experimental profile. E01 latch, CR7 EMA, CR8 gate, shared NC2.1 RLS."""
import hashlib,json,random
from collections import deque
import numpy as np
from .history_reference import memory,ema
from inherited.experiments.neurolab.kernel import BrainState,NeuronState

MODES=('FULL','HIST','FIFO8','REACT','FIXG','NULL','NOREPLAY')
LATCH=('FULL','FIXG','NULL','NOREPLAY')
def dump(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(x):return hashlib.sha256(dump(x).encode()).hexdigest()
def need(b):
    if not b:raise ValueError('invalid state or operation')
def tup(x):return tuple(tup(v) for v in x) if isinstance(x,list) else x
def rows(d):return [[list(k),list(v)] for k,v in sorted(d.items())]
def unrows(d,n):
    out={}
    for k,v in d:
        need(len(k)==n and all(type(x) is int for x in k) and len(v)==3 and all(type(x) is int and 0<=x<=255 for x in v) and sum(v)>0 and tuple(k) not in out)
        out[tuple(k)]=tuple(v)
    return out

class PersistentProfile:
    def __init__(self,mode='FULL',seed=0):
        need(mode in MODES and type(seed) is int)
        self.mode=mode;self.brain=memory() if mode in LATCH else None
        self.state=self.brain.initial() if self.brain else None
        self.tick=0;self.physical_ticks=0;self.learning=True
        self.active=[None,None];self.fifo=deque(maxlen=8);self.traces=[None,None]
        self.losses=[1.,1.];self.models={};self.predictor={}
        self.w=np.zeros(4);self.P=np.eye(4)*10
        self.reservoir=[];self.seen=0
        self.rng=random.Random(seed);self.replay_rng=random.Random(seed+2000000);self.store_rng=random.Random(seed+3000000)
        self.q=None;self.pending=None
    def gate(self):return 0 if self.mode=='FIXG' else int(self.losses[1]<self.losses[0])
    def _step(self,inputs=None):
        if self.brain:self.state=self.brain.step(self.state,inputs)
        self.physical_ticks+=1
    def observe(self,event,tick=None):
        need(self.q is None and isinstance(event,(tuple,list)) and len(event)==2 and all(type(v) is int and v in (0,1) for v in event))
        need(tick is None or type(tick) is int and tick==self.tick+1)
        f,b=event
        if self.learning:self.traces[f]=b
        if self.mode=='HIST':self.active[f]=b
        if self.mode=='FIFO8':self.fifo.append((f,b))
        self._step({f'X{b}':255} if self.brain and f==self.gate() else None);self._step();self.tick+=1
    def advance(self,n=1):
        need(self.q is None and type(n) is int and 0<=n<=1024)
        for _ in range(n):self._step();self._step();self.tick+=1
    def h(self):
        b=None
        if self.brain:
            v=[self.state.neurons[f'H{i}'].output for i in range(3)]
            if any(v):b=max(range(3),key=lambda i:v[i])
        elif self.mode=='HIST':b=self.active[self.gate()]
        elif self.mode=='FIFO8':b=next((b for f,b in reversed(self.fifo) if f==self.gate()),None)
        return 2*b-1 if b in (0,1) else 0
    def query(self,q):
        need(self.pending is None and self.q is None and type(q) is int and q in (-1,0,1))
        self._step();self.tick+=1;self.q=q
    def features(self,q):
        h=self.h();return np.array((1.,h,q,h*q),dtype=float)
    def predict(self,q,a):
        need(type(q) is int and q in (-1,0,1) and type(a) is int and a in (0,1))
        v=self.predictor.get((self.h(),q,a),(128,)*3);return tuple(x/sum(v) for x in v)
    def decide(self):
        need(self.q is not None and self.pending is None)
        q=self.q;x=self.features(q);a=int(float(self.w@x)>1e-10)
        if self.learning:
            u,v=self.rng.random(),self.rng.random();explored=u<.5
            if explored:a=int(v>=.5)
            self.pending=[q,a,x.tolist(),list(self.traces),explored,None]
        self.q=None;return a
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[5] is None and type(y) is int and y in (0,1,2))
        q,a,x,tr,explored,_=self.pending
        key=(int(x[1]),q,a);self.predictor[key]=ema(self.predictor.get(key,(128,)*3),y)
        for f,b in enumerate(tr):
            if b is None:continue
            k=(f,b,q,a);v=self.models.get(k,(128,)*3)
            if explored:
                e=sum((p/sum(v)-int(j==y))**2 for j,p in enumerate(v))
                self.losses[f]+=(e-self.losses[f])/16
            self.models[k]=ema(v,y)
        self.pending[5]=y
    def _update(self,x,y):
        x=np.array(x,dtype=float);v=self.P@x;den=.995+x@v;need(np.isfinite(den) and den>0)
        self.w=self.w+v/den*(y-self.w@x);p=(self.P-np.outer(v/den,v))/.995;self.P=(p+p.T)*.5
        need(np.isfinite(self.w).all() and np.isfinite(self.P).all())
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and type(r) is int and r in (-1,0,1))
        q,a,x,_,_,_=self.pending;y=(2*a-1)*r
        self._update(x,y)
        candidates=[z for z in self.reservoir if (z[2]==0)!=(q==0)]
        z=self.replay_rng.choice(candidates) if candidates else (x,y,q)
        if self.mode=='NOREPLAY':z=(x,y,q)
        self._update(z[0],z[1])
        self.seen+=1;entry=(x,y,q)
        if len(self.reservoir)<64:self.reservoir.append(entry)
        else:
            j=self.store_rng.randrange(self.seen)
            if j<64:self.reservoir[j]=entry
        self.pending=None
    def finish_without_feedback(self):
        need(self.learning and self.pending is not None);self.pending=None
    def set_learning(self,b):
        need(type(b) is bool and self.pending is None and self.q is None);self.learning=b
    def parameters(self):return sha([self.w.tolist(),self.P.tolist(),self.losses,rows(self.models),rows(self.predictor),self.reservoir,self.seen])
    def lesion_memory(self):
        need(self.brain is not None and not self.learning and self.pending is None)
        self.state=BrainState(self.state.tick,{k:NeuronState() for k in self.state.neurons})
    def snapshot(self):
        p=dict(version='NC2.2-exp',mode=self.mode,kernel=self.brain.checkpoint(self.state) if self.brain else None,tick=self.tick,physical_ticks=self.physical_ticks,learning=self.learning,active=self.active,fifo=list(self.fifo),traces=self.traces,losses=self.losses,models=rows(self.models),predictor=rows(self.predictor),w=self.w.tolist(),P=self.P.tolist(),reservoir=self.reservoir,seen=self.seen,rng=self.rng.getstate(),replay_rng=self.replay_rng.getstate(),store_rng=self.store_rng.getstate(),q=self.q,pending=self.pending)
        return dump(dict(payload=p,sha256=sha(p)))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=262144);d=json.loads(s);p=d['payload'];need(set(d)=={'payload','sha256'} and d['sha256']==sha(p))
        t=PersistentProfile(self.mode,0);base=json.loads(t.snapshot())['payload'];need(set(p)==set(base) and p['version']==base['version'] and p['mode']==self.mode)
        for k in ('tick','physical_ticks','seen'):need(type(p[k]) is int and p[k]>=0);setattr(t,k,p[k])
        need(type(p['learning']) is bool);t.learning=p['learning']
        if t.brain:t.state=t.brain.restore(p['kernel']);need(t.state.tick==t.physical_ticks)
        else:need(p['kernel'] is None)
        for k in ('active','traces'):need(len(p[k])==2 and all(v is None or type(v) is int and v in (0,1) for v in p[k]));setattr(t,k,list(p[k]))
        need(len(p['fifo'])<=8 and all(len(v)==2 and all(type(x) is int and x in (0,1) for x in v) for v in p['fifo']));t.fifo=deque((tuple(v) for v in p['fifo']),maxlen=8)
        need(len(p['losses'])==2 and all(type(x) in (int,float) and np.isfinite(x) and 0<=x<=2 for x in p['losses']));t.losses=list(p['losses'])
        t.models=unrows(p['models'],4);t.predictor=unrows(p['predictor'],3)
        need(all(f in (0,1) and b in (0,1) and q in (-1,0,1) and a in (0,1) for f,b,q,a in t.models) and all(h in (-1,0,1) and q in (-1,0,1) and a in (0,1) for h,q,a in t.predictor))
        t.w=np.array(p['w'],dtype=float);t.P=np.array(p['P'],dtype=float);need(t.w.shape==(4,) and t.P.shape==(4,4) and np.isfinite(t.w).all() and np.isfinite(t.P).all() and np.array_equal(t.P,t.P.T) and min(np.linalg.eigvalsh(t.P))>0)
        def validx(x,q):return len(x)==4 and x[0]==1 and x[1] in (-1,0,1) and x[2]==q and x[3]==x[1]*q
        need(len(p['reservoir'])==min(64,t.seen) and all(q in (-1,0,1) and y in (-1,0,1) and validx(x,q) for x,y,q in p['reservoir']));t.reservoir=p['reservoir']
        for k in ('rng','replay_rng','store_rng'):getattr(t,k).setstate(tup(p[k]))
        need(p['q'] is None or type(p['q']) is int and p['q'] in (-1,0,1));t.q=p['q']
        if p['pending'] is not None:
            q,a,x,tr,e,y=p['pending'];need(t.learning and t.q is None and q in (-1,0,1) and a in (0,1) and validx(x,q) and len(tr)==2 and all(b is None or b in (0,1) for b in tr) and type(e) is bool and y in (None,0,1,2));t.pending=p['pending']
        need(t.snapshot()==dump(d));self.__dict__.update(t.__dict__)
