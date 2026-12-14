"""Offline arithmetic audit; no import of runtime or runner."""
import json,hashlib,random,itertools,sys
from pathlib import Path
from collections import Counter

def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def unpack(s):
    d=json.loads(s);assert hashlib.sha256(canonical(d['payload']).encode()).hexdigest()==d['sha256'];return d['payload']
def audit(path,rounds=512):
    z=json.loads(path.read_text());seed=z['seed'];A=seed in (20261214030104,20261214030101,42);H,K=(2,2) if A else (3,3);ids=tuple(f'a{i}' for i in range(K));profiles=tuple(itertools.product((-1,1) if A else (-1,0,1),(-1,1)));rng=random.Random(seed+1000000);goals=[[rng.choice(ids) for _ in range(H)] for c in range(2)];new=rng.choice([a for a in ids if a!=goals[0][0]])
    def goal(c,j,rev):return new if rev and c==0 and j==0 else goals[c][j]
    def key(c,f,j,cal):return (0 if cal else 1,*[2*b-1 for b in reversed((c,f,j) if A else (c,f,j//2,j%2))])
    effects={};mass={};utility={};support=set();coverage=Counter();success=Counter();trace=[];stage='calibrate';count=0;episodes=0;checks={};current=None;idx=0;flag=1;N=len(profiles)
    def update_effect(k,y):
        p=tuple(float(i==y) for i in range(N));old=effects.get(k);effects[k]=p if old is None else tuple(.875*a+.125*b for a,b in zip(old,p))
    def update_mass(k,r,alpha):
        s,l=mass.get(k,(0.,1.));mass[k]=((1-alpha)*s+alpha*r,(1-alpha)*l)
    def check(stage):
        p=unpack(z['checkpoints'][stage]);assert p['trace']==[] and p['credit']==z['mode'] and p['limit']==H;b=unpack(p['base']);t=b['tables'];assert b['receipt'] is None
        for name,d in [('effects',effects),('mass',mass),('utility',utility)]:assert {tuple(k):tuple(v) for k,v in t[name]}==d,(stage,name)
        assert {tuple(k) for k in t['support']}==support
        base=unpack(b['base']);assert base['pending'] is None and base['ready'] is None
        # Scores for these observed reachable states: direct return if present;
        # with no direct return, choose has no utility rows, hence zero.
        for probe in [p for p in z['probes'] if p['stage']==stage]:
            cal=probe['kind']=='calibrate';c,f,j=probe['c'],probe['f'],probe['j'];k=key(c,f,j,cal);scores={}
            for a in ids:
                ka=(*k,a)
                if ka in mass:s,l=mass[ka];scores[a]=s/(1-l)
                else:
                    assert not cal;scores[a]=0.
            assert scores==probe['scores'];a=max(ids,key=lambda a:scores[a]);assert a==probe['a'];strict=all(scores[a]>v for q,v in scores.items() if q!=a);assert strict==probe['strict'];assert probe['correct']==(a==(ids[c] if cal else goal(c,j,stage in ('reverse','retain'))))
            if not cal:assert probe['next']==int(f and a==goal(c,j,stage in ('reverse','retain')))
        checks[stage]=True
    for ev in z['events']:
        if ev[0]=='settle':
            _,ph,c,r,tick=ev;assert current==(ph,c) and idx==H and r==2*flag-1 and len(trace)==H
            for k in trace if z['mode']=='MC' else trace[-1:]:update_mass(k,r,1/32)
            trace=[];current=None;idx=0;success[ph,c]+=flag;episodes+=1;continue
        ph,c,j,f,a,eff,r,tick=ev;assert a in ids and c in (0,1)
        if ph!=stage:
            assert not trace;check(stage);stage=ph
        cal=ph=='calibrate';k=key(c,f,j,cal);ka=(*k,a)
        if cal:
            assert j==0 and f==1 and tuple(eff)==profiles[ids.index(a)] and r==(1 if a==ids[c] else -1);y=profiles.index(tuple(eff));update_effect(ka,y);update_mass(ka,r,.125);u=list(utility.get(k,(0.,)*N));u[y]=.875*u[y]+.125*r;utility[k]=tuple(u);support.add((*k,y))
        else:
            if j==0:assert current is None and f==1;current=(ph,c);flag=1
            assert current==(ph,c) and j==idx and f==flag and r is None;flag=int(f and a==goal(c,j,ph=='reverse'));term=j==H-1;expected=((2*flag-1) if A or term or not flag else 0,2*int(term)-1);assert tuple(eff)==expected;update_effect(ka,profiles.index(expected));trace.append(ka);idx+=1;coverage[ph,c,j,a]+=1
        count+=1
    assert not trace;check(stage);check('retain');check('final');assert count==256+3*rounds*H==z['decisions'] and episodes==3*rounds;assert coverage==Counter({tuple(k):v for k,v in z['coverage']}) and success==Counter({tuple(k):v for k,v in z['success']});assert min(coverage[p,c,0,a] for p,c in (('acquire',0),('acquire',1),('reverse',0)) for a in ids)==z['mincov']
    seq=[p for p in z['probes'] if p['kind']=='choose'];calok=all(p['strict'] and p['correct'] for p in z['probes'] if p['kind']=='calibrate');strict=sum(p['strict'] and p['correct'] for p in seq);lasttie=all(len(set(p['scores'].values()))==1 for p in seq if p['j']==0)
    assert len(seq)==6*H and strict==z['strict'] and len(seq)==z['seq_probes'] and lasttie==z['lasttie'] and calok==z['calok']
    passed=calok and z['mincov']>=4 and ((strict==len(seq) and all(success[p,c]>0 for p,c in (('acquire',0),('acquire',1),('reverse',0)))) if z['mode']=='MC' else lasttie)
    assert passed==z['passed'];counts=Counter(ev[0] for ev in z['events']);assert counts['calibrate']==256 and counts['acquire']==2*rounds*H and counts['reverse']==rounds*H and counts['settle']==3*rounds
    arm=path.parent/path.stem;assert [json.loads(line) for line in (arm/'events.jsonl').read_text().splitlines()]==z['events']
    expected_events={'calibrate':256,'acquire':256+2*rounds*(H+1),'reverse':256+3*rounds*(H+1),'retain':len(z['events']),'final':len(z['events'])}
    for st,num in expected_events.items():
        cp=json.loads((arm/(st+'.json')).read_text());assert cp==dict(events=num,snapshot=z['checkpoints'][st],probes=[p for p in z['probes'] if p['stage']==st])
    assert len(z['checkpoints']['final'].encode())==z['snapshot_bytes']
    return dict(seed=seed,mode=z['mode'],decisions=count,episodes=episodes,strict=z['strict'],probes=z['seq_probes'],coverage=z['mincov'],passed=z['passed'],checkpoints=checks,success=z['success'],snapshot_bytes=z['snapshot_bytes'])
if __name__=='__main__':
    p=Path(sys.argv[1]);synthetic=len(sys.argv)>2 and sys.argv[2]=='synthetic';files=sorted(p.glob('42_*.json' if synthetic else '2026*.json'));r=[audit(f,8 if synthetic else 512) for f in files]
    ids=[(42,'MC')] if synthetic else [(s,m) for s in (20261214030104,20261214030101,20261214030102,20261214030103) for m in ('MC','LAST')]
    by={(x['seed'],x['mode']):x for x in r};assert set(by)==set(ids) and len(r)==len(ids)
    expected=[]
    for seed,mode in ids:expected.extend([dict(state='START',seed=seed,mode=mode),dict(state='COMPLETE',seed=seed,mode=mode,passed=by[seed,mode]['passed'])])
    assert [json.loads(line) for line in (p/'ledger.jsonl').read_text().splitlines()]==expected
    assert sum(x['decisions'] for x in r)==(304 if synthetic else 32768)
    print(json.dumps(dict(audit='PASS',decisions=sum(x['decisions'] for x in r),cases=r),indent=2))
