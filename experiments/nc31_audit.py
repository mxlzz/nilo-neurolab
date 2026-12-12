"""Offline tape/metric/snapshot audit. No learning rollouts or new interventions."""
import json,random,sys,hashlib,collections,math
from pathlib import Path
import numpy as np
from neurocore.relative_core import RelativeCore,dump,digest,ARMS as KINDS
from experiments import nc31 as run,nc24 as old

p=Path(sys.argv[1]);cases=[];counts=collections.Counter();diag=[]
for i in range(8):
    c=json.loads((p/f'case{i}.json').read_text());cases.append(c)
    mp,ids,ev=run.build(i);assert c['seed']==run.SEED+i and c['mapping']==mp and c['indices']==[list(x) for x in ids] and digest(dump(ev))==c['tape_sha']
    assert c['family']==('XOR' if i<4 else 'MUX');train=[e for e in ev if e[0]=='t'];old_events=[e for e in ev if e[0]=='o'];new_events=[e for e in ev if e[0]=='p'];counts['tapes']+=1
    rng=random.Random(c['seed']);explore_s=0
    for e in train:
        u=rng.random();rng.random();explore_s+=int(e[2]=='S' and u<.5)
    for k,a in c['arms'].items():
        # Reconstruct selector arithmetic from observed actions and paired outcomes.
        rng2=random.Random(c['seed']);traces=[None,None];rows={};loss=[1.,1.];window=collections.deque(maxlen=32);ix=0;oi=0;src=[0,0,0]
        for e in ev:
            if e[0]=='t':
                _,stage,l,seq,y,delay,u,noise,zm,z=e
                for f,b in seq:traces[f]=b
                action=int(a['actions'][ix]);explored=rng2.random()<.5;choice=rng2.random()
                if explored:assert action==int(choice>=.5)
                before=loss[:];errs=[];outcome=a['outcomes'][ix]
                if outcome!='n':
                    v=int(outcome);cue=run.CONF.cues.index(mp[l])
                    for f,b in enumerate(traces):
                        if b is None:continue
                        key=(f,b,cue,action);row=rows.get(key,(128,)*3);den=sum(row)
                        err=sum((q/den-int(j==v))**2 for j,q in enumerate(row));errs.append((f,err))
                        rows[key]=tuple(q+(1 if d>=0 else -1)*((abs(d)+4)//8) for j,q in enumerate(row) for d in (255*int(j==v)-q,))
                    if explored:
                        delta=errs[0][1]-errs[1][1] if len(errs)==2 else None
                        if k=='OLD':
                            for f,err in errs:loss[f]+=(err-loss[f])/16
                        elif delta is not None and delta!=0:
                            if k=='WINDOW':window.append(delta);d=math.fsum(window)/64
                            else:d=max(-1.,min(1.,loss[0]-loss[1]+delta/16))
                            loss=[1+d/2,1-d/2]
                        if stage in ('S0','S1') and delta is not None:
                            src[0]+=1;src[1]+=int(delta==0);src[2]+=int(delta==0 and loss==before)
                assert a['gate_trace'][ix]==str(int(loss[1]<loss[0])),(i,k,ix,loss)
                counts['gate_trace']+=1
                for f,b in delay:traces[f]=b
                ix+=1
            elif e[0]=='g':assert a['loss_edges'][e[1]]==loss
            elif e[0]=='o':
                cp=a['old'][oi];oi+=1;assert cp['losses']==loss and cp['gate']==int(loss[1]<loss[0])
            elif e[0]=='p':
                cp=a['new'][e[1]];assert cp['losses']==loss and cp['gate']==int(loss[1]<loss[0])
        assert ix==len(a['gate_trace']) and src==a['source_equal']
        counts['equal_error_exploration']+=src[0]
        if k=='FULL':assert src[0]==src[1]==src[2] and src[0]>0
        assert set(a['actions'])<={'0','1'} and len(train)==len(a['actions'])==len(a['rewards'])==len(a['outcomes']);opp=collections.Counter();ph=iter(a['p_h'])
        for e,act,rr,oo in zip(train,a['actions'],a['rewards'],a['outcomes']):
            action=int(act);_,stage,l,seq,y,delay,u,noise,zm,z=e
            r=None if y is None else (1 if (u<(.875 if action==y else .125) if noise else action==y) else -1)
            o=old.consequence_p(l,i,action) if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
            assert rr==('n' if r is None else str(r+1)) and oo==('n' if o is None else str(o));counts['decisions']+=1
            if zm=='p':h=int(next(ph))-1;assert h in (-1,0,1);opp[f'{l}:{h}:{action}']+=1;counts['opportunity']+=1
            if stage[0]!='o':
                # Source/transfer patterns: reconstruct lag vector from allowed tokens and exclude heldout.
                bits=tuple(b for f,b in reversed(seq[1:]));assert bits in run.TRAIN and seq[0][0]==1 and (stage=='noise' or seq[0][1]==bits[0])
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
    for name,v in c['causal_gate'].items():
        assert [(l,L,long,y) for l,L,long,a,y in v['records']]==mt and v['accuracy']==sum(a==y for l,L,long,a,y in v['records'])/len(mt);counts['causal_selector']+=len(mt)
    assert c['causal_gate']['base']==c['causal_gate']['sham']
    s=c['final_snapshot'];assert digest(s)==c['final_snapshot_sha'];m=RelativeCore(run.CONF,0);m.restore(s);assert m.snapshot()==s and m.inspect()=={**c['inspect']['FULL'],'lag':tuple(c['inspect']['FULL']['lag'])} and m.parameters()==c['arms']['FULL']['old'][-1]['parameters'];counts['snapshots']+=1
    sid=run.CONF.cues.index(mp['S']);keys=[(b,a) for b in (0,1) for a in (0,1)];assert all(m.models.get((0,b,sid,a))==m.models.get((1,b,sid,a)) for b,a in keys)
    gates=[cp['gate'] for cp in c['arms']['FULL']['old']];di=dict(case=i,family=c['family'],gate_checkpoints=gates,expected=[old.truth(i,p)[0] for p in (0,1,2,2)],losses=m.losses,source_rows_equal=True,source_exploration_events=explore_s,final_gate=m.gate(),noise_end=c['arms']['FULL']['loss_edges']['noise_end'])
    diag.append(di)
assert run.summary(cases)==json.loads((p/'summary.json').read_text())
out=dict(status='PASS',counts=dict(counts),gate_diagnostic=diag,scope='Independent arithmetic reconstruction of gate traces from actions and public consequences (not policy rollout), tape and metrics with inherited helper, snapshots restored; same investigator, not independent replication.')
with (p/'audit.json').open('x') as f:f.write(dump(out)+'\n')
print(dump(out))
