"""NC-C4.3: absolute reward tables over existing captured neural features.
Reuse the NC-C4.2 TAB projection/error rule, not its separate memory/encoder.
"""
import json
import numpy as np
from .dynamic_actions import DynamicCore, DynamicConfig
from .core_v024 import dump, digest, need, integer, encode, decode

VERSION='NC-C4.3-projected'
EPS=1e-10

class ProjectedCore(DynamicCore):
    def __init__(self,config,seed):
        need(type(config) is DynamicConfig,'config')
        f=2*config.depth+3
        need((config.capacity*(len(config.cues)*f*3+(len(config.cues)+1)*(2*config.depth+5))+len(config.cues)*f)*8<=12*1024*1024,'reader budget')
        super().__init__(config,seed)
        self.F=f;self.q={};self.loss=np.ones((self.C,f))
    def register(self,action_id,semantic):
        super().register(action_id,semantic)
        self.q[action_id]=np.zeros((self.C,self.F,3))
    def keys(self,v,z):
        return np.asarray([0,*(int(x)+1 for x in v[1:]),int(np.argmax(z))],dtype=np.intp)
    def _scores(self,ids,c,v,z):
        j=int(np.argmin(self.loss[c]));k=self.keys(v,z)[j]
        return {a:float(self.q[a][c,j,k]) for a in ids}
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue');ids=self._available(available);v=self.shared._v()
        return self._scores(ids,self.config.cues.index(cue),v,self.shared._z(v))
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None,'decide');ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;z=self.shared._z(v).tolist();explored=False
        if len(ids)==1:a=ids[0]
        else:
            s=self._scores(ids,c,v,z);top=max(s.values());a=next(i for i in ids if top-s[i]<=EPS)
            if self.learning:
                u,b=self.rng.random(),self.rng.random();explored=u<.5
                if explored:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,explored,None,z]
        self.ready=None;return a
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and integer(r,-1,1),'feedback')
        c,a,v,tr,explored,y,z=self.pending;j=np.arange(self.F);k=self.keys(v,z);q=self.q[a][c,j,k].copy()
        self.loss[c]+=((q-r)**2-self.loss[c])/64
        self.q[a][c,j,k]+=(r-q)/8
        need(np.isfinite(self.loss[c]).all() and np.isfinite(self.q[a][c]).all(),'finite');self.pending=None
    def learned_rows(self):
        return [encode(self.loss),[[a,encode(q)] for a,q in sorted(self.q.items()) if np.any(q)]]
    def parameter_digest(self):return digest(dump([super().parameter_digest(),self.learned_rows()]))
    def snapshot(self):
        p=dict(version=VERSION,base=super().snapshot(),loss=encode(self.loss),q={k:encode(v) for k,v in self.q.items()})
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=32*1024*1024,'snapshot size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and digest(dump(p))==d['sha256'] and set(p)=={'version','base','loss','q'} and p['version']==VERSION,'snapshot schema')
            b=DynamicCore(self.config,0);b.restore(p['base']);t=ProjectedCore(self.config,b.seed);t.__dict__.update(b.__dict__)
            need(not any(np.any(x) for x in t.readers.values()),'unused LMS readers')
            need(type(p['q']) is dict and set(p['q'])==set(t.registry),'readers identity');t.q={a:decode(q,(t.C,t.F,3)) for a,q in p['q'].items()}
            need(all(np.max(np.abs(q))<=1 for q in t.q.values()),'Q range')
            t.loss=decode(p['loss'],(t.C,t.F));need(np.min(t.loss)>=0 and np.max(t.loss)<=4,'loss range')
            need(t.snapshot()==s,'canonical projected snapshot');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid projected snapshot') from exc
