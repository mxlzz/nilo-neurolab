"""NC-U4-G optional selective writer around unchanged TemporalBrain."""
import json, math
from .dynamic_actions import need, dump, digest
from .temporal_port import TemporalBrain

class SelectivePort:
    VERSION='NC-U4-G-exp'
    def __init__(self,brain,cue,sources,mode='SELECT'):
        need(type(brain) is TemporalBrain and type(sources) is tuple and 2<=len(sources)<=3 and len(set(sources))==len(sources) and all(type(s) is str and 0<len(s)<=64 for s in sources),'schema')
        schema=brain.config.schema(cue)
        need(mode in ('SELECT','FIX','FULL') and brain.config.depth>=4 and schema.raw.depth*(2 if schema.remember else 1)+int(schema.remember)<brain.config.depth,'namespace')
        self.brain=brain;self.cue=cue;self.sources=sources;self.mode=mode
        self.models={};self.errors=[0.]*len(sources);self.n=0
        self._clear()
    @property
    def core(self):return self.brain._brain._core
    def gate(self):return 0 if self.mode=='FIX' else min(range(len(self.sources)),key=lambda i:self.errors[i])
    def _clear(self):self.traces={};self.latch=None;self.selected=None;self.action=None;self.explored=None
    def token(self,source,bit):
        need(self.core.idle() and not self.core.trace and self.action is None and source in self.sources and source not in self.traces and type(bit) is bool,'token')
        if not self.traces:self.selected=self.gate()
        self.brain.advance(1);self.traces[source]=int(bit)
        if self.mode!='FULL' and source==self.sources[self.selected]:self.latch=int(bit)
    def bits(self):
        need(len(self.traces)==len(self.sources),'incomplete prefix')
        if self.mode=='FULL':raw=tuple(self.traces[s] for s in self.sources)
        else:
            need(self.latch is not None,'latch')
            raw=(self.selected//2,self.selected%2,self.latch)
        return raw+(0,)*(self.brain.config.depth-len(raw)-1)+(1,)
    def choose(self,available):
        need(self.action is None and self.core.idle() and not self.core.trace,'state')
        bits=self.bits()
        a=self.brain._brain.choose(self.cue,{'b'+str(i):bool(b) for i,b in enumerate(bits)},available)
        if self.core.learning:
            p=self.core.pending;need(p is not None and p[1]==a and type(p[4]) is bool,'exploration')
            self.action=a;self.explored=p[4]
        else:self._clear()
        return a
    def learn(self,effect,reward):
        need(self.action is not None and type(reward) is int and reward in (-1,0,1) and type(effect) is tuple and effect in self.core.profiles,'feedback')
        y=self.core.profiles.index(effect)
        self.brain.consequence(effect);self.brain.feedback(reward)
        if self.explored:
            n=len(self.core.profiles)
            for i,s in enumerate(self.sources):
                k=(i,self.traces[s],self.action);row=self.models.setdefault(k,[1]*n);total=sum(row)
                self.errors[i]+=sum((v/total-int(j==y))**2 for j,v in enumerate(row));row[y]+=1
            self.n+=1
        self._clear()
    def finish(self):
        need(self.action is not None,'finish')
        self.brain.finish_without_feedback();self._clear()
    def model_state(self):
        return dict(models=[[list(k),v] for k,v in sorted(self.models.items())],errors=self.errors,n=self.n)
    def digest(self):return digest(dump([self.brain.parameter_digest(),self.model_state()]))
    def snapshot(self):
        need(not self.traces and self.core.idle() and not self.core.trace,'idle snapshot')
        p=dict(version=self.VERSION,brain=self.brain.snapshot(),cue=self.cue,sources=self.sources,mode=self.mode,gate=self.model_state())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=128*1024*1024,'size')
        p=json.loads(s);v=p['payload'];need(set(p)=={'payload','sha256'} and p['sha256']==digest(dump(v)) and set(v)=={'version','brain','cue','sources','mode','gate'} and (v['version'],v['cue'],tuple(v['sources']),v['mode'])==(self.VERSION,self.cue,self.sources,self.mode),'snapshot')
        b=TemporalBrain(self.brain.config,0);b.restore(v['brain']);t=SelectivePort(b,self.cue,self.sources,self.mode);g=v['gate']
        need(set(g)=={'models','errors','n'} and type(g['n']) is int and 0<=g['n']<=10**9 and len(g['errors'])==len(self.sources) and all(type(x) in (int,float) and math.isfinite(x) and 0<=x<=2*g['n']+1e-8 for x in g['errors']),'gate')
        t.n=g['n'];t.errors=g['errors'];n=len(t.core.profiles)
        for k,row in g['models']:
            need(type(k) is list and len(k)==3 and type(k[0]) is int and 0<=k[0]<len(self.sources) and type(k[1]) is int and k[1] in (0,1) and k[2] in t.core.registry and tuple(k) not in t.models and len(row)==n and all(type(x) is int and 1<=x<=t.n+1 for x in row),'model')
            t.models[tuple(k)]=row
        need(all(sum(sum(v)-n for k,v in t.models.items() if k[0]==i)==t.n for i in range(len(self.sources))),'count')
        need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
