"""NC-C4.1: identity-keyed pair contrasts, original binary EMA and shrink.
Experimental; the inherited LMS arrays remain zero for base snapshot validation.
"""
import itertools,json,math
import numpy as np
from .dynamic_actions import DynamicCore,DynamicConfig,name
from .predictive_core import shrink
from .core_v024 import dump,digest,need,integer,encode,decode

VERSION='NC-C4.1-pair'
EPS=1e-10
PAIR_BUDGET=12*1024*1024
SNAPSHOT_LIMIT=32*1024*1024

class ConservativeCore(DynamicCore):
    def __init__(self,config,seed):
        need(type(config) is DynamicConfig,'config')
        k=config.capacity
        need(k*(k-1)//2*(len(config.cues)+1)*(2*config.depth+5)*8<=PAIR_BUDGET,'pair budget')
        super().__init__(config,seed)
        self.pairs={};self.eligible=None
    def _margin(self,p,c,v,z):
        n=self.shared.d
        return float((shrink(p[c+1,:n])+shrink(p[0,:n])/16)@v)+float((shrink(p[c+1,n:])+shrink(p[0,n:])/16)@z)/3
    def _scores(self,ids,c,v,z):
        v=np.asarray(v,dtype=float);z=np.asarray(z)
        s=dict.fromkeys(ids,0.)
        for i,j in itertools.combinations(ids,2):
            p=self.pairs.get((i,j))
            if p is None:continue
            m=self._margin(p,c,v,z);need(math.isfinite(m),'margin')
            s[i]-=m/2;s[j]+=m/2
        return s
    def scores(self,cue,available=None):
        need(cue in self.config.cues,'cue');ids=self._available(available);v=self.shared._v()
        return self._scores(ids,self.config.cues.index(cue),v,self.shared._z(v))
    def decide(self,available=None):
        need(self.ready is not None and self.pending is None and self.eligible is None,'decide');ids=self._available(available)
        if not ids:self.ready=None;return None
        c,v,tr=self.ready;z=self.shared._z(v).tolist();explored=False
        if len(ids)==1:a=ids[0]
        else:
            s=self._scores(ids,c,v,z);top=max(s.values());a=next(i for i in ids if top-s[i]<=EPS)
            if self.learning:
                u,b=self.rng.random(),self.rng.random();explored=u<.5
                if explored:a=ids[int(b*len(ids))]
        if self.learning:self.pending=[c,a,v,tr,explored,None,z];self.eligible=ids
        self.ready=None;return a
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and self.eligible is not None and integer(r,-1,1),'feedback')
        c,a,v,tr,explored,y,z=self.pending;v=np.asarray(v,dtype=float);z=np.asarray(z,dtype=float);n=self.shared.d
        for other in self.eligible:
            if other==a:continue
            key=tuple(sorted((a,other)));p=self.pairs.get(key)
            if p is None:p=self.pairs[key]=np.zeros((self.C+1,self.d))
            y=(1 if a==key[1] else -1)*r
            p[0,:n]+=(y*v-p[0,:n])/32;p[c+1,:n]+=(y*v-p[c+1,:n])/32
            p[0,n:]+=(y*z-p[0,n:])/32;p[c+1,n:]+=(y*z-p[c+1,n:])/32
            need(np.isfinite(p).all(),'finite')
        self.pending=None;self.eligible=None
    def finish_without_feedback(self):
        super().finish_without_feedback();self.eligible=None
    def _pair_rows(self):return [[list(k),encode(v)] for k,v in sorted(self.pairs.items())]
    def parameter_digest(self):return digest(dump([super().parameter_digest(),self._pair_rows()]))
    def snapshot(self):
        p=dict(version=VERSION,base=super().snapshot(),eligible=self.eligible,pairs=self._pair_rows())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=SNAPSHOT_LIMIT,'snapshot size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and digest(dump(p))==d['sha256'] and set(p)=={'version','base','eligible','pairs'} and p['version']==VERSION,'snapshot schema')
            b=DynamicCore(self.config,0);b.restore(p['base']);t=ConservativeCore(self.config,b.seed);t.__dict__.update(b.__dict__)
            need(not any(np.any(x) for x in t.readers.values()),'unused LMS readers')
            need(type(p['pairs']) is list,'pairs')
            for k,v in p['pairs']:
                need(type(k) is list and len(k)==2 and all(name(x) and x in t.registry for x in k) and k[0]<k[1] and tuple(k) not in t.pairs,'pair identity')
                a=decode(v,(t.C+1,t.d));need(np.max(np.abs(a))<=1,'pair range');t.pairs[tuple(k)]=a
            if t.pending is None:need(p['eligible'] is None,'eligible without pending')
            else:
                e=p['eligible'];need(type(e) is list and len(e)>0 and t._available(tuple(e))==tuple(e) and t.pending[1] in e,'eligible pending');t.eligible=tuple(e)
                need(len(e)>1 or not t.pending[4],'single action exploration')
            need(t.snapshot()==s,'canonical pair snapshot');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid conservative snapshot') from exc
