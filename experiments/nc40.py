"""NC4.0 prospective engineering/individuality bank. No modification of the learned core."""
import gc,hashlib,itertools,json,math,random,resource,statistics,sys,time,tracemalloc
from pathlib import Path
import numpy as np
from neurocore.relative_core import RelativeCore,Config,dump,digest
from experiments.nc24 import obs,query,longseq,tokens
SEED=20261212040000
LABELS=('A','Q','M','S','U','V')

def config(d,C,wide=False):
    names=tuple((f'c{i:02d}'+('é'*61)) if wide else f'c{i}' for i in range(C))
    return Config(('λ'*64,'r'*64) if wide else ('l','r'),names,('α'*64,'β'*64) if wide else ('a','b'),d)
def clone(m):
    n=RelativeCore(m.config,0);s=m.snapshot();n.restore(s);assert n.snapshot()==s;return n

def reject(m,peer,fn):
    a=m.snapshot();b=peer.snapshot()
    try:fn()
    except (ValueError,TypeError,KeyError,IndexError,OverflowError):pass
    else:raise AssertionError('accepted invalid input')
    assert m.snapshot()==a and peer.snapshot()==b

def pack(p):return dump(dict(payload=p,sha256=digest(dump(p))))
def mutate(s,level,key,value):
    p=json.loads(s)['payload']
    if level==0:p[key]=value
    else:p['base']=mutate(p['base'],level-1,key,value)
    return pack(p)

def fixture():
    checks=0;results=[]
    for d,C in itertools.product((2,8),(1,24)):
        cfg=config(d,C,C==24);m=RelativeCore(cfg,SEED);peer=RelativeCore(cfg,SEED);c=cfg.cues[0]
        assert m.snapshot()==peer.snapshot();obs(m,0,1);obs(m,1,0);m.advance(3);assert m.physical_ticks==2*m.tick and m.state.tick==2*m.tick
        assert m.inspect()['tick']==m.tick and math.isclose(sum(m.predict(c,cfg.actions[0])),1)
        for fn in (lambda:m.observe(('token',cfg.families[0],0),m.tick),lambda:m.observe(('token','?',1),m.tick+1),lambda:m.observe(('token',cfg.families[0],True),m.tick+1),lambda:m.observe(('token',cfg.families[0],2),m.tick+1),lambda:m.observe(('cue','?'),m.tick+1),lambda:m.observe(['cue',c],m.tick+1),lambda:m.observe(('no',),m.tick+1),lambda:m.advance(-1),lambda:m.advance(10001),lambda:m.advance(True),lambda:m.decide(),lambda:m.feedback(1),lambda:m.consequence(0),lambda:m.finish_without_feedback(),lambda:m.set_learning(1)):
            reject(m,peer,fn);checks+=1
        m.observe(('cue',c),m.tick+1);ready=clone(m);reject(m,peer,lambda:m.advance(1));checks+=1
        assert m.decide()==ready.decide();obs(m,0,0);obs(ready,0,0);assert m.snapshot()==ready.snapshot();p=clone(m)
        s=m.snapshot();m.feedback(None);assert m.snapshot()==s
        for fn in (lambda:m.observe(('cue',c),m.tick+1),lambda:m.decide(),lambda:m.set_learning(False),lambda:m.consequence(3),lambda:m.feedback(True),lambda:m.feedback(2)):
            reject(m,peer,fn);checks+=1
        m.consequence(2);p.consequence(2);reject(m,peer,lambda:m.consequence(2));checks+=1
        m.feedback(0);p.feedback(0);assert m.snapshot()==p.snapshot()
        query(m,c);ph=m.parameters();m.finish_without_feedback();assert m.parameters()==ph
        m.set_learning(False);ph=m.parameters();rng=m.rng.getstate();tr=m.traces[:];m.advance(64);query(m,c);assert m.parameters()==ph and m.rng.getstate()==rng and m.traces==tr
        s=m.snapshot();base=json.loads(json.loads(json.loads(s)['payload']['base'])['payload']['base'])['payload'];rep=json.loads(json.loads(s)['payload']['base'])['payload'];badarr=dict(rep['arrays']);badarr['W']='AAAA'
        for bad in (s[:-1]+'!',mutate(s,0,'version','bad'),mutate(s,0,'window',[.1]),mutate(s,1,'arrays',badarr),mutate(s,2,'tick',base['tick']+1),mutate(s,2,'w','AAAA'),mutate(s,2,'losses',[0,2]),RelativeCore(config(3,2),0).snapshot(),' '*((8*1024*1024)+1)):
            reject(m,peer,lambda bad=bad:m.restore(bad));checks+=1
        assert clone(m).snapshot()==s and peer.tick==0
        results.append(dict(depth=d,cues=C,snapshot=len(s.encode()),tick=m.tick))
    invalid=[lambda:Config(('a','b'),('q',),('a','b'),1),lambda:Config(('a','a'),('q',),('a','b')),lambda:Config(('a','b'),(),('a','b')),lambda:Config(('a','b'),tuple(map(str,range(25))),('a','b')),lambda:Config(('a','b'),('a'*65,),('a','b')),lambda:Config(('a','b'),('q',),('a','a')),lambda:Config(('a','b'),('q',),('a','b'),True),lambda:RelativeCore(config(2,1),-1)]
    for fn in invalid:
        try:fn()
        except ValueError:checks+=1
        else:raise AssertionError('invalid config accepted')
    return dict(status='PASS',configs=results,rejections=checks)

def make(i,b):
    d,C=(4,6) if i<2 else (8,12);cfg=config(d,C);g=random.Random(SEED+i+1000000+b*1000000);common=random.Random(SEED+i+4000000);names=list(cfg.cues);common.shuffle(names);mapping=dict(zip(LABELS,names));ev=[];phase0=(i+b)%2
    def val(l,seq,gate):
        if l=='A':return b
        h=next(v for f,v in reversed(seq) if f==gate)
        return h^b if l=='Q' else int(h==seq[-2][1])^b
    def t(l,seq,y,con='n',z=None,noise=True):ev.append(('t',l,seq,y,tokens(g,8),g.random(),con,z,noise))
    def oldtrain(l,n,gate):
        for _ in range(n):
            seq=tokens(g,d) if l=='A' else longseq(g)[0];t(l,seq,val(l,seq,gate),'r' if l=='Q' else 'n',noise=l!='M')
    def oldprobe(tag,gate):
        rows=[];shared=random.Random(SEED+i+5000000+sum(map(ord,tag)))
        for _ in range(32):
            # Equal bits in both families, same A stimulus for both peers.
            bit=shared.randrange(2);seq=[(1,bit),(0,bit)]+[(shared.randrange(2),bit) for _ in range(d)]
            rows.append(('A',seq,b,False))
        for L,f,h,last in itertools.product((16,32,64),(0,1),(0,1),itertools.product((0,1),repeat=2)):
            bits=[g.randrange(2),g.randrange(2)];bits[gate]=h;seq,_,_=longseq(g,L,f,bits,last)
            for l in ('Q','M'):rows.append((l,seq,val(l,seq,gate),f!=gate))
        ev.append(('p',tag,gate,tokens(g,64),rows))
    oldtrain('Q',512,phase0);labs=['A']*128+['M']*384;g.shuffle(labs)
    for l in labs:oldtrain(l,1,phase0)
    oldprobe('initial',phase0);oldtrain('Q',512,1-phase0);oldprobe('revision',1-phase0)
    pats=list(itertools.product((0,1),repeat=d));train=[x for x in pats if not(x[0] and x[-1])];test=[x for x in pats if x[0] and x[-1]]
    def prefix(x):return [(1,x[0])]+[(0,v) for v in reversed(x)]
    for _ in range(512):
        x=g.choice(train);seq=[(1,g.randrange(2))]+[(0,v) for v in reversed(x)];t('V',seq,None,'c',g.randrange(2))
    ev.append(('g','noise',1-phase0))
    def z(x,phase):
        k=1 if phase==0 or d==4 else 4
        y=(x[k+1] if x[k] else x[k+2]) if i==3 else int(x[k]==x[k+1]);return y^b^(phase if d==4 else 0)
    def source(phase):
        for _ in range(96 if d==4 else 12):
            p=train[:];g.shuffle(p)
            for x in p:t('S',prefix(x),None,'c',z(x,phase))
    def newprobe(tag,phase,labels):
        rows=[(l,prefix(x),z(x,phase)^int(l=='V'),False) for l in labels for x in test];ev.append(('p',tag,1-phase0,tokens(g,64),rows))
    def patterns(n):
        out=[]
        while len(out)<n:
            p=train[:];g.shuffle(p);out+=p
        return out[:n]
    source(0);newprobe('S0',0,('S',))
    for x in patterns(128):t('U',prefix(x),z(x,0))
    for j,x in enumerate(patterns(128),1):
        t('V',prefix(x),z(x,0)^1)
        if j==64:newprobe('V64',0,('S','U','V'))
    newprobe('V128',0,('S','U','V'));source(1);newprobe('S1',1,('S','U','V'));oldprobe('final',1-phase0)
    assert len(train)==3*len(test) and not set(train)&set(test)
    return cfg,mapping,ev

def step(m,e,mapping,r,index,restore):
    if e[0]=='t':
        _,l,seq,y,delay,u,con,z,noisy=e
        for f,v in seq:obs(m,f,v)
        a=query(m,mapping[l]);reward=None if y is None else (2*int(u<(.875 if a==y else .125))-1 if noisy else 2*int(a==y)-1)
        for f,v in delay:obs(m,f,v)
        if restore and index==777:
            s=m.snapshot();m.restore(s);assert m.snapshot()==s;r['pending_restore']=digest(s)
        out=(reward+1)//2 if con=='r' else z if con=='c' else None
        if out is not None:m.consequence(out)
        if reward is None:m.finish_without_feedback()
        else:m.feedback(reward)
        r['decisions'].append([a,reward,out]);r['gates'].append(m.gate())
    elif e[0]=='g':r['gate_edges'][e[1]]=[m.gate(),e[2]]
    else:
        _,tag,gate,wash,rows=e;m.set_learning(False);before=m.parameters();tr=m.traces[:];rng=m.rng.getstate();tick=m.tick;recs=[]
        for f,v in wash:obs(m,f,v)
        for l,seq,y,long in rows:
            for f,v in seq:obs(m,f,v)
            pr=m.representation().tolist() if l=='S' else None
            a=query(m,mapping[l]);recs.append([l,y,a,long,pr])
        assert before==m.parameters() and tr==m.traces and rng==m.rng.getstate() and m.tick>=tick+64
        r['probes'][tag]=dict(gate=m.gate(),expected_gate=gate,records=recs,parameters=before,snapshot_sha=digest(m.snapshot()))
        m.set_learning(True)

def empty(m,ev):return dict(initial=digest(m.snapshot()),tape=digest(dump(ev)),decisions=[],gates=[],probes={},gate_edges={},pending_restore=None)
def finish(m,r):
    r.update(final_snapshot=m.snapshot(),final_parameters=m.parameters(),inspect=m.inspect());return r

def serial(i,b):
    cfg,mp,ev=make(i,b);m=RelativeCore(cfg,SEED+i);r=empty(m,ev)
    for j,e in enumerate(ev):step(m,e,mp,r,j,False)
    return finish(m,r)

def interleaved(i,part,out):
    data=[make(i,b) for b in (0,1)];models=[RelativeCore(cfg,SEED+i) for cfg,mp,ev in data];raw=[empty(m,ev) for m,(cfg,mp,ev) in zip(models,data)];n=len(data[0][2]);assert len(data[1][2])==n
    if part==1:
        prev=json.loads((out/f'inter{i}_0.json').read_text());assert prev['end']==n//2;raw=prev['raw']
        for m,s in zip(models,prev['snapshots']):m.restore(s);assert m.snapshot()==s
    lo,hi=(0,n//2) if part==0 else (n//2,n)
    for j in range(lo,hi):
        for b in ((0,1) if j%2==0 else (1,0)):
            cfg,mp,ev=data[b];step(models[b],ev[j],mp,raw[b],j,True)
    if part==0:return dict(end=hi,raw=raw,snapshots=[m.snapshot() for m in models])
    return [finish(m,r) for m,r in zip(models,raw)]

def metrics(r):
    acc={};checks=[]
    for tag,p in r['probes'].items():
        c={}
        for l,y,a,long,pr in p['records']:
            v=int(np.argmax(pr)==y if l=='S' else a==y)
            for k in [l]+([l+'_long'] if long else []):
                c.setdefault(k,[0,0]);c[k][0]+=v;c[k][1]+=1
        acc[tag]={k:a/n for k,(a,n) in c.items()}
        checks.append(p['gate']==p['expected_gate'])
        for k,v in acc[tag].items():
            if tag=='V64' and k=='V':continue
            checks.append(v>=(.95 if k=='S' else .875 if k=='A' else .90))
    checks.extend(a==b for a,b in r['gate_edges'].values());return dict(pass_all=all(checks),accuracy=acc,gate_edges=r['gate_edges'])

def summary(out):
    rows=[];total=0
    for i in range(4):
        a=[json.loads((out/f'serial{i}_{b}.json').read_text()) for b in (0,1)];c=json.loads((out/f'inter{i}_1.json').read_text());equal=[];checks=[]
        for b in (0,1):
            assert c[b]['pending_restore'] is not None and a[b]['pending_restore'] is None
            equal.append(all(a[b][k]==c[b][k] for k in a[b] if k!='pending_restore'));assert equal[-1]
            cfg,_,ev=make(i,b);m=RelativeCore(cfg,0);m.restore(a[b]['final_snapshot']);assert m.snapshot()==a[b]['final_snapshot'] and m.parameters()==a[b]['final_parameters'] and a[b]['tape']==digest(dump(ev))
            # Reconstruct rewards and outcomes from recorded actions and exogenous tape.
            ts=[e for e in ev if e[0]=='t'];assert len(ts)==len(a[b]['decisions'])
            for e,(act,r,z) in zip(ts,a[b]['decisions']):
                _,l,seq,y,delay,u,con,v,noisy=e;expected=None if y is None else (2*int(u<(.875 if act==y else .125))-1 if noisy else 2*int(act==y)-1);assert r==expected and z==((r+1)//2 if con=='r' else v if con=='c' else None)
            checks.append(metrics(a[b]));total+=len(ts)
        opposite={}
        for tag in ('initial','revision','final'):
            x=[[v[2] for v in r['probes'][tag]['records'] if v[0]=='A'] for r in a];opposite[tag]=sum(u!=v for u,v in zip(*x))/32
        assert a[0]['initial']==a[1]['initial'];rows.append(dict(pair=i,depth=4 if i<2 else 8,exact=equal,individuals=checks,opposition=opposite,paired_pass=all(x['pass_all'] for x in checks) and min(opposite.values())>=.875,parameters_differ=a[0]['final_parameters']!=a[1]['final_parameters']))
    return dict(rows=rows,individual_pass=sum(v['pass_all'] for r in rows for v in r['individuals']),pair_pass=sum(r['paired_pass'] for r in rows),exact=sum(sum(r['exact']) for r in rows),decisions_unique=total,decisions_with_engineering_replay=2*total)

def stress(out):
    cfg=config(8,24);m=RelativeCore(cfg,SEED+999);g=random.Random(SEED+888);counts=[]
    for j in range(4096):
        for f,v in tokens(g,8):obs(m,f,v)
        query(m,cfg.cues[j%24]);m.consequence(g.randrange(3));m.feedback(g.randrange(-1,2))
        if j in (255,1023,2047,4095):counts.append([j+1,len(m.models),len(m.predictor),len(m.snapshot().encode())])
    assert len(m.models)<=8*24 and len(m.predictor)<=6*24;assert clone(m).snapshot()==m.snapshot()
    s=m.snapshot();(out/'stress_snapshot.json').write_text(s);return dict(counts=counts,model_rows=len(m.models),predictor_rows=len(m.predictor),snapshot_bytes=len(s.encode()),numeric_bytes=sum(a.nbytes for a in (m.w,m.P,m.W,m.b,m.V,m.c,m.extra)))

def memory(out):
    cfg=config(8,24);s=(out/'stress_snapshot.json').read_text();r=[]
    for trained in (False,True):
        for n in (1,16,64,128):
            gc.collect();tracemalloc.start();base=tracemalloc.get_traced_memory()[0];models=[]
            for i in range(n):
                m=RelativeCore(cfg,SEED+i)
                if trained:m.restore(s)
                models.append(m)
            gc.collect();now,peak=tracemalloc.get_traced_memory();tracemalloc.stop();r.append(dict(trained=trained,n=n,current_delta=now-base,peak_delta=peak-base,bytes_per_individual=(now-base)/n));del models,m
    return r

def latency(n):
    cfg=config(8,24);r=[]
    for rep in range(3):
        models=[RelativeCore(cfg,SEED+i) for i in range(n)];t=time.perf_counter()
        for j in range(64):
            for m in models:obs(m,j%2,j%2)
        tick=(time.perf_counter()-t)/(64*n);t=time.perf_counter()
        for j in range(32):
            for m in models:
                query(m,cfg.cues[j%24]);m.advance(8);m.consequence(j%3);m.feedback(1 if j%2 else -1)
        dec=(time.perf_counter()-t)/(32*n);r.append([tick,dec])
    return dict(n=n,reps=r,tick_s=statistics.median(v[0] for v in r),decision_s=statistics.median(v[1] for v in r))

def main():
    out=Path(sys.argv[1]);kind=sys.argv[2];args=[int(v) for v in sys.argv[3:]];t=time.monotonic();out.mkdir(exist_ok=True,parents=True)
    name=kind+('_'.join(map(str,args)) if args else '')+'.json'
    if kind=='fixture':v=fixture()
    else:
        assert json.loads((out/'fixture.json').read_text())['status']=='PASS'
        if kind=='serial':v=serial(*args)
        elif kind=='inter':v=interleaved(*args,out)
        elif kind=='summary':v=summary(out)
        elif kind=='stress':v=stress(out)
        elif kind=='memory':v=memory(out)
        elif kind=='latency':v=latency(*args)
        else:raise ValueError(kind)
    with (out/name).open('x') as f:f.write(dump(v)+'\n')
    elapsed=time.monotonic()-t;print(kind,args,round(elapsed,3),'RSS',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
if __name__=='__main__':main()
