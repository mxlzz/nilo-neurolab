"""Offline tape/metric/snapshot audit. No learning rollouts or new interventions."""
import json,random,sys,hashlib,collections,math
from pathlib import Path
import numpy as np
from neurocore.predictive_core import PredictiveCore,dump,digest,KINDS
from experiments import nc30 as run,nc24 as old

p=Path(sys.argv[1]);cases=[];counts=collections.Counter();diag=[]
for i in range(8):
    c=json.loads((p/f'case{i}.json').read_text());cases.append(c)
    mp,ids,ev=run.build(i);assert c['seed']==run.SEED+i and c['mapping']==mp and c['indices']==[list(x) for x in ids] and digest(dump(ev))==c['tape_sha']
    assert c['family']==('XOR' if i<4 else 'MUX');train=[e for e in ev if e[0]=='t'];old_events=[e for e in ev if e[0]=='o'];new_events=[e for e in ev if e[0]=='p'];counts['tapes']+=1
    rng=random.Random(c['seed']);explore_s=0
    for e in train:
        u=rng.random();rng.random();explore_s+=int(e[2]=='S' and u<.5)
    for k,a in c['arms'].items():
        assert set(a['actions'])<={'0','1'} and len(train)==len(a['actions'])==len(a['rewards'])==len(a['outcomes']);opp=collections.Counter();ph=iter(a['p_h'])
        for e,act,rr,oo in zip(train,a['actions'],a['rewards'],a['outcomes']):
            action=int(act);_,stage,l,seq,y,delay,u,noise,zm,z=e
            r=None if y is None else (1 if (u<(.875 if action==y else .125) if noise else action==y) else -1)
            o=old.consequence_p(l,i,action) if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
            assert rr==('n' if r is None else str(r+1)) and oo==('n' if o is None else str(o));counts['decisions']+=1
            if zm=='p':h=int(next(ph))-1;assert h in (-1,0,1);opp[f'{l}:{h}:{action}']+=1;counts['opportunity']+=1
            if stage[0]!='o':
                # Source/transfer patterns: reconstruct lag vector from allowed tokens and exclude heldout.
                bits=tuple(b for f,b in reversed(seq[1:]));assert bits in run.TRAIN and seq[0]==(1,bits[0])
        assert next(ph,None) is None and dict(opp)==a['p_opportunity']
        assert len(a['old'])==len(old_events)
        for cp,e in zip(a['old'],old_events):
            _,phase,wash,tape=e;records=cp['records'];expected=[(l,L,int(long),y) for l,seq,y,L,long in tape if not l.startswith('P')]
            assert [(l,L,long,y) for l,L,long,action,y in records]==expected and all(r[3] in (0,1) for r in records)
            expp=[(l,2*seq[0][1]-1,act,old.consequence_p(l,i,act)) for l,seq,y,L,long in tape if l.startswith('P') for act in (0,1)]
            ps=cp['pred_records'];assert [(l,h,act,y) for l,h,act,y,v in ps]==expp and all(len(v)==3 and all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12 for _,_,_,_,v in ps)
            cnt,pm=old.metrics(records,ps);assert cnt==cp['counts'] and pm==cp['prediction'];counts['old_probes']+=len(records);counts['old_predictions']+=len(ps)
        assert set(a['new'])=={e[1] for e in new_events}
        for e in new_events:
            _,tag,wash,tape=e;cp=a['new'][tag];rs=cp['records'];assert [(l,y) for l,y,act,pr in rs]==[(l,y) for l,seq,y in tape]
            assert all(tuple(b for f,b in reversed(seq[1:])) in run.TEST for _,seq,_ in tape)
            cts=collections.defaultdict(lambda:[0,0])
            for l,y,act,pr in rs:
                assert act in (0,1)
                if l=='S':assert len(pr)==3 and all(math.isfinite(v) and 0<=v<=1 for v in pr) and abs(sum(pr)-1)<1e-12;pred=max(range(3),key=lambda j:pr[j]);counts['new_predictions']+=1
                else:assert pr is None;pred=act;counts['new_action_probes']+=1
                cts[l][0]+=int(pred==y);cts[l][1]+=1
            assert {l:v[0]/v[1] for l,v in cts.items()}==cp['metrics']
    vt=next(e[3] for e in new_events if e[1]=='V128');ex=[(l,y) for l,seq,y in vt if l=='V']
    for name,v in c['causal'].items():
        assert [(l,y) for l,y,a,pr in v['records']]==ex and all(pr is None for l,y,a,pr in v['records']);assert v['accuracy']==sum(a==y for l,y,a,pr in v['records'])/len(ex);counts['causal_z']+=len(ex)
    assert c['causal']['base']==c['causal']['sham']
    mt=[(l,L,int(long),y) for l,seq,y,L,long in old_events[-1][3] if l=='M' and long]
    for name,v in c['causal_memory'].items():
        assert [(l,L,long,y) for l,L,long,a,y in v['records']]==mt and v['accuracy']==sum(a==y for l,L,long,a,y in v['records'])/len(mt);counts['causal_memory']+=len(mt)
    assert c['causal_memory']['base']==c['causal_memory']['sham']
    s=c['final_snapshot'];assert digest(s)==c['final_snapshot_sha'];m=PredictiveCore(run.CONF,0);m.restore(s);assert m.snapshot()==s and m.inspect()=={**c['inspect']['FULL'],'lag':tuple(c['inspect']['FULL']['lag'])} and m.parameters()==c['arms']['FULL']['old'][-1]['parameters'];counts['snapshots']+=1
    sid=run.CONF.cues.index(mp['S']);keys=[(b,a) for b in (0,1) for a in (0,1)];assert all(m.models.get((0,b,sid,a))==m.models.get((1,b,sid,a)) for b,a in keys)
    gates=[cp['gate'] for cp in c['arms']['FULL']['old']];di=dict(case=i,family=c['family'],gate_checkpoints=gates,expected=[old.truth(i,p)[0] for p in (0,1,2,2)],losses=m.losses,source_rows_equal=True,source_exploration_events=explore_s,ideal_difference_factor=(15/16)**explore_s,final_gate=m.gate())
    diag.append(di)
assert run.summary(cases)==json.loads((p/'summary.json').read_text())
out=dict(status='PASS',counts=dict(counts),gate_diagnostic=diag,mechanism='Source S presents identical traces x0 to both families; paired outcome rows start equal and receive the same labels and updates. For each exploratory source event, both losses receive identical Brier error, so their exact-arithmetic difference is multiplied by 15/16. No discriminating evidence for earlier gate relevance; finite precision tie can select family 0. This is a source-code/record diagnosis, not an intervention or independent replication.',scope='Tape and arithmetic, old metrics helper reused, candidate snapshot restoration; not independent auditor, not retraining or replay of learned policies.')
with (p/'audit.json').open('x') as f:f.write(dump(out)+'\n')
print(dump(out))
