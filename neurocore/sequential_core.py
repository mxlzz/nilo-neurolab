"""NC-U2-S: finite episodic return on captured action contexts; U2 unchanged."""
import json
from .predictive_context import PredictiveContextCore
from .dynamic_actions import need,integer,name,dump,digest
VERSION='NC-U2-S-exp'
class SequentialCore(PredictiveContextCore):
    def __init__(self,config,seed,alphabets,limit=8,credit='MC'):
        need(integer(limit,1,8) and credit in ('MC','LAST'),'trace config')
        super().__init__(config,seed,alphabets,'U');self.limit=limit;self.credit=credit;self.trace=[]
    def observe(self,event,tick):
        if type(event) is tuple and event and event[0]=='cue':need(len(self.trace)<self.limit,'trace full')
        super().observe(event,tick)
    def register(self,action_id,semantic):
        need(not self.trace,'open trace');super().register(action_id,semantic)
    def set_active(self,action_id,active,semantic=None):
        need(not self.trace,'open trace');super().set_active(action_id,active,semantic)
    def set_learning(self,enabled):
        need(not self.trace,'open trace');super().set_learning(enabled)
    def feedback(self,r=None):
        if r is None:return
        need(not self.trace,'open trace');super().feedback(r)
    def defer(self):
        need(self.learning and self.pending is not None and len(self.trace)<self.limit,'defer')
        c,a,v,*_=self.pending;self.trace.append((*self.context(c,v),a));super().finish_without_feedback()
    def settle(self,reward):
        if reward is None:return
        need(self.idle() and self.learning and self.trace and integer(reward,-1,1),'settle')
        for k in self.trace if self.credit=='MC' else self.trace[-1:]:
            s,l=self.mass.get(k,(0.,1.));self.mass[k]=(31/32*s+reward/32,31/32*l)
        self.trace=[]
    def abort_episode(self):
        need(self.idle() and self.trace,'abort');self.trace=[]
    def snapshot(self):
        p=dict(version=VERSION,base=super().snapshot(),limit=self.limit,credit=self.credit,trace=self.trace)
        return dump(dict(payload=p,sha256=digest(dump(p))))
    def restore(self,s):
        try:
            need(type(s) is str and len(s.encode())<=64*1024*1024,'size');d=json.loads(s);p=d['payload']
            need(set(d)=={'payload','sha256'} and d['sha256']==digest(dump(p)) and set(p)=={'version','base','limit','credit','trace'} and p['version']==VERSION and p['limit']==self.limit and p['credit']==self.credit,'snapshot')
            b=PredictiveContextCore(self.config,self.seed,self.alphabets,'U');b.restore(p['base']);t=SequentialCore(self.config,b.seed,self.alphabets,self.limit,self.credit);t.__dict__.update(b.__dict__)
            q=p['trace'];need(type(q) is list and len(q)<=t.limit and (not q or t.learning) and (len(q)<t.limit or t.idle()),'trace')
            for k in q:
                need(type(k) is list and len(k)==t.config.depth+2 and integer(k[0],0,t.C-1) and all(type(x) is int and x in (-1,1) for x in k[1:-1]) and name(k[-1]) and k[-1] in t.registry and t.registry[k[-1]][1],'trace row')
            t.trace=[tuple(k) for k in q];need(t.snapshot()==s,'canonical');self.__dict__.update(t.__dict__)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError,RecursionError) as exc:raise ValueError('invalid sequence snapshot') from exc
