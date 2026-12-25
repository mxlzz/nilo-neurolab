"""NC-U4-H experimental opt-in interpolation partition; original tables untouched."""
import json
import numpy as np
from .dynamic_actions import need,dump,digest
from .optimized_predictor import OptimizedSequentialCore
from .predictive_context import fit
from .selective_port import SelectivePort

class PartitionedCore(OptimizedSequentialCore):
    def _same(self,h,k):
        return h[0]==k[0] and (k[0]!=self.partition_cue or h[1]==k[1])
    def _p(self,k,a):
        if k[0]!=self.partition_cue:return super()._p(k,a)
        p=self.effects.get((*k,a));n=len(self.profiles)
        if p is not None:return p
        if self.mode=='T':return (1/n,)*n
        z=np.maximum(0,fit([(h[:-1],v) for h,v in sorted(self.effects.items()) if self._same(h,k) and h[-1]==a],k,[1/n]*n))
        return tuple(map(float,z/z.sum())) if z.sum()>0 else (1/n,)*n
    def _u(self,k):
        if k[0]!=self.partition_cue:return super()._u(k)
        u=self.utility.get(k,(0.,)*len(self.profiles))
        if self.mode=='T':return u
        return tuple(u[j] if (*k,j) in self.support else float(np.clip(fit([(h,v[j]) for h,v in sorted(self.utility.items()) if self._same(h,k) and (*h,j) in self.support],k,0.),-1,1)) for j in range(len(self.profiles)))

class PartitionedPort:
    VERSION='NC-U4-H-exp'
    def __init__(self,port):
        need(type(port) is SelectivePort and port.core.idle() and not port.traces,'idle G port')
        # Independent copy: preserve G snapshot and eliminate mutation of input.
        p=SelectivePort(type(port.brain)(port.brain.config,0),port.cue,port.sources,port.mode);p.restore(port.snapshot())
        self.port=p;self._install()
    def _install(self):
        p=self.port;old=p.core
        c=PartitionedCore(old.config,old.seed,old.alphabets,old.limit,old.credit);c.restore(old.snapshot())
        c.partition_cue=c.config.cues.index(p.cue);p.brain._brain._core=c
    def snapshot(self):
        p=dict(version=self.VERSION,partition='cue-last-bit',g=self.port.snapshot())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=128*1024*1024,'size')
        d=json.loads(s);v=d['payload']
        need(set(d)=={'payload','sha256'} and set(v)=={'version','partition','g'} and d['sha256']==digest(dump(v)) and v['version']==self.VERSION and v['partition']=='cue-last-bit','snapshot')
        p=self.port;t=SelectivePort(type(p.brain)(p.brain.config,0),p.cue,p.sources,p.mode);t.restore(v['g'])
        q=PartitionedPort(t);need(q.snapshot()==s,'canonical');self.port=q.port
