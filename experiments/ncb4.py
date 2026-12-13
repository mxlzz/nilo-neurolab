"""NC-B4 prospective bank, full guard fixture, synchronous arms and offline audit."""
import collections,gzip,itertools,json,math,random,statistics,sys,time
from pathlib import Path
import numpy as np
from neurocore.contextual_core import new_contextual,MODES,DynamicConfig,dump,digest
from experiments.ncb1 import reg,reject
BASE=20261213150000
CFG=DynamicConfig(('f0','f1'),('c0','c1','c2'),8,64)
PROBES=(2,4,6,8,10,11,12)
X=tuple(tuple(2*((i>>j)&1)-1 for j in range(4)) for i in range(16))
OUT=Path('b4_results')

def load(p):return json.loads(p.read_text())
def write(p,x):p.write_text(dump(x))
def new(mode,seed=0):return new_contextual(CFG,seed,mode)
def functions(i,x):return (x[0]*x[1],x[2]*x[3]) if i<4 else (x[1] if x[0]==1 else x[2],x[1] if x[3]==1 else x[2])
def phi(x):return [1,*x,*(x[a]*x[b] for a,b in itertools.combinations(range(len(x)),2))]
def partition(i,r):
    choices=[]
    for h in itertools.combinations(range(16),4):
        if len({functions(i,X[j]) for j in h})==4 and np.linalg.matrix_rank([phi(X[j]) for j in range(16) if j not in h],tol=1e-9)==11:choices.append(h)
    assert len(choices)==(208 if i<4 else 136)
    return r.choice(choices)
def bits(x,positions):
    z=[0]*6+[1,1]
    for j,p in enumerate(positions):z[p]=(X[x][j]+1)//2
    return z
def context(z):return tuple(2*b-1 for b in z[::-1])+(1,)
def emit(m,z,order=0):
    for j,b in enumerate(z):m.observe(('token',CFG.families[(j+order)%2],b),m.tick+1)
def pre(m,z,order):
    emit(m,z,order);lag,h=m.memory_values();assert (*lag,h)==context(z)
def preds(m,c,x,ids,mode):
    if mode=='B':return [m.predict_at(c,x[-1],a) if (c,x[-1],a) in m.predictor else None for a in ids]
    return m.predictions(c,x,ids)
def bank(i):
    r=random.Random(BASE+i+1000);ids=[f'a{j:02d}' for j in range(6)];r.shuffle(ids)
    ids[:2]=sorted(ids[:2],reverse=bool(i&1));ids[4:]=sorted(ids[4:],reverse=bool((i//2)&1));cs=list(CFG.cues);r.shuffle(cs);ys=list(range(3));r.shuffle(ys)
    pos=r.sample(range(6),4);sign=[r.choice((-1,1)) for _ in range(2)];hold=partition(i,r);train=[j for j in range(16) if j not in hold];rel=[tuple(a*b for a,b in zip(functions(i,x),sign)) for x in X];cd=[r.choice([j for j in train if rel[j][0]==v]) for v in (-1,1)];cal=r.choice(train)
    def make(spec):
        events=[(c,j,k%2,tuple(r.randrange(2) for _ in range(8))) for c,js,n in spec for j in js for k in range(n)];r.shuffle(events);return events
    def probe():return make([(1,range(16),4),(2,cd,16)])
    tape=[make([(0,[cal],256)]),make([(1,train,96),(2,cd,256)]),probe(),make([(1,train,96),(2,cd,256)]),probe(),make([(2,cd,384)]),probe(),make([(2,cd,384)]),probe(),make([(1,train,96)]),probe(),probe(),probe()]
    return dict(ids=ids,cs=cs,ys=ys,pos=pos,rel=rel,hold=hold,train=train,cd=cd,cal=cal,tape=tape)
def old(c,t):return (2 if t==1 else 3) if c==1 else (0 if t==1 else 1)
def fresh(t):return 4 if t==1 else 5
def category(j,t,u):return int(j==old(1,t)) if j<4 else 2 if j==fresh(u) else 0
def signals(b,phase,c,x,j):
    t,u=b['rel'][x];ys=b['ys']
    if phase==0:y=(2,0,1,1)[j];return ys[y],y-1
    if phase==1:
        if c==1:y=category(j,t,t);return ys[y],y-1
        return None,0 if j==old(2,t) else -1
    if phase in (3,9):return ys[category(j,t,u if phase==9 else t)],None
    opt=fresh(-t if phase==5 else t);return None,1 if j==opt else 0 if j==old(2,t) else -1
def target(b,phase,c,x):
    t,u=b['rel'][x]
    if phase in (2,11):return old(c,t)
    if c==2:return fresh(-t if phase==6 else t)
    return fresh(u if phase in (10,12) else t)
def active(b,phase):return sorted(b['ids'] if 3<=phase<=10 or phase==12 else b['ids'][:4])
def event(m,mode,cue,z,order,dist,rng,learn,signal):
    pre(m,z,order);c=CFG.cues.index(cue);x=context(z);ids=m.active();ps=preds(m,c,x,ids,mode);scores=m.scores(cue) if mode=='B' else m.scores_from(c,x,ids,ps);assert list(scores)==list(ids);rank=max(ids,key=scores.get)
    if not learn:assert scores==m.scores(cue)
    m.observe(('cue',cue),m.tick+1);v=list(m.ready[1]);assert tuple(v[1:10])==x;a=m.decide();u,q=rng.random(),rng.random();assert a==(ids[int(q*len(ids))] if u<.5 else rank) and m.pending[4]==(u<.5) and m.pending[2]==v
    y=r=None
    if learn:
        y,r=signal(a);emit(m,dist,order);assert m.pending[2]==v
        if y is not None:m.consequence(y)
        if r is not None:m.feedback(r)
        else:m.finish_without_feedback()
    else:m.finish_without_feedback()
    return [a,rank,list(scores.values()),ps,y,r]
def fixture():
    res=[]
    for mode in MODES:
        m=new(mode);checks=0
        for i in range(64):reg(m,f'a{i:02d}')
        for order,oldbit,j in itertools.product((0,1),(0,1),range(16)):
            emit(m,[oldbit]*8,order);m.advance(64 if oldbit else 8);z=bits(j,(0,2,4,5));pre(m,z,order);checks+=1
            m.observe(('cue','c0'),m.tick+1);v=m.ready[1][:];a=m.decide();emit(m,[0]*8,order);assert m.pending[2]==v and tuple(v[1:10])==context(z);checks+=1;m.finish_without_feedback()
        for k in (0,1,4,6,26,64):
            ids=m.active()[:k];z=bits(k%16,(0,2,4,5));pre(m,z,0);m.observe(('cue','c0'),m.tick+1);reject(m,lambda:m.decide(('unknown',)));reject(m,lambda:m.register('bad','bad'));checks+=2
            n=new(mode,1);n.restore(m.snapshot());assert n.snapshot()==m.snapshot();checks+=1
            rng=m.rng.getstate();a=m.decide(ids[::-1]);assert a==n.decide(ids) and n.snapshot()==m.snapshot();checks+=1
            if k<2:assert m.rng.getstate()==rng;checks+=1
            if not k:continue
            reject(m,lambda:m.observe(('cue','c0'),m.tick+1));reject(m,lambda:m.set_active(a,False,'s'+a));checks+=2
            old=m.mass.copy();u=m.u[:];m.consequence(2);n.consequence(2);assert m.mass==old and m.u==u;checks+=1;reject(m,lambda:m.consequence(2));checks+=1
            q=new(mode,1);q.restore(m.snapshot());assert q.snapshot()==m.snapshot();checks+=1
            for w in (m,n,q):w.feedback(1)
            key=(0,1,a) if mode=='B' else (0,context(z),a);s,l=old.get(key,(0.,1.));assert m.mass[key]==(.875*s+.125,.875*l) and m.u[2]==u[2]+(1-u[2])/8 and m.snapshot()==n.snapshot()==q.snapshot();checks+=1
            reject(m,lambda:m.feedback(0));checks+=1
            pre(m,z,0);m.observe(('cue','c0'),m.tick+1);m.decide((a,));p=m.parameter_digest();m.feedback(None);assert m.parameter_digest()==p and m.pending is not None;m.finish_without_feedback();assert m.parameter_digest()==p;checks+=2
            pre(m,z,0);m.observe(('cue','c0'),m.tick+1);m.decide((a,));s,l=m.mass[key];u=m.u[:];m.feedback(0);assert m.mass[key]==(.875*s,.875*l) and m.u==u;checks+=1
        a=m.active()[0];p=m.parameter_digest();r=m.rng.getstate();m.set_active(a,False,'s'+a);assert a not in m.active();m.set_active(a,True,'s'+a);assert m.parameter_digest()==p and m.rng.getstate()==r;checks+=2
        s=m.snapshot();reject(m,lambda:m.restore(s[:-1]));bad=json.loads(s);bad['payload']['unexpected']=0;bad['sha256']=digest(dump(bad['payload']));reject(m,lambda:m.restore(dump(bad)));checks+=1;q=new(mode,1);q.restore(s);emit(q,[0]*8);assert m.snapshot()==s;checks+=2
        q=new(mode);reg(q,'a');pre(q,[0]*6+[1,1],0);q.observe(('cue','c0'),q.tick+1);q.decide();q.consequence(2);q.feedback(1);u=q.u[:];mass=q.mass.copy();r=q.rng.getstate();t=q.tick;reg(q,'b');assert q.u==u and q.mass==mass and q.rng.getstate()==r and q.tick==t;assert q.scores('c0')['b']==0;checks+=2
        # Finite, normalized contextual predictor, restore-derived cache exact continuation.
        n=new(mode,1);n.restore(q.snapshot());z=bits(3,(0,2,4,5));pre(q,z,1);pre(n,z,1);assert q.scores('c0')==n.scores('c0');checks+=1
        # Independent numeric checks on neutral fixture signals, not development histories.
        z=[1,0,0,1,0,1,1,1];x=context(z);n=new(mode,2);reg(n,'a');pre(n,z,0);n.observe(('cue','c0'),n.tick+1);n.decide();emit(n,[0]*8,1)
        if mode=='L':
            V,b=n._init_head((0,'a'));W=n.W.copy();bias=n.b.copy();h=np.tanh(W@np.asarray(x)+bias);p=V@h+b;p=np.exp(p-p.max());p/=p.sum();e=p.copy();e[1]-=1;dh=(V.T@e)*(1-h*h)
            n.consequence(1);vv,bb=n.heads[0,'a'];assert np.array_equal(vv,V-.05*np.outer(e,h)) and np.array_equal(bb,b-.05*e) and np.array_equal(n.W,W-.05*np.outer(dh,x)) and np.array_equal(n.b,bias-.05*dh);checks+=1
        else:
            n.consequence(1)
            if mode in ('P','E'):assert n.raw[0,'a'][x]==(0.,1.,0.);checks+=1
        n.finish_without_feedback();pre(n,z,1);n.observe(('cue','c0'),n.tick+1);n.decide();n.consequence(2);n.finish_without_feedback()
        if mode in ('P','E'):assert n.raw[0,'a'][x]==(0.,.875,.125);checks+=1
        if mode=='P':
            z2=[0,1,0,0,1,0,1,1];pre(n,z2,1);n.observe(('cue','c0'),n.tick+1);n.decide();n.consequence(0);n.finish_without_feedback();rows=n.raw[0,'a'];xx=np.asarray([n._features(k) for k in sorted(rows)]);yy=np.asarray([rows[k] for k in sorted(rows)]);w=np.linalg.solve(xx.T@xx+.001*np.eye(xx.shape[1]),xx.T@yy)
            assert np.allclose(w,n._cache[0,'a'][3],rtol=0,atol=1e-10);checks+=1
        for pp in preds(n,0,x,n.active(),mode):assert pp is not None and all(0<=v<=1 for v in pp) and abs(sum(pp)-1)<1e-12;checks+=1
        res.append(dict(mode=mode,checks=checks,snapshot_bytes=len(m.snapshot().encode())))
    return res
def benchmark():
    result={}
    for mode in MODES:
        m=new(mode,77);r=random.Random(77)
        for j in range(6):reg(m,f'a{j:02d}')
        # Neutral, non-bank histories and signals; no development seeds or holdouts.
        zlist=[[int(j==i%6 or i>=6 and j==(i+1)%6) for j in range(6)]+[1,1] for i in range(12)];dur=[]
        for k in range(3):
            t=time.monotonic()
            for j in range(256):
                rec=event(m,mode,CFG.cues[j%3],zlist[(j//3)%12],j%2,[j%2]*8,r,True,lambda a:(j%3,None if j%2 else 0));dump(rec)
            dur.append((time.monotonic()-t)/256)
        result[mode]=dur
    return result

def run(i,mode,checkpoint=None):
    b=bank(i);m=new(mode,BASE+i);r=random.Random(BASE+i);records=[];checkpoints=[];coverage=collections.Counter();probes={}
    for a in b['ids'][:4]:reg(m,a)
    for phase,events in enumerate(b['tape']):
        if phase in (3,11,12):
            oldmass=m.mass.copy();u=m.u[:];rng=m.rng.getstate();tick=m.tick
            for a in b['ids'][4:]:reg(m,a) if phase==3 else m.set_active(a,phase==12,'s'+a)
            assert m.mass==oldmass and m.u==u and m.rng.getstate()==rng and m.tick==tick
        assert list(m.active())==active(b,phase);probe=phase in PROBES;before=m.parameter_digest();rows={};hits=collections.Counter();explore=collections.Counter();seq=[]
        if probe:m.advance(64)
        for c,x,order,dist in events:
            z=bits(x,b['pos']);rec=event(m,mode,b['cs'][c],z,order,dist,r,not probe,lambda a:signals(b,phase,c,x,b['ids'].index(a)));seq.append(rec)
            a,rank,scores,ps,y,reward=rec;j=b['ids'].index(a)
            if probe:
                key=f'{c}:{x}';targetid=b['ids'][target(b,phase,c,x)];gap=sorted(scores,reverse=True);row=dict(rank=rank,target=targetid,correct=rank==targetid,gap=gap[0]-gap[1],scores=scores,predictions=ps)
                assert key not in rows or rows[key]==row;rows[key]=row;hits[c]+=a==targetid
            else:coverage[phase,c,x,j]+=1
        if probe:assert m.parameter_digest()==before;probes[str(phase)]=dict(rows=rows,hits=dict(hits))
        checkpoints.append(dict(phase=phase,parameter=m.parameter_digest(),snapshot=digest(m.snapshot()),tick=m.tick));records.append(seq)
        if checkpoint is not None:checkpoint(phase,seq,checkpoints[-1],probes.get(str(phase)))
    result=dict(i=i,mode=mode,tape_hash=digest(dump(b)),records=records,coverage=[[list(k),v] for k,v in sorted(coverage.items())],probes=probes,checkpoints=checkpoints)
    result['checks']=score(b,result);result['passed']=all(result['checks'].values());return result

def score(b,res):
    p=res['probes'];cov={tuple(k):v for k,v in res['coverage']};checks={}
    for phase in PROBES:
        rows=p[str(phase)]['rows'];tr=[rows[f'1:{j}'] for j in b['train']];ho=[rows[f'1:{j}'] for j in b['hold']];cd=[rows[f'2:{j}'] for j in b['cd']]
        checks[f'cM{phase}']=sum(x['correct'] for x in tr)>=11 and all(x['correct'] for x in ho)
        checks[f'cD{phase}']=all(x['correct'] for x in cd)
        if phase in (4,10,12):checks[f'margin{phase}']=min(x['gap'] for x in ho)>=.25
        if phase in (6,8):checks[f'dmargin{phase}']=min(x['gap'] for x in cd)>=.25
        if phase in (4,10):
            errs=[]
            for x,row in zip(b['hold'],ho):
                t,u=b['rel'][x]
                for a,pp in zip(active(b,phase),row['predictions']):
                    y=b['ys'][category(b['ids'].index(a),t,u if phase==10 else t)];pp=pp or (1/3,)*3;errs.append(sum((v-int(k==y))**2 for k,v in enumerate(pp)))
            checks[f'brier{phase}']=statistics.mean(errs)<=.10
    required={}
    for phase in (0,1,3,5,7,9):
        for c,x,_,_ in b['tape'][phase]:
            for a in active(b,phase):required[phase,c,x,b['ids'].index(a)]=16 if phase==0 or c==2 and phase in (1,5,7) else 1
    checks['coverage']=all(cov.get(k,0)>=n for k,n in required.items());return checks

def audit(i,mode,res):
    b=bank(i);assert digest(dump(b))==res['tape_hash'];rng=random.Random(BASE+i);mass={};u=[0.,0.,0.];cov=collections.Counter();tick=0
    for phase,events in enumerate(b['tape']):
        ids=active(b,phase);probe=phase in PROBES;tick+=64 if probe else 0;assert len(events)==len(res['records'][phase])
        for (c,x,order,dist),(a,rank,scores,ps,y,r) in zip(events,res['records'][phase]):
            ctx=context(bits(x,b['pos']));kctx=1 if mode=='B' else ctx;cc=CFG.cues.index(b['cs'][c]);expected=[]
            for a0,pp in zip(ids,ps):
                s,l=mass.get((cc,kctx,a0),(0.,1.));expected.append(s/(1-l) if l!=1 else 0. if pp is None else sum(v*w for v,w in zip(pp,u)))
                if pp is not None:assert len(pp)==3 and all(0<=v<=1 for v in pp) and abs(sum(pp)-1)<1e-12
            assert all(abs(v-w)<=1e-12 for v,w in zip(expected,scores)) and rank==max(ids,key=lambda a0:scores[ids.index(a0)]);q,w=rng.random(),rng.random();assert a==(ids[int(w*len(ids))] if q<.5 else rank);tick+=9
            if probe:
                assert y is None and r is None;row=res['probes'][str(phase)]['rows'][f'{c}:{x}'];assert row['scores']==scores and row['predictions']==ps and row['rank']==rank and row['target']==b['ids'][target(b,phase,c,x)]
            else:
                tick+=8;assert (y,r)==signals(b,phase,c,x,b['ids'].index(a));cov[phase,c,x,b['ids'].index(a)]+=1
                if r is not None:
                    k=(cc,kctx,a);s,l=mass.get(k,(0.,1.));mass[k]=(.875*s+.125*r,.875*l)
                    if y is not None:u[y]+=(r-u[y])/8
        assert tick==res['checkpoints'][phase]['tick']
    assert [[list(k),v] for k,v in sorted(cov.items())]==res['coverage'] and score(b,res)==res['checks'];return True

def main(arg):
    t=time.monotonic()
    if arg=='fixture':
        OUT.mkdir(exist_ok=False);f=fixture();bench=benchmark();seconds=time.monotonic()-t;forecast=sum(max(v) for v in bench.values())*6944*8*1.25+seconds+25+9.64+2.0;write(OUT/'preflight.json',dict(fixture=f,bench=bench,wall=seconds,forecast=forecast,pass_cost=forecast<=500));print('PREFLIGHT',sum(x['checks'] for x in f),seconds,forecast,flush=True);return
    preflight=load(OUT/'preflight.json');assert preflight['pass_cost'];i,mode=arg.split(':');i=int(i);assert 0<=i<8 and mode in MODES
    path=OUT/f'case{i}_{mode}.json.gz';assert not path.exists();res=run(i,mode);assert audit(i,mode,res);raw=dump(res);path.write_bytes(gzip.compress(raw.encode(),mtime=0));assert gzip.decompress(path.read_bytes()).decode()==raw
    summary=dict(i=i,mode=mode,checks=res['checks'],passed=res['passed'],sha256=digest(raw),bytes=len(raw),wall=time.monotonic()-t);write(OUT/f'case{i}_{mode}.summary.json',summary);print(summary,flush=True)
if __name__=='__main__':main(sys.argv[1])
