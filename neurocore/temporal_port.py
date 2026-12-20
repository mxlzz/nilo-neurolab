"""NC-U4-C experimental port: designed per-cue one-frame memory, U4-B learner unchanged."""
from dataclasses import dataclass, asdict
import json
from .dynamic_actions import need, integer, dump, digest
from .sensor_frame import Field, Frame
from .api_unified import UnifiedConfig, MAX_SNAPSHOT
from .optimized_predictor import OptimizedUnifiedBrain

VERSION = 'NC-U4-C-exp'

@dataclass(frozen=True)
class TemporalSchema:
    raw: Frame
    remember: bool = False
    def __post_init__(self):
        need(type(self.raw) is Frame and type(self.remember) is bool, 'schema')

@dataclass(frozen=True)
class TemporalConfig:
    schemas: tuple
    alphabets: tuple
    depth: int = 5
    capacity: int = 16
    limit: int = 4
    def __post_init__(self):
        need(integer(self.depth, 2, 8), 'depth')
        need(type(self.schemas) is tuple and 1 <= len(self.schemas) <= 4, 'schemas')
        need(all(type(p) is tuple and len(p) == 2 and type(p[1]) is TemporalSchema for p in self.schemas), 'schema')
        need(all(s.raw.depth * (2 if s.remember else 1) + int(s.remember) <= self.depth for _,s in self.schemas), 'width')
        self.inner()
    def inner(self):
        f = Frame(tuple(Field('b'+str(i),'bool',(False,True)) for i in range(self.depth)), self.depth)
        return UnifiedConfig(tuple((c,f) for c,_ in self.schemas),self.alphabets,self.capacity,self.limit)
    def schema(self,cue):
        need(type(cue) is str and cue in tuple(c for c,_ in self.schemas),'cue')
        return dict(self.schemas)[cue]

class TemporalBrain:
    __slots__ = ('_config','_brain','_previous')
    def __init__(self,config,seed):
        need(type(config) is TemporalConfig,'config')
        self._config=config
        self._brain=OptimizedUnifiedBrain(config.inner(),seed)
        self._previous={c:None for c,s in config.schemas if s.remember}
    @property
    def config(self):return self._config
    @property
    def tick(self):return self._brain.tick
    def active(self):return self._brain.active()
    def register(self,action_id,semantic):self._brain.register(action_id,semantic)
    def set_active(self,action_id,active,semantic):self._brain.set_active(action_id,active,semantic)
    def _bits(self,cue,values):
        s=self.config.schema(cue);raw=s.raw.encode(values)
        p=self._previous.get(cue)
        bits=((int(p is not None),*(p if p is not None else (0,)*s.raw.depth),*raw) if s.remember else raw)
        return raw,bits+(0,)*(self.config.depth-len(bits))
    def observe_frame(self,cue,values):
        s=self.config.schema(cue);raw=s.raw.encode(values)
        need(self._brain._core.idle(),'observation state')
        self._brain.advance(1)
        if s.remember:self._previous[cue]=raw
    def choose(self,cue,values,available=None):
        raw,bits=self._bits(cue,values)
        a=self._brain.choose(cue,{'b'+str(i):bool(b) for i,b in enumerate(bits)},available)
        if cue in self._previous:self._previous[cue]=raw
        return a
    def advance(self,n=1):self._brain.advance(n)
    def consequence(self,values):self._brain.consequence(values)
    def feedback(self,reward=None):self._brain.feedback(reward)
    def finish_without_feedback(self):self._brain.finish_without_feedback()
    def defer(self):self._brain.defer()
    def settle(self,reward):self._brain.settle(reward)
    def abort_episode(self):self._brain.abort_episode()
    def set_learning(self,enabled):self._brain.set_learning(enabled)
    def inspect(self):
        out=self._brain.inspect();out.update(api_version=VERSION,history_present={c:v is not None for c,v in self._previous.items()});return out
    def parameter_digest(self):return self._brain.parameter_digest()
    def snapshot(self):
        p=dict(version=VERSION,config=asdict(self.config),previous=self._previous,brain=self._brain.snapshot())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=2*MAX_SNAPSHOT,'size')
            d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and set(p)=={'version','config','previous','brain'} and d['sha256']==digest(dump(p)) and p['version']==VERSION,'snapshot')
            need(p['config']==json.loads(dump(asdict(self.config))),'config mismatch')
            t=TemporalBrain(self.config,0);h=p['previous']
            need(type(h) is dict and set(h)==set(t._previous),'history keys')
            for c,raw in h.items():
                if raw is not None:
                    need(type(raw) is list,'history')
                    raw=tuple(raw);self.config.schema(c).raw.decode(raw)
                t._previous[c]=raw
            t._brain.restore(p['brain'])
            need(t.snapshot()==s,'canonical snapshot')
            self._brain=t._brain;self._previous=t._previous
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:
            raise ValueError('invalid temporal snapshot') from exc
