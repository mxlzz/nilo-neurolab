"""NC-U4-A internal candidate port; not a security sandbox or final product."""
from dataclasses import dataclass, asdict
import itertools, json
from .dynamic_actions import DynamicConfig, need, integer, name, dump, digest
from .sensor_frame import Frame, Field
from .sequential_core import SequentialCore

API_VERSION = 'NC-U4-A-exp'
MAX_SNAPSHOT = 64 * 1024 * 1024
__all__ = ['API_VERSION', 'UnifiedConfig', 'UnifiedBrain', 'Field', 'Frame']

@dataclass(frozen=True)
class UnifiedConfig:
    schemas: tuple
    alphabets: tuple
    capacity: int = 16
    limit: int = 4
    def __post_init__(self):
        need(type(self.schemas) is tuple and 1 <= len(self.schemas) <= 4, 'schemas')
        need(all(type(p) is tuple and len(p) == 2 and type(p[0]) is str and 0 < len(p[0]) <= 64 and type(p[1]) is Frame for p in self.schemas), 'schema pair')
        need(len(set(self.cues)) == len(self.cues) and all(f.depth == self.depth for _,f in self.schemas), 'schema identity/depth')
        need(all(type(field.kind) is str and (field.kind != 'int' or all(integer(v,-2**31,2**31-1) for v in field.values)) for _,f in self.schemas for field in f.fields), 'field domain')
        need(integer(self.capacity,1,32) and len(self.cues)*2**self.depth*self.capacity <= 8192, 'capacity envelope')
        need(integer(self.limit,1,8), 'limit')
        a=self.alphabets
        need(type(a) is tuple and 1<=len(a)<=3 and all(type(z) is tuple and 1<=len(z)<=3 and all(integer(i,-1,1) for i in z) and tuple(sorted(set(z)))==z for z in a), 'alphabet')
        need(2<=len(tuple(itertools.product(*a)))<=8, 'profile envelope')
    @property
    def cues(self):return tuple(c for c,_ in self.schemas)
    @property
    def depth(self):return self.schemas[0][1].depth
    def frame(self,cue):
        need(type(cue) is str and cue in self.cues,'cue')
        return self.schemas[self.cues.index(cue)][1]

class UnifiedBrain:
    """One mutable actor. Host owns event delivery, time and external effects."""
    __slots__ = ('_config','_core')
    def __init__(self,config,seed):
        need(type(config) is UnifiedConfig and integer(seed,0,2**63-1),'config/seed')
        self._config=config
        self._core=SequentialCore(DynamicConfig(('x','y'),config.cues,config.depth,config.capacity),seed,config.alphabets,config.limit,'MC')
    @property
    def config(self):return self._config
    @property
    def tick(self):return self._core.tick
    def active(self):return self._core.active()
    def register(self,action_id,semantic):
        need(name(action_id) and name(semantic),'identity');self._core.register(action_id,semantic)
    def set_active(self,action_id,active,semantic):
        need(name(action_id) and name(semantic) and type(active) is bool,'activation');self._core.set_active(action_id,active,semantic)
    def choose(self,cue,values,available=None):
        f=self.config.frame(cue);f.encode(values)
        m=self._core
        need(m.idle() and len(m.trace)<m.limit,'decision state')
        ids=m._available(available) # validate entire mask before any clock change
        f.apply(m,values,cue)
        return m.decide(ids)
    def advance(self,n=1):
        need(integer(n,0,10000),'advance');self._core.advance(n)
    def consequence(self,values):self._core.consequence(values)
    def feedback(self,reward=None):self._core.feedback(reward)
    def finish_without_feedback(self):self._core.finish_without_feedback()
    def defer(self):self._core.defer()
    def settle(self,reward):self._core.settle(reward)
    def abort_episode(self):self._core.abort_episode()
    def set_learning(self,enabled):
        need(type(enabled) is bool,'learning');self._core.set_learning(enabled)
    def inspect(self):
        m=self._core
        return dict(api_version=API_VERSION,tick=m.tick,status='ready' if m.ready is not None else 'pending' if m.pending is not None else 'idle', learning=m.learning,trace_length=len(m.trace),receipt_received=m.receipt is not None,active=m.active(),registered=len(m.registry),effect_rows=len(m.effects),mass_rows=len(m.mass),utility_rows=len(m.utility),support_rows=len(m.support))
    def parameter_digest(self):return self._core.parameter_digest()
    def snapshot(self):
        p=dict(version=API_VERSION,config=asdict(self.config),core=self._core.snapshot())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=MAX_SNAPSHOT,'snapshot size')
            d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','config','core'} and p['version']==API_VERSION,'snapshot')
            need(p['config']==json.loads(dump(asdict(self.config))),'config mismatch')
            t=UnifiedBrain(self.config,0);t._core.restore(p['core'])
            need(t._core.ready is None and integer(t._core.seed,0,2**63-1),'unreachable API state')
            need(t.snapshot()==s,'canonical snapshot');self._core=t._core
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:
            raise ValueError('invalid or incompatible unified snapshot') from exc
