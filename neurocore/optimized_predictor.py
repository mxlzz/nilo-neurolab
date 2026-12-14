"""NC-U4-B: ephemeral per-query indexing; identical policy and snapshots."""
from contextlib import contextmanager
import numpy as np
from .predictive_context import fit
from .sequential_core import SequentialCore
from .api_unified import UnifiedBrain, UnifiedConfig
from .dynamic_actions import DynamicConfig

class OptimizedSequentialCore(SequentialCore):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._query=None
    @contextmanager
    def _scope(self):
        if self._query is not None:
            yield
            return
        self._query={'index':None,'utility':{}}
        try:yield
        finally:self._query=None
    def _p(self,k,a):
        if self._query is None:return super()._p(k,a)
        p=self.effects.get((*k,a));n=len(self.profiles)
        if p is not None:return p
        if self.mode=='T':return (1/n,)*n
        if self._query['index'] is None:
            index={}
            for key,v in sorted(self.effects.items()):
                index.setdefault((key[0],key[-1]),[]).append((key[:-1],v))
            self._query['index']=index
        z=np.maximum(0,fit(self._query['index'].get((k[0],a),()),k,[1/n]*n))
        return tuple(map(float,z/z.sum())) if z.sum()>0 else (1/n,)*n
    def _u(self,k):
        if self._query is None:return super()._u(k)
        u=self._query['utility']
        if k not in u:u[k]=super()._u(k)
        return u[k]
    def decide(self,available=None):
        with self._scope():return super().decide(available)
    def scores(self,cue,available=None):
        with self._scope():return super().scores(cue,available)
    def predictive_representation(self,cue,available=None):
        with self._scope():return super().predictive_representation(cue,available)

class OptimizedUnifiedBrain(UnifiedBrain):
    """Same trusted snapshot format and consumer contract as U4-A."""
    __slots__=()
    def __init__(self,config,seed):
        super().__init__(config,seed)
        self._core=OptimizedSequentialCore(DynamicConfig(('x','y'),config.cues,config.depth,config.capacity),seed,config.alphabets,config.limit,'MC')
    def restore(self,s):
        # Validate using unmodified facade on separate instance first.
        raw=UnifiedBrain(self.config,0);raw.restore(s)
        core=OptimizedSequentialCore(raw._core.config,raw._core.seed,self.config.alphabets,self.config.limit,'MC')
        core.restore(raw._core.snapshot());self._core=core
