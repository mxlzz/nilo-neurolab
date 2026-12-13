"""NC-B4 internal contextual consequence predictors over frozen NC-B1/B2."""
import json,math,itertools
import numpy as np
from .outcome_core import OutcomeCore,DynamicConfig,need,integer,name,dump,digest
from .core_v024 import encode,decode
from .composition_core import CompositionCore

VERSION='NC-B4'
MODES=('L','P','E','B')

class ContextualCore(OutcomeCore):
    def __init__(self,config,seed,variant='L'):
        need(variant in ('L','P','E'),'variant');super().__init__(config,seed,'F')
        self.variant=variant;self.mass={};self.raw={};self.heads={};self._cache={}
        n=config.depth+1;self.pairs=tuple(itertools.combinations(range(n),2))
        rng=np.random.default_rng(seed+2000000)
        self.W=rng.normal(0,1/math.sqrt(n),(16,n)) if variant=='L' else np.zeros((0,n))
        self.b=np.zeros(self.W.shape[0])
    def _context(self,v):return tuple(v[1:self.config.depth+2])
    def _features(self,x):return np.asarray([1,*x,*(x[i]*x[j] for i,j in self.pairs)],dtype=float)
    def _init_head(self,k):
        r=np.random.default_rng(int(digest(dump([self.seed,*k])),16))
        return r.normal(0,.25,(3,16)),np.zeros(3)
    def _forward(self,x,k):
        V,b=self.heads[k];h=np.tanh(self.W@np.asarray(x,dtype=float)+self.b);z=V@h+b;z-=z.max();p=np.exp(z);p/=p.sum()
        return h,p
    def _fit(self,k):
        rows=self.raw[k];xs=tuple(sorted(rows));cached=self._cache.get(k)
        if cached is None or cached[0]!=xs:
            X=np.asarray([self._features(x) for x in xs]);inv=np.linalg.inv(X@X.T+.001*np.eye(len(xs)))
        else:_,X,inv,_=cached
        coef=X.T@(inv@np.asarray([rows[x] for x in xs]));need(np.isfinite(coef).all(),'ridge');self._cache[k]=(xs,X,inv,coef)
    def prediction(self,c,x,a):
        k=(c,a)
        if self.variant=='L':return tuple(map(float,self._forward(x,k)[1])) if k in self.heads else None
        if k not in self.raw:return None
        if self.variant=='E':return self.raw[k].get(x)
        z=np.clip(self._features(x)@self._cache[k][3],0.,1.);s=z.sum()
        return tuple(map(float,z/s)) if s else (1/3,)*3
    def value(self,c,x,a):
        s,l=self.mass.get((c,x,a),(0.,1.))
        if l!=1.:return s/(1.-l)
        p=self.prediction(c,x,a);return 0. if p is None else sum(w*v for w,v in zip(p,self.u))
    def predictions(self,c,x,ids):
        # Share only deterministic intermediate arithmetic, never learned state.
        out=[]
        if self.variant=='L':
            h=np.tanh(self.W@np.asarray(x,dtype=float)+self.b)
            for a in ids:
                if (c,a) not in self.heads:out.append(None);continue
                V,b=self.heads[c,a];z=V@h+b;z-=z.max();p=np.exp(z);p/=p.sum();out.append(tuple(map(float,p)))
        elif self.variant=='P':
            f=self._features(x)
            for a in ids:
                if (c,a) not in self.raw:out.append(None);continue
                z=np.clip(f@self._cache[c,a][3],0.,1.);total=z.sum();out.append(tuple(map(float,z/total)) if total else (1/3,)*3)
        else:out=[self.raw.get((c,a),{}).get(x) for a in ids]
        return out
    def scores_from(self,c,x,ids,ps):
        out={}
        for a,p in zip(ids,ps):
            s,l=self.mass.get((c,x,a),(0.,1.));out[a]=s/(1.-l) if l!=1. else 0. if p is None else sum(w*v for w,v in zip(p,self.u))
        return out
    def _scores_at(self,c,x,ids):
        missing=[a for a in ids if (c,x,a) not in self.mass];ps=dict(zip(missing,self.predictions(c,x,missing)))
        return self.scores_from(c,x,ids,[ps.get(a) for a in ids])
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue');c=self.config.cues.index(cue);x=self._context(self.shared._v())
        return self._scores_at(c,x,self._available(available))
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None,'decide');ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;x=self._context(v);scores=self._scores_at(c,x,ids);a=max(ids,key=scores.get);e=False
        if self.learning and len(ids)>1:
            u,b=self.rng.random(),self.rng.random();e=u<.5
            if e:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,e,None,self.shared._z(v).tolist()]
        self.ready=None;return a
    def consequence(self,y):
        need(self.learning and self.pending is not None and self.pending[5] is None and integer(y,0,2),'consequence')
        c,a,v,*_=self.pending;x=self._context(v);k=(c,a);super().consequence(y)
        if self.variant=='L':
            if k not in self.heads:self.heads[k]=self._init_head(k)
            V,b=self.heads[k];h,p=self._forward(x,k);e=p.copy();e[y]-=1;dh=(V.T@e)*(1-h*h)
            V-=.05*np.outer(e,h);b-=.05*e;self.W-=.05*np.outer(dh,x);self.b-=.05*dh
            need(all(np.isfinite(z).all() for z in (V,b,self.W,self.b)),'finite')
        else:
            row=self.raw.setdefault(k,{});target=tuple(float(i==y) for i in range(3));old=row.get(x)
            row[x]=target if old is None else tuple(.875*v+.125*w for v,w in zip(old,target))
            if self.variant=='P':self._fit(k)
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,tr,e,y,z=self.pending;k=(c,self._context(v),a);s,l=self.mass.get(k,(0.,1.));self.mass[k]=(.875*s+.125*r,.875*l)
        if y is not None:self.u[y]+=(r-self.u[y])/8
        self.pending=None
    def _payload(self):
        return dict(mass=[[c,list(x),a,list(v)] for (c,x,a),v in sorted(self.mass.items())],raw=[[c,a,list(x),list(v)] for (c,a),rows in sorted(self.raw.items()) for x,v in sorted(rows.items())],heads=[[c,a,encode(V),encode(b)] for (c,a),(V,b) in sorted(self.heads.items())],W=encode(self.W),b=encode(self.b))
    def parameter_digest(self):return digest(dump([super().parameter_digest(),self.variant,self._payload()]))
    def snapshot(self):
        p=dict(version=VERSION,variant=self.variant,base=super().snapshot(),context=self._payload());return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','variant','base','context'} and p['version']==VERSION and p['variant']==self.variant,'snapshot')
            base=OutcomeCore(self.config,self.seed,'F');base.restore(p['base']);need(not base.q and not base.by_id,'unused rows')
            t=ContextualCore(self.config,base.seed,self.variant);t.__dict__.update(base.__dict__);q=p['context'];need(set(q)=={'mass','raw','heads','W','b'},'context')
            def key(c,a):return integer(c,0,t.C-1) and name(a) and a in t.registry
            def ctx(x):return type(x) is list and len(x)==t.config.depth+1 and all(integer(v,-1,1) for v in x)
            def nums(v,n):return type(v) is list and len(v)==n and all(type(z) in (float,int) and math.isfinite(z) for z in v)
            need(all(type(q[k]) is list for k in ('mass','raw','heads')),'rows')
            for c,x,a,v in q['mass']:
                need(key(c,a) and ctx(x) and nums(v,2) and 0<=v[1]<1 and abs(v[0])<=1-v[1]+1e-12 and (c,tuple(x),a) not in t.mass,'mass');t.mass[c,tuple(x),a]=tuple(v)
            for c,a,x,v in q['raw']:
                need(t.variant in ('P','E') and key(c,a) and ctx(x) and nums(v,3) and all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12,'raw');row=t.raw.setdefault((c,a),{});need(tuple(x) not in row,'duplicate');row[tuple(x)]=tuple(v)
            for c,a,V,b in q['heads']:
                need(t.variant=='L' and key(c,a) and (c,a) not in t.heads,'head');t.heads[c,a]=(decode(V,(3,16)),decode(b,(3,)))
            t.W=decode(q['W'],t.W.shape);t.b=decode(q['b'],t.b.shape)
            if t.variant=='P':
                for k in sorted(t.raw):t._fit(k)
            need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError,np.linalg.LinAlgError) as exc:raise ValueError('invalid contextual snapshot') from exc

def new_contextual(config,seed,mode):
    need(mode in MODES,'mode');return CompositionCore(config,seed,'H0') if mode=='B' else ContextualCore(config,seed,mode)
