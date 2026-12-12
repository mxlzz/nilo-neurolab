"""NC5.0 frozen contract: consumer API and cumulative independent development bank."""
import base64,gc,gzip,hashlib,itertools,json,math,random,resource,statistics,sys,time,tracemalloc
from pathlib import Path
import numpy as np
from neurocore.api_v1 import Config,NeuroCore,API_VERSION
from neurocore.relative_core import RelativeCore,errors
from neurocore.core_v024 import dump,digest,encode
from experiments import nc24 as old
from experiments.nc31 import prefix,latent
from experiments.nc40 import config,mutate
SEED=20261212050000
POS=old.LABELS[:14];OLD=POS+('B0','B1','P0','A','Q-','Q+','M');LABELS=OLD+('S','U','V');assert len(LABELS)==24
CONF=Config(('left','right'),old.CUES,('a','b'))
PATTERNS=tuple(itertools.product((0,1),repeat=8));TRAIN=tuple(x for x in PATTERNS if x[0] or x[7]);TEST=tuple(x for x in PATTERNS if not(x[0] or x[7]))
ARMS=('FULL','DIRECT','RESET')
SHA31=['3e2e6b5ca85a3ffec1e4a7ce31849db9191acb57','3c5ae9e76a3c89ff855e64e7b94f4be915d72b37','a904a6cfaa2ec909721a5d309308abb2333b31db','bd8a37be49117c47e1a7a01bbee54470ebae5b00','db0180f13be0914b5af8bb0df6718b1abd650e45','2817cc90f96dd39f225c6a2eecc29ba441d08a40','6a0324b705e0d9bfdf8ab43bec08586807d04fb4','eaf12314740be2224f0b7a95b428f2a7a0fad079']
SHA40=['c7a0a1a596dd67b19b63e24ede79b66e9d6b94ba','e482c65c45988026868423993de6632d84e4b886','0a732c48f92deb516e4c6f9b36be664c91647667','a47b5e3bec7346f60005415c9f4fe5541c63aa8b']
STRESS_SHA='7952988b1f21689bdb843aef0ac338564f9aa1bd'
def gitsha(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def verified(path,sha):
    b=path.read_bytes();assert gitsha(b)==sha,(path,gitsha(b));return b

def base(s):
    p=json.loads(s)['payload'];p=json.loads(p['base'])['payload'];return json.loads(p['base'])['payload']
def cfg_from(s):
    c=base(s)['config'];return Config(tuple(c['families']),tuple(c['cues']),tuple(c['actions']),c['depth'])
def param(m):return m.parameter_digest() if isinstance(m,NeuroCore) else m.parameters()
def gate(m):return m.inspect()['gate'] if isinstance(m,NeuroCore) else m.gate()
def evdiff(m):return m.inspect()['selector_evidence'] if isinstance(m,NeuroCore) else m.losses[0]-m.losses[1]
def obs(m,f,b):m.observe(('token',m.config.families[f],b),m.tick+1)
def query(m,c):m.observe(('cue',c),m.tick+1);return m.config.actions.index(m.decide())
def act(m,j):
    for f,b in ((0,j%2),(1,(j//2)%2)):obs(m,f,b)
    a=query(m,m.config.cues[j%len(m.config.cues)]);m.advance(8);m.consequence(j%3);m.feedback(j%3-1);return a

def reject(m,peer,fn):
    a=m.snapshot();b=peer.snapshot()
    try:fn()
    except ValueError:pass
    else:raise AssertionError('invalid accepted')
    assert m.snapshot()==a and peer.snapshot()==b

def certificate():
    from collections import Counter
    a=Counter(x[1:7] for x in TRAIN);b=Counter(x[1:7] for x in TEST)
    assert len(a)==len(b)==64 and set(a.values())=={3} and set(b.values())=={1} and not set(TRAIN)&set(TEST)
    sizes=[]
    for idsset in (itertools.combinations(range(1,7),2),itertools.permutations(range(1,7),3)):
        seen={}
        for ids in idsset:
            for pol in (0,1):
                tr=tuple(latent(x,ids,pol) for x in TRAIN);te=tuple(latent(x,ids,pol) for x in TEST)
                assert sum(te)==32 and sum(tr)==96 and (tr not in seen or seen[tr]==te);seen[tr]=te
                z=[0]*8;ys=[]
                for u,v in itertools.product((0,1),repeat=2):
                    z[ids[0]]=u;z[ids[1]]=v
                    if len(ids)==3:z[ids[2]]=1-v
                    ys.append(latent(z,ids,pol))
                assert ys[0]==ys[3]!=ys[1]==ys[2]
        sizes.append(len(seen))
    return dict(train=192,test=64,coverage=[3,1],identifiable=sizes,affine_ceiling=[.75,.875])

def fixture(p31,p40):
    from examples.neurocore_v1_example import main as consumer
    consumer();rejections=0;parities=0;credit=[];restored=[]
    for d,C in itertools.product((2,8),(1,24)):
        cfg=config(d,C,C==24);a=NeuroCore(cfg,SEED);b=RelativeCore(cfg,SEED);peer=NeuroCore(cfg,SEED+1);c=cfg.cues[0]
        for j in range(32):assert act(a,j)==act(b,j) and a.snapshot()==b.snapshot();parities+=1
        assert a.physical_ticks==2*a.tick
        for f in (lambda:a.observe(('token',cfg.families[0],1),a.tick),lambda:a.observe(('token',cfg.families[0],True),a.tick+1),lambda:a.observe(('cue','?'),a.tick+1),lambda:a.observe(['cue',c],a.tick+1),lambda:a.observe(([],c),a.tick+1),lambda:a.advance(-1),lambda:a.advance(10001),lambda:a.decide(),lambda:a.consequence(0),lambda:a.feedback(1),lambda:a.finish_without_feedback(),lambda:a.set_learning(1),lambda:a.predict([],cfg.actions[0])):
            reject(a,peer,f);rejections+=1
        for f,v in ((0,1),(1,0)):obs(a,f,v)
        a.observe(('cue',c),a.tick+1);p=NeuroCore(cfg,0);p.restore(a.snapshot());assert p.snapshot()==a.snapshot() and p.decide()==a.decide();assert a.inspect()['status']=='pending'
        for x in (a,p):x.advance(8)
        s=a.snapshot();q=NeuroCore(cfg,0);q.restore(s);assert q.snapshot()==s
        for x in (a,p,q):x.feedback(None);assert x.snapshot()==s;x.consequence(1);x.feedback(0)
        assert a.snapshot()==p.snapshot()==q.snapshot();s=a.snapshot()
        rep=json.loads(json.loads(s)['payload']['base'])['payload'];raw=base(s)
        bads=[s[:-1]+'!',mutate(s,0,'version','bad'),mutate(s,0,'window',[.1]),mutate(s,2,'tick',raw['tick']+1),mutate(s,2,'w','AAAA'),NeuroCore(config(3,2),0).snapshot(),' '*((8*1024*1024)+1)]
        for k,arr in rep['arrays'].items():
            z=bytearray(base64.b64decode(arr));z[:8]=np.array([np.nan],dtype='<f8').tobytes();dct=dict(rep['arrays']);dct[k]=base64.b64encode(z).decode();bads.append(mutate(s,1,'arrays',dct))
        z=bytearray(base64.b64decode(raw['w']));z[:8]=np.array([np.nan],dtype='<f8').tobytes();bads.append(mutate(s,2,'w',base64.b64encode(z).decode()))
        for bad in bads:reject(a,peer,lambda bad=bad:a.restore(bad));rejections+=1
        r=a.inspect();r['gate']=999;r['lag']=();assert a.snapshot()==s and a.inspect()['gate']!=999 and len(a.inspect()['lag'])==d
        a.set_learning(False);frozen=base(a.snapshot());h=a.parameter_digest();t=a.tick;a.advance(64);query(a,c);r=base(a.snapshot());assert a.parameter_digest()==h and frozen['rng']==r['rng'] and frozen['traces']==r['traces'] and a.tick==t+65
        # Credit: direct equation from captured decision vector and representation code.
        a=NeuroCore(cfg,SEED);b=RelativeCore(cfg,SEED)
        for x in (a,b):
            for j in range(d):obs(x,0,1)
            query(x,c)
        ci,ai,v,*_=b.pending;z=np.asarray(b.rep_pending,dtype=float);v=np.asarray(v,dtype=float);w=b.w.copy();extra=b.extra.copy()
        for x in (a,b):x.advance(8)
        assert not np.array_equal(v,b._v())
        y=2*ai-1;dd=b.d;w[:dd]+=(y*v-w[:dd])/32;w[(ci+1)*dd:(ci+2)*dd]+=(y*v-w[(ci+1)*dd:(ci+2)*dd])/32;extra[0]+=(y*z-extra[0])/32;extra[ci+1]+=(y*z-extra[ci+1])/32
        for x in (a,b):x.feedback(1)
        assert np.array_equal(b.w,w) and np.array_equal(b.extra,extra) and a.snapshot()==b.snapshot();credit.append(d)
    samples=[]
    for i,sha in enumerate(SHA31):samples.append((f'NC31-{i}',json.loads(gzip.decompress(verified(p31/f'case{i}.json.gz',sha)))['final_snapshot']))
    for i,sha in enumerate(SHA40):
        z=json.loads(gzip.decompress(verified(p40/f'pair{i}.json.gz',sha)))
        for j in (0,1):samples.append((f'NC40-{i}-{j}',z['files'][f'serial{i}_{j}.json']['data']['final_snapshot']))
    samples.append(('NC40-stress',verified(p40/'stress_snapshot.json',STRESS_SHA).decode()))
    for label,s in samples:
        cfg=cfg_from(s);a=NeuroCore(cfg,0);b=RelativeCore(cfg,0);a.restore(s);b.restore(s);assert a.snapshot()==b.snapshot()==s
        a.set_learning(True);b.set_learning(True)
        for j in range(16):assert act(a,j)==act(b,j) and a.snapshot()==b.snapshot()
        restored.append([label,digest(s),digest(a.snapshot())])
    # Independent individuals in serial and interleaved event blocks.
    cfg=config(4,6);serial=[];peers=[NeuroCore(cfg,SEED+j) for j in range(2)]
    for j in range(2):
        m=NeuroCore(cfg,SEED+j);actions=[act(m,k+j*11) for k in range(128)];serial.append((actions,m.snapshot()))
    acts=[[],[]]
    for k in range(128):
        for j in ((0,1) if k%2==0 else (1,0)):
            m=peers[j];t=k+j*11
            for f,v in ((0,t%2),(1,(t//2)%2)):obs(m,f,v)
            a=query(m,cfg.cues[t%len(cfg.cues)]);m.advance(8)
            if k==63:
                s=m.snapshot();p=NeuroCore(cfg,0);p.restore(s);assert p.snapshot()==s;peers[j]=m=p
            m.consequence(t%3);m.feedback(t%3-1);acts[j].append(a)
    assert all(acts[j]==serial[j][0] and peers[j].snapshot()==serial[j][1] for j in range(2))
    return dict(status='PASS',api=API_VERSION,configurations=4,parity_decisions=parities,credit=credit,rejections=rejections,nonfinite_rejections=24,compatibility=restored,interleaved_exact=2,certificate=certificate())

def target(l,seq,i,phase):
    if l=='B1':return old.truth(i,0)[3][1]
    return old.target(l,seq,i,phase)
def oldprobe(rng,i,phase):
    return [(l,s,target(l,s,i,phase),L,long) for l,s,y,L,long in old.probe_tape(rng,i,phase) if l in OLD and not(l=='B1' and phase==0)]
def build(i):
    rng=random.Random(SEED+i+1000000);names=list(CONF.cues);rng.shuffle(names);mp=dict(zip(LABELS,names));ev=[]
    for phase in range(3):
        b=112+(i%5)*8;q=448+(i%5)*32
        labs=([l for l in POS for _ in range(64)]+['B0']*b+['P0']*512+['A']*512+['M']*256 if phase==0 else ['B1' if phase==1 else 'B0']*b+[rng.choice(('Q-','Q+')) for _ in range(q)]+['M']*256)
        rng.shuffle(labs)
        for l in labs:
            seq=old.tokens(rng,int(l[1:].split('_')[0])) if l.startswith('T') else old.tokens(rng,8) if l.startswith(('B','P')) else old.longseq(rng)[0]
            noise=l.startswith('B') or l=='A' or l.startswith('Q');zm='p' if l=='P0' else 'r' if l=='A' or l.startswith('Q') else 'n'
            ev.append(('t','old'+str(phase),l,seq,target(l,seq,i,phase),old.tokens(rng,8),rng.random(),int(noise),zm,None))
        ev.append(('o',phase,old.tokens(rng,64),oldprobe(rng,i,phase)))
    perm=list(range(1,7));rng.shuffle(perm);k=2 if i<4 else 3;inds=(perm[:k],perm[k:2*k]);pol=i&1;orient=(i>>1)&1
    def tgt(l,x,phase):
        y=latent(x,inds[phase],pol);return y if l=='S' else y^orient^int(l=='V')
    def event(l,x,phase,stage):
        y=tgt(l,x,phase);return ('t',stage,l,prefix(x),None if l=='S' else y,[(0,rng.randrange(2)) for _ in range(8)],rng.random(),int(l!='S'),'c' if l=='S' else 'n',y if l=='S' else None)
    def source(phase):
        for _ in range(12):
            pats=list(TRAIN);rng.shuffle(pats)
            for x in pats:ev.append(event('S',x,phase,'S'+str(phase)))
    def probe(tag,phase,labels):
        tape=[(l,prefix(x),tgt(l,x,phase)) for x in TEST for l in labels];rng.shuffle(tape);ev.append(('p',tag,old.tokens(rng,64),tape))
    nr=random.Random(SEED+i+3000000)
    for _ in range(512):
        x=nr.choice(TRAIN);seq=[(1,nr.randrange(2))]+[(0,b) for b in reversed(x)];ev.append(('t','noise','V',seq,None,old.tokens(nr,8),nr.random(),0,'c',nr.randrange(2)))
    ev.append(('g','noise_end'));source(0);probe('S0',0,('S',));ev.append(('reset',))
    for x in rng.sample(TRAIN,128):ev.append(event('U',x,0,'U'))
    probe('U',0,('S','U'))
    for j,x in enumerate(rng.sample(TRAIN,128),1):
        ev.append(event('V',x,0,'V'))
        if j in (16,32,64,128):probe('V'+str(j),0,('S','U','V'))
    source(1);probe('S1',1,('S','U','V'));ev.append(('o',2,old.tokens(rng,64),oldprobe(rng,i,2)))
    return mp,inds,ev

def reward_out(e,i,a):
    _,stage,l,seq,y,delay,u,noise,zm,z=e
    r=None if y is None else 2*int(u<(.875 if a==y else .125))-1 if noise else 2*int(a==y)-1
    v=(i+a)%3 if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
    return r,v

def freeze(m,wash):
    m.set_learning(False);p=base(m.snapshot());q=(param(m),p['traces'],p['rng'],m.tick)
    for f,b in wash:obs(m,f,b)
    return q
def guard(m,g):
    p,tr,rng,t=g;s=base(m.snapshot());assert param(m)==p and s['traces']==tr and s['rng']==rng and m.tick>=t+64

def newmetric(records):
    c={}
    for l,y,a,p in records:
        r=c.setdefault(l,[0,0]);r[0]+=int(np.argmax(p)==y if l=='S' else a==y);r[1]+=1
    return {l:a/n for l,(a,n) in c.items()}
def newprobes(m,tape,mp):
    rec=[]
    for l,seq,y in tape:
        for f,b in seq:obs(m,f,b)
        p=list(map(float,m.representation())) if l=='S' else None;a=query(m,mp[l]);rec.append([l,y,a,p])
    return rec

def run_group(i,arms):
    mp,inds,ev=build(i);models={k:NeuroCore(CONF,SEED+i) if k=='FULL' else RelativeCore(CONF,SEED+i,k) for k in arms}
    raw={k:dict(actions=[],rewards=[],outcomes=[],p_h=[],p_opportunity={},old=[],new={},gate_trace=[],source_evidence=[],gate_edges={}) for k in arms}
    for e in ev:
        if e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e
            for k,m in models.items():
                a,h=old.play(m,seq,mp[l]);r,v=reward_out(e,i,a)
                for f,b in delay:obs(m,f,b)
                if v is not None:
                    before=evdiff(m) if stage in ('S0','S1') else None;m.consequence(v)
                    if before is not None:raw[k]['source_evidence'].append([before,evdiff(m)])
                raw[k]['gate_trace'].append(str(gate(m)))
                if zm=='p':
                    raw[k]['p_h'].append(str(h+1));key=f'{h}:{a}';q=raw[k]['p_opportunity'];q[key]=q.get(key,0)+1
                if r is None:m.finish_without_feedback()
                else:m.feedback(r)
                raw[k]['actions'].append(str(a));raw[k]['rewards'].append('n' if r is None else str(r+1));raw[k]['outcomes'].append('n' if v is None else str(v))
        elif e[0]=='reset':
            if 'RESET' in models:models['RESET'].reset_encoder_control()
        elif e[0]=='g':
            for k,m in models.items():raw[k]['gate_edges'][e[1]]=gate(m)
        elif e[0]=='o':
            _,phase,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec,ps=old.probes(m,tape,mp,i);guard(m,g);cnt,pm=old.metrics(rec,ps)
                raw[k]['old'].append(dict(gate=gate(m),counts=cnt,prediction=pm,records=rec,pred_records=ps,parameters=param(m),snapshot_sha=digest(m.snapshot())))
                if len(raw[k]['old'])<4:m.set_learning(True)
        elif e[0]=='p':
            _,tag,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec=newprobes(m,tape,mp);guard(m,g);raw[k]['new'][tag]=dict(records=rec,metrics=newmetric(rec),gate=gate(m),parameters=param(m),snapshot_sha=digest(m.snapshot()));m.set_learning(True)
    for r in raw.values():
        for key in ('actions','rewards','outcomes','p_h','gate_trace'):r[key]=''.join(r[key])
    s=models['FULL'].snapshot() if 'FULL' in models else None
    return dict(case=i,seed=SEED+i,family='XOR' if i<4 else 'MUX',indices=inds,mapping=mp,tape_sha=digest(dump(ev)),arms=raw,final_snapshot=s,final_snapshot_sha=digest(s) if s else None,inspect={k:m.inspect() for k,m in models.items()})

def score(c):
    i=c['case'];d={};want=old.truth(i,2)[0]
    for k,r in c['arms'].items():
        cs=r['old'];op=all(r['p_opportunity'].get(f'{h}:{a}',0)>=24 for h in (-1,1) for a in (0,1))
        def g(prefix,t):return all(v[0]/v[1]>=t for cp in cs for name,v in cp['counts'].items() if name.startswith(prefix))
        v=dict(B=g('B',.875),Tpos=g('T',.95),A=g('A_',.90),Q=g('Q_',.90),M=g('M_',.90),G=[p['gate'] for p in cs]==[old.truth(i,p)[0] for p in (0,1,2,2)],P=op and all(p['prediction']['argmax'] and p['prediction']['brier']<=.05 for p in cs),P_opportunity=op)
        v['R']=all(v.values());x={t:p['metrics'] for t,p in r['new'].items()};curve=[x['V'+str(n)]['V'] for n in (16,32,64,128)]
        v.update(S=x['S0']['S']>=.95 and x['S1']['S']>=.95,U=all(x[t]['U']>=.90 for t in ('U','V16','V32','V64','V128')),V=curve[2]>=.90 and curve[3]>=.90,REORG=x['S1']['U']>=.90 and x['S1']['V']>=.90,K=r['gate_edges']['noise_end']==want and all(r['new'][t]['gate']==want for t in ('S0','S1')),E=len(r['source_evidence'])==4608 and all(a==b for a,b in r['source_evidence']),curve=curve)
        v['F']=all(v[q] for q in ('S','U','V','REORG'));d[k]=v
    f=d['FULL'];tr=all(f['curve'][2]-d[k]['curve'][2]>=.10 for k in ('DIRECT','RESET'));return dict(case=i,family=c['family'],arms=d,TR=tr,J=f['R'] and f['F'] and f['K'] and tr)
def summary(cases):
    rs=[score(c) for c in cases];return dict(cases=len(cases),decisions=sum(len(r['actions']) for c in cases for r in c['arms'].values()),gates={k:{q:sum(x['arms'][k][q] for x in rs) for q in rs[0]['arms'][k] if q!='curve'} for k in ARMS},TR=sum(x['TR'] for x in rs),J=sum(x['J'] for x in rs),J_by_family={f:sum(x['J'] for x in rs if x['family']==f) for f in ('XOR','MUX')},results=rs)

def resources(p40):
    s=verified(p40/'stress_snapshot.json',STRESS_SHA).decode();cfg=cfg_from(s);mem=[]
    for trained in (False,True):
        gc.collect();tracemalloc.start();b=tracemalloc.get_traced_memory()[0];ms=[NeuroCore(cfg,SEED+j) for j in range(128)]
        if trained:
            for m in ms:m.restore(s)
        gc.collect();now,peak=tracemalloc.get_traced_memory();tracemalloc.stop();mem.append(dict(trained=trained,n=128,current_delta=now-b,peak_delta=peak-b,bytes_per_individual=(now-b)/128));del ms
    times=[]
    for rep in range(3):
        ms=[NeuroCore(cfg,SEED+j) for j in range(128)];start=time.perf_counter()
        for j in range(64):
            for m in ms:obs(m,j%2,j%2)
        tick=(time.perf_counter()-start)/(64*128);start=time.perf_counter()
        for j in range(32):
            for m in ms:query(m,cfg.cues[j%24]);m.advance(8);m.consequence(j%3);m.feedback(1 if j%2 else -1)
        times.append([tick,(time.perf_counter()-start)/(32*128)])
    m=NeuroCore(cfg,0);m.restore(s);p=m.inspect();assert p['model_rows']<=192 and p['predictor_rows']<=144
    ti,de=[statistics.median(x[j] for x in times) for j in (0,1)];ok=max(x['bytes_per_individual'] for x in mem)<=512*1024 and len(s.encode())<=256*1024 and ti<=.002 and de<=.020
    return dict(status='PASS' if ok else 'FAIL',memory=mem,latencies=times,tick_s=ti,decision_s=de,snapshot_bytes=len(s.encode()),model_rows=p['model_rows'],predictor_rows=p['predictor_rows'])
def main():
    out=Path(sys.argv[1]);mode=sys.argv[2];start=time.monotonic();out.mkdir(exist_ok=True,parents=True)
    if mode=='fixture':v=fixture(Path(sys.argv[3]),Path(sys.argv[4]));p=out/'fixture.json'
    else:
        assert json.loads((out/'fixture.json').read_text())['status']=='PASS'
        if mode=='resources':v=resources(Path(sys.argv[3]));p=out/'resources.json'
        elif mode=='summary':v=summary([json.loads((out/f'case{i}.json').read_text()) for i in range(8)]);p=out/'summary.json'
        else:
            i=int(mode);grp=sys.argv[3];assert 0<=i<8
            if grp=='merge':
                a=json.loads((out/f'part{i}_full.json').read_text());b=json.loads((out/f'part{i}_controls.json').read_text());assert all(a[k]==b[k] for k in ('case','seed','family','indices','mapping','tape_sha'));assert set(a['arms'])=={'FULL'} and set(b['arms'])=={'DIRECT','RESET'};a['arms'].update(b['arms']);a['inspect'].update(b['inspect']);v=a;p=out/f'case{i}.json'
            else:
                assert grp in ('full','controls');v=run_group(i,('FULL',) if grp=='full' else ('DIRECT','RESET'));p=out/f'part{i}_{grp}.json'
    with p.open('x') as f:f.write(dump(v)+'\n')
    elapsed=time.monotonic()-start;print(mode,round(elapsed,3),'RSS',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
    if mode=='summary':print(dump({k:v[k] for k in ('gates','TR','J','J_by_family','decisions')}),flush=True)
if __name__=='__main__':main()
