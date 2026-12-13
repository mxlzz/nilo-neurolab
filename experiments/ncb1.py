"""NC-B1 preregistered development bank and compact lossless decision record."""
import collections, gzip, hashlib, json, math, random, statistics, sys, time
from pathlib import Path
from neurocore.outcome_core import OutcomeCore, TabularCore, DynamicConfig, PRIOR, ema, dump, digest

BASE=20261213130000
ARMS=('F','T','I','D')
ROLES='ABCDEF'
U=(-1,0,1)
CFG=DynamicConfig(('f0','f1'),('c0','c1'),8,64)

def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def new(arm,seed,cfg=CFG):return OutcomeCore(cfg,seed,arm) if arm in ('F','I') else TabularCore(cfg,seed,arm)
def reg(m,a):m.register(a,'s'+a)
def tokens(m,h,order,gap):
    for f in (order,1-order):m.observe(('token',m.config.families[f],int(h==1)),m.tick+1)
    m.advance(gap)
def pending_h(m):return m.pending[2][m.config.depth+1] if isinstance(m,OutcomeCore) else m.pending[1]
def explored(m):return m.pending[4] if isinstance(m,OutcomeCore) else m.pending[3]
def query(m,c,available=None):m.observe(('cue',c),m.tick+1);return m.decide(available)
def valhash(m):return sha(dump([sorted((list(k),list(v)) for k,v in m.predictor.items()),m._values()]))
def snapshot_hash(m):return sha(m.snapshot())
def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except ValueError:assert m.snapshot()==s;return
    raise AssertionError('expected rejection')

def fixture():
    result=[]
    for arm in ARMS:
        m=new(arm,0);checks=0;cost={}
        for i in range(64):reg(m,f'a{i:02d}')
        for old in (-1,1):
            for h in (-1,1):
                for order in (0,1):
                    for gap in (8,16,64):
                        tokens(m,old,order,8);tokens(m,h,order,gap);assert m.memory_values()[1]==h;checks+=1
                        a=query(m,'c0');assert pending_h(m)==h;tokens(m,-h,order,8);assert m.memory_values()[1]==-h and pending_h(m)==h;checks+=1
                        p=dict(m.predictor);m.consequence(2);assert m.predictor[0,h,a]==ema(p.get((0,h,a),PRIOR),2);checks+=1
                        m.finish_without_feedback()
        for k in (0,1,4,6,26,64):
            ids=m.active()[:k];tokens(m,1,0,8);m.observe(('cue','c0'),m.tick+1)
            reject(m,lambda:m.decide(('unknown',)));reject(m,lambda:m.register('other','other'));checks+=2
            q=new(arm,0);q.restore(m.snapshot());assert q.snapshot()==m.snapshot();checks+=1
            rng=m.rng.getstate();a=m.decide(ids[::-1]);assert a==q.decide(ids) and q.snapshot()==m.snapshot();checks+=1
            if k<2:assert m.rng.getstate()==rng;checks+=1
            if k:
                reject(m,lambda:m.observe(('cue','c1'),m.tick+1));reject(m,lambda:m.set_active(a,False,'s'+a));checks+=2
                m.consequence(0);q.consequence(0);reject(m,lambda:m.consequence(0));checks+=1
                z=new(arm,0);z.restore(m.snapshot());assert z.snapshot()==m.snapshot();checks+=1
                m.feedback(1);q.feedback(1);z.feedback(1);assert m.snapshot()==q.snapshot()==z.snapshot();checks+=1
                reject(m,lambda:m.feedback(0));checks+=1
                p=valhash(m);tokens(m,1,0,8);query(m,'c0',(a,));m.feedback(None);assert valhash(m)==p and m.pending is not None;checks+=1
                m.finish_without_feedback();assert valhash(m)==p;checks+=1
                tokens(m,1,0,8);query(m,'c0',(a,));m.consequence(0);v=m.q.get((0,1,a),0.) if arm=='D' else (m.by_id[a] if arm=='I' else m.u)[0];m.feedback(0);w=m.q.get((0,1,a),0.) if arm=='D' else (m.by_id[a] if arm=='I' else m.u)[0];assert m.idle() and w==v-v/8;checks+=1
            if k>=4:
                times=[]
                for _ in range(32):
                    tokens(m,1,0,8);m.observe(('cue','c0'),m.tick+1);t=time.perf_counter();m.decide(ids);times.append(time.perf_counter()-t);m.finish_without_feedback()
                cost[str(k)]={'median_decide_s':statistics.median(times),'snapshot_bytes':len(m.snapshot().encode()),'predictor_rows':len(m.predictor),'predictor_uint8_equivalent_bytes':3*len(m.predictor)}
        a=m.active()[0];p=valhash(m);rng=m.rng.getstate();m.set_active(a,False,'s'+a);assert a not in m.active();m.set_active(a,True,'s'+a);assert valhash(m)==p and m.rng.getstate()==rng;checks+=2
        s=m.snapshot();reject(m,lambda:m.restore(s[:-1]));q=new(arm,1);q.restore(s);tokens(q,-1,1,8);assert m.snapshot()==s;checks+=2
        # Separate non-full catalog: prove registration does not mutate retained rows or clock/RNG.
        z=new(arm,1);reg(z,'a00');tokens(z,1,0,8);query(z,'c0');z.consequence(2);z.feedback(1);p=dict(z.predictor);u=list(z.u);rng=z.rng.getstate();tick=z.tick;reg(z,'a01');assert z.predictor==p and z.u==u and z.tick==tick and z.rng.getstate()==rng;checks+=1
        result.append(dict(arm=arm,checks=checks,cost=cost))
    return result

def bank(i):
    r=random.Random(BASE+i+1000)
    ids=[f'a{j:02d}' for j in range(6)];r.shuffle(ids);old=ids[:4];newids=sorted(ids[4:]);ids=old+newids[::(-1 if i%2 else 1)]
    # C/D assignment and E/F orientation contrabalance independently of opaque names.
    if (i//2)%2:ids[2],ids[3]=ids[3],ids[2]
    cues=list(CFG.cues);r.shuffle(cues)
    def make(n,h,gap):
        x=[(v,j%2,gap) for v in h for j in range(n)];r.shuffle(x);return x
    return ids,cues,[make(256,[1],8),make(256,[-1,1],8),make(16,[-1,1],16),make(384,[-1,1],8),make(16,[-1,1],16),make(16,[-1,1],16),make(16,[-1,1],16)]

def outcome(role,c,h):
    if c==0:return (2,0,1,1)[role]
    if role<4:return int(role==(2 if h==1 else 3))
    return 2 if role==(4 if h==1 else 5) else 0

def run(i,arm):
    ids,cues,tape=bank(i);m=new(arm,BASE+i);[reg(m,a) for a in ids[:4]];r=random.Random(BASE+i)
    actions=[];coverage=collections.Counter();cal=collections.Counter();probes=[];checkpoints=[];pred_error=0.;utility_error=0.;oldrows={};counts={}
    for phase,events in enumerate(tape):
        if phase==3:
            p=dict(m.predictor);u=list(m.u);by=dict(m.by_id);q=dict(m.q);rng=m.rng.getstate();tick=m.tick;shared=m.shared.snapshot() if isinstance(m,OutcomeCore) else m.h
            for a in ids[4:]:reg(m,a)
            assert m.predictor==p and m.u==u and m.q==q and all(m.by_id[k]==v for k,v in by.items()) and m.rng.getstate()==rng and m.tick==tick and (m.shared.snapshot() if isinstance(m,OutcomeCore) else m.h)==shared
            assert all(m.predict_at(CFG.cues.index(cues[1]),h,a)==(1/3,)*3 for h in (-1,1) for a in ids[4:])
        if phase in (5,6):
            p=valhash(m);rng=m.rng.getstate();tick=m.tick
            for a in ids[4:]:m.set_active(a,phase==6,'s'+a)
            assert valhash(m)==p and m.rng.getstate()==rng and m.tick==tick
        probe=phase in (2,4,5,6);before=m.parameter_digest();vh=valhash(m);seq=[];metrics={};ex=0;hits=0;null=0;alt_hits=0
        if probe:m.advance(64)
        for h,order,gap in events:
            c=0 if phase==0 else 1;cue=cues[c];tokens(m,h,order,gap);assert m.memory_values()[1]==h
            scores=m.scores(cue);rank=max(scores,key=scores.get);u,b=r.random(),r.random();eligible=m.active();a=query(m,cue);assert a==(eligible[int(b*len(eligible))] if u<.5 else rank) and explored(m)==(u<.5) and pending_h(m)==h
            role=ids.index(a);seq.append(str(role))
            if probe:
                target=ids[(4 if h==1 else 5) if phase in (4,6) else (2 if h==1 else 3)]
                alternate=ids[5 if h==1 else 4];row=[scores,rank,target,rank==target]
                assert str(h) not in metrics or metrics[str(h)]==row;metrics[str(h)]=row
                hits+=a==target;ex+=u<.5;alt_hits+=a==alternate;null+=int(rank==target)+int(rank==alternate)
                m.finish_without_feedback()
            else:
                y=outcome(role,c,h);tokens(m,-h,order,8);assert pending_h(m)==h and m.memory_values()[1]==-h
                m.consequence(y);coverage[(phase,h,role)]+=1
                if phase<3:
                    if phase==0:cal[y]+=1
                    m.feedback(U[y])
                else:m.finish_without_feedback()
        actions.append(''.join(seq))
        if probe:
            assert m.parameter_digest()==before and valhash(m)==vh
            probes.append(dict(phase=phase,metrics=metrics,hits=hits,explored=ex,alternate_hits=alt_hits,null_rank_sum=null,parameter_digest=before,value_digest=vh))
        else:
            for h in ([1] if phase==0 else [-1,1]):
                for j in range(6 if phase==3 else 4):
                    counts[(phase,h,j)]=coverage[phase,h,j];p=m.predict_at(CFG.cues.index(cues[c]),h,ids[j]);y=outcome(j,c,h);pred_error=max(pred_error,sum(abs(p[k]-(k==y)) for k in range(3)))
        checkpoints.append(dict(phase=phase,value_digest=valhash(m),parameter_digest=m.parameter_digest(),snapshot_hash=snapshot_hash(m),tick=m.tick))
    utility_error=max(abs(x-y) for x,y in zip(m.u,U)) if arm in ('F','T') else None
    cov=min(counts.values());cal_min=min(cal.get(y,0) for y in range(3));rank_ok=all(row[3] for p in probes for row in p['metrics'].values());gap=min(sorted(row[0].values(),reverse=True)[0]-sorted(row[0].values(),reverse=True)[1] for row in probes[1]['metrics'].values());assert probes[1]['metrics']==probes[3]['metrics']
    assert probes[1]['null_rank_sum']<=32 and probes[1]['hits']+probes[1]['alternate_hits']<=32
    passed=rank_ok and cov>=16 and cal_min>=16 and pred_error<=.223 and utility_error is not None and utility_error<=.119 and gap>=.25
    return dict(arm=arm,actions=actions,coverage=[[list(k),v] for k,v in sorted(counts.items())],calibration=dict(cal),min_coverage=cov,min_calibration=cal_min,max_predictor_l1=pred_error,utility=m.u,max_utility_error=utility_error,expansion_gap=gap,rank_ok=rank_ok,passed=passed,probes=probes,checkpoints=checkpoints)

def audit_case(i,case):
    # Independent policy/EMA re-accounting from public tape and recorded decisions, no neural execution.
    ids,cues,tape=bank(i);assert case['tape_hash']==sha(dump([ids,cues,tape]))
    for arm in ARMS:
        x=case['arms'][arm];p={};u=[0.,0.,0.];by={a:[0.,0.,0.] for a in ids[:4]} if arm=='I' else {};q={};rng=random.Random(BASE+i);cov=collections.Counter();cal=collections.Counter();tick=0
        for phase,events in enumerate(tape):
            if phase==3 and arm=='I':by.update({a:[0.,0.,0.] for a in ids[4:]})
            elig=sorted(ids if phase in (3,4,6) else ids[:4]);probe=phase in (2,4,5,6);tick+=64 if probe else 0
            assert len(x['actions'][phase])==len(events)
            for (h,order,gap),digit in zip(events,x['actions'][phase]):
                c=CFG.cues.index(cues[0 if phase==0 else 1]);scores={}
                for a in elig:
                    w=p.get((c,h,a),PRIOR);v=by[a] if arm=='I' else u
                    scores[a]=q.get((c,h,a),0.) if arm=='D' else sum(b*z for b,z in zip(w,v))/sum(w)
                rank=max(scores,key=scores.get);a0,b=rng.random(),rng.random();a=elig[int(b*len(elig))] if a0<.5 else rank;assert ids[int(digit)]==a;tick+=2+gap+1
                if probe:
                    record=next(z for z in x['probes'] if z['phase']==phase)['metrics'][str(h)];assert record[0]==scores and record[1]==rank
                else:
                    k=(c,h,a);y=outcome(ids.index(a),0 if phase==0 else 1,h);p[k]=ema(p.get(k,PRIOR),y);cov[phase,h,ids.index(a)]+=1;tick+=10
                    if phase<3:
                        if phase==0:cal[y]+=1
                        if arm=='D':v=q.get(k,0.);q[k]=v+(U[y]-v)/8
                        else:
                            v=by[a] if arm=='I' else u;v[y]+=(U[y]-v[y])/8
            vh=sha(dump([sorted((list(k),list(v)) for k,v in p.items()),dict(u=u,by_id=by,q=[[list(k),v] for k,v in sorted(q.items())])]))
            assert vh==x['checkpoints'][phase]['value_digest'] and tick==x['checkpoints'][phase]['tick']
        assert all(cov[tuple(k)]==v for k,v in x['coverage']) and dict(cal)=={int(k):v for k,v in x['calibration'].items()}
    return True

def main(out):
    start=time.monotonic();out.mkdir(exist_ok=False);f=fixture();(out/'fixture.json').write_text(dump(f));print('FIXTURE',sum(x['checks'] for x in f),flush=True)
    results=[]
    for i in range(8):
        assert time.monotonic()-start<235
        ids,cues,tape=bank(i);case=dict(i=i,tape_hash=sha(dump([ids,cues,tape])),arms={})
        for arm in ARMS:
            case['arms'][arm]=run(i,arm);(out/f'partial_{i}.json').write_text(dump(case))
        assert audit_case(i,case);a=case['arms'];parity=a['F']['actions']==a['T']['actions'] and all(x['value_digest']==y['value_digest'] for x,y in zip(a['F']['checkpoints'],a['T']['checkpoints'])) and all(x['metrics']==y['metrics'] for x,y in zip(a['F']['probes'],a['T']['probes']))
        def acc(arm):return sum(row[3] for row in a[arm]['probes'][1]['metrics'].values())/2
        case['parity']=parity;case['specific']=[acc('F')-acc('I'),acc('F')-acc('D')];raw=dump(case);(out/f'case_{i}.json').write_text(raw);(out/f'case_{i}.json.gz').write_bytes(gzip.compress(raw.encode(),mtime=0));(out/f'partial_{i}.json').unlink()
        results.append(dict(i=i,parity=parity,specific=case['specific'],arms={k:{z:v[z] for z in ('passed','rank_ok','min_coverage','min_calibration','max_predictor_l1','max_utility_error','expansion_gap')}|dict(expansion_accuracy=acc(k),active_hits=v['probes'][1]['hits'],null_rank_sum=v['probes'][1]['null_rank_sum']) for k,v in a.items()},sha256=sha(raw)));print('CASE',i,results[-1],flush=True)
    joint=sum(x['arms']['F']['passed'] and x['arms']['T']['passed'] for x in results);parity=sum(x['parity'] for x in results);specific=[statistics.mean(x['specific'][j] for x in results) for j in range(2)];summary=dict(joint=joint,parity=parity,specific=specific,passed=joint>=7 and parity==8 and min(specific)>=.25,decisions=8*4*1664,fixture_checks=sum(x['checks'] for x in f),audit='self_offline_policy_value_reaccounting',results=results,wall_s=time.monotonic()-start);(out/'summary.json').write_text(dump(summary));print('SUMMARY',summary['joint'],summary['parity'],summary['specific'],summary['passed'],summary['wall_s'],flush=True)

if __name__=='__main__':main(Path(sys.argv[1]))
