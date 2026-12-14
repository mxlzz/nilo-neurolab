"""NC-U4-A engineering parity and bounded synthetic cost; no scientific cohort."""
import itertools,json,statistics,time,resource,sys,hashlib
from pathlib import Path
from neurocore.api_unified import UnifiedBrain,UnifiedConfig,Field,Frame
from neurocore.dynamic_actions import DynamicConfig,dump,digest
from neurocore.sequential_core import SequentialCore
from experiments.ncu3 import A,B,IDS,MOV,CONFIG,obsA,obsB

ROOT=Path(sys.argv[1])
ALPH=((-1,1),(-1,1))
CFG=UnifiedConfig((('sense',A),('move',B)),ALPH,7,4)

def reject(m,fn):
    old=m.snapshot()
    try:fn()
    except ValueError:pass
    else:raise AssertionError('unexpected acceptance')
    assert m.snapshot()==old

def wrapped(config,raw):
    # Test-only packaging of an exact archived research state. No migration API.
    b=UnifiedBrain(config,0);b._core.restore(raw);s=b.snapshot();b=UnifiedBrain(config,99);b.restore(s);assert b.snapshot()==s;return b

def parity():
    rows=[]
    for seed in range(20261214040100,20261214040104):
        for stage,probe_stage in [('sense','sense'),('joint','joint'),('final','retain')]:
            z=json.loads((ROOT/'results/science'/f'{seed}_U'/f'{stage}.json').read_text())
            raw=z['snapshot'];b=wrapped(CFG,raw);m=SequentialCore(CONFIG,0,ALPH,4,'MC');m.restore(raw)
            b.set_learning(False);m.set_learning(False);param=b.parameter_digest();checks=0
            def decision(cue,o,ids,p):
                nonlocal checks
                f=CFG.frame(cue);f.apply(m,o,cue);k=m.context(m.ready[0],m.ready[1]);scores={a:m.value(k,a) for a in ids};a=m.decide(ids)
                assert scores==p['scores'] and a==p['a'] and b.choose(cue,o,ids)==a
                assert b._core.snapshot()==m.snapshot() and b.parameter_digest()==param;checks+=1
            for p in z['probes']:
                if p['stage']!=probe_stage:continue
                if p['kind']=='sense':decision('sense',obsA(p['obs']),IDS,p)
                else:
                    for j in p['path']:decision('move',obsB(j['p'],p['goal']),MOV,j)
            b.set_learning(True);m.set_learning(True);assert b._core.snapshot()==m.snapshot()
            s=b.snapshot();b.restore(s);assert b.snapshot()==s
            rows.append(dict(seed=seed,stage=stage,decisions=checks,archived_snapshot_sha256=hashlib.sha256(raw.encode()).hexdigest()))
    return rows

def fixtures():
    f=Frame((Field('n','int',(0,1),True),),2);cfg=UnifiedConfig((('c',f),),ALPH,2,2)
    b=UnifiedBrain(cfg,7);m=SequentialCore(DynamicConfig(('x','y'),('c',),2,2),7,ALPH,2,'MC');checks=[]
    def same(label):
        assert b._core.snapshot()==m.snapshot();checks.append(label)
    def check(label,ok):assert ok,label;checks.append(label)
    def both(method,*args):getattr(b,method)(*args);getattr(m,method)(*args);same(method)
    for a in ('a','b'):both('register',a,a)
    for label,fn in [('wrong_cue',lambda:b.choose('z',{'n':0})),('bad_mask',lambda:b.choose('c',{'n':0},('z',))),('duplicate_mask',lambda:b.choose('c',{'n':0},('a','a'))),('mask_list',lambda:b.choose('c',{'n':0},['a'])),('bad_type',lambda:b.choose('c',{'n':False})),('missing',lambda:b.choose('c',{})),('extra',lambda:b.choose('c',{'n':0,'x':0})),('bad_range',lambda:b.choose('c',{'n':2})),('bad_activation',lambda:b.set_active('a',1,'a')),('bad_advance',lambda:b.advance(True))]:
        reject(b,fn);checks.append(label)
    def choose(o,ids=None):
        f.apply(m,o,'c');a=m.decide(ids);assert b.choose('c',o,ids)==a;same('choose');return a
    before=b.tick;choose({'n':None},());check('empty_advances',b.tick==before+3 and b.inspect()['status']=='idle')
    choose({'n':0});reject(b,lambda:b.choose('c',{'n':1}));checks.append('pending_reject')
    snap=b.snapshot();b=restored(cfg,snap);same('pending_restore')
    reject(b,lambda:b.consequence(None));checks.append('effect_none_reject')
    both('consequence',(-1,1));reject(b,lambda:b.consequence((-1,1)));checks.append('duplicate_receipt')
    before=b.snapshot();both('feedback',None);check('none_noop',before==b.snapshot())
    both('advance',8);both('feedback',0);check('zero_reward',b.inspect()['mass_rows']==1)
    choose({'n':None});both('consequence',(1,-1));both('defer');s=b.snapshot();b=restored(cfg,s);same('trace_restore')
    reject(b,lambda:b.register('z','z'));checks.append('open_trace_register_reject')
    reject(b,lambda:b.set_learning(False));checks.append('open_trace_learning_reject')
    choose({'n':1});both('consequence',(1,1));both('defer');reject(b,lambda:b.choose('c',{'n':0}));checks.append('trace_full_reject')
    both('advance',8);both('settle',1)
    choose({'n':0});both('defer');both('abort_episode')
    choose({'n':1});both('finish_without_feedback')
    both('set_active','a',False,'a');reject(b,lambda:b.choose('c',{'n':0},('a',)));checks.append('retired_mask_reject');both('set_active','a',True,'a')
    both('set_learning',False);choose({'n':0});both('set_learning',True)
    c=restored(cfg,b.snapshot());s=c.snapshot();b.advance(64);check('isolation',c.snapshot()==s);view=c.inspect();view['registered']=99;check('copy',c.inspect()['registered']==2)
    reject(c,lambda:c.restore(s[:-1]));checks.append('corrupt_restore')
    alt=UnifiedConfig((('c',Frame((Field('other','int',(0,1),True),),2)),),ALPH,2,2)
    foreign=UnifiedBrain(alt,7).snapshot();reject(c,lambda:c.restore(foreign));checks.append('schema_mismatch')
    # Ready state cannot be reached by public choose, and must not restore.
    z=UnifiedBrain(cfg,7);z.register('a','a');f.apply(z._core,{'n':0},'c');reject(c,lambda:c.restore(z.snapshot()));checks.append('ready_restore_reject')
    for label,fn in [('duplicate_schema',lambda:UnifiedConfig((('c',f),('c',f)),ALPH)),('capacity_limit',lambda:UnifiedConfig((('c',f),),ALPH,33)),('effect_limit',lambda:UnifiedConfig((('c',f),),((-1,0,1),)*2)),('bad_seed',lambda:UnifiedBrain(cfg,True)),('bad_depth',lambda:UnifiedConfig((('c',f),('d',Frame((Field('z','bool',(False,True)),),3))),ALPH))]:
        try:fn()
        except ValueError:checks.append(label)
        else:raise AssertionError(label)
    return checks

def restored(cfg,s):
    b=UnifiedBrain(cfg,99);b.restore(s);assert b.snapshot()==s;return b

def resources():
    f=Frame(tuple(Field(f'b{i}','bool',(False,True)) for i in range(8)),8);cfg=UnifiedConfig((('c',f),),((-1,1),)*3,32,8);b=UnifiedBrain(cfg,42);ids=tuple(f'a{i:02}' for i in range(32))
    for a in ids:b.register(a,a)
    m=b._core;data=[]
    def values(k):return {f'b{i}':bool(k&(1<<(7-i))) for i in range(8)}
    def add(start,end):
        for i in range(start,end):
            k=(0,*[2*q-1 for q in reversed(f.encode(values(i)))])
            m.utility[k]=tuple((1. if j==i%8 else -.5) for j in range(8));m.support.update((*k,j) for j in range(8))
            for j,a in enumerate(ids):
                y=(i+j)%8;m.effects[(*k,a)]=tuple(float(z==y) for z in range(8));m.mass[(*k,a)]=(.25 if j==i%32 else -.25,.5)
    for start,end in ((0,128),(128,256)):
        add(start,end);b.set_learning(False)
        t=time.perf_counter();s=b.snapshot();sw=time.perf_counter()-t;t=time.perf_counter();c=restored(cfg,s);rw=time.perf_counter()-t
        assert len(s.encode())<64*1024*1024 and c.inspect()['effect_rows']==end*32
        d=c.parameter_digest()
        timings={}
        for label,k in [('known',1)]+([('missing',200)] if end==128 else []):
            vals=[]
            for _ in range(8):
                t=time.perf_counter();a=c.choose('c',values(k));vals.append((time.perf_counter()-t)*1000);assert a in ids
            assert c.parameter_digest()==d
            timings[label]=dict(samples_ms=vals,median_ms=statistics.median(vals),max_ms=max(vals))
        data.append(dict(contexts=end,rows=end*32,snapshot_bytes=len(s.encode()),snapshot_seconds=sw,restore_and_readback_seconds=rw,timings=timings,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
        b.set_learning(True)
    return data

if __name__=='__main__':
    start=time.monotonic();out=dict(parity=parity(),fixture=fixtures(),resources=resources());out['total_seconds']=time.monotonic()-start;out['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;out['passed']=True
    print(json.dumps(out,indent=2))
