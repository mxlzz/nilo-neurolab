"""U4-B paired exact arithmetic and engineering cost; no scientific training cohort."""
import sys,time,statistics,resource,json,hashlib
from pathlib import Path
from neurocore.api_unified import UnifiedBrain,UnifiedConfig,Field,Frame
from neurocore.optimized_predictor import OptimizedUnifiedBrain
from neurocore.dynamic_actions import dump,digest
from experiments import ncu4a as old
from experiments.ncu3 import IDS,MOV,obsA,obsB
ROOT=Path(sys.argv[1]);ALPH=((-1,1),(-1,1))

def pair(cfg,s):
    b=UnifiedBrain(cfg,0);o=OptimizedUnifiedBrain(cfg,99);b.restore(s);o.restore(s);assert b.snapshot()==o.snapshot()==s;return b,o

def same(b,o):
    assert b.snapshot()==o.snapshot() and b.parameter_digest()==o.parameter_digest() and o._core._query is None

def queries(b,o,cue,ids):
    x,y=b._core,o._core
    for mask in (ids,ids[:1],()):
        assert x.scores(cue,mask)==y.scores(cue,mask)
        assert x.predictive_representation(cue,mask)==y.predictive_representation(cue,mask)
    for a in ids:assert x.predict(cue,a)==y.predict(cue,a)
    assert y._query is None

def parity():
    rows=[]
    for seed in range(20261214040100,20261214040104):
        for stage,probe_stage in [('sense','sense'),('joint','joint'),('final','retain')]:
            z=json.loads((ROOT/'results/science'/f'{seed}_U'/f'{stage}.json').read_text());a=UnifiedBrain(old.CFG,0);a._core.restore(z['snapshot']);b,o=pair(old.CFG,a.snapshot());n=0
            for x in (b,o):x.set_learning(False)
            d=b.parameter_digest()
            def choose(cue,obs,ids,p):
                nonlocal n
                # Use raw pre-cue state for score comparison, then same public choose.
                for x in (b,o):
                    f=x.config.frame(cue);f.apply(x._core,obs,cue)
                kb=b._core.context(b._core.ready[0],b._core.ready[1]);ko=o._core.context(o._core.ready[0],o._core.ready[1]);assert kb==ko
                with o._core._scope():scores={i:o._core.value(ko,i) for i in ids}
                assert scores=={i:b._core.value(kb,i) for i in ids}==p['scores']
                assert b._core.decide(ids)==o._core.decide(ids)==p['a'];same(b,o);assert d==o.parameter_digest();n+=1
            for p in z['probes']:
                if p['stage']!=probe_stage:continue
                if p['kind']=='sense':choose('sense',obsA(p['obs']),IDS,p)
                else:
                    for j in p['path']:choose('move',obsB(j['p'],p['goal']),MOV,j)
            for x in (b,o):x.set_learning(True)
            same(b,o);b,o=pair(old.CFG,o.snapshot());same(b,o);rows.append(dict(seed=seed,stage=stage,decisions=n,archived_sha256=hashlib.sha256(z['snapshot'].encode()).hexdigest()))
    return rows

def fixture():
    # Reuse U4-A guards and operation-by-operation raw parity, without new cohort.
    prev=old.UnifiedBrain;old.UnifiedBrain=OptimizedUnifiedBrain
    try:checks=old.fixtures()
    finally:old.UnifiedBrain=prev
    f=Frame((Field('n','int',(0,1),True),Field('z','bool',(False,True))),3);cfg=UnifiedConfig((('c',f),),ALPH,3,2);b=UnifiedBrain(cfg,7);o=OptimizedUnifiedBrain(cfg,7);ids=('a','b','c');extra=[];cost=[[],[]]
    for x in (b,o):
        for a in ids:x.register(a,a)
    def check(label):same(b,o);extra.append(label)
    def both(method,*args):
        r=[]
        for i,x in enumerate((b,o)):
            t=time.perf_counter();r.append(getattr(x,method)(*args));cost[i].append((time.perf_counter()-t)*1000)
        assert r[0]==r[1];check(method);return r[0]
    for i in range(18):
        obs={'n':(None,0,1)[i%3],'z':bool(i%2)}
        both('choose','c',obs,ids);queries(b,o,'c',ids)
        both('consequence',((-1,1),(1,-1),(1,1))[i%3]);queries(b,o,'c',ids)
        both('feedback',None);both('feedback',(-1,0,1)[i%3]);queries(b,o,'c',ids);check('queries_after_update')
    both('choose','c',{'n':None,'z':False});both('defer');b,o=pair(cfg,o.snapshot());check('trace_restore');both('choose','c',{'n':1,'z':True});b,o=pair(cfg,o.snapshot());check('pending_restore');both('consequence',(1,1));both('defer');both('settle',1);queries(b,o,'c',ids);check('terminal_update_queries')
    both('set_active','b',False,'b');queries(b,o,'c',('a','c'));both('set_active','b',True,'b')
    s=o.snapshot()
    for fn in (lambda:o._core.scores('c',('missing',)),lambda:o._core.predictive_representation('bad',ids),lambda:o._core.decide()):
        old.reject(o,fn);assert o._core._query is None;check('scope_cleanup_exception')
    # Force exception inside a populated scope; never leak derived index.
    try:
        with o._core._scope():
            o._core._p((0,1,1,1),'a');raise RuntimeError('fixture')
    except RuntimeError:pass
    assert o._core._query is None and o.snapshot()==s;check('scope_cleanup_populated')
    b,o=pair(cfg,s);queries(b,o,'c',ids);check('cross_restore_queries')
    return dict(base_checks=checks,extra_checks=extra,update_samples_ms=cost,update_total_ms=[sum(c) for c in cost])

def resources():
    f=Frame(tuple(Field(f'b{i}','bool',(False,True)) for i in range(8)),8);cfg=UnifiedConfig((('c',f),),((-1,1),)*3,32,8);b=UnifiedBrain(cfg,42);ids=tuple(f'a{i:02}' for i in range(32))
    for a in ids:b.register(a,a)
    m=b._core;data=[]
    def values(k):return {f'b{i}':bool(k&(1<<(7-i))) for i in range(8)}
    for start,end in ((0,128),(128,256)):
        for i in range(start,end):
            k=(0,*[2*q-1 for q in reversed(f.encode(values(i)))])
            m.utility[k]=tuple((1. if j==i%8 else -.5) for j in range(8));m.support.update((*k,j) for j in range(8))
            for j,a in enumerate(ids):
                y=(i+j)%8;m.effects[(*k,a)]=tuple(float(z==y) for z in range(8));m.mass[(*k,a)]=(.25 if j==i%32 else -.25,.5)
        b.set_learning(False);s=b.snapshot();x,y=pair(cfg,s);d=x.parameter_digest();timings={}
        for label,k in [('known',1)]+([('missing',200)] if end==128 else []):
            samples=[[],[]]
            for i in range(8):
                actions=[None,None]
                for j in ((0,1) if i%2==0 else (1,0)):
                    z=(x,y)[j];t=time.perf_counter();actions[j]=z.choose('c',values(k));samples[j].append((time.perf_counter()-t)*1000)
                assert actions[0]==actions[1];same(x,y)
            # Same pre-cue context scores, separate clones, not timed.
            a,c=pair(cfg,x.snapshot());f.apply(a._core,values(k),'c');f.apply(c._core,values(k),'c');key=a._core.context(a._core.ready[0],a._core.ready[1])
            with c._core._scope():assert {i:a._core.value(key,i) for i in ids}=={i:c._core.value(key,i) for i in ids}
            assert d==x.parameter_digest()==y.parameter_digest();med=[statistics.median(v) for v in samples]
            timings[label]=dict(samples_ms=samples,median_ms=med,max_ms=[max(v) for v in samples],speedup=med[0]/med[1]);assert med[0]/med[1]>=3 if label=='missing' else med[1]<=2*med[0]
        data.append(dict(contexts=end,rows=end*32,snapshot_bytes=len(s.encode()),timings=timings,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss));b.set_learning(True)
    return data

if __name__=='__main__':
    start=time.monotonic();out=dict(parity=parity(),fixture=fixture(),resources=resources());out.update(total_seconds=time.monotonic()-start,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,passed=True);print(json.dumps(out,indent=2))
