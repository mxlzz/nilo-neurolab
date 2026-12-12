"""Offline arithmetic/tape/selector audit for NC5.0, no policy rollout."""
import collections,gzip,json,math,random,sys
from pathlib import Path
from neurocore.api_v1 import NeuroCore
from neurocore.core_v024 import dump,digest
from experiments import nc50 as run,nc24 as old

p=Path(sys.argv[1]);cases=[];counts=collections.Counter();diag=[]
for i in range(8):
    path=p/f'case{i}.json';c=json.loads(path.read_text() if path.exists() else gzip.decompress((p/f'case{i}.json.gz').read_bytes()));cases.append(c)
    mp,ids,ev=run.build(i);assert c['seed']==run.SEED+i and c['mapping']==mp and c['indices']==[list(x) for x in ids] and digest(dump(ev))==c['tape_sha'] and c['family']==('XOR' if i<4 else 'MUX')
    train=[e for e in ev if e[0]=='t'];old_events=[e for e in ev if e[0]=='o'];new_events=[e for e in ev if e[0]=='p'];counts['tapes']+=1
    for k,a in c['arms'].items():
        assert len(train)==len(a['actions'])==len(a['rewards'])==len(a['outcomes'])==len(a['gate_trace']) and set(a['actions'])<={'0','1'}
        rng=random.Random(c['seed']);tr=[None,None];rows={};loss=[1.,1.];ix=oi=si=0;opp=collections.Counter();ph=iter(a['p_h'])
        for e in ev:
            if e[0]=='t':
                _,stage,l,seq,y,delay,u,noise,zm,z=e
                for f,b in seq:tr[f]=b
                action=int(a['actions'][ix]);explored=rng.random()<.5;choice=rng.random()
                if explored:assert action==int(choice>=.5)
                r=None if y is None else (1 if (u<(.875 if action==y else .125) if noise else action==y) else -1)
                v=(i+action)%3 if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
                assert a['rewards'][ix]==('n' if r is None else str(r+1)) and a['outcomes'][ix]==('n' if v is None else str(v));counts['decisions']+=1
                if zm=='p':h=int(next(ph))-1;assert h in (-1,0,1);opp[f'{h}:{action}']+=1;counts['prediction_opportunities']+=1
                if not stage.startswith('old'):
                    bits=tuple(b for f,b in reversed(seq[1:]));assert bits in run.TRAIN and seq[0][0]==1 and (stage=='noise' or seq[0][1]==bits[0])
                before=loss[0]-loss[1];errs=[]
                if v is not None:
                    cue=run.CONF.cues.index(mp[l])
                    for f,b in enumerate(tr):
                        if b is None:continue
                        key=(f,b,cue,action);row=rows.get(key,(128,)*3);den=sum(row);err=sum((q/den-int(j==v))**2 for j,q in enumerate(row));errs.append(err)
                        rows[key]=tuple(q+(1 if d>=0 else -1)*((abs(d)+4)//8) for j,q in enumerate(row) for d in (255*int(j==v)-q,))
                    if explored and len(errs)==2 and errs[0]!=errs[1]:
                        d=max(-1.,min(1.,before+(errs[0]-errs[1])/16));loss=[1+d/2,1-d/2]
                    if stage in ('S0','S1'):
                        assert len(errs)==2 and errs[0]==errs[1] and a['source_evidence'][si]==[before,loss[0]-loss[1]] and before==loss[0]-loss[1];si+=1;counts['equal_source_events']+=1
                        if explored:counts['equal_source_exploration']+=1
                assert a['gate_trace'][ix]==str(int(loss[1]<loss[0]));counts['gate_trace']+=1
                for f,b in delay:tr[f]=b
                ix+=1
            elif e[0]=='g':assert a['gate_edges'][e[1]]==int(loss[1]<loss[0])
            elif e[0]=='o':assert a['old'][oi]['gate']==int(loss[1]<loss[0]);oi+=1
            elif e[0]=='p':assert a['new'][e[1]]['gate']==int(loss[1]<loss[0])
        assert ix==len(train) and si==len(a['source_evidence'])==4608 and next(ph,None) is None and dict(opp)==a['p_opportunity']
        for cp,e in zip(a['old'],old_events):
            _,phase,wash,tape=e;rs=cp['records'];expected=[(l,L,int(long),y) for l,seq,y,L,long in tape if l!='P0'];assert [(l,L,long,y) for l,L,long,act,y in rs]==expected and all(r[3] in (0,1) for r in rs)
            ps=cp['pred_records'];expectp=[(l,2*seq[0][1]-1,act,(i+act)%3) for l,seq,y,L,long in tape if l=='P0' for act in (0,1)];assert [(l,h,act,y) for l,h,act,y,v in ps]==expectp and all(len(v)==3 and all(0<=z<=1 for z in v) and abs(sum(v)-1)<1e-12 for _,_,_,_,v in ps)
            cnt,pm=old.metrics(rs,ps);assert cnt==cp['counts'] and pm==cp['prediction'];counts['old_probes']+=len(rs);counts['old_predictions']+=len(ps)
        for e in new_events:
            _,tag,wash,tape=e;cp=a['new'][tag];rs=cp['records'];assert [(l,y) for l,y,act,pr in rs]==[(l,y) for l,seq,y in tape] and all(tuple(b for f,b in reversed(seq[1:])) in run.TEST for _,seq,_ in tape)
            cts=collections.defaultdict(lambda:[0,0])
            for l,y,act,pr in rs:
                assert act in (0,1)
                if l=='S':assert len(pr)==3 and all(math.isfinite(v) and 0<=v<=1 for v in pr) and abs(sum(pr)-1)<1e-12;pred=max(range(3),key=lambda j:pr[j]);counts['new_predictions']+=1
                else:assert pr is None;pred=act;counts['new_action_probes']+=1
                cts[l][0]+=int(pred==y);cts[l][1]+=1
            assert {l:v[0]/v[1] for l,v in cts.items()}==cp['metrics']
        if k=='FULL':
            s=c['final_snapshot'];assert digest(s)==c['final_snapshot_sha'];m=NeuroCore(run.CONF,0);m.restore(s);assert m.snapshot()==s and m.parameter_digest()==a['old'][-1]['parameters'] and m.inspect()=={**c['inspect']['FULL'],'lag':tuple(c['inspect']['FULL']['lag'])};counts['snapshots']+=1
            raw=run.base(s);assert raw['losses']==loss;assert {tuple(key):tuple(v) for key,v in raw['models']}==rows
            diag.append(dict(case=i,selector=loss,source_events=si,Q=[{key:v for key,v in cp['counts'].items() if key.startswith('Q_')} for cp in a['old']]))
assert run.summary(cases)==json.loads((p/'summary.json').read_text())
fixture=json.loads((p/'fixture.json').read_text());res=json.loads((p/'resources.json').read_text());assert fixture['status']==res['status']=='PASS' and len(fixture['compatibility'])==17 and fixture['interleaved_exact']==2
assert all(x['bytes_per_individual']<=512*1024 for x in res['memory']) and res['snapshot_bytes']<=256*1024 and res['tick_s']<=.002 and res['decision_s']<=.020
out=dict(status='PASS',counts=dict(counts),diagnostic=diag,scope='Reconstruction of actions-conditioned rewards, selector arithmetic and model rows from public outcomes, paired tape and metrics, restoration; same investigator, no policy rollout or independent replication.')
with (p/'audit.json').open('x') as f:f.write(dump(out)+'\n')
print(dump({'status':out['status'],'counts':out['counts']}))
