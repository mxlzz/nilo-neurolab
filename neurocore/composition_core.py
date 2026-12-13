"""NC-B2: separate evidence-weighted component over frozen NC-B1."""
import json, math
from .outcome_core import OutcomeCore, TabularCore, DynamicCore, need, integer, name, dump, digest

VERSION='NC-B2'
MODES=('H','T','F','D','H0')

class Composition:
    def _init_composition(self,mode):
        self.mode=mode;self.mass={}
    def _mediated(self,c,h,a):
        p=self.predictor.get((c,h,a))
        return 0. if p is None else sum(x*v for x,v in zip(p,self.u))/sum(p)
    def _value(self,c,h,a):
        k=(c,h,a);s,l=self.mass.get(k,(0.,1.));m=self._mediated(c,h,a)
        if self.mode=='F':return m
        if self.mode=='D':return s
        if self.mode=='H0':return m if l==1. else s/(1.-l)
        return s+l*m
    def _learn(self,c,h,a,y,r):
        k=(c,h,a);s,l=self.mass.get(k,(0.,1.))
        self.mass[k]=(.875*s+.125*r,.875*l)
        if y is not None:self.u[y]+=(r-self.u[y])/8
    def mass_rows(self):return [[list(k),list(v)] for k,v in sorted(self.mass.items())]
    def composition_values(self):return dict(u=self.u,mass=self.mass_rows())
    def parameter_digest(self):return digest(dump([super().parameter_digest(),self.mode,self.mass_rows()]))
    def snapshot(self):
        p=dict(version=VERSION,mode=self.mode,base=super().snapshot(),mass=self.mass_rows())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'size')
            d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','mode','base','mass'} and p['version']==VERSION and p['mode']==self.mode,'snapshot')
            base=OutcomeCore(self.config,self.seed,'F') if self.mode in ('H','F','H0') else TabularCore(self.config,self.seed,'T')
            base.restore(p['base']);need(not base.q and not base.by_id,'unused rows')
            t=type(self)(self.config,base.seed,self.mode);t.__dict__.update(base.__dict__);t._init_composition(self.mode)
            need(type(p['mass']) is list,'mass')
            for k,v in p['mass']:
                need(type(k) is list and len(k)==3 and integer(k[0],0,len(t.config.cues)-1) and integer(k[1],-1,1) and name(k[2]) and k[2] in t.registry and tuple(k) not in t.mass,'key')
                need(type(v) is list and len(v)==2 and all(type(x) in (float,int) and math.isfinite(x) for x in v),'mass value')
                a,l=v;need(0<=l<1 and abs(a)<=1-l+1e-12,'mass range');t.mass[tuple(k)]=tuple(v)
            need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid composition snapshot') from exc

class CompositionCore(Composition,OutcomeCore):
    def __init__(self,config,seed,mode='H'):
        need(mode in ('H','F','H0'),'mode');OutcomeCore.__init__(self,config,seed,'F');self._init_composition(mode)

class CompositionTable(Composition,TabularCore):
    def __init__(self,config,seed,mode='T'):
        need(mode in ('T','D'),'mode');TabularCore.__init__(self,config,seed,'T');self._init_composition(mode)

def new_composition(config,seed,mode):
    return CompositionCore(config,seed,mode) if mode in ('H','F','H0') else CompositionTable(config,seed,mode)
