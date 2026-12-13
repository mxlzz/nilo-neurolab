"""NC-F2 pre-data exact memoization of deterministic E01 transitions, per instance."""
from collections import OrderedDict
import random,sys,time
from pathlib import Path
from inherited.experiments.neurolab.kernel import BrainState
from neurocore.multioutcome import JointCore,MODES,profile,dump
from experiments import ncf2 as b

LIMIT=4096
PRIOR=18.03
class CachedJointCore(JointCore):
    def __init__(self,*args):
        super().__init__(*args);self._install()
    def _install(self):
        net=self.shared.net;original=net.step;cache=OrderedDict();names=tuple(n.id for n in net.neurons);inputs=frozenset(n.id for n in net.neurons if n.kind=='input')
        def step(previous,stimuli=None):
            # Only internal valid input path; delegate every other input to original validation.
            if len(previous.neurons)!=len(names) or any(n not in previous.neurons for n in names):return original(previous,stimuli)
            if stimuli is not None and (type(stimuli) is not dict or any(k not in inputs or type(v) is not int or not 0<=v<=255 for k,v in stimuli.items())):return original(previous,stimuli)
            key=(tuple(previous.neurons[n] for n in names),tuple(sorted((stimuli or {}).items())))
            if key in cache:
                row=cache[key];cache.move_to_end(key)
                return BrainState(previous.tick+1,dict(row))
            out=original(previous,stimuli);cache[key]=tuple(out.neurons.items())
            if len(cache)>LIMIT:cache.popitem(last=False)
            return out
        net.step=step
    def restore(self,s):
        super().restore(s);self._install()

def equivalence():
    t=time.monotonic();counts={}
    for mode in MODES:
        a=JointCore(b.CFG,42,mode);z=CachedJointCore(b.CFG,42,mode);rng=random.Random(999);checks=0
        for i in range(8):
            for m in (a,z):b.reg(m,f'a{i}')
        for j in range(128):
            c=b.CFG.cues[j%4];h=1 if j%3 else -1;order=j%2;gap=j%17;ids=a.active();mask=tuple(sorted(rng.sample(ids,2+j%7)))
            for m in (a,z):b.tokens(m,h,order,gap)
            assert a.snapshot()==z.snapshot() and a.scores(c,mask)==z.scores(c,mask);checks+=1
            x=b.query(a,c,mask);y=b.query(z,c,mask);assert x==y and a.snapshot()==z.snapshot();checks+=1
            for k in range(8):
                bit=rng.randrange(2)
                for m in (a,z):m.observe(('token',b.CFG.families[k%2],bit),m.tick+1)
                assert a.snapshot()==z.snapshot();checks+=1
            if j%5:
                for m in (a,z):m.consequence(profile(j%4))
                assert a.snapshot()==z.snapshot();checks+=1
            for m in (a,z):m.feedback(j%3-1) if j%4 else m.finish_without_feedback()
            assert a.snapshot()==z.snapshot();checks+=1
            if j%16==0:
                z.restore(a.snapshot());assert a.snapshot()==z.snapshot();checks+=1
        counts[mode]=checks
    return dict(checks=counts,inner=time.monotonic()-t)

def main(arg):
    if arg=='equivalence':
        x=equivalence();b.write(Path('f2_equivalence.json'),x);print(x,flush=True);return
    b.JointCore=CachedJointCore
    if arg=='fixture':
        t=time.monotonic();b.OUT.mkdir(exist_ok=False);f=b.fixture();bench=b.benchmark();s=time.monotonic()-t
        eq=b.read(Path('f2_equivalence.json'));charge=max(2.,eq['inner']+2.)
        forecast=sum(max(v) for v in bench.values())*4544*8*1.25+s+25+PRIOR+charge
        b.write(b.OUT/'preflight.json',dict(fixture=f,bench=bench,inner=s,forecast=forecast,pass_cost=forecast<=240,equivalence_charge=charge,prior=PRIOR));print(sum(x['checks'] for x in f),s,forecast,flush=True);return
    b.main(arg)
if __name__=='__main__':main(sys.argv[1])
