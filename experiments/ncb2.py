"""NC-B2 grouped prospective bank; compact raw records and offline equation audit."""
import collections, gzip, json, random, statistics, sys, time
from pathlib import Path
from neurocore.composition_core import new_composition, MODES
from neurocore.outcome_core import DynamicConfig, PRIOR, ema, dump, digest
from experiments.ncb1 import tokens, query, pending_h, explored, reg, reject, sha

BASE=20261213140000
CFG=DynamicConfig(('f0','f1'),('c0','c1','c2'),8,64)
PROBES=(2,4,6,8,9,10)
TRAIN=(0,1,3,5,7)

def new(mode,seed):return new_composition(CFG,seed,mode)
def value_hash(p,u,mass):return sha(dump([sorted((list(k),list(v)) for k,v in p.items()),u,sorted((list(k),list(v)) for k,v in mass.items())]))
def vh(m):return value_hash(m.predictor,m.u,m.mass)
def value(mode,k,p,u,mass):
    s,l=mass.get(k,(0.,1.));w=p.get(k);v=0. if w is None else sum(x*y for x,y in zip(w,u))/sum(w)
    if mode=='F':return v
    if mode=='D':return s
    if mode=='H0':return v if l==1. else s/(1.-l)
    return s+l*v

def fixture():
    results=[]
    for mode in MODES:
        m=new(mode,0);checks=0;cost={}
        for j in range(64):reg(m,f'a{j:02d}')
        for old in (-1,1):
            for h in (-1,1):
                for order in (0,1):
                    for gap in (8,16,64):
                        tokens(m,old,order,8);tokens(m,h,order,gap);assert m.memory_values()[1]==h;checks+=1
                        a=query(m,'c0');tokens(m,-h,order,8);assert pending_h(m)==h and m.memory_values()[1]==-h;checks+=1
                        p=dict(m.predictor);u=list(m.u);mass=dict(m.mass);m.consequence(2);k=(0,h,a);assert m.predictor[k]==ema(p.get(k,PRIOR),2) and m.u==u and m.mass==mass;checks+=1
                        m.finish_without_feedback();assert m.u==u and m.mass==mass;checks+=1
        for k in (0,1,4,6,26,64):
            ids=m.active()[:k];tokens(m,1,0,8);m.observe(('cue','c0'),m.tick+1)
            reject(m,lambda:m.decide(('unknown',)));reject(m,lambda:m.register('new','new'));checks+=2
            q=new(mode,0);q.restore(m.snapshot());assert q.snapshot()==m.snapshot();checks+=1
            rng=m.rng.getstate();a=m.decide(ids[::-1]);assert a==q.decide(ids) and m.snapshot()==q.snapshot();checks+=1
            if k<2:assert m.rng.getstate()==rng;checks+=1
            if k:
                reject(m,lambda:m.observe(('cue','c1'),m.tick+1));reject(m,lambda:m.set_active(a,False,'s'+a));checks+=2
                m.consequence(0);q.consequence(0);reject(m,lambda:m.consequence(0));checks+=1
                z=new(mode,1);z.restore(m.snapshot());assert z.snapshot()==m.snapshot();checks+=1
                old=m.mass.get((0,1,a),(0.,1.));u=list(m.u);p=dict(m.predictor)
                for t in (m,q,z):t.feedback(1)
                assert m.snapshot()==q.snapshot()==z.snapshot() and m.mass[0,1,a]==(.875*old[0]+.125,.875*old[1]) and m.u[0]==u[0]+(1-u[0])/8 and m.predictor==p;checks+=1
                reject(m,lambda:m.feedback(0));checks+=1
                tokens(m,1,0,8);query(m,'c0',(a,));before=vh(m);m.feedback(None);assert vh(m)==before and m.pending is not None;m.finish_without_feedback();assert vh(m)==before;checks+=2
                tokens(m,1,0,8);query(m,'c0',(a,));old=m.mass[0,1,a];u=list(m.u);p=dict(m.predictor);m.feedback(0);assert m.mass[0,1,a]==(.875*old[0],.875*old[1]) and m.u==u and m.predictor==p;checks+=1
                tokens(m,1,0,8);scores=m.scores('c0',ids);assert all(-1-1e-12<=v<=1+1e-12 and v==value(mode,(0,1,a),m.predictor,m.u,m.mass) for a,v in scores.items());checks+=1
            if k>=4:
                durations=[]
                for _ in range(16):
                    tokens(m,1,0,8);m.observe(('cue','c0'),m.tick+1);t=time.perf_counter();m.decide(ids);durations.append(time.perf_counter()-t);m.finish_without_feedback()
                cost[str(k)]=dict(median_decide_s=statistics.median(durations),snapshot_bytes=len(m.snapshot().encode()),predictor_rows=len(m.predictor),mass_rows=len(m.mass))
        a=m.active()[0];before=vh(m);rng=m.rng.getstate();m.set_active(a,False,'s'+a);assert a not in m.active();m.set_active(a,True,'s'+a);assert vh(m)==before and m.rng.getstate()==rng;checks+=2
        s=m.snapshot();reject(m,lambda:m.restore(s[:-1]));q=new(mode,1);q.restore(s);tokens(q,-1,1,8);assert m.snapshot()==s;checks+=2
        z=new(mode,1);reg(z,'a00');tokens(z,1,0,8);query(z,'c0');z.consequence(2);z.feedback(1);before=vh(z);rng=z.rng.getstate();tick=z.tick;reg(z,'a01');assert vh(z)==before and z.rng.getstate()==rng and z.tick==tick;checks+=1
        results.append(dict(mode=mode,checks=checks,cost=cost))
    return results

def bank(i):
    r=random.Random(BASE+i+1000);ids=[f'a{j:02d}' for j in range(6)];r.shuffle(ids);ids[:2]=sorted(ids[:2],reverse=bool((i//2)%2));ids[4:]=sorted(ids[4:],reverse=bool(i%2));cues=list(CFG.cues);r.shuffle(cues);ys=list(range(3));r.shuffle(ys)
    def make(n,cs,hs,gap):
        x=[(c,h,j%2,gap) for c in cs for h in hs for j in range(n)];r.shuffle(x);return x
    def probe():return make(16,(1,2),(-1,1),16)
    tape=[make(256,(0,),(1,),8),make(256,(1,2),(-1,1),8),probe(),make(384,(1,2),(-1,1),8),probe(),make(384,(2,),(-1,1),8),probe(),make(384,(2,),(-1,1),8),probe(),probe(),probe()]
    return ids,cues,ys,tape

def old(c,h):return (2 if h==1 else 3) if c==1 else (0 if h==1 else 1)
def fresh(h):return 4 if h==1 else 5

def signals(phase,c,h,j,ys):
    if phase==0:
        y=(2,0,1,1)[j];return ys[y],y-1
    if phase==1:
        if c==1:y=int(j==old(c,h));return ys[y],y-1
        return None,0 if j==old(c,h) else -1
    if phase==3:
        y=int(j==old(1,h)) if j<4 else 2 if j==fresh(h) else 0
        return ys[y],None
    opt=5 if fresh(h)==4 else 4
    if phase==7:opt=fresh(h)
    return None,1 if j==opt else 0 if j==old(c,h) else -1

def target(phase,c,h):
    if phase in (2,9):return old(c,h)
    if phase==6 and c==2:return 5 if fresh(h)==4 else 4
    return fresh(h)

def active_ids(ids,phase):return sorted(ids if phase in (3,4,5,6,7,8,10) else ids[:4])

def metrics(scores,rank,ids,phase,c,h):
    t=ids[target(phase,c,h)];vals=sorted(scores.values(),reverse=True)
    return dict(scores=scores,rank=rank,target=t,correct=rank==t,gap=vals[0]-vals[1])

def score_case(rows,coverage):
    p={x['phase']:x for x in rows};oks={}
    def correct(phase,c):return all(p[phase]['rows'][f'{c}:{h}']['correct'] for h in (-1,1))
    def margin(phase,c):return min(p[phase]['rows'][f'{c}:{h}']['gap'] for h in (-1,1))
    oks['initial']=correct(2,1) and correct(2,2)
    oks['transfer']=correct(4,1) and margin(4,1)>=.25
    oks['prior_conflict']=correct(4,2) # diagnostic: inverse of future correction target
    oks['correction']=correct(6,2) and margin(6,2)>=.25
    oks['reversal']=correct(8,2) and margin(8,2)>=.25
    oks['preservation']=correct(6,1) and correct(8,1)
    oks['retire']=correct(9,1) and correct(9,2)
    oks['return']=correct(10,1) and correct(10,2)
    oks['coverage']=len(coverage)==68 and min(coverage.values(),default=0)>=16
    return oks,all(oks.values())

def run(i,mode):
    ids,cues,ys,tape=bank(i);m=new(mode,BASE+i);[reg(m,a) for a in ids[:4]];rng=random.Random(BASE+i);coverage=collections.Counter();acts=[];pr=[];cp=[]
    for phase,events in enumerate(tape):
        if phase==3:
            before=vh(m);r=m.rng.getstate();tick=m.tick;shared=m.shared.snapshot() if hasattr(m,'shared') else m.h
            for a in ids[4:]:reg(m,a)
            assert vh(m)==before and m.rng.getstate()==r and m.tick==tick and (m.shared.snapshot() if hasattr(m,'shared') else m.h)==shared
        if phase in (9,10):
            before=vh(m);r=m.rng.getstate();tick=m.tick
            for a in ids[4:]:m.set_active(a,phase==10,'s'+a)
            assert vh(m)==before and m.rng.getstate()==r and m.tick==tick
        probe=phase in PROBES;before=m.parameter_digest();before_v=vh(m);seq=[];rows={};hits=collections.Counter();ex=collections.Counter();null_rank=0;null_act=0
        if probe:m.advance(64)
        for c,h,order,gap in events:
            cue=cues[c];tokens(m,h,order,gap);assert m.memory_values()[1]==h
            scores=m.scores(cue);rank=max(scores,key=scores.get);u,b=rng.random(),rng.random();eligible=m.active();assert list(eligible)==active_ids(ids,phase);a=query(m,cue);assert a==(eligible[int(b*len(eligible))] if u<.5 else rank) and explored(m)==(u<.5) and pending_h(m)==h
            j=ids.index(a);seq.append(str(j))
            if probe:
                row=metrics(scores,rank,ids,phase,c,h);key=f'{c}:{h}';assert key not in rows or rows[key]==row;rows[key]=row;hits[c]+=a==row['target'];ex[c]+=u<.5
                if phase==4 and c==2:
                    alt=ids[5 if fresh(h)==4 else 4];null_rank+=int(rank==row['target'])+int(rank==alt);null_act+=int(a==row['target'])+int(a==alt)
                m.finish_without_feedback()
            else:
                y,r=signals(phase,c,h,j,ys);tokens(m,-h,order,8);assert pending_h(m)==h and m.memory_values()[1]==-h
                if y is not None:m.consequence(y)
                if r is not None:m.feedback(r)
                else:m.finish_without_feedback()
                coverage[phase,c,h,j]+=1
        acts.append(''.join(seq));cp.append(dict(phase=phase,value_digest=vh(m),parameter_digest=m.parameter_digest(),snapshot_hash=sha(m.snapshot()),tick=m.tick))
        if probe:
            assert m.parameter_digest()==before and vh(m)==before_v and null_rank<=32 and null_act<=32
            pr.append(dict(phase=phase,rows=rows,hits=dict(hits),explored=dict(ex),null_rank_sum=null_rank,null_action_sum=null_act))
    assert pr[3]['rows']==pr[5]['rows']
    oks,passed=score_case(pr,coverage)
    return dict(mode=mode,actions=acts,coverage=[[list(k),v] for k,v in sorted(coverage.items())],checks=oks,passed=passed,min_coverage=min(coverage.values()),probes=pr,checkpoints=cp)

def audit(i,mode,x):
    ids,cues,ys,tape=bank(i);rng=random.Random(BASE+i);p={};u=[0.,0.,0.];mass={};cov=collections.Counter();pr=[];tick=0
    for phase,events in enumerate(tape):
        probe=phase in PROBES;eligible=active_ids(ids,phase);tick+=64 if probe else 0;rows={};hits=collections.Counter();ex=collections.Counter();nr=0;na=0
        assert len(x['actions'][phase])==len(events)
        for (c,h,order,gap),digit in zip(events,x['actions'][phase]):
            ci=CFG.cues.index(cues[c]);scores={a:value(mode,(ci,h,a),p,u,mass) for a in eligible};rank=max(scores,key=scores.get);d,b=rng.random(),rng.random();a=eligible[int(b*len(eligible))] if d<.5 else rank;assert ids[int(digit)]==a;tick+=2+gap+1
            if probe:
                key=f'{c}:{h}';row=metrics(scores,rank,ids,phase,c,h);assert key not in rows or rows[key]==row;rows[key]=row;hits[c]+=a==row['target'];ex[c]+=d<.5
                if phase==4 and c==2:
                    alt=ids[5 if fresh(h)==4 else 4];nr+=int(rank==row['target'])+int(rank==alt);na+=int(a==row['target'])+int(a==alt)
            else:
                y,r=signals(phase,c,h,int(digit),ys);k=(ci,h,a);tick+=10;cov[phase,c,h,int(digit)]+=1
                if y is not None:p[k]=ema(p.get(k,PRIOR),y)
                if r is not None:
                    s,l=mass.get(k,(0.,1.));mass[k]=(.875*s+.125*r,.875*l)
                    if y is not None:u[y]+=(r-u[y])/8
        assert value_hash(p,u,mass)==x['checkpoints'][phase]['value_digest'] and tick==x['checkpoints'][phase]['tick']
        if probe:pr.append(dict(phase=phase,rows=rows,hits=dict(hits),explored=dict(ex),null_rank_sum=nr,null_action_sum=na))
    assert dump(pr)==dump(x['probes']) and [[list(k),v] for k,v in sorted(cov.items())]==x['coverage'];oks,passed=score_case(pr,cov);assert x['checks']==oks and x['passed']==passed
    return True

def main(out,seconds=495):
    start=time.monotonic();out.mkdir(exist_ok=False);f=fixture();(out/'fixture.json').write_text(dump(f));print('FIXTURE',sum(x['checks'] for x in f),flush=True);results=[]
    for i in range(8):
        ids,cues,ys,tape=bank(i);case=dict(i=i,tape_hash=sha(dump([ids,cues,ys,tape])),arms={})
        for mode in MODES:
            if time.monotonic()-start>=seconds:raise TimeoutError('ledger cap')
            x=run(i,mode);assert audit(i,mode,x);case['arms'][mode]=x;(out/f'partial_{i}.json').write_text(dump(case));print('ARM',i,mode,x['passed'],x['checks'],x['min_coverage'],flush=True)
        a=case['arms'];parity=a['H']['actions']==a['T']['actions'] and a['H']['probes']==a['T']['probes'] and all(x['value_digest']==y['value_digest'] for x,y in zip(a['H']['checkpoints'],a['T']['checkpoints']));case['parity']=parity;raw=dump(case);(out/f'case_{i}.json').write_text(raw);(out/f'case_{i}.json.gz').write_bytes(gzip.compress(raw.encode(),mtime=0));(out/f'partial_{i}.json').unlink();results.append(dict(i=i,parity=parity,arms={k:{z:v[z] for z in ('checks','passed','min_coverage')} for k,v in a.items()},sha256=sha(raw)));print('CASE',i,parity,flush=True)
        if not parity:raise AssertionError('H/T parity STOP')
    counts={k:sum(x['arms'][k]['passed'] for x in results) for k in MODES};joint=sum(x['arms']['H']['passed'] and x['arms']['T']['passed'] for x in results);parity=sum(x['parity'] for x in results);summary=dict(counts=counts,joint=joint,parity=parity,passed=joint>=7 and parity==8,fixture_checks=sum(x['checks'] for x in f),decisions=189440,results=results,wall_s=time.monotonic()-start);(out/'summary.json').write_text(dump(summary));print('SUMMARY',summary,flush=True)

if __name__=='__main__':main(Path(sys.argv[1]),float(sys.argv[2]) if len(sys.argv)>2 else 495)
