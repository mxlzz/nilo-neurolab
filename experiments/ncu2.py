"""Frozen NC-U2 development runner; environment law never enters core."""
import itertools,json,random,resource,sys,time
from collections import Counter
from pathlib import Path
import numpy as np
from neurocore.dynamic_actions import DynamicConfig
from neurocore.unified_core import UnifiedCore
from neurocore.predictive_context import PredictiveContextCore
SEEDS=range(20261214020100,20261214020104)

def env(seed):
    A=seed<20261214020102;d=3 if A else 4;alph=((-1,1),(-1,1)) if A else ((-1,0,1),(-1,1));profiles=tuple(itertools.product(*alph));K=len(profiles)
    old=tuple(f'a{i}' for i in range(K));new=tuple(f'b{i}' for i in range(K));rng=random.Random(seed+1000000);p=list(profiles);q=list(profiles);o=list(profiles);rng.shuffle(p);rng.shuffle(q);rng.shuffle(o)
    mapping=dict(zip(old+new,p+q));targets=o[:3];allc=tuple(itertools.product((0,1),repeat=d));hold=(allc[0],allc[-1]);train=allc[1:-1];bit=0 if A else 1
    return dict(A=A,d=d,alph=alph,profiles=profiles,old=old,new=new,mapping=mapping,targets=targets,allc=allc,hold=hold,train=train,bit=bit,cfg=DynamicConfig(('x','y'),('choice',),d,2*K))
def effect(e,c,a):
    p=e['mapping'][a];return p if e['A'] else (p[0],p[1]*(2*c[0]-1))
def target(e,c,rev):return e['targets'][0 if not c[e['bit']] else 2 if rev else 1]
def ctx(c):return (0,*[2*b-1 for b in reversed(c)])
def hist(m,c):
    for b in c:m.observe(('token','x',b),m.tick+1)
    assert tuple(m.memory_values()[0])==ctx(c)[1:]
def cue(m):m.observe(('cue','choice'),m.tick+1)
def reg(m,ids):
    for a in ids:m.register(a,a)
def reject(m,f):
    s=m.snapshot()
    try:f()
    except ValueError:pass
    else:raise AssertionError('accepted invalid')
    assert m.snapshot()==s

def preflight(seed):
    e=env(seed);m=PredictiveContextCore(e['cfg'],seed,e['alph']);reg(m,e['old']+e['new'])
    for c in e['allc']:hist(m,c)
    X=np.array([[1,*ctx(c)[1:]] for c in e['train']],float);Z=np.array([[1,*ctx(c)[1:]] for c in e['allc']],float)
    assert np.linalg.matrix_rank(X)==e['d']+1
    rows=[]
    for rev in (False,True):
        U=np.array([[1 if p==target(e,c,rev) else -1 for p in e['profiles']] for c in e['allc']],float)
        u=np.linalg.lstsq(X,U[1:-1],rcond=None)[0];assert np.max(np.abs(Z@u-U))<1e-10
        ur=np.clip(Z@np.linalg.solve(X.T@X+.01*np.eye(X.shape[1]),X.T@U[1:-1]),-1,1)
        for ids in (e['old'],e['new']):
            ps=[]
            for a in ids:
                Y=np.array([[int(p==effect(e,c,a)) for p in e['profiles']] for c in e['allc']],float)
                w=np.linalg.lstsq(X,Y[1:-1],rcond=None)[0];assert np.max(np.abs(Z@w-Y))<1e-10
                pr=np.maximum(Z@np.linalg.solve(X.T@X+.01*np.eye(X.shape[1]),X.T@Y[1:-1]),0);pr/=pr.sum(axis=1,keepdims=True);assert np.all(pr.argmax(axis=1)==Y.argmax(axis=1));ps.append(pr)
            v=np.array([np.sum(pr*ur,axis=1) for pr in ps]).T
            for j,c in enumerate(e['allc']):
                a=ids[int(np.argmax(v[j]))];assert effect(e,c,a)==target(e,c,rev) and sum(v[j]==max(v[j]))==1
            rows.append(dict(reversal=rev,catalog=ids,min_margin=float(min(np.sort(v,axis=1)[:,-1]-np.sort(v,axis=1)[:,-2]))))
    return dict(seed=seed,rank=int(np.linalg.matrix_rank(X)),history_count=len(e['allc']),holdout=e['hold'],oracle=rows)

def fixture(ref):
    c=DynamicConfig(('x','y'),('choice',),2,8);alph=((-1,1),(-1,1));seed=20261214010100
    a=UnifiedCore(c,seed);b=PredictiveContextCore(c,seed,alph,'T');ids=tuple(f'a{i}' for i in range(4));reg(a,ids);reg(b,ids)
    raw=json.loads(Path(ref).read_text())['events'][:32]
    for phase,context,action,y,r,tick in raw:
        for m in (a,b):
            hist(m,(context,0));cue(m);assert m.decide(ids)==action;m.consequence(b.profiles[y]);m.advance(8);m.feedback(r);assert m.tick==tick
        assert a.tables()=={k:v for k,v in b.tables().items() if k!='support'}
    e=env(20261214020102);m=PredictiveContextCore(e['cfg'],0,e['alph']);reg(m,e['old']);h=e['train'][0];hist(m,h);cue(m);s=m.snapshot();n=PredictiveContextCore(e['cfg'],9,e['alph']);n.restore(s);assert n.snapshot()==s
    reject(m,lambda:m.decide(('absent',)));assert m.decide(()) is None and m.idle();m.restore(s)
    assert m.decide()==n.decide();reject(m,lambda:m.consequence(None));reject(m,lambda:m.consequence((None,1)))
    for z in (m,n):z.consequence((0,1));z.advance(8)
    p=m.snapshot();f=PredictiveContextCore(e['cfg'],1,e['alph']);f.restore(p);assert n.snapshot()==p==f.snapshot();m.feedback(None);assert m.snapshot()==p
    reject(m,lambda:m.consequence((0,1)));reject(m,lambda:m.register('z','z'))
    for z in (m,n,f):z.feedback(0)
    assert m.snapshot()==n.snapshot()==f.snapshot() and m.support and m.mass
    before=m.parameter_digest();m.set_active(e['old'][0],False,e['old'][0]);m.set_active(e['old'][0],True,e['old'][0]);assert before==m.parameter_digest();reject(m,lambda:m.restore(p[:-1]))
    q=PredictiveContextCore(e['cfg'],4,e['alph']);reg(q,e['old']);old=q.snapshot();m.advance(64);assert old==q.snapshot()
    hist(m,h);before=m.parameter_digest();m.scores('choice');m.predictive_representation('choice');assert before==m.parameter_digest()
    cue(m);m.decide();m.consequence((0,1));before=m.parameter_digest();m.finish_without_feedback();assert m.parameter_digest()==before and m.idle()
    for alph in ((),((-1,-1),(-1,1)),((0,),),((-1,2),)):
        try:PredictiveContextCore(e['cfg'],0,alph)
        except ValueError:pass
        else:raise AssertionError('bad alphabet')
    return dict(legacy_u1_exact_events=32,ready_restore=True,pending_restore=True,continuation=True,invalid_mask=True,empty_mask=True,missing_effect_reject=True,physical_zero=True,none_vs_reward_zero=True,duplicate=True,pending_register=True,retire_return=True,bad_restore=True,isolation=True,query_invariance=True,no_reward_close=True,invalid_alphabets=True)

def run(seed,mode):
    e=env(seed);m=PredictiveContextCore(e['cfg'],seed,e['alph'],mode);reg(m,e['old']);raw=[];probes=[];coverage=Counter();checkpoints={}
    def step(phase,c,ids,rev=False):
        hist(m,c);cue(m);a=m.decide(ids);assert a in ids;y=effect(e,c,a);r=None if phase=='expand' else 1 if y==target(e,c,rev) else -1
        m.consequence(y);m.advance(8)
        if r is None:m.finish_without_feedback()
        else:m.feedback(r)
        coverage[phase,c,a]+=1;raw.append([phase,c,a,y,r,m.tick])
    def probe(stage,catalogs,rev=False):
        before=m.parameter_digest();m.set_learning(False)
        for ids in catalogs:
            for c in e['allc']:
                hist(m,c);scores=m.scores('choice',ids);pred={a:m.predict('choice',a) for a in ids};cue(m);a=m.decide(ids);strict=all(scores[a]>x for k,x in scores.items() if k!=a)
                correct=effect(e,c,a)==target(e,c,rev) and strict
                predok=all(pred[k].index(max(pred[k]))==e['profiles'].index(effect(e,c,k)) for k in ids)
                probes.append(dict(stage=stage,context=c,ids=ids,scores=scores,pred=pred,selected=a,strict=strict,correct=correct,predok=predok,tick=m.tick))
        m.set_learning(True);assert m.parameter_digest()==before;checkpoints[stage]=m.snapshot()
    for _ in range(160):
        for c in e['train']:step('acquire',c,e['old'])
    probe('acquire',(e['old'],));reg(m,e['new'])
    for _ in range(160):
        for c in e['train']:step('expand',c,e['new'])
    probe('expand',(e['old'],e['new']))
    for _ in range(160):
        for c in e['train']:
            if c[e['bit']]:step('reverse',c,e['old'],True)
    probe('reverse',(e['old'],e['new']),True);d=m.parameter_digest();m.advance(64);assert d==m.parameter_digest();probe('retain',(e['old'],e['new']),True)
    c=e['train'][0];best=next(a for a in e['new'] if effect(e,c,a)==target(e,c,True));d=m.parameter_digest();m.set_active(best,False,best);hist(m,c);m.set_learning(False);cue(m);alt=m.decide(tuple(a for a in e['new'] if a!=best));assert alt!=best;m.set_learning(True);m.set_active(best,True,best);assert d==m.parameter_digest()
    snap=m.snapshot();clone=PredictiveContextCore(e['cfg'],0,e['alph'],mode);clone.restore(snap);assert clone.snapshot()==snap;checkpoints['final']=snap
    expected=[coverage[p,c,a] for p,ids,cs in (('acquire',e['old'],e['train']),('expand',e['new'],e['train']),('reverse',e['old'],tuple(c for c in e['train'] if c[e['bit']]))) for c in cs for a in ids]
    assert not any(tuple(k[:-1]) in {ctx(c) for c in e['hold']} for k in m.effects) and not any(k[-1].startswith('b') for k in m.mass)
    seen=[p for p in probes if tuple(p['context']) in e['train']];held=[p for p in probes if tuple(p['context']) in e['hold']]
    passed=min(expected)>=4 and all(p['correct'] for p in seen) and (all(p['correct'] and p['predok'] for p in held) if mode=='U' else not any(p['strict'] for p in held))
    return dict(seed=seed,mode=mode,depth=e['d'],alph=e['alph'],events=raw,probes=probes,checkpoints=checkpoints,coverage=[[list(k),v] for k,v in sorted(coverage.items())],min_coverage=min(expected),seen_correct=sum(p['correct'] for p in seen),seen_total=len(seen),held_correct=sum(p['correct'] for p in held),held_total=len(held),held_predok=sum(p['predok'] for p in held),passed=passed,rows={k:len(v) for k,v in m.tables().items()},snapshot_bytes=len(snap.encode()),retire_alt=alt)

if __name__=='__main__':
    out=Path(sys.argv[1]);out.mkdir(exist_ok=False);start=time.monotonic();pre=[preflight(s) for s in SEEDS];(out/'preflight.json').write_text(json.dumps(pre));f=fixture(sys.argv[2]);(out/'fixture.json').write_text(json.dumps(f));print('PREFLIGHT/FIXTURE PASS',flush=True)
    for seed in SEEDS:
        for mode in ('U','T'):
            r=run(seed,mode);(out/f'{seed}_{mode}.json').write_text(json.dumps(r,sort_keys=True,separators=(',',':')));print(seed,mode,r['passed'],r['seen_correct'],r['seen_total'],r['held_correct'],r['held_total'],r['held_predok'],r['min_coverage'],flush=True)
    (out/'timing.json').write_text(json.dumps(dict(wall_s=time.monotonic()-start,peak_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))
