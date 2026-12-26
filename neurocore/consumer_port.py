"""NC-U4-I: local transactional consumer for H, one writer, no persistent pending."""
import json, os, secrets, tempfile
from pathlib import Path
from .dynamic_actions import need,dump,digest
from .partitioned_port import PartitionedPort

def atomic_write(path,data):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class LocalConsumer:
    VERSION='NC-U4-I-exp'
    def __init__(self,h,path,allowed):
        need(type(h) is PartitionedPort and type(allowed) is tuple and allowed and len(set(allowed))==len(allowed) and all(a in h.port.brain.active() for a in allowed),'config')
        self.h=PartitionedPort(h.port);self.path=Path(path);self.allowed=allowed
        self.origin=digest(h.snapshot());self.revision=0;self.pending=None
        if self.path.exists():
            data=self.path.read_text(encoding='utf-8');self._restore(data);self.committed=data
        else:
            self.committed=self._encode(0);atomic_write(self.path,self.committed)
    def _encode(self,revision):
        p=dict(version=self.VERSION,origin=self.origin,allowed=self.allowed,revision=revision,h=self.h.snapshot())
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def _restore(self,s):
        d=json.loads(s);p=d['payload']
        need(set(d)=={'payload','sha256'} and set(p)=={'version','origin','allowed','revision','h'} and d['sha256']==digest(dump(p)) and p['version']==self.VERSION and p['origin']==self.origin and tuple(p['allowed'])==self.allowed and type(p['revision']) is int and p['revision']>=0,'consumer snapshot')
        temp=PartitionedPort(self.h.port) if self.h.port.core.idle() and not self.h.port.traces else None
        need(temp is not None,'restore must use idle instance')
        temp.restore(p['h']);self.h=temp;self.revision=p['revision']
        need(self._encode(self.revision)==s,'canonical')
    def _rollback(self):
        # Replace any pending instance with a known idle checkpoint via its constructor.
        p=self.h.port
        from .selective_port import SelectivePort
        from .temporal_port import TemporalBrain
        idle=SelectivePort(TemporalBrain(p.brain.config,0),p.cue,p.sources,p.mode)
        self.h=PartitionedPort(idle);self._restore(self.committed);self.pending=None
    def state(self):
        p=self.h.port
        return dict(version=self.VERSION,revision=self.revision,sources=list(p.sources),allowed=list(self.allowed),profiles=[list(x) for x in p.core.profiles],gate=p.gate(),exploratory_updates=p.n,mean_errors=[x/p.n if p.n else None for x in p.errors],parameter_digest=p.digest(),committed_sha256=digest(self.committed),pending=self.pending.copy() if self.pending else None)
    def choose(self,tokens,available):
        p=self.h.port
        need(self.pending is None,'pending')
        need(type(tokens) is list and len(tokens)==len(p.sources) and all(type(x) is list and len(x)==2 and type(x[0]) is str and x[0] in p.sources and type(x[1]) is bool for x in tokens) and len({x[0] for x in tokens})==len(p.sources),'tokens')
        need(type(available) is list and available and all(type(a) is str and a in self.allowed for a in available) and len(set(available))==len(available),'mask')
        try:
            p.brain.set_learning(True)
            for source,bit in tokens:p.token(source,bit)
            action=p.choose(tuple(available))
            self.pending=dict(id=secrets.token_hex(16),revision=self.revision,action=action,explored=p.explored,gate=p.selected)
            return self.state()
        except Exception:
            self._rollback();raise
    def result(self,token,revision,effect,reward):
        p=self.h.port;pending=self.pending
        need(pending is not None and type(token) is str and token==pending['id'] and type(revision) is int and revision==self.revision,'stale result')
        noresult=effect is None and reward is None
        need(noresult or (type(effect) is list and all(type(x) is int for x in effect) and tuple(effect) in p.core.profiles and type(reward) is int and reward in (-1,0,1)),'result')
        try:
            if noresult:p.finish()
            else:p.learn(tuple(effect),reward)
            data=self._encode(self.revision+1)
            atomic_write(self.path,data)
        except Exception:
            self._rollback();raise
        self.revision+=1;self.committed=data;self.pending=None
        return self.state()
