"""CR9.0: synaptic selection of recurrent activity; CR7 value and EMA."""
import json
from .history_reference import HistoryReference, ema
from inherited.experiments.neurolab.kernel import Brain, NeuronSpec, SynapseSpec, NeuronState

MODES=('FULL','TAB','FIXG','PERM','FIXVAL','HIST')
def network(w):
    ns=[NeuronSpec('R',kind='input',decay=255)]
    ss=[]
    for f in range(3):
        for b in range(2):
            x,h,o=f'X{f}{b}',f'H{f}{b}',f'H{f}{1-b}'
            ns.extend((NeuronSpec(x,kind='input',decay=255),NeuronSpec(h,decay=255)))
            ss.extend((SynapseSpec(h,h,255),SynapseSpec(x,h,255),SynapseSpec(x,o,255,'inh'),SynapseSpec('R',h,255,'inh'),SynapseSpec(h,f'P{f}',255)))
        ns.extend((NeuronSpec(f'P{f}',decay=255),NeuronSpec(f'G{f}',decay=255)))
    ss.extend(SynapseSpec(f'P{f}',f'G{f}',w[f]) for f in range(3))
    return Brain(ns,ss)

def plastic(w,t):
    d=t-w
    return w+(1 if d>0 else -1)*max(1,abs(d)//16) if d else w

class SynapticHistory(HistoryReference):
    def __init__(self,variant='FULL'):
        if variant not in MODES:raise ValueError('variant')
        super().__init__('TAB')
        self.variant=variant;self.models={};self.count=0;self.explored=False
        self.net=None if variant in ('TAB','HIST') else network((128,)*3)
        self.activity=self.net.initial() if self.net else None
        self.symbols=[None]*3 if self.net is None else None
        self.symbol_weights=(128,)*3 if self.net is None else None
    @property
    def weights(self):
        return tuple(s.weight for s in self.net.synapses[-3:]) if self.net else self.symbol_weights
    def _tick(self,inputs=None):
        if self.net:self.activity=self.net.step(self.activity,inputs)
    def _ticks(self,n):
        for _ in range(n):self._tick()
    def bits(self):
        if self.net is None:return tuple(self.symbols)
        return tuple(next((b for b in range(2) if self.activity.neurons[f'H{f}{b}'].output),None) for f in range(3))
    def read(self):
        bits=self.bits()
        g=[self.activity.neurons[f'G{f}'].output for f in range(3)] if self.net else [w if b is not None else 0 for w,b in zip(self.weights,bits)]
        if not any(g):return -1,None
        f=max(range(3),key=lambda i:g[i]);return f,bits[f]
    def _set_weights(self,w):
        if self.net:
            if tuple(w)!=self.weights:self.net=network(w)
        else:self.symbol_weights=tuple(w)
        self._ticks(2)
    def write(self,b):raise ValueError('external write unavailable')
    def token(self,t):
        if self.open is not None or type(t) is not int or t not in range(6) or self.count>=6:raise ValueError('token')
        f,b=divmod(t,2)
        if self.net:self._tick({f'X{f}{b}':255});self._ticks(3)
        else:self.symbols[f]=b
        self.count+=1
    def cue(self,c):
        if self.open is not None or type(c) is not int or c not in range(7) or (self.count!=6 if c==3 else self.count!=0):raise ValueError('cue')
        super().write(2);super().cue(c)
    def _row(self,f,b,a=None):
        if f<0 or b is None:return (128,)*3
        m=self.models.get((f,b,2),(128,)*3)
        return m if a is None else self.models.get((f,b,a),m)
    def scores(self,a=None):
        if self.open is None or (a is not None and a not in (0,1)):raise ValueError('scores')
        if self.open[1]!=3:return super().scores(a)
        if self.variant=='HIST':
            b=self.bits();return self._row(3,4*b[0]+2*b[1]+b[2],a) if None not in b else (128,)*3
        return self._row(*self.read(),a)
    def emit(self,u=1.,v=0.):
        a=super().emit(u,v);self.explored=u<.5;return a
    def observe(self,y=None):
        if self.open is None or (y is not None and (type(y) is not int or y not in range(3))) or (self.action is not None and y is None):raise ValueError('observe')
        query=self.open[1]==3
        if query and y is not None and self.action is not None:
            a=self.action;bits=self.bits();targets=[];eligible=[]
            for f,b in enumerate(bits):
                q=self._row(f,b,a);e=sum((x/sum(q)-int(j==y))**2 for j,x in enumerate(q))
                targets.append(round(255*(1-e/2)));eligible.append(self.activity.neurons[f'P{f}'].output>0 if self.net else b is not None)
                if b is not None:
                    for k in (a,2):self.models[f,b,k]=ema(self.models.get((f,b,k),(128,)*3),y)
            if self.variant=='HIST' and None not in bits:
                b=4*bits[0]+2*bits[1]+bits[2]
                for k in (a,2):self.models[3,b,k]=ema(self.models.get((3,b,k),(128,)*3),y)
            if self.explored and self.variant!='FIXG':
                self._set_weights(tuple(plastic(w,targets[(f+1)%3 if self.variant=='PERM' else f]) if eligible[f] else w for f,w in enumerate(self.weights)))
        super().observe(y)
        if query:
            if self.net:self._tick({'R':255});self._ticks(3)
            else:self.symbols=[None]*3
        self.count=0;self.explored=False
    def feedback(self,r=None):
        if self.variant!='FIXVAL':return super().feedback(r)
        old=self.beta;out=super().feedback(r);self.beta=old;return out
    def lesion_activity(self):
        if not self.net or self.open is not None:raise ValueError('lesion')
        for k in self.activity.neurons:
            if k.startswith(('H','P','G')):self.activity.neurons[k]=NeuronState()
    def swap_gate(self):
        w=list(self.weights);a=max(range(3),key=lambda f:w[f]);b=min(range(3),key=lambda f:w[f]);w[a],w[b]=w[b],w[a];self._set_weights(w)
    def snapshot(self):
        return json.dumps(dict(version='CR9.0',variant=self.variant,base=super().snapshot(),weights=self.weights,activity=self.net.checkpoint(self.activity) if self.net else None,symbols=self.symbols,count=self.count,explored=self.explored,models=[[list(k),list(v)] for k,v in sorted(self.models.items())]),sort_keys=True,separators=(',',':'))
    def restore(self,s):
        d=json.loads(s)
        if set(d)!={'version','variant','base','weights','activity','symbols','count','explored','models'} or d['version']!='CR9.0' or d['variant']!=self.variant:raise ValueError('snapshot')
        tmp=SynapticHistory(self.variant);HistoryReference.restore(tmp,d['base'])
        w=d['weights']
        if len(w)!=3 or any(type(x) is not int or not 0<=x<=255 for x in w) or type(d['count']) is not int or not 0<=d['count']<=6 or type(d['explored']) is not bool:raise ValueError('state')
        if tmp.net:
            if d['symbols'] is not None:raise ValueError('symbols')
            tmp.net=network(w);tmp.activity=tmp.net.restore(d['activity'])
        else:
            if d['activity'] is not None or len(d['symbols'])!=3 or any(x is not None and (type(x) is not int or x not in (0,1)) for x in d['symbols']):raise ValueError('symbol state')
            tmp.symbols=list(d['symbols']);tmp.symbol_weights=tuple(w)
        for k,v in d['models']:
            if len(k)!=3 or any(type(x) is not int for x in k) or k[0] not in range(4) or k[1] not in range(8 if k[0]==3 else 2) or k[2] not in range(3) or len(v)!=3 or any(type(x) is not int or not 0<=x<=255 for x in v) or not sum(v) or tuple(k) in tmp.models:raise ValueError('model')
            tmp.models[tuple(k)]=tuple(v)
        tmp.count=d['count'];tmp.explored=d['explored'];self.__dict__.update(tmp.__dict__)
