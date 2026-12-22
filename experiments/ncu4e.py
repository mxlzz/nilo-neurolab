"""NC-U4-E frozen runner; one recovered subject, no core modifications."""
import hashlib, json, os, sys, time, platform, resource
from pathlib import Path
from collections import Counter
import numpy as np
from experiments import ncu4d as d
from neurocore.dynamic_actions import dump

SEED=202612200200
EXPECTED='7ef7980bf22cec24b3723b0a612f230f3b9af8c8ecc4d74c2424236b20277942'
WANT={'sense':[4,2],'temporal':[12,4],'temporal_effects':8,'move':10}
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def clone(s):
    a=d.Actor(0);a.restore(s);assert a.snapshot()==s;return a
def save(path,obj): d.json_file(path,obj)
def write_checkpoint(path,a):
    s=a.snapshot();path.write_text(s);assert path.read_text()==s
    c=clone(s)
    # independently apply identical subsequent active, no-reward transitions
    x=a
    for q in (c,x):
        q.b.advance(3);q.step('sense',d.TRAIN[0],diagnostic=True)
    assert c.snapshot()==x.snapshot();a.restore(s);assert a.snapshot()==s
    return sha(s)
def hold_absent(t):
    for cue,hold in [('sense',d.HOLD),('temporal',d.THOLD)]:
        keys={d.key(cue,x) for x in hold}
        for f,rows in t.items():
            if any((tuple(r[:-1]) if f=='support' else tuple(r[0][:-1] if f in ('effects','mass') else r[0])) in keys for r in rows):return False
    return True
def probe(a,e,reverse,path):
    rows,before=d.collect(a,e,d.CUES)
    for r in rows:
        if r['kind']=='temporal' and reverse:
            q=next(z for z in d.TEMP if z!=r['target'])
            r['target']=q;r['correct']=r['action']==q
            r['strict']=bool(r['scores'][q]>max(v for k,v in r['scores'].items() if k!=q)+1e-10)
        if r['kind']!='move':
            q=r['target'];r['margin']=r['scores'][q]-max(v for k,v in r['scores'].items() if q!=k)
    sc=d.summarize(rows);save(path,dict(rows=rows,digest=before,summary=sc,tick=a.b.tick))
    return sc
def preflight(s,e,out):
    assert sha(s)==EXPECTED
    a=clone(s);assert a.b.config==d.CONFIG and a.b._brain._core.seed==SEED
    assert a.b.inspect()['status']=='idle' and set(a.b.active())==set(sum((tuple(v) for v in d.MASKS.values()),()))
    assert hold_absent(a.tables())
    original=d.op_preflight()
    assert len(set(e['temporal_effects'].values()))==2
    # same affine design with both directions and actual fixed profiles
    X=np.array([[1,*d.key('temporal',x)[1:]] for x in d.TTRAIN],float)
    gaps={}
    for sign in (1,-1):
        vals=[]
        for z in d.TEMP:
            Y=np.array([sign*(1 if z==d.target(e,'temporal',x) else -1) for x in d.TTRAIN])
            vals.append(np.linalg.solve(X.T@X+.01*np.eye(X.shape[1]),X.T@Y))
        gaps[str(sign)]=[float((1 if sign*(1 if d.TEMP[0]==d.target(e,'temporal',x) else -1)>0 else -1)*np.array([1,*d.key('temporal',x)[1:]])@(vals[0]-vals[1])) for x in d.THOLD]
        assert min(gaps[str(sign)])>.5
    sc=probe(a,e,False,out/'preflight_baseline.json');assert sc==WANT
    save(out/'preflight.json',dict(passed=True,original=original,gaps=gaps,summary=sc,checkpoint=EXPECTED,env=d.env_json(e)))
def main():
    s=Path(sys.argv[1]).read_text();out=Path(sys.argv[2]);out.mkdir()
    start=time.monotonic();e=d.environment(SEED)
    d.emit(out/'ledger.jsonl',{'status':'PREFLIGHT_START'})
    preflight(s,e,out)
    d.emit(out/'ledger.jsonl',{'status':'PREFLIGHT_PASS'})
    base=clone(s);static={c:dump(d.slice_tables(base.tables(),c)) for c in ('sense','move')}
    result={}
    for branch in ('revision','unchanged','frozen'):
        a=clone(s);p=out/branch;p.mkdir();tab={tuple(k):tuple(v) for k,v in a.tables()['mass']}
        summary={};summary['baseline']=probe(a,e,False,p/'baseline.json')
        for phase in ('inversion','return'):
            d.emit(out/'ledger.jsonl',{'branch':branch,'phase':phase,'status':'START'})
            rev=branch=='revision' and phase=='inversion'
            cov=Counter();lat=[]
            with (p/(phase+'_journal.jsonl')).open('x') as j:
                if branch!='frozen':a.b.set_learning(True)
                for i in range(64):
                    for k,x in enumerate(d.TTRAIN):
                        delay=2 if (i*len(d.TTRAIN)+k)%2==0 else 5
                        z,_,_,_=a.step('temporal',x,delay)
                        y=d.effect(e,'temporal',z);r=(1 if z==d.target(e,'temporal',x) else -1)*(-1 if rev else 1)
                        if branch!='frozen':
                            a.b.consequence(y);a.b.advance(1);a.b.feedback(r)
                            ka=(*d.key('temporal',x),z);v,l=tab.get(ka,(0.,1.));tab[ka]=(.875*v+.125*r,.875*l)
                        else:a.b.advance(1)
                        cov[x,z]+=1;lat.append(a.latencies[-1]);j.write(dump(dict(round=i,obs=x,action=z,effect=y,reward=r if branch!='frozen' else None,delay=delay,tick=a.b.tick,choose_ms=lat[-1]))+'\n')
                    j.flush();os.fsync(j.fileno())
                    assert time.monotonic()-start<90
            sc=probe(a,e,rev,p/(phase+'.json'));dig=a.digest();a.b.advance(64);assert dig==a.digest()
            retained=probe(a,e,rev,p/(phase+'_retained.json'));assert dig==a.digest()
            t=a.tables();static_ok=all(dump(d.slice_tables(t,c))==v for c,v in static.items())
            table_rows=[]
            for x in d.COMB:
                k=d.key('temporal',x);scores={z:(lambda v,l:v/(1-l) if l!=1 else 0.)(*tab.get((*k,z),(0.,1.))) for z in d.TEMP}
                q=d.target(e,'temporal',x)
                if rev:q=next(z for z in d.TEMP if z!=q)
                table_rows.append(dict(obs=x,scores=scores,target=q,strict=scores[q]>max(v for z,v in scores.items() if z!=q)+1e-10))
            save(p/(phase+'_table.json'),table_rows)
            table_hits=[sum(r['strict'] for r in table_rows if tuple(r['obs']) in xs) for xs in (d.TTRAIN,d.THOLD)]
            restore=write_checkpoint(p/(phase+'_checkpoint.json'),a)
            row=dict(probe=sc,retained=retained,coverage_min=min(cov[x,z] for x in d.TTRAIN for z in d.TEMP),coverage=[[x,z,cov[x,z]] for x in d.TTRAIN for z in d.TEMP],static_exact=static_ok,hold_absent=hold_absent(t),table_hits=table_hits,checkpoint_sha256=restore,choose_ms={'median':float(np.median(lat)),'max':max(lat)},events=len(lat),digest=dig)
            if branch=='frozen':row['passed']=sc==WANT and retained==WANT and dig==base.digest()
            else:row['passed']=sc==retained==WANT and row['coverage_min']>=16 and static_ok and row['hold_absent'] and table_hits[1]==0
            summary[phase]=row;save(p/(phase+'_summary.json'),row)
            d.emit(out/'ledger.jsonl',{'branch':branch,'phase':phase,'status':'COMPLETE','passed':row['passed']})
        result[branch]=summary
    save(out/'summary.json',dict(branches=result,passed=all(p['passed'] for b in result.values() for k,p in b.items() if k!='baseline'),seconds=time.monotonic()-start,python=platform.python_version(),numpy=np.__version__,platform=platform.platform(),rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
if __name__=='__main__':main()
