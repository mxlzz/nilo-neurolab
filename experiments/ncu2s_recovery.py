"""NC-U2-S frozen bank; environment and oracle never enter core."""
import itertools,json,random,time,resource,sys,os
from collections import Counter
from pathlib import Path
from neurocore.dynamic_actions import DynamicConfig
from neurocore.predictive_context import PredictiveContextCore
from neurocore.sequential_core import SequentialCore
SEEDS=(20261214030104,20261214030101,20261214030102,20261214030103)
A_SEEDS=(20261214030104,20261214030101,42) # 42 is instrument fixture only
def env(seed):
    A=seed in A_SEEDS;d,K,H=(3,2,2) if A else (4,3,3);alph=((-1,1),(-1,1)) if A else ((-1,0,1),(-1,1));ids=tuple(f'a{i}' for i in range(K));rng=random.Random(seed+1000000);goals=[[rng.choice(ids) for _ in range(H)] for c in range(2)];new=rng.choice([a for a in ids if a!=goals[0][0]])
    return dict(A=A,d=d,K=K,H=H,alph=alph,ids=ids,goals=goals,new=new,cfg=DynamicConfig(('x','y'),('calibrate','choose'),d,K))
def goal(e,c,j,rev):return e['new'] if rev and c==0 and j==0 else e['goals'][c][j]
def bits(e,c,f,j):return (c,f,j) if e['A'] else (c,f,j//2,j%2)
def key(e,c,f,j,cue=1):return (cue,*[2*b-1 for b in reversed(bits(e,c,f,j))])
def transition(e,c,f,j,a,rev):
    g=int(f and a==goal(e,c,j,rev));term=j==e['H']-1;effect=((2*g-1) if e['A'] or term or not g else 0,2*int(term)-1);return g,effect

def hist(m,b):
    for x in b:m.observe(('token','x',x),m.tick+1)
    assert tuple(m.memory_values()[0])==tuple(2*x-1 for x in reversed(b))
def reg(m,ids):
    for a in ids:m.register(a,a)
def make(e,seed,mode):return SequentialCore(e['cfg'],seed,e['alph'],e['H'],mode)
def cue(m,c):m.observe(('cue',c),m.tick+1)
def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except ValueError:pass
    else:raise AssertionError('accepted invalid')
    assert m.snapshot()==s

def preflight(seed):
    e=env(seed);m=make(e,seed,'MC');reg(m,e['ids']);keys=set();states=0
    for c in range(2):
        for j in range(e['H']):
            for f in ((1,) if j==0 else (0,1)):
                hist(m,bits(e,c,f,j));k=key(e,c,f,j);assert k not in keys;keys.add(k);states+=1
    for rev in (False,True):
        for c in range(2):
            good=[]
            for path in itertools.product(e['ids'],repeat=e['H']):
                f=1
                for j,a in enumerate(path):f,y=transition(e,c,f,j,a,rev);assert y in m.profiles
                if f:good.append(path)
            assert good==[tuple(goal(e,c,j,rev) for j in range(e['H']))]
    return dict(seed=seed,states=states,paths_per_context=e['K']**e['H'],unique_success=True)

def fixture(ref):
    # Prefix original U2, common support and original choices, no new cohort.
    src=json.loads(Path(ref).read_text());cfg=DynamicConfig(('x','y'),('choice',),3,8);alph=((-1,1),(-1,1));seed=20261214020100
    a=PredictiveContextCore(cfg,seed,alph);b=SequentialCore(cfg,seed,alph);ids=tuple(f'a{i}' for i in range(4));reg(a,ids);reg(b,ids)
    for phase,c,action,y,r,tick in src['events'][:32]:
        for m in (a,b):
            hist(m,c);cue(m,'choice');assert m.decide(ids)==action;m.consequence(tuple(y));m.advance(8);m.feedback(r);assert m.tick==tick
        assert a.tables()==b.tables() and a.scores('choice')==b.scores('choice') and a.predictive_representation('choice')==b.predictive_representation('choice')
    e=env(SEEDS[2]);m=make(e,1,'MC');reg(m,e['ids']);hist(m,bits(e,0,1,0));cue(m,'choose');s=m.snapshot();n=make(e,9,'MC');n.restore(s);assert n.snapshot()==s
    reject(m,lambda:m.decide(('invalid',)));assert m.decide()==n.decide()
    for z in (m,n):z.consequence((0,-1))
    p=m.snapshot();f=make(e,0,'MC');f.restore(p);assert p==f.snapshot()==n.snapshot()
    for z in (m,n,f):z.defer()
    p=m.snapshot();q=make(e,0,'MC');q.restore(p);assert q.snapshot()==p
    for fn in (lambda:m.register('z','z'),lambda:m.set_active('a0',False,'a0'),lambda:m.set_learning(False),lambda:m.defer()):reject(m,fn)
    for j in range(1,e['H']):
        for z in (m,n,f,q):hist(z,bits(e,0,1,j));cue(z,'choose');z.decide();z.consequence((1,1));z.defer()
    reject(m,lambda:cue(m,'choose'));p=m.snapshot();m.settle(None);assert p==m.snapshot();reject(m,lambda:m.settle(2))
    for z in (m,n,f,q):z.advance(8);z.settle(0)
    assert m.snapshot()==n.snapshot()==f.snapshot()==q.snapshot() and m.mass and not m.trace
    reject(m,lambda:m.restore(p[:-1]));d=m.parameter_digest();hist(m,bits(e,0,1,0));cue(m,'choose');m.decide();m.defer();m.abort_episode();assert m.parameter_digest()==d
    untouched=q.snapshot();m.advance(64);assert q.snapshot()==untouched
    hist(m,bits(e,0,1,0));cue(m,'choose');m.decide();m.defer();hist(m,bits(e,0,1,1));cue(m,'choose');m.decide();reject(m,lambda:m.feedback(1));m.defer();m.abort_episode()
    return dict(prefix_exact=32,ready_restore=True,pending_restore=True,trace_restore=True,continuation=True,mask_reject=True,register_guard=True,activation_guard=True,learning_guard=True,full_guard=True,none_zero=True,invalid_reward=True,corrupt_restore=True,abort=True,isolation=True,direct_guard=True)

def calibration_rows(tables):
    return {field:[row for row in rows if (row[0] if field=='support' else row[0][0])==0] for field,rows in tables.items()}

def atomic(path,value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('x') as f:
        json.dump(value,f,sort_keys=True,separators=(',',':'));f.flush();os.fsync(f.fileno())
    if path.exists():raise FileExistsError(path)
    tmp.rename(path)

def ledger(path,record):
    with path.open('a') as f:
        f.write(json.dumps(record,sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())

def run(seed,mode,out,rounds=512):
    e=env(seed);m=make(e,seed,mode);reg(m,e['ids']);events=[];probes=[];checkpoints={};coverage=Counter();success=Counter();cal=None
    out.mkdir(exist_ok=False);journal=out/'events.jsonl';journal.touch(exist_ok=False)
    def persist(event):
        events.append(event)
        with journal.open('a') as f:f.write(json.dumps(event,separators=(',',':'))+'\n');f.flush()
    def checkpoint(stage):
        with journal.open('ab') as f:f.flush();os.fsync(f.fileno())
        atomic(out/(stage+'.json'),dict(events=len(events),snapshot=checkpoints[stage],probes=[p for p in probes if p['stage']==stage]))
    def traincal(c):
        hist(m,bits(e,c,1,0));cue(m,'calibrate');a=m.decide();y=m.profiles[e['ids'].index(a)];r=1 if a==e['ids'][c] else -1;m.consequence(y);m.feedback(r);persist(['calibrate',c,0,1,a,y,r,m.tick])
    def probe(stage,rev=False,seq=True):
        d=m.parameter_digest();m.set_learning(False)
        for c in range(2):
            hist(m,bits(e,c,1,0));scores=m.scores('calibrate');cue(m,'calibrate');a=m.decide();probes.append(dict(stage=stage,kind='calibrate',c=c,j=0,f=1,scores=scores,a=a,strict=all(scores[a]>v for k,v in scores.items() if k!=a),correct=a==e['ids'][c],tick=m.tick))
            if not seq:continue
            f=1
            for j in range(e['H']):
                hist(m,bits(e,c,f,j));scores=m.scores('choose');cue(m,'choose');a=m.decide();g,y=transition(e,c,f,j,a,rev);probes.append(dict(stage=stage,kind='choose',c=c,j=j,f=f,scores=scores,a=a,strict=all(scores[a]>v for k,v in scores.items() if k!=a),correct=a==goal(e,c,j,rev),next=g,tick=m.tick));f=g
        m.set_learning(True);assert m.parameter_digest()==d;checkpoints[stage]=m.snapshot();checkpoint(stage)
    for _ in range(128):
        for c in range(2):traincal(c)
    probe('calibrate',seq=False)
    cal=calibration_rows(m.tables())
    def episode(phase,c,rev):
        f=1
        for j in range(e['H']):
            hist(m,bits(e,c,f,j));cue(m,'choose');a=m.decide();g,y=transition(e,c,f,j,a,rev);m.consequence(y);m.defer();coverage[phase,c,j,a]+=1;persist([phase,c,j,f,a,y,None,m.tick]);f=g
        m.advance(8);r=2*f-1;m.settle(r);persist(['settle',phase,c,r,m.tick]);success[phase,c]+=f
    for _ in range(rounds):
        for c in range(2):episode('acquire',c,False)
    probe('acquire')
    for _ in range(rounds):episode('reverse',0,True)
    probe('reverse',True);d=m.parameter_digest();m.advance(64);assert d==m.parameter_digest();probe('retain',True)
    assert cal==calibration_rows(m.tables());snap=m.snapshot();clone=make(e,0,mode);clone.restore(snap);assert clone.snapshot()==snap;checkpoints['final']=snap;checkpoint('final')
    mincov=min(coverage[p,c,0,a] for p,c in (('acquire',0),('acquire',1),('reverse',0)) for a in e['ids'])
    seq=[p for p in probes if p['kind']=='choose'];calok=all(p['strict'] and p['correct'] for p in probes if p['kind']=='calibrate');strict=sum(p['strict'] and p['correct'] for p in seq);lasttie=all(len(set(p['scores'].values()))==1 for p in seq if p['j']==0)
    passed=calok and mincov>=4 and ((strict==len(seq) and all(success[p,c]>0 for p,c in (('acquire',0),('acquire',1),('reverse',0)))) if mode=='MC' else lasttie)
    return dict(seed=seed,mode=mode,depth=e['d'],K=e['K'],H=e['H'],events=events,probes=probes,checkpoints=checkpoints,coverage=[[list(k),v] for k,v in sorted(coverage.items())],success=[[list(k),v] for k,v in sorted(success.items())],mincov=mincov,strict=strict,seq_probes=len(seq),lasttie=lasttie,calok=calok,passed=passed,decisions=256+3*rounds*e['H'],snapshot_bytes=len(snap.encode()))

if __name__=='__main__':
    out=Path(sys.argv[1]);op=sys.argv[2]
    if op=='preflight':
        out.mkdir(exist_ok=False)
        pre=[preflight(s) for s in SEEDS];atomic(out/'preflight.json',pre);atomic(out/'fixture.json',fixture(sys.argv[3]))
        test={'effects':[[[0,-1,'a0'],[1,0]],[[1,-1,'a0'],[0,1]]],'support':[[0,-1,0],[1,-1,1]]}
        assert calibration_rows(test)=={'effects':[test['effects'][0]],'support':[test['support'][0]]}
        print('preflight and original fixture PASS, filter PASS',flush=True)
    elif op in ('arm','synthetic'):
        seed,mode=int(sys.argv[3]),sys.argv[4];rounds=512 if op=='arm' else 8
        assert seed in SEEDS if op=='arm' else seed==42
        out.mkdir(exist_ok=True);base=f'{seed}_{mode}';start=time.monotonic()
        if (out/(base+'.json')).exists() or (out/base).exists():raise FileExistsError(base)
        ledger(out/'ledger.jsonl',dict(state='START',seed=seed,mode=mode))
        result=run(seed,mode,out/base,rounds);result['wall_s']=time.monotonic()-start;result['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        atomic(out/(base+'.json'),result)
        ledger(out/'ledger.jsonl',dict(state='COMPLETE',seed=seed,mode=mode,passed=result['passed']))
        print(seed,mode,result['passed'],result['strict'],result['seq_probes'],result['mincov'],flush=True)
        sys.exit(0 if op=='synthetic' or result['passed'] else 1)
    else:raise ValueError(op)
