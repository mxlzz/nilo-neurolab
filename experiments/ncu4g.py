"""Frozen NC-U4-G engineering runner."""
import itertools,json,sys,time,platform,resource
from pathlib import Path
from collections import Counter
import numpy as np
from experiments import ncu4d as d
from experiments.ncu4e import clone,sha,WANT,EXPECTED
from neurocore.selective_port import SelectivePort
from neurocore.dynamic_actions import dump
SOURCES=('alpha','beta','gamma'); MODES=('SELECT','FIX','FULL')
BITS=list(itertools.product(range(2),repeat=3));ORDERS=list(itertools.permutations(range(3)))
TRAIN=(ORDERS[0],ORDERS[-1]);HOLD=[o for o in ORDERS if o not in TRAIN]
def make(s,mode):return SelectivePort(clone(s).b,'temporal',SOURCES,mode)
def prefix(p,x,o):
    for i in o:p.token(SOURCES[i],bool(x[i]))
    return p.bits()
def key(p,b):return (d.CUES.index(p.cue),*(2*v-1 for v in b[::-1]))
def run_episode(p,x,o,rel,train):
    b=prefix(p,x,o);g=p.selected;k=key(p,b);scores={a:p.core.value(k,a) for a in d.TEMP}
    a=p.choose(d.TEMP);e=p.explored;target=d.TEMP[x[rel]];ok=a==target
    if train:p.learn(d.PROFILES[3 if ok else 0],1 if ok else -1)
    elif p.core.learning:p.finish()
    return dict(x=x,order=o,bits=b,gate=g,action=a,explored=e,target=target,effect=(3 if ok else 0) if train else None,reward=(1 if ok else -1) if train else None,scores=scores,strict=scores[target]>max(v for z,v in scores.items() if z!=target)+1e-10,tick=p.brain.tick)
def probe(p,rel):
    p.brain.set_learning(False);before=p.digest()
    rows=[run_episode(p,x,o,rel,False) for o in HOLD for x in BITS]
    assert before==p.digest();return rows
def restore(p):
    snap=p.snapshot();q=SelectivePort(d.TemporalBrain(d.CONFIG,0),'temporal',SOURCES,p.mode);q.restore(snap);assert q.snapshot()==snap
    return q
def regression(p):
    a=d.Actor(0);a.b=p.brain
    rows,_=d.collect(a,d.environment(202612200200),d.CUES);return rows,d.summarize(rows)
def guard(fn):
    try:fn()
    except ValueError:return True
    raise AssertionError('guard')
def preflight(s,out):
    assert sha(s)==EXPECTED
    p=make(s,'SELECT');rows,summary=regression(p);assert summary==WANT
    old={d.packed('temporal',x) for x in d.COMB}
    new=set()
    for mode in MODES:
        q=make(s,mode)
        for i in range(3):
            q.errors=[float(j!=i) for j in range(3)]
            for x in BITS:
                new.add(prefix(q,x,TRAIN[0]));q._clear()
    assert not (new & old) and all(b[-1]==1 for b in new)
    assert guard(lambda:p.choose(d.TEMP))
    p.token(SOURCES[0],False);assert guard(lambda:p.token(SOURCES[0],True));assert guard(p.snapshot);p._clear()
    p.brain.set_learning(True);z=p.digest();r=run_episode(p,BITS[0],TRAIN[0],0,False);assert type(r['explored']) is bool and z==p.digest();q=restore(p)
    # malformed checksum rejection without mutation
    snap=q.snapshot();assert guard(lambda:q.restore(snap.replace('"sha256":"','"sha256":"x',1))) and q.snapshot()==snap
    assert run_episode(p,BITS[1],TRAIN[1],0,False)==run_episode(q,BITS[1],TRAIN[1],0,False) and p.snapshot()==q.snapshot()
    d.json_file(out/'preflight.json',dict(passed=True,summary=summary,rows=rows,namespace_keys=sorted(new),ceilings=[32,16],source=EXPECTED,guards=True))
def old_rows(t):
    i=d.CUES.index('temporal')
    def keep(k):return k[0]!=i or k[1]==-1
    return {f:[r for r in rows if keep(r if f=='support' else r[0])] for f,rows in t.items()}
def main():
    s=Path(sys.argv[1]).read_text();out=Path(sys.argv[2]);out.mkdir();start=time.monotonic();preflight(s,out)
    base=clone(s).tables();summary={}
    for rel in (0,2):
        for mode in MODES:
            nm=f'{rel}_{mode}';p=make(s,mode);folder=out/nm;folder.mkdir();p.brain.set_learning(True)
            cov=Counter();ec=Counter()
            d.emit(out/'ledger.jsonl',dict(arm=nm,status='START'))
            with (folder/'train.jsonl').open('x') as j:
                for rnd in range(128):
                    for o in TRAIN:
                        for i in range(8):
                            x=BITS[(i+rnd)%8];r=run_episode(p,x,o,rel,True);j.write(dump(r)+'\n')
                            cov[tuple(r['bits']),r['action']]+=1
                            if r['explored']:
                                for h,v in enumerate(x):ec[h,v,r['action']]+=1
            g=p.gate();before=p.digest();holds=probe(p,rel);p.brain.set_learning(True)
            active=[run_episode(p,BITS[i%8],ORDERS[i%6],rel,False) for i in range(64)]
            assert before==p.digest();retained=probe(p,rel);assert before==p.digest()
            rows,reg=regression(p);old_exact=old_rows(p.core.tables())==old_rows(base)
            snap=p.snapshot();(folder/'checkpoint.json').write_text(snap);q=restore(p)
            assert run_episode(p,BITS[0],HOLD[0],rel,False)==run_episode(q,BITS[0],HOLD[0],rel,False) and p.snapshot()==q.snapshot()
            d.json_file(folder/'probes.json',dict(hold=holds,active=active,retained=retained,regression=rows))
            minexp=min(ec[i,b,a] for i in range(3) for b in (0,1) for a in d.TEMP)
            keys={tuple(r['bits']) for r in holds};minkey=min(cov[k,a] for k in keys for a in d.TEMP)
            hits=sum(r['strict'] for r in holds);ret=sum(r['strict'] for r in retained)
            expected=(hits<=16 if mode=='FIX' and rel==2 else hits==32)
            passed=expected and hits==ret and minexp>=4 and minkey>=4 and old_exact and reg==WANT and (mode!='SELECT' or g==rel)
            row=dict(gate=g,gate_state=p.model_state(),hits=hits,retained=ret,exploration_min=minexp,key_min=minkey,regression=reg,old_exact=old_exact,restore=True,retention=True,checkpoint_sha256=sha(snap),passed=passed)
            summary[nm]=row;d.json_file(folder/'summary.json',row);d.emit(out/'ledger.jsonl',dict(arm=nm,status='COMPLETE',passed=passed))
    d.json_file(out/'summary.json',dict(arms=summary,passed=all(r['passed'] for r in summary.values()),seconds=time.monotonic()-start,python=platform.python_version(),numpy=np.__version__,platform=platform.platform(),rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
if __name__=='__main__':main()
