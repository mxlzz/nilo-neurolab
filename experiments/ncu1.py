"""Frozen NC-U1 development runner. Raw records include evaluator-only context/reward."""
import sys,json,random,hashlib,time,resource
from collections import Counter
from pathlib import Path
from neurocore.unified_core import UnifiedCore
from neurocore.multioutcome import JointCore,DynamicConfig,profile

CFG=DynamicConfig(('x','y'),('choice',),2,8)
OLD=tuple(f'a{i}' for i in range(4));NEW=tuple(f'b{i}' for i in range(4))
SEEDS=range(20261214010100,20261214010104)

def hist(m,c):
    for b in (c,0):m.observe(('token','x',b),m.tick+1)
    assert m.memory_values()==((-1,2*c-1),-1)

def cue(m):m.observe(('cue','choice'),m.tick+1)
def reg(m,ids):
    for a in ids:m.register(a,a)
def make(cls,seed):
    m=cls(CFG,seed);reg(m,OLD);return m

def rejects(m,f):
    before=m.snapshot()
    try:f()
    except ValueError:pass
    else:raise AssertionError('accepted invalid operation')
    assert m.snapshot()==before

def fixture():
    m=make(UnifiedCore,SEEDS[0]);hist(m,0);cue(m)
    ready=m.snapshot();n=UnifiedCore(CFG,0);n.restore(ready);assert n.snapshot()==ready
    rejects(m,lambda:m.decide(('missing',)))
    assert m.decide(()) is None and m.idle()
    m.restore(ready);a=m.decide(OLD);assert n.decide(OLD)==a
    m.consequence(profile(0));n.consequence(profile(0));m.advance(8);n.advance(8)
    s=m.snapshot();p=UnifiedCore(CFG,0);p.restore(s);assert p.snapshot()==s==n.snapshot()
    m.feedback(None);assert m.snapshot()==s
    rejects(m,lambda:m.consequence(profile(1)))
    rejects(m,lambda:m.register('z','z'))
    for z in (m,n,p):z.feedback(0)
    assert m.snapshot()==n.snapshot()==p.snapshot() and m.tables()['mass']
    d=m.parameter_digest();m.set_active(a,False,a);m.set_active(a,True,a);assert m.parameter_digest()==d
    rejects(m,lambda:m.restore(s[:-1]))
    o=make(UnifiedCore,SEEDS[1]);old=o.snapshot();m.advance(64);assert o.snapshot()==old
    hist(m,0);cue(m);m.decide(OLD);m.consequence(profile(1));m.finish_without_feedback();assert m.idle()
    return {'ready_restore':True,'pending_restore':True,'continuation':True,'invalid_mask':True,'empty_mask':True,'none_zero_distinct':True,'duplicate_consequence':True,'pending_register':True,'retire_return':True,'bad_restore':True,'isolation':True,'no_feedback_close':True}

def run(cls,seed):
    m=make(cls,seed);perm=list(range(4));random.Random(seed+1000000).shuffle(perm)
    effects={a:perm[i] for ids in (OLD,NEW) for i,a in enumerate(ids)};target=[perm[0],perm[1]]
    raw=[];probes=[];coverage=Counter();checkpoints={}
    def train(phase,c,ids,feedback):
        hist(m,c);cue(m);a=m.decide(ids);assert a in ids
        y=effects[a];r=(1 if y==target[c] else -1) if feedback else None
        m.consequence(profile(y));m.advance(8)
        if feedback:m.feedback(r)
        else:m.finish_without_feedback()
        coverage[phase,c,a]+=1;raw.append([phase,c,a,y,r,m.tick])
    def probe(phase,ids,contexts=(0,1)):
        m.set_learning(False)
        for c in contexts:
            hist(m,c);scores=m.scores('choice',ids);cue(m);a=m.decide(ids)
            rank=all(scores[a]>v for b,v in scores.items() if b!=a)
            probes.append(dict(phase=phase,context=c,ids=ids,scores=scores,selected=a,correct=effects[a]==target[c],strict=rank,tick=m.tick))
        m.set_learning(True)
    for _ in range(256):
        for c in (0,1):train('acquire',c,OLD,True)
    probe('acquire',OLD);checkpoints['acquire']=m.snapshot()
    reg(m,NEW)
    for _ in range(256):
        for c in (0,1):train('expand',c,NEW,False)
    probe('expand_old',OLD);probe('expand_new',NEW);checkpoints['expand']=m.snapshot()
    target[0]=perm[2]
    for _ in range(256):train('reverse',0,OLD,True)
    probe('reverse_old',OLD);probe('reverse_new',NEW);checkpoints['reverse']=m.snapshot()
    d=m.parameter_digest();m.advance(64);assert m.parameter_digest()==d
    probe('retain_old',OLD);probe('retain_new',NEW);assert m.parameter_digest()==d
    best=NEW[perm.index(target[0])];before=m.parameter_digest();m.set_active(best,False,best)
    m.set_learning(False);hist(m,0);cue(m);alt=m.decide();assert alt!=best and alt in OLD+NEW
    m.set_learning(True);m.set_active(best,True,best);assert m.parameter_digest()==before
    probe('return_new',NEW,(0,));s=m.snapshot();clone=cls(CFG,0);clone.restore(s);assert clone.snapshot()==s
    checkpoints['final']=s
    null=make(UnifiedCore,seed);null.set_learning(False);null_hits=0
    for c in (0,1):
        hist(null,c);cue(null);null_hits+=effects[null.decide(OLD)]==perm[c]
    assert null_hits<=1
    expected_coverage=[coverage[p,c,a] for p,ids,cs in (('acquire',OLD,(0,1)),('expand',NEW,(0,1)),('reverse',OLD,(0,))) for c in cs for a in ids]
    correct=sum(x['correct'] and x['strict'] for x in probes)
    return dict(seed=seed,arm=cls.__name__,perm=perm,events=raw,probes=probes,coverage=[[list(k),v] for k,v in sorted(coverage.items())],min_coverage=min(expected_coverage),passed=correct==len(probes) and min(expected_coverage)>=8,strict_correct=correct,probe_count=len(probes),null_hits=null_hits,checkpoints=checkpoints,tables=m.tables(),parameter_digest=m.parameter_digest(),snapshot_bytes=len(s.encode()),retire_alternative=alt)

if __name__=='__main__':
    out=Path(sys.argv[1]);out.mkdir(exist_ok=False);t=time.monotonic();f=fixture();(out/'fixture.json').write_text(json.dumps(f,sort_keys=True))
    for seed in SEEDS:
        for cls in (UnifiedCore,JointCore):
            r=run(cls,seed);(out/f'{seed}_{cls.__name__}.json').write_text(json.dumps(r,sort_keys=True,separators=(',',':')))
            print(seed,cls.__name__,r['strict_correct'],r['probe_count'],r['min_coverage'],r['passed'],flush=True)
    (out/'timing.json').write_text(json.dumps(dict(wall_s=time.monotonic()-t,peak_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))
