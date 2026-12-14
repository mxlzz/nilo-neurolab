"""Independent arithmetic check of U1 records; no NeuroCore imports."""
import json,sys,random,hashlib
from pathlib import Path
from collections import Counter
OLD=tuple('a'+str(i) for i in range(4));NEW=tuple('b'+str(i) for i in range(4))
SEEDS=range(20261214010100,20261214010104)

def audit(r):
    seed=r['seed'];perm=list(range(4));random.Random(seed+1000000).shuffle(perm);assert r['perm']==perm
    effect=dict(zip(OLD,perm))|dict(zip(NEW,perm));targets=[perm[0],perm[1]]
    p={};u={};mass={};coverage=Counter();pos=0;probes=r['probes'];j=0;last_tick=0
    def score(c,a):
        k=(0,-1,2*c-1);ka=(*k,a)
        if ka in mass:
            s,l=mass[ka];return s/(1-l)
        return sum(x*y for x,y in zip(p.get(ka,(0.,)*4),u.get(k,(0.,)*4)))
    def probe(phase,ids,contexts=(0,1)):
        nonlocal j,last_tick
        for c in contexts:
            q=probes[j];j+=1
            assert q['phase']==phase and q['context']==c and tuple(q['ids'])==ids
            assert q['tick']>=last_tick+3;last_tick=q['tick'];assert set(q['scores'])==set(ids)
            if r['arm']=='UnifiedCore':
                assert q['scores']=={a:score(c,a) for a in ids}
            a=max(ids,key=lambda a:q['scores'][a]);assert a==q['selected']
            assert q['correct']==(effect[a]==targets[c]);assert q['strict']==all(q['scores'][a]>q['scores'][b] for b in ids if b!=a)
    for phase,ids,contexts in [('acquire',OLD,(0,1)),('expand',NEW,(0,1)),('reverse',OLD,(0,))]:
        if phase=='reverse':targets[0]=perm[2]
        for _ in range(256):
            for c in contexts:
                ph,cc,a,y,reward,tick=r['events'][pos];pos+=1
                assert (ph,cc)==(phase,c) and a in ids and y==effect[a]
                assert reward==(None if phase=='expand' else (1 if y==targets[c] else -1))
                assert tick>=last_tick+11;last_tick=tick;coverage[phase,c,a]+=1
                if r['arm']=='UnifiedCore':
                    k=(0,-1,2*c-1);ka=(*k,a);one=tuple(float(z==y) for z in range(4))
                    p[ka]=one if ka not in p else tuple(.875*x+.125*z for x,z in zip(p[ka],one))
                    if reward is not None:
                        s,l=mass.get(ka,(0.,1.));mass[ka]=(.875*s+.125*reward,.875*l)
                        arr=list(u.get(k,(0.,)*4));arr[y]=.875*arr[y]+.125*reward;u[k]=tuple(arr)
        if phase=='acquire':probe('acquire',OLD)
        else:
            probe(phase+'_old',OLD);probe(phase+'_new',NEW)
    probe('retain_old',OLD);probe('retain_new',NEW);probe('return_new',NEW,(0,))
    assert pos==1280==len(r['events']) and j==len(probes)==15
    expected=[coverage[phase,c,a] for phase,ids,cs in [('acquire',OLD,(0,1)),('expand',NEW,(0,1)),('reverse',OLD,(0,))] for c in cs for a in ids]
    assert r['coverage']==[[list(k),v] for k,v in sorted(coverage.items())] and r['min_coverage']==min(expected)
    n=sum(x['correct'] and x['strict'] for x in probes);assert n==r['strict_correct'] and r['probe_count']==j and r['passed']==(n==j and min(expected)>=8)
    assert r['null_hits']<=1 and r['retire_alternative']!=NEW[perm.index(targets[0])]
    for s in r['checkpoints'].values():
        a=json.loads(s);assert hashlib.sha256(json.dumps(a['payload'],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()==a['sha256']
    if r['arm']=='UnifiedCore':
        def rows(d):return [[list(k),list(v)] for k,v in sorted(d.items())]
        assert r['tables']==dict(effects=rows(p),utility=rows(u),mass=rows(mass))
        assert all(k[-1] in OLD for k in mass)
    return dict(seed=seed,arm=r['arm'],correct=n,probes=j,coverage=min(expected),passed=r['passed'],snapshot_bytes=r['snapshot_bytes'],null_hits=r['null_hits'])

if __name__=='__main__':
    path=Path(sys.argv[1]);assert all(json.loads((path/'fixture.json').read_text()).values())
    results=[]
    for s in SEEDS:
        for arm in ('UnifiedCore','JointCore'):
            results.append(audit(json.loads((path/f'{s}_{arm}.json').read_text())))
    print(json.dumps(dict(audit='PASS',training_events=10240,results=results),indent=2))
