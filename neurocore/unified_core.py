"""NC-U1 experimental exact-history reference. No task-specific dispatch."""
import json,math
from .dynamic_actions import DynamicCore,need,integer,name,dump,digest
from .multioutcome import category

VERSION='NC-U1-exp'

class UnifiedCore(DynamicCore):
    def __init__(self,config,seed):
        super().__init__(config,seed)
        self.effects={};self.utility={};self.mass={};self.receipt=None
    def context(self,c,v):
        return (c,*v[1:1+self.config.depth])
    def value(self,k,a):
        s,l=self.mass.get((*k,a),(0.,1.))
        if l!=1:return s/(1-l)
        p=self.effects.get((*k,a))
        if p is None:return 0.
        return sum(x*y for x,y in zip(p,self.utility.get(k,(0.,)*4)))
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue')
        k=self.context(self.config.cues.index(cue),self.shared._v())
        return {a:self.value(k,a) for a in self._available(available)}
    def predict(self,cue,action):
        need(cue in self.config.cues and name(action) and action in self.registry,'predict')
        k=self.context(self.config.cues.index(cue),self.shared._v())
        return self.effects.get((*k,action),(.25,)*4)
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None and self.receipt is None,'decide')
        ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;k=self.context(c,v)
        a=max(ids,key=lambda a:self.value(k,a));e=False
        if self.learning and len(ids)>1:
            u,b=self.rng.random(),self.rng.random();e=u<.5
            if e:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,e,None,self.shared._z(v).tolist()]
        self.ready=None;return a
    def consequence(self,x):
        need(self.learning and self.pending is not None and self.receipt is None,'receipt')
        y=category(x);c,a,v,*_=self.pending;k=(*self.context(c,v),a)
        p=tuple(float(i==y) for i in range(4));old=self.effects.get(k)
        self.effects[k]=p if old is None else tuple(.875*z+.125*w for z,w in zip(old,p))
        self.receipt=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,*_=self.pending;k=self.context(c,v);ka=(*k,a)
        s,l=self.mass.get(ka,(0.,1.));self.mass[ka]=(.875*s+.125*r,.875*l)
        if self.receipt is not None:
            u=list(self.utility.get(k,(0.,)*4));y=self.receipt;u[y]=.875*u[y]+.125*r;self.utility[k]=tuple(u)
        self.pending=None;self.receipt=None
    def finish_without_feedback(self):
        super().finish_without_feedback();self.receipt=None
    def tables(self):
        def rows(d):return [[list(k),list(v)] for k,v in sorted(d.items())]
        return dict(effects=rows(self.effects),utility=rows(self.utility),mass=rows(self.mass))
    def parameter_digest(self):
        return digest(dump([super().parameter_digest(),self.tables()]))
    def snapshot(self):
        p=dict(version=VERSION,base=super().snapshot(),tables=self.tables(),receipt=self.receipt)
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','base','tables','receipt'} and p['version']==VERSION,'snapshot')
            base=DynamicCore(self.config,self.seed);base.restore(p['base'])
            need(not base.predictor and not base.models and not any(v.any() for v in base.readers.values()) and (base.pending is None or base.pending[5] is None),'unused ternary')
            t=UnifiedCore(self.config,base.seed);t.__dict__.update(base.__dict__);q=p['tables'];need(set(q)=={'effects','utility','mass'},'tables')
            def ctx(k):return type(k) is list and len(k)==t.config.depth+1 and integer(k[0],0,t.C-1) and all(type(v) is int and v in (-1,1) for v in k[1:])
            def key(k):return type(k) is list and len(k)==t.config.depth+2 and ctx(k[:-1]) and name(k[-1]) and k[-1] in t.registry
            def nums(v,n):return type(v) is list and len(v)==n and all(type(z) in (int,float) and math.isfinite(z) for z in v)
            for field,check,n in (('effects',key,4),('utility',ctx,4),('mass',key,2)):
                out=getattr(t,field);need(type(q[field]) is list,'rows')
                for k,v in q[field]:
                    need(check(k) and tuple(k) not in out and nums(v,n),'row')
                    if field=='effects':need(all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12,'probability')
                    elif field=='utility':need(all(-1<=z<=1 for z in v),'utility')
                    else:need(0<=v[1]<1 and abs(v[0])<=1-v[1]+1e-12,'mass')
                    out[tuple(k)]=tuple(v)
            y=p['receipt'];need(y is None or (integer(y,0,3) and t.pending is not None),'receipt');t.receipt=y
            if y is not None:
                c,a,v,*_=t.pending;k=(*t.context(c,v),a);need(k in t.effects and t.effects[k][y]>0,'receipt row')
            need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid U1 snapshot') from exc
