"""NC-F2 joint effects, contextual utility; experimental internal API."""
import json,math
from .dynamic_actions import DynamicCore,DynamicConfig,name,need,integer,dump,digest

MODES=('J','G','D')
VERSION='NC-F2'

def category(x):
    need(type(x) is tuple and len(x)==2 and all(type(v) is int and v in (-1,1) for v in x),'effect')
    return 2*int(x[0]==1)+int(x[1]==1)

def profile(y):
    need(integer(y,0,3),'category');return (2*(y//2)-1,2*(y%2)-1)

class JointCore(DynamicCore):
    def __init__(self,config,seed,mode='J'):
        need(mode in MODES,'mode');super().__init__(config,seed);self.mode=mode
        self.joint={};self.uc=[[0.]*4 for _ in config.cues];self.ug=[0.]*4;self.mass={};self.receipt=None
    def value(self,c,h,a):
        k=(c,h,a);s,l=self.mass.get(k,(0.,1.))
        if l!=1:return s/(1-l)
        p=self.joint.get(k)
        if p is None or self.mode=='D':return 0.
        return sum(x*y for x,y in zip(p,self.uc[c] if self.mode=='J' else self.ug))
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue');c=self.config.cues.index(cue);h=self.memory_values()[1]
        return {a:self.value(c,h,a) for a in self._available(available)}
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None and self.receipt is None,'decide');ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;h=v[self.config.depth+1];a=max(ids,key=lambda a:self.value(c,h,a));e=False
        if self.learning and len(ids)>1:
            u,b=self.rng.random(),self.rng.random();e=u<.5
            if e:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,e,None,self.shared._z(v).tolist()]
        self.ready=None;return a
    def consequence(self,x):
        need(self.learning and self.pending is not None and self.receipt is None,'receipt');y=category(x)
        c,a,v,*_=self.pending;k=(c,v[self.config.depth+1],a);p=tuple(float(i==y) for i in range(4));old=self.joint.get(k)
        self.joint[k]=p if old is None else tuple(.875*z+.125*w for z,w in zip(old,p));self.receipt=y
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,*_=self.pending;k=(c,v[self.config.depth+1],a);s,l=self.mass.get(k,(0.,1.));self.mass[k]=(.875*s+.125*r,.875*l)
        y=self.receipt
        if y is not None:
            self.uc[c][y]=.875*self.uc[c][y]+.125*r;self.ug[y]=.875*self.ug[y]+.125*r
        self.pending=None;self.receipt=None
    def finish_without_feedback(self):
        super().finish_without_feedback();self.receipt=None
    def tables(self):
        return dict(joint=[[list(k),list(v)] for k,v in sorted(self.joint.items())],uc=self.uc,ug=self.ug,mass=[[list(k),list(v)] for k,v in sorted(self.mass.items())])
    def parameter_digest(self):return digest(dump([super().parameter_digest(),self.mode,self.tables()]))
    def snapshot(self):
        p=dict(version=VERSION,mode=self.mode,base=super().snapshot(),tables=self.tables(),receipt=self.receipt);return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'size');d=json.loads(s);p=d['payload'];need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','mode','base','tables','receipt'} and p['version']==VERSION and p['mode']==self.mode,'snapshot')
            base=DynamicCore(self.config,self.seed);base.restore(p['base']);need(not base.predictor and not base.models and not any(v.any() for v in base.readers.values()) and (base.pending is None or base.pending[5] is None),'unused ternary')
            t=JointCore(self.config,base.seed,self.mode);t.__dict__.update(base.__dict__);q=p['tables'];need(set(q)=={'joint','uc','ug','mass'},'tables')
            def key(k):return type(k) is list and len(k)==3 and integer(k[0],0,t.C-1) and integer(k[1],-1,1) and name(k[2]) and k[2] in t.registry
            def nums(v,n):return type(v) is list and len(v)==n and all(type(z) in (int,float) and math.isfinite(z) for z in v)
            def util(v):return nums(v,4) and all(-1<=z<=1 for z in v)
            need(type(q['uc']) is list and len(q['uc'])==t.C and all(util(v) for v in q['uc']) and util(q['ug']),'utility');t.uc=q['uc'];t.ug=q['ug']
            need(type(q['joint']) is list and type(q['mass']) is list,'rows')
            for k,v in q['joint']:
                need(key(k) and tuple(k) not in t.joint and nums(v,4) and all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12,'joint');t.joint[tuple(k)]=tuple(v)
            for k,v in q['mass']:
                need(key(k) and tuple(k) not in t.mass and nums(v,2) and 0<=v[1]<1 and abs(v[0])<=1-v[1]+1e-12,'mass');t.mass[tuple(k)]=tuple(v)
            y=p['receipt'];need(y is None or (integer(y,0,3) and t.pending is not None),'receipt');t.receipt=y
            if y is not None:
                c,a,v,*_=t.pending;need((c,v[t.config.depth+1],a) in t.joint and t.joint[c,v[t.config.depth+1],a][y]>0,'receipt row')
            need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid joint snapshot') from exc
