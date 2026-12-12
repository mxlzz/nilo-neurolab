"""NC-C4.1 prospective parity, technical, dynamic and conditional regression.
Reuses frozen NC-C3.1 and NC-C4.0 generators and thresholds.
"""
import collections,copy,json,platform,random,resource,sys,time
from pathlib import Path
import numpy as np
from neurocore.api_v1 import Config,NeuroCore
from neurocore.conservative_actions import ConservativeCore,DynamicConfig
from neurocore.core_v024 import dump,digest,encode
from experiments import ncc31 as dynamic,ncc40 as cumulative
from experiments import ncc40_bank as bank
SEED=20261212094100

def new(seed,ids=('a','b'),families=('left','right'),cues=('c0','c1'),depth=8,cap=64):
    m=ConservativeCore(DynamicConfig(families,cues,depth,cap),seed)
    for a in ids:m.register(a,'semantic:'+a)
    return m

def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except ValueError:assert m.snapshot()==s
    else:raise AssertionError('invalid accepted')

def parity(a,b):
    x=a._core;y=b.shared;ids=a.config.actions;n=x.d
    assert ids==tuple(sorted(ids)) and b.active()==ids
    assert a.tick==b.tick and x.state==y.state and x.memory_values()==b.memory_values()
    assert x.learning==b.learning and x.ready==b.ready and x.losses==y.losses and x.traces==y.traces and x.rng.getstate()==b.rng.getstate()
    assert x.gate()==y.gate() and x.seed==y.seed and list(x.window)==list(y.window)
    for k in ('W','V','b','c'):assert np.array_equal(getattr(x,k),getattr(y,k)),k
    p=b.pairs.get(ids,np.zeros((b.C+1,b.d)))
    assert set(b.pairs).issubset({ids}) and np.array_equal(x.w.reshape(b.C+1,n),p[:,:n]) and np.array_equal(x.extra,p[:,n:])
    assert {(*k[:-1],ids[k[-1]]):v for k,v in x.models.items()}==b.models
    assert {(*k[:-1],ids[k[-1]]):v for k,v in x.predictor.items()}==b.predictor
    assert a.representation()==b.representation()
    if x.pending is None:assert b.pending is None and b.eligible is None and x.rep_pending is None
    else:
        c,k,v,tr,e,z=x.pending;assert b.pending==[c,ids[k],v,tr,e,z,x.rep_pending] and b.eligible==ids
    for cue in a.config.cues[:2]:
        for k in ids:assert a.predict(cue,k)==b.predict(cue,k)
    return True

def paired_fixture():
    rows=[]
    for i,(depth,cues) in enumerate(((2,('c0','c1')),(8,bank.CONF.cues))):
        seed=SEED+90+i;cfg=Config(('left','right'),cues,('a','b'),depth)
        a=NeuroCore(cfg,seed);b=new(seed,cues=cues,depth=depth);g=random.Random(seed+1);tape=[];restores=0
        assert parity(a,b)
        for j in range(512):
            learn=j%19!=0
            for m in (a,b):m.set_learning(learn)
            obs=[(g.randrange(2),g.randrange(2)) for _ in range(g.randrange(1,10))];cue=cues[j%len(cues)]
            for m in (a,b):
                for f,v in obs:m.observe(('token',cfg.families[f],v),m.tick+1)
                m.observe(('cue',cue),m.tick+1)
            assert parity(a,b)
            if j%127==0:
                s=b.snapshot();peer=new(0,cues=cues,depth=depth);peer.restore(s);assert peer.snapshot()==s;b=peer;restores+=1
            act=a.decide();act2=b.decide(tuple(reversed(cfg.actions)));assert act==act2,(i,j,act,act2)
            assert parity(a,b)
            delay=[(g.randrange(2),g.randrange(2)) for _ in range(j%9)]
            for m in (a,b):
                for f,v in delay:m.observe(('token',cfg.families[f],v),m.tick+1)
            r=([-1,0,1,None][g.randrange(4)] if learn else None);z=g.randrange(3) if learn and j%3!=0 else None
            if learn:
                if z is not None:
                    for m in (a,b):m.consequence(z)
                assert parity(a,b)
                if j%127==1:
                    s=b.snapshot();peer=new(0,cues=cues,depth=depth);peer.restore(s);assert peer.snapshot()==s;b=peer;restores+=1
                for m in (a,b):
                    m.feedback(r)
                    if r is None:m.finish_without_feedback()
            assert parity(a,b)
            tape.append(dict(obs=obs,cue=cue,learning=learn,action=act,delay=delay,reward=r,outcome=z,gate=b.shared.gate()))
        rows.append(dict(seed=seed,depth=depth,cues=len(cues),decisions=len(tape),restores=restores,tape=tape,v1_snapshot_sha=digest(a.snapshot()),candidate_snapshot_sha=digest(b.snapshot()),exact=True))
    return rows

def extra_technical():
    b=new(SEED+90,ids=('a','b','c'),families=('ext','int'),cues=('choice',),cap=6)
    def decision(mask):return dynamic.choice(b,0,mask)
    decision(('a','b'));b.feedback(1);assert set(b.pairs)=={('a','b')};before=b.pairs[('a','b')].copy()
    s=b.shared.snapshot();g=b.rng.getstate();b.register('d','semantic:d');assert b.shared.snapshot()==s and b.rng.getstate()==g and np.array_equal(b.pairs[('a','b')],before)
    b.set_active('a',False,'semantic:a');decision(('b','c','d'));b.feedback(-1);assert np.array_equal(b.pairs[('a','b')],before) and all('a' not in k for k in b.pairs if k!=('a','b'))
    b.set_active('a',True,'semantic:a');assert np.array_equal(b.pairs[('a','b')],before)
    fixed={k:v.copy() for k,v in b.pairs.items()};a=decision(('a','c'));assert b.eligible==('a','c');s=b.snapshot()
    p=new(0,ids=(),families=('ext','int'),cues=('choice',),cap=6);p.restore(s);assert p.snapshot()==s
    for m in (b,p):m.consequence(2);m.feedback(1)
    assert b.snapshot()==p.snapshot() and all(np.array_equal(b.pairs[k],v) for k,v in fixed.items() if k!=('a','c'))
    invalid=[];q=json.loads(b.snapshot());q['payload']['pairs'].append(q['payload']['pairs'][0]);invalid.append(q)
    q=json.loads(b.snapshot());q['payload']['pairs'][0][0]=['a','missing'];invalid.append(q)
    q=json.loads(b.snapshot());q['payload']['pairs'][0][1]=encode(np.full((b.C+1,b.d),1.001));invalid.append(q)
    q=json.loads(b.snapshot());q['payload']['eligible']=['a','b'];invalid.append(q)
    for q in invalid:q['sha256']=digest(dump(q['payload']));reject(b,lambda q=q:b.restore(dump(q)))
    decision(('a','c'));q=json.loads(b.snapshot());q['payload']['eligible']=['a','missing'];q['sha256']=digest(dump(q['payload']));reject(b,lambda:b.restore(dump(q)));b.finish_without_feedback()
    reject(b,lambda:b.restore(b.shared.snapshot()))
    try:new(0,ids=(),cap=1000,cues=bank.CONF.cues)
    except ValueError:pass
    else:raise AssertionError('pair budget')
    rows=[]
    for k in (0,1,2,4,8,26,64):
        ids=tuple('k%03d'%j for j in range(k));m=new(SEED+90,ids,families=('ext','int'),cues=('choice',));t=time.perf_counter()
        a=dynamic.choice(m,0,ids);assert (a is None)==(k==0)
        if k:m.feedback(1)
        wall=time.perf_counter()-t;assert len(m.pairs)==max(0,k-1)
        s=m.snapshot();peer=new(0,ids=(),families=('ext','int'),cues=('choice',));peer.restore(s);assert peer.snapshot()==s
        rows.append(dict(k=k,pairs=len(m.pairs),pair_bytes=sum(x.nbytes for x in m.pairs.values()),snapshot_bytes=len(s.encode()),wall_seconds=wall,restore=True))
    return dict(pair_admin=True,mask_credit=True,rejections=len(invalid)+2,pair_budget_guard=True,resources=rows)

PHASES=(('train1',4,1024,True),('initial',4,128,False),('train2',6,1536,True),('common',4,128,False),('joint',6,192,False),('retired',6,192,False),('returned',6,192,False))
def audit_f(c):
    t=c['target'];ref=None;total=0
    for arm,x in c['arms'].items():
        trace=x['trace'];ctx=[z[1] for z in trace]
        if ref is None:ref=ctx
        else:assert ref==ctx
        j=0;m={}
        for phase,k,n,train in PHASES:
            hits=collections.Counter();counts=collections.Counter();ids=set(dynamic.IDS[:k])
            if phase=='retired':ids.remove(t[0])
            for p,v,a,r in trace[j:j+n]:
                assert p==phase and 0<=v<k and a in ids and r==((1 if a==t[v] else -1) if train else None)
                hits[v]+=a==t[v];counts[v]+=1
            assert counts==dict.fromkeys(range(k),n//k)
            for z in range(j,j+n,k):assert set(ctx[z:z+k])==set(range(k))
            if not train:m[phase]=[hits[i]/counts[i] if i in counts else None for i in range(6)];assert m[phase]==x[phase]
            j+=n
        assert j==len(trace);total+=j
        avg=lambda a:sum(a)/len(a);ini=m['initial'][:4];co=m['common'][:4];jo=m['joint'];ret=m['returned']
        ok=avg(ini)>=.85 and avg(co)>=.85 and avg(ini)-avg(co)<=.10 and avg(jo)>=.85 and avg(jo[4:])>=.85 and ret[0]>=.85 and min(ini+co+jo+ret)>=.75
        assert ok==x['gate']
    return total

def cumulative_new(arm,seed,c=bank.CONF):
    if arm=='V1':return NeuroCore(c,seed)
    return new(seed,c.actions,c.families,c.cues,c.depth)

def cumulative_case(i):
    mp,inds,ev=bank.build(i);r=dict(case=i,seed=bank.SEED+i,family='XOR' if i<4 else 'MUX',mapping=mp,indices=inds,tape_sha=digest(dump(ev)),arms={})
    for arm in ('V1','DYN'):
        a=cumulative.run(i,arm,mp,ev);a['audit_decisions']=cumulative.audit(i,mp,ev,a);r['arms'][arm]=a
    a,b=(r['arms'][k] for k in ('V1','DYN'))
    for k in ('actions','rewards','outcomes','p_h','p_opportunity','gate_trace','source_evidence','noise_gate','score'):assert a[k]==b[k],k
    for x,y in zip(a['old'],b['old']):
        for k in ('counts','prediction','records','pred_records','actions','gate'):assert x[k]==y[k],k
    for tag,x in a['new'].items():
        for k in ('records','metrics','gate'):assert x[k]==b['new'][tag][k],(tag,k)
    v=cumulative_new('V1',0);w=cumulative_new('DYN',0);v.restore(a['final_snapshot']);w.restore(b['final_snapshot']);assert parity(v,w)
    r['exact']=True;return r

def main():
    start=time.perf_counter();out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False)
    def save(name,r):(out/name).write_text(dump(r)+'\n')
    def checkpoint():
        result.update(wall_seconds=time.perf_counter()-start,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss);save('summary.json',result)
    result=dict(environment=dict(python=platform.python_version(),numpy=np.__version__,platform=platform.platform()),status='STARTED',F=[],R=[])
    checkpoint()
    try:
        p=paired_fixture();save('parity.json',p);result['P']=[{k:v for k,v in a.items() if k!='tape'} for a in p];checkpoint();print('P PASS',len(p),round(time.perf_counter()-start,2),flush=True)
        dynamic.DynamicCore=ConservativeCore;dynamic.SEED=SEED
        t=dynamic.tech();extra=extra_technical();result['T']=dict(inherited=t,extra=extra);result['O']=dynamic.opportunity();checkpoint();print('T/O PASS',round(time.perf_counter()-start,2),flush=True)
        for j in range(8):
            c=dynamic.case(SEED+j);n=audit_f(c);save(f'F{j}.json',c)
            row=dict(seed=c['seed'],target=c['target'],decisions=n,arms={a:{k:v for k,v in x.items() if k!='trace'} for a,x in c['arms'].items()});result['F'].append(row);checkpoint()
            print('F',j,row['arms']['FULL']['gate'],row['arms']['FULL']['initial'],row['arms']['FULL']['joint'],round(time.perf_counter()-start,2),flush=True)
        result['F_pass']=sum(c['arms']['FULL']['gate'] for c in result['F']);checkpoint()
        if result['F_pass']<7:result['status']='NEGATIVE_DYNAMIC_STOP_R';checkpoint();print(result['status'],flush=True);return
        bank.SEED=SEED+20;cumulative.new=cumulative_new
        for i in (0,3,4,7):
            c=cumulative_case(i);save(f'R{i}.json',c);result['R'].append(dict(case=i,seed=c['seed'],family=c['family'],exact=c['exact'],tape_sha=c['tape_sha'],arms={a:dict(score=x['score'],decisions=x['audit_decisions'],snapshot_sha=x['final_snapshot_sha']) for a,x in c['arms'].items()}));checkpoint();print('R',i,result['R'][-1],round(time.perf_counter()-start,2),flush=True)
        rs=result['R'];scores=[r['arms']['DYN']['score'] for r in rs];g={k:sum(v[k] for v in scores) for k in scores[0] if k!='curve'};f={x:sum(r['arms']['DYN']['score']['J'] for r in rs if r['family']==x) for x in ('XOR','MUX')}
        result['R_gates']=g;result['R_by_family']=f;result['status']='PASS_LIMITED' if all(g[k]>=3 for k in ('J','R','F','K')) and g['E']==4 and min(f.values())>=1 else 'REFERENCE_LIMIT_ABSOLUTE_GATE';checkpoint()
    except Exception as e:
        result['status']='INSTRUMENTAL_OR_PARITY_STOP';result['error']=repr(e);checkpoint();raise
if __name__=='__main__':main()
