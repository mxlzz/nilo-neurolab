"""NC-F2 prospective bank, neutral fixture, individual arm and offline replay audit."""
import collections,gzip,itertools,json,random,sys,time
from pathlib import Path
from neurocore.multioutcome import JointCore,DynamicConfig,MODES,profile,category,dump,digest
from experiments.ncb1 import reg,tokens,query,reject
BASE=20261213160000
CFG=DynamicConfig(('f0','f1'),('c0','c1','c2','c3'),8,64)
PROBES=(1,3,5,7,8,9)
OUT=Path('f2_results')
def new(mode,seed=0):return JointCore(CFG,seed,mode)
def write(p,x):p.write_text(dump(x))
def read(p):return json.loads(p.read_text())
def bank(i):
    r=random.Random(BASE+i+1000);ids=[f'a{k:02d}' for k in range(8)];r.shuffle(ids);ys=[list(range(4)),list(range(4))]
    for y in ys:r.shuffle(y)
    y=ys[0]+ys[1];cues=list(CFG.cues);r.shuffle(cues);rules=list(itertools.product(range(2),(-1,1)));rev=rules[i//2];r.shuffle(rules);revised=rules.index(rev)
    def events(spec):
        tape=[(c,tuple(a),j%2,tuple(r.randrange(2) for _ in range(8))) for c,a,n in spec for j in range(n)];r.shuffle(tape);return tape
    def train(cs,group,n):return events([(c,group,n) for c in cs])
    def probe(groups):return events([(c,a,4) for c in range(4) for group in groups for a in itertools.combinations(group,2)])
    old=tuple(range(4));fresh=tuple(range(4,8));both=old+fresh
    tape=[train(range(4),old,256),probe([old]),train(range(4),both,512),probe([old,fresh]),train([revised],old,256),probe([old,fresh]),train([revised],old,256),probe([old,fresh]),probe([old]),probe([old,fresh])]
    return dict(ids=ids,y=y,cues=cues,rules=rules,revised=revised,tape=tape)
def reward(b,phase,c,j):
    d,s=b['rules'][c];return s*profile(b['y'][j])[d]*(-1 if phase in (4,5) and c==b['revised'] else 1)
def cueindex(b,c):return CFG.cues.index(b['cues'][c])
def event(m,b,phase,e,rng):
    c,roles,order,dist=e;ids=tuple(sorted(b['ids'][j] for j in roles));cue=b['cues'][c];probe=phase in PROBES
    tokens(m,1,order,8);assert m.memory_values()[1]==1;scores=m.scores(cue,ids);rank=max(ids,key=scores.get)
    a=query(m,cue,ids);u,q=rng.random(),rng.random();assert m.pending[2][9]==1 and a==(ids[int(q*len(ids))] if u<.5 else rank) and m.pending[4]==(u<.5)
    y=r=None
    if not probe:
        for k,v in enumerate(dist):m.observe(('token',CFG.families[(order+k)%2],v),m.tick+1)
        assert m.pending[2][9]==1;j=b['ids'].index(a);y=b['y'][j];r=None if phase==2 else reward(b,phase,c,j);m.consequence(profile(y))
        if r is not None:m.feedback(r)
        else:m.finish_without_feedback()
    else:m.finish_without_feedback()
    return [a,rank,[scores[k] for k in ids],y,r]
def fixture():
    results=[]
    assert all(category(profile(y))==y for y in range(4))
    for mode in MODES:
        m=new(mode);checks=1
        for i in range(64):reg(m,f'a{i:02d}')
        for h,order,y in itertools.product((-1,1),(0,1),range(4)):
            tokens(m,h,order,8);a=query(m,'c0');tokens(m,-h,order,8);assert m.pending[2][9]==h and m.memory_values()[1]==-h;checks+=1
            old=m.joint.copy();uc=[v[:] for v in m.uc];ug=m.ug[:];mass=m.mass.copy();k=(0,h,a);z=tuple(float(i==y) for i in range(4));m.consequence(profile(y));assert m.joint[k]==(z if k not in old else tuple(.875*v+.125*w for v,w in zip(old[k],z))) and m.uc==uc and m.ug==ug and m.mass==mass;checks+=1
            reject(m,lambda:m.consequence(profile(y)));m.finish_without_feedback();assert m.uc==uc and m.ug==ug and m.mass==mass;checks+=2
        for k in (0,1,4,8,26,64):
            ids=m.active()[:k];tokens(m,1,0,8);m.observe(('cue','c1'),m.tick+1);reject(m,lambda:m.decide(('unknown',)));reject(m,lambda:m.register('x','x'));checks+=2
            q=new(mode,1);q.restore(m.snapshot());assert q.snapshot()==m.snapshot();checks+=1
            rng=m.rng.getstate();a=m.decide(ids[::-1]);assert q.decide(ids)==a and q.snapshot()==m.snapshot();checks+=1
            if k<2:assert m.rng.getstate()==rng;checks+=1
            if not k:continue
            reject(m,lambda:m.observe(('cue','c0'),m.tick+1));reject(m,lambda:m.set_active(a,False,'s'+a));reject(m,lambda:m.consequence((0,1)));checks+=3
            z=new(mode,1);z.restore(m.snapshot());assert z.snapshot()==m.snapshot();checks+=1
            before=m.parameter_digest();m.feedback(None);assert m.pending is not None and m.parameter_digest()==before;checks+=1
            for v in (m,q,z):v.consequence(profile(3))
            t=new(mode,1);t.restore(m.snapshot());assert t.snapshot()==m.snapshot();checks+=1
            key=(1,1,a);old=m.mass.get(key,(0.,1.));uc=[v[:] for v in m.uc];ug=m.ug[:];p=m.joint.copy()
            for v in (m,q,z,t):v.feedback(1)
            uc[1][3]=.875*uc[1][3]+.125;ug[3]=.875*ug[3]+.125
            assert m.snapshot()==q.snapshot()==z.snapshot()==t.snapshot() and m.mass[key]==(.875*old[0]+.125,.875*old[1]) and m.uc==uc and m.ug==ug and m.joint==p;checks+=1
            reject(m,lambda:m.feedback(0));checks+=1
            tokens(m,1,0,8);query(m,'c1',(a,));old=m.mass[key];uc=[v[:] for v in m.uc];ug=m.ug[:];p=m.joint.copy();m.feedback(0);assert m.mass[key]==(.875*old[0],.875*old[1]) and m.uc==uc and m.ug==ug and m.joint==p;checks+=1
        a=m.active()[0];before=m.parameter_digest();rng=m.rng.getstate();m.set_active(a,False,'s'+a);assert a not in m.active();m.set_active(a,True,'s'+a);assert m.parameter_digest()==before and m.rng.getstate()==rng;checks+=2
        snap=m.snapshot();reject(m,lambda:m.restore(snap[:-1]));bad=json.loads(snap);bad['payload']['receipt']=0;bad['sha256']=digest(dump(bad['payload']));reject(m,lambda:m.restore(dump(bad)));q=new(mode,1);q.restore(snap);tokens(q,-1,1,8);assert m.snapshot()==snap;checks+=3
        q=new(mode);reg(q,'a');tokens(q,1,0,8);query(q,'c0');q.consequence((-1,-1));q.feedback(1);before=q.parameter_digest();rng=q.rng.getstate();tick=q.tick;reg(q,'b');assert q.tick==tick and q.rng.getstate()==rng and q.scores('c0')['b']==0;checks+=1
        tokens(q,1,0,8);query(q,'c0',('b',));q.consequence((-1,-1));q.finish_without_feedback();expected=q.uc[0][0] if mode=='J' else q.ug[0] if mode=='G' else 0.;assert q.scores('c0')['b']==expected;checks+=1
        p=q.parameter_digest();tokens(q,1,0,8);query(q,'c0');q.finish_without_feedback();assert q.parameter_digest()==p and q.tick>tick;checks+=1
        assert not m.predictor and not m.models and not q.predictor and not q.models;checks+=1
        for badx in ((1,),[1,1],(True,1),(1,2),None):
            tokens(q,1,0,8);query(q,'c0');reject(q,lambda:q.consequence(badx));q.finish_without_feedback();checks+=1
        tokens(q,1,0,8);query(q,'c1',('a',));q.consequence((-1,-1));u=[v[:] for v in q.uc];g=q.ug[:];q.feedback(-1);assert q.uc[0]==u[0] and q.uc[1][0]==.875*u[1][0]-.125 and q.ug[0]==.875*g[0]-.125;checks+=1
        tokens(q,1,0,8);query(q,'c1',('a',));q.consequence((-1,-1));u=[v[:] for v in q.uc];g=q.ug[:];q.feedback(0);assert q.uc[1][0]==.875*u[1][0] and q.ug[0]==.875*g[0];checks+=1
        q.set_learning(False);tokens(q,1,0,8);p=q.parameter_digest();r=q.rng.getstate();query(q,'c0');assert q.idle() and q.parameter_digest()==p and q.rng.getstate()==r;checks+=1
        q.set_learning(True);snap2=q.snapshot();bad=json.loads(snap2);bad['payload']['tables']['uc'][0][0]=2;bad['sha256']=digest(dump(bad['payload']));reject(q,lambda:q.restore(dump(bad)));checks+=1
        n=new(mode,1);reg(n,'a');assert n.scores('c0')['a']==0 and q.snapshot()==snap2;checks+=1
        results.append(dict(mode=mode,checks=checks,snapshot_bytes=len(snap.encode())))
    return results
def benchmark():
    out={}
    b=dict(ids=[f'a{k}' for k in range(8)],cues=list(CFG.cues),rules=list(itertools.product(range(2),(-1,1))),y=list(range(4))*2,revised=0)
    for mode in MODES:
        m=new(mode,42);rng=random.Random(42)
        for a in b['ids']:reg(m,a)
        vals=[]
        for k in range(3):
            t=time.monotonic()
            for j in range(256):dump(event(m,b,0,(j%4,tuple(range(8)),j%2,tuple([j%2]*8)),rng))
            vals.append((time.monotonic()-t)/256)
        out[mode]=vals
    return out
def tables(m):return json.loads(dump(m.tables()))
def run(i,mode,checkpoint):
    b=bank(i);m=new(mode,BASE+i);rng=random.Random(BASE+i);records=[];cps=[]
    for a in b['ids'][:4]:reg(m,a)
    for phase,events in enumerate(b['tape']):
        if phase in (2,8,9):
            old=tables(m);r=m.rng.getstate();tick=m.tick
            for a in b['ids'][4:]:reg(m,a) if phase==2 else m.set_active(a,phase==9,'s'+a)
            assert tables(m)==old and m.rng.getstate()==r and m.tick==tick
        before=m.parameter_digest();probe=phase in PROBES
        if probe:m.advance(64)
        seq=[event(m,b,phase,e,rng) for e in events]
        if probe:assert m.parameter_digest()==before
        cp=dict(phase=phase,tick=m.tick,parameter=m.parameter_digest(),snapshot=digest(m.snapshot()),tables=tables(m));records.append(seq);cps.append(cp);checkpoint(phase,seq,cp)
    res=dict(i=i,mode=mode,tape_hash=digest(dump(b)),records=records,checkpoints=cps);res['metrics']=audit(i,mode,res);return res
def audit(i,mode,res):
    b=bank(i);assert res['tape_hash']==digest(dump(b));rng=random.Random(BASE+i);p={};uc=[[0.]*4 for _ in range(4)];ug=[0.]*4;mass={};cov=collections.Counter();stats={};tick=0;prior=None
    for phase,events in enumerate(b['tape']):
        probe=phase in PROBES;tick+=64 if probe else 0;assert len(events)==len(res['records'][phase]);rows={};hits=collections.Counter();strict=collections.Counter();ties=collections.Counter();gaps={}
        for (c,roles,order,dist),(a,rank,vals,y,r) in zip(events,res['records'][phase]):
            ids=tuple(sorted(b['ids'][j] for j in roles));cc=cueindex(b,c);expected=[]
            for a0 in ids:
                k=(cc,1,a0);s,l=mass.get(k,(0.,1.));z=p.get(k);expected.append(s/(1-l) if l!=1 else 0. if z is None or mode=='D' else sum(x*w for x,w in zip(z,uc[cc] if mode=='J' else ug)))
            assert vals==expected and rank==max(ids,key=lambda k:vals[ids.index(k)]);u,q=rng.random(),rng.random();assert a==(ids[int(q*len(ids))] if u<.5 else rank);tick+=11
            if probe:
                assert y is None and r is None;group='old' if roles[0]<4 else 'new';key=(c,tuple(roles));row=(rank,tuple(vals));assert key not in rows or rows[key]==row;rows[key]=row
                targets=[reward(b,phase,c,j) for j in roles]
                if targets[0]==targets[1]:ties[group]+=1;continue
                target=b['ids'][roles[targets.index(max(targets))]];strict[group]+=1;hits[group]+=int(a==target);gaps[key]=(group,rank==target,vals[ids.index(target)]-vals[ids.index(next(k for k in ids if k!=target))])
            else:
                tick+=8;j=b['ids'].index(a);assert y==b['y'][j] and r==(None if phase==2 else reward(b,phase,c,j));cov[phase,c,j]+=1;k=(cc,1,a);z=tuple(float(x==y) for x in range(4));old=p.get(k);p[k]=z if old is None else tuple(.875*v+.125*w for v,w in zip(old,z))
                if r is not None:
                    s,l=mass.get(k,(0.,1.));mass[k]=(.875*s+.125*r,.875*l);uc[cc][y]=.875*uc[cc][y]+.125*r;ug[y]=.875*ug[y]+.125*r
        cp=res['checkpoints'][phase];assert cp['tick']==tick;tab=dict(joint=[[list(k),list(v)] for k,v in sorted(p.items())],uc=uc,ug=ug,mass=[[list(k),list(v)] for k,v in sorted(mass.items())]);assert cp['tables']==tab
        if probe:
            assert prior is not None and cp['parameter']==prior['parameter'];groups={}
            for group in strict:
                g=[v for v in gaps.values() if v[0]==group];assert len(g)==16 and strict[group]==64 and ties[group]==32;groups[group]=dict(correct=sum(v[1] for v in g),min_gap=min(v[2] for v in g),hits=hits[group],strict=64,ties=32)
            stats[str(phase)]=groups
        prior=cp
    req={(phase,c,j) for phase in (0,2,4,6) for c,roles,_,_ in b['tape'][phase] for j in roles};assert len(req)==56
    def group_ok(g):return g['correct']==16 and g['min_gap']>=.5
    cp=res['checkpoints'];rev=cueindex(b,b['revised']);newids=set(b['ids'][4:]);newrows=lambda t:[row for row in t['joint'] if row[0][2] in newids]
    checks={'coverage':min(cov.get(k,0) for k in req)>=16,'rank_margin':all(group_ok(g) for x in stats.values() for g in x.values()),'other_utilities_preserved':all(cp[2]['tables']['uc'][c]==cp[4]['tables']['uc'][c]==cp[6]['tables']['uc'][c] for c in range(4) if c!=rev),'new_predictions_preserved':newrows(cp[2]['tables'])==newrows(cp[4]['tables'])==newrows(cp[6]['tables'])==newrows(cp[9]['tables']),'no_new_reward':all(k[2] not in newids for k in mass)}
    return dict(checks=checks,passed=all(checks.values()),probes=stats,min_support=min(cov.get(k,0) for k in req),coverage=[[list(k),v] for k,v in sorted(cov.items())])
def main(arg):
    t=time.monotonic()
    if arg=='fixture':
        OUT.mkdir(exist_ok=False);f=fixture();bench=benchmark();s=time.monotonic()-t;forecast=sum(max(v) for v in bench.values())*4544*8*1.25+s+25+6;write(OUT/'preflight.json',dict(fixture=f,bench=bench,inner=s,forecast=forecast,pass_cost=forecast<=240));print(sum(x['checks'] for x in f),s,forecast);return
    assert read(OUT/'preflight.json')['pass_cost'];i,mode=arg.split(':');i=int(i);assert 0<=i<8 and mode in MODES
    name=f'case{i}_{mode}';path=OUT/(name+'.json.gz');part=OUT/(name+'.partial.jsonl');assert not path.exists() and not part.exists()
    with part.open('x') as f:
        def checkpoint(phase,seq,cp):f.write(dump(dict(phase=phase,records=seq,checkpoint=cp))+'\n');f.flush()
        res=run(i,mode,checkpoint)
    assert audit(i,mode,res)==res['metrics'];raw=dump(res);path.write_bytes(gzip.compress(raw.encode(),mtime=0));assert gzip.decompress(path.read_bytes()).decode()==raw
    write(OUT/(name+'.summary.json'),dict(i=i,mode=mode,metrics=res['metrics'],sha256=digest(raw),bytes=len(raw),wall=time.monotonic()-t));part.unlink();print(i,mode,res['metrics']['passed'],time.monotonic()-t,flush=True)
if __name__=='__main__':main(sys.argv[1])
