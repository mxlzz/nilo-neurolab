"""Contract NC-U4-C runner; all results local, no dependencies beyond existing stack."""
import itertools, json, random, time, sys, os, resource, platform
from pathlib import Path
import numpy as np
from neurocore.temporal_port import TemporalBrain, TemporalConfig, TemporalSchema
from neurocore.sensor_frame import Field, Frame
from neurocore.optimized_predictor import OptimizedUnifiedBrain
from neurocore.dynamic_actions import dump,digest

B=Field('s','bool',(False,True)); N=Field('n','bool',(False,True))
F=Frame((B,N),2)
C=TemporalConfig((('static',TemporalSchema(F)),('temporal',TemporalSchema(F,True))),((-1,1),),5,4,4)
IDS={'static':('a0','a1'),'temporal':('b0','b1')}
SEEDS=range(202612200100,202612200104)
ST=[(0,0),(1,0)]
ALL=list(itertools.product(range(2),repeat=4))
TR=[x for x in ALL if not(x[1] and x[3])]
HO=[x for x in ALL if x[1] and x[3]]
def raw(a,b):return dict(s=bool(a),n=bool(b))
def bits(c,x):return (x[0],x[1],0,0,0) if c=='static' else (1,*x)
def key(c,x):return (int(c=='temporal'),*(2*b-1 for b in reversed(bits(c,x))))
def rng_world(seed):
    rng=random.Random(seed+1000000);o={};e={}
    for c in IDS:
        a=list(IDS[c]);rng.shuffle(a);o[c]=a
        p=[-1,1];rng.shuffle(p);e[c]=dict(zip(IDS[c],p))
    return o,e
def jwrite(p,obj):
    with p.open('a') as f:f.write(dump(obj)+'\n');f.flush();os.fsync(f.fileno())
def assert_reject(b,fn):
    s=b.snapshot()
    try:fn()
    except ValueError:pass
    else:raise AssertionError('accepted invalid input')
    assert s==b.snapshot()
def config_guard():
    checks=[]
    def ok(name,cond):assert cond,name;checks.append(name)
    b=TemporalBrain(C,12)
    for c in IDS:
        for a in IDS[c]:b.register(a,a)
    clone=lambda:TemporalBrain(C,0)
    ok('empty history',b.inspect()['history_present']=={'temporal':False})
    t=clone();t.restore(b.snapshot());ok('empty restore',t.snapshot()==b.snapshot())
    b.observe_frame('temporal',raw(0,1));b.advance(17)
    ok('memory persists',b._bits('temporal',raw(1,0))[1]==(1,0,1,1,0))
    b.observe_frame('static',raw(1,1));ok('cue isolation',b._bits('temporal',raw(1,0))[1]==(1,0,1,1,0))
    t.restore(b.snapshot());ok('history restore',t.snapshot()==b.snapshot())
    for name,fn in [('bad observe',lambda:b.observe_frame('temporal',{'s':0,'n':False})),('bad cue',lambda:b.choose('other',raw(0,0))),('bad mask',lambda:b.choose('temporal',raw(0,0),('missing',))),('bad frame',lambda:b.choose('temporal',{'s':False}))]:
        assert_reject(b,fn);checks.append(name)
    a=b.choose('temporal',raw(1,0),IDS['temporal']);ok('chosen',a in IDS['temporal'])
    assert_reject(b,lambda:b.observe_frame('temporal',raw(0,0)));checks.append('pending rejects observe')
    t.restore(b.snapshot());ok('pending restore',t.snapshot()==b.snapshot())
    for m in (b,t):m.consequence((1,));m.defer();m.observe_frame('temporal',raw(1,1));m.advance(2)
    ok('pending continuation',t.snapshot()==b.snapshot())
    u=clone();u.restore(t.snapshot());ok('trace restore',u.snapshot()==b.snapshot())
    for m in (b,t,u):m.settle(1)
    ok('trace continuation',b.snapshot()==t.snapshot()==u.snapshot())
    s=b.snapshot()
    for name,mut in [('invalid previous',lambda p:p['previous'].update(temporal=[2,0])),('extra cue',lambda p:p['previous'].update(static=[0,0])),('wrong schema',lambda p:p['config'].update(depth=6)),('wrong version',lambda p:p.update(version='wrong'))]:
        p=json.loads(s)['payload'];mut(p);bad=dump(dict(payload=p,sha256=digest(dump(p))))
        assert_reject(b,lambda:b.restore(bad));checks.append(name)
    assert_reject(b,lambda:b.restore(s[:-1]));checks.append('corrupt snapshot')
    b.set_learning(False);ok('empty mask',b.choose('temporal',raw(0,0),()) is None)
    ok('empty updates memory',b._previous['temporal']==(0,0))
    b.set_active('b0',False,'b0');assert_reject(b,lambda:b.choose('temporal',raw(1,1),('b0',)));checks.append('retired')
    b.set_active('b0',True,'b0');ok('isolated clones',t._previous!=b._previous)
    # Optional raw field: absent vs present false, independently from absent prior frame.
    of=Frame((Field('opt','bool',(False,True),True),),2)
    oc=TemporalConfig((('x',TemporalSchema(of,True)),),((-1,1),),5,2)
    ob=TemporalBrain(oc,4);ob.observe_frame('x',{'opt':None})
    ok('optional previous absent value',ob._bits('x',{'opt':False})[1]==(1,0,0,1,0))
    ot=TemporalBrain(oc,0);ot.restore(ob.snapshot());ok('optional restore',ot.snapshot()==ob.snapshot())
    # Static path exact raw U4-B parity, separate fresh instances.
    p=TemporalBrain(C,100);q=OptimizedUnifiedBrain(C.inner(),100)
    for m in (p,q):
        for a in IDS['static']:m.register(a,a)
    for x in ST:
        a=p.choose('static',raw(*x),IDS['static']);z=q.choose('static',{'b'+str(i):bool(v) for i,v in enumerate(bits('static',x))},IDS['static'])
        ok('static decision parity',a==z)
        for m in (p,q):m.consequence((1,));m.feedback(1)
        ok('static snapshot parity',p._brain.snapshot()==q.snapshot())
    return checks

def opportunity():
    assert len({bits('temporal',x) for x in ALL})==16
    assert len(TR)==12 and len(HO)==4
    X=np.asarray([[1,*key('temporal',x)[1:]] for x in TR],float)
    Y=np.asarray([2*x[0]-1 for x in TR],float)
    beta=np.linalg.solve(X.T@X+.01*np.eye(X.shape[1]),X.T@Y)
    margins=[(2*x[0]-1)*2*float(np.asarray([1,*key('temporal',x)[1:]])@beta) for x in HO]
    assert min(margins)>.5
    return {'train':len(TR),'holdout':len(HO),'reactive_ceiling':.5,'ideal_margins':margins,'guards':config_guard()}

def tables(m):
    return m._brain._core.tables()
def run(seed,mode,out):
    b=TemporalBrain(C,seed);m=b._brain._core;m.mode=mode
    o,e=rng_world(seed)
    events=[];sondes={};cover={};snapshots={}
    for a in IDS['static']:b.register(a,a)
    def feed(c,x,idx,training):
        if c=='temporal':
            b.observe_frame(c,raw(*x[:2]));b.advance(2 if idx%2==0 else 5);v=raw(*x[2:])
        else:v=raw(*x)
        assert b._bits(c,v)[1]==bits(c,x)
        k=key(c,x)
        if training:
            a=b.choose(c,v,IDS[c]);assert tuple(m.context(*[m.pending[0],m.pending[2]]))==k
            b.advance(1);y=e[c][a];r=1 if a==o[c][x[0]] else -1
            b.consequence((y,));b.feedback(r)
            events.append([c,list(x),a,y,r,b.tick])
            cover[(c,x,a)]=cover.get((c,x,a),0)+1
        else:
            with m._scope():
                scores={a:m.value(k,a) for a in IDS[c]}
                pp={a:m._p(k,a) for a in IDS[c]};u=m._u(k)
            a=b.choose(c,v,IDS[c]);assert a==max(IDS[c],key=lambda z:scores[z])
            target=o[c][x[0]];other=next(z for z in IDS[c] if z!=target)
            return {'c':c,'x':x,'a':a,'target':target,'scores':scores,'p':pp,'u':u,'strict':scores[target]>scores[other]+1e-10,'tick':b.tick}
    def probe(label,groups):
        b.set_learning(False);d=b.parameter_digest()
        outrows=[]
        for c,xx in groups:
            for i,x in enumerate(xx):outrows.append(feed(c,x,i,False))
        assert d==b.parameter_digest()
        sondes[label]=outrows
        return d
    for i in range(64):
        for x in ST:feed('static',x,i,True)
    d1=probe('static',[('static',ST)])
    static_tables={f:[row for row in v if (row[0] if f!='support' else row)[0]==0] for f,v in tables(b).items()}
    b.set_learning(True)
    for a in IDS['temporal']:b.register(a,a)
    for i in range(64):
        for j,x in enumerate(TR):feed('temporal',x,i*len(TR)+j,True)
    d2=probe('joint',[('static',ST),('temporal',ALL)])
    assert static_tables=={f:[row for row in v if (row[0] if f!='support' else row)[0]==0] for f,v in tables(b).items()}
    b.advance(64);d3=probe('retain',[('static',ST),('temporal',ALL)]);assert d2==d3
    for x in HO:
        k=key('temporal',x);assert k not in m.utility and all((*k,a) not in m.mass and (*k,a) not in m.effects for a in IDS['temporal'])
    minimum=min(cover.get((c,x,a),0) for c,xs in [('static',ST),('temporal',TR)] for x in xs for a in IDS[c])
    restore=None
    if mode=='U':
        s=b.snapshot();t=TemporalBrain(C,0);t.restore(s);assert t.snapshot()==s
        for z in (b,t):
            z.observe_frame('temporal',raw(1,1));z.advance(3);z.choose('temporal',raw(0,1),IDS['temporal'])
        assert t.snapshot()==b.snapshot();restore=True
    result=dict(seed=seed,mode=mode,events=events,sondes=sondes,coverage_min=minimum,tables=tables(b),digests=[d1,d2,d3],restore=restore,bytes=len(b.snapshot().encode()),time_tick=b.tick,mapping={'targets':o,'effects':e})
    jwrite(out,result)
    return dict(seed=seed,mode=mode,coverage_min=minimum,restore=restore,events=len(events),bytes=result['bytes'],strict={label:[sum(x['strict'] for x in v if x['c']=='static'),sum(x['strict'] for x in v if x['c']=='temporal' and tuple(x['x']) in TR),sum(x['strict'] for x in v if x['c']=='temporal' and tuple(x['x']) in HO)] for label,v in sondes.items()})

if __name__=='__main__':
    root=Path(sys.argv[1]);root.mkdir(exist_ok=False);start=time.monotonic()
    p=root/'events.jsonl'
    pre=opportunity();(root/'preflight.json').write_text(dump(pre)+'\n')
    out=[]
    for seed in SEEDS:
        for mode in ('U','T'):
            jwrite(root/'ledger.jsonl',dict(seed=seed,mode=mode,status='START'))
            out.append(run(seed,mode,p))
            jwrite(root/'ledger.jsonl',dict(seed=seed,mode=mode,status='COMPLETE'))
    summary=dict(preflight=pre,cases=out,seconds=time.monotonic()-start,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,python=platform.python_version(),numpy=np.__version__,platform=platform.system())
    (root/'runner_summary.json').write_text(dump(summary)+'\n');print(dump(summary))
