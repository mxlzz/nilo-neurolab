"""NC-U2 bounded joint-effect predictive representation, based on NC-U1."""
import itertools,json,math
import numpy as np
from .unified_core import UnifiedCore
from .dynamic_actions import DynamicCore,need,integer,name,dump,digest
VERSION='NC-U2-exp'

def fit(rows,k,default):
    if not rows:return np.asarray(default,dtype=float)
    x=np.asarray([[1,*h[1:]] for h,y in rows],dtype=float)
    y=np.asarray([y for h,y in rows],dtype=float)
    return np.asarray([1,*k[1:]])@np.linalg.solve(x.T@x+.01*np.eye(x.shape[1]),x.T@y)

class PredictiveContextCore(UnifiedCore):
    def __init__(self,config,seed,alphabets,mode='U'):
        need(type(alphabets) is tuple and 1<=len(alphabets)<=3 and all(type(z) is tuple and 1<=len(z)<=3 and all(integer(i,-1,1) for i in z) and tuple(sorted(set(z)))==z for z in alphabets),'alphabet')
        p=tuple(itertools.product(*alphabets));need(2<=len(p)<=16 and mode in ('U','T'),'profiles/mode')
        super().__init__(config,seed);self.alphabets=alphabets;self.profiles=p;self.mode=mode;self.support=set()
    def _p(self,k,a):
        p=self.effects.get((*k,a));n=len(self.profiles)
        if p is not None:return p
        if self.mode=='T':return (1/n,)*n
        rows=[(key[:-1],v) for key,v in sorted(self.effects.items()) if key[0]==k[0] and key[-1]==a]
        z=np.maximum(0,fit(rows,k,[1/n]*n));return tuple(map(float,z/z.sum())) if z.sum()>0 else (1/n,)*n
    def _u(self,k):
        u=self.utility.get(k,(0.,)*len(self.profiles))
        if self.mode=='T':return u
        return tuple(u[j] if (*k,j) in self.support else float(np.clip(fit([(h,v[j]) for h,v in sorted(self.utility.items()) if h[0]==k[0] and (*h,j) in self.support],k,0.),-1,1)) for j in range(len(self.profiles)))
    def value(self,k,a):
        s,l=self.mass.get((*k,a),(0.,1.))
        if l!=1:return s/(1-l)
        if self.mode=='T' and (*k,a) not in self.effects:return 0.
        return sum(x*y for x,y in zip(self._p(k,a),self._u(k)))
    def predict(self,cue,action):
        need(cue in self.config.cues and name(action) and action in self.registry,'predict')
        return self._p(self.context(self.config.cues.index(cue),self.shared._v()),action)
    def predictive_representation(self,cue,available=None):
        need(cue in self.config.cues,'cue');k=self.context(self.config.cues.index(cue),self.shared._v())
        return dict(effects={a:self._p(k,a) for a in self._available(available)},utility=self._u(k))
    def consequence(self,x):
        need(self.learning and self.pending is not None and self.receipt is None,'receipt')
        need(type(x) is tuple and all(type(i) is int for i in x) and x in self.profiles,'effect')
        y=self.profiles.index(x);c,a,v,*_=self.pending;k=(*self.context(c,v),a)
        p=tuple(float(i==y) for i in range(len(self.profiles)));old=self.effects.get(k)
        self.effects[k]=p if old is None else tuple(.875*z+.125*w for z,w in zip(old,p));self.receipt=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,*_=self.pending;k=self.context(c,v);ka=(*k,a)
        s,l=self.mass.get(ka,(0.,1.));self.mass[ka]=(.875*s+.125*r,.875*l)
        if self.receipt is not None:
            u=list(self.utility.get(k,(0.,)*len(self.profiles)));j=self.receipt;u[j]=.875*u[j]+.125*r;self.utility[k]=tuple(u);self.support.add((*k,j))
        self.pending=None;self.receipt=None
    def tables(self):
        d=super().tables();d['support']=[list(k) for k in sorted(self.support)];return d
    def parameter_digest(self):return digest(dump([DynamicCore.parameter_digest(self),self.alphabets,self.mode,self.tables()]))
    def snapshot(self):
        p=dict(version=VERSION,base=DynamicCore.snapshot(self),alphabets=self.alphabets,mode=self.mode,tables=self.tables(),receipt=self.receipt)
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','base','alphabets','mode','tables','receipt'} and p['version']==VERSION and p['mode']==self.mode and p['alphabets']==[list(a) for a in self.alphabets],'snapshot')
            base=DynamicCore(self.config,self.seed);base.restore(p['base'])
            need(not base.predictor and not base.models and not any(v.any() for v in base.readers.values()) and (base.pending is None or base.pending[5] is None),'unused ternary')
            t=PredictiveContextCore(self.config,base.seed,self.alphabets,self.mode);t.__dict__.update(base.__dict__);q=p['tables'];need(set(q)=={'effects','utility','mass','support'},'tables');n=len(t.profiles)
            def ctx(k):return type(k) is list and len(k)==t.config.depth+1 and integer(k[0],0,t.C-1) and all(type(v) is int and v in (-1,1) for v in k[1:])
            def key(k):return type(k) is list and len(k)==t.config.depth+2 and ctx(k[:-1]) and name(k[-1]) and k[-1] in t.registry
            for field,check,nr in (('effects',key,n),('utility',ctx,n),('mass',key,2)):
                out=getattr(t,field);need(type(q[field]) is list,'rows')
                for k,v in q[field]:
                    need(check(k) and tuple(k) not in out and type(v) is list and len(v)==nr and all(type(z) in (int,float) and math.isfinite(z) for z in v),'row')
                    if field=='effects':need(all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12,'probability')
                    elif field=='utility':need(all(-1<=z<=1 for z in v),'utility')
                    else:need(0<=v[1]<1 and abs(v[0])<=1-v[1]+1e-12,'mass')
                    out[tuple(k)]=tuple(v)
            need(type(q['support']) is list,'support')
            for k in q['support']:
                need(type(k) is list and ctx(k[:-1]) and integer(k[-1],0,n-1) and tuple(k[:-1]) in t.utility and tuple(k) not in t.support,'support row');t.support.add(tuple(k))
            need(all(any((*k,j) in t.support for j in range(n)) and all(v[j]==0 or (*k,j) in t.support for j in range(n)) for k,v in t.utility.items()),'utility support')
            y=p['receipt'];need(y is None or (integer(y,0,n-1) and t.pending is not None),'receipt');t.receipt=y
            if y is not None:
                c,a,v,*_=t.pending;k=(*t.context(c,v),a);need(k in t.effects and t.effects[k][y]>0,'receipt row')
            need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid U2 snapshot') from exc
