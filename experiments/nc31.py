"""NC3.1 paired prospective selector regression, reusing NC3.0 bank."""
import hashlib,itertools,json,random,resource,sys,time
from pathlib import Path
import numpy as np
from neurocore.predictive_core import PredictiveCore,Config,dump,digest
from neurocore.relative_core import RelativeCore,ARMS as KINDS,update,difference,errors
from experiments import nc30 as prev
from neurocore.core_v024 import Core as Base
from experiments import nc24 as old
SEED=20261212031000
OLD=tuple(l for l in old.LABELS if l not in ('T8_1','T8_3','T8_5','T8_7'))
LABELS=OLD+('S','U','V','W');CONF=Config(('left','right'),old.CUES,('a','b'))
PATTERNS=tuple(itertools.product((0,1),repeat=8))
TRAIN=tuple(x for x in PATTERNS if not (x[0] and x[7]));TEST=tuple(x for x in PATTERNS if x[0] and x[7])

def clone(m):
    n=RelativeCore(m.config,0,m.arm);n.restore(m.snapshot());return n

def prefix(x):return [(1,x[0])]+[(0,b) for b in reversed(x)]
def latent(x,ids,polarity):
    if len(ids)==2:y=int(x[ids[0]]==x[ids[1]])
    else:y=x[ids[1]] if x[ids[0]] else x[ids[2]]
    return y^polarity

def preflight():
    from collections import Counter
    a=Counter(x[1:7] for x in TRAIN);b=Counter(x[1:7] for x in TEST)
    assert len(a)==len(b)==64 and set(a.values())=={3} and set(b.values())=={1} and not set(TRAIN)&set(TEST)
    families=(list(itertools.combinations(range(1,7),2)),list(itertools.permutations(range(1,7),3)))
    sizes=[]
    for idsset in families:
        seen={}
        for ids in idsset:
            for pol in (0,1):
                tr=tuple(latent(x,ids,pol) for x in TRAIN);te=tuple(latent(x,ids,pol) for x in TEST)
                assert sum(te)==32 and sum(tr)==96 and (tr not in seen or seen[tr]==te)
                seen[tr]=te
                if len(ids)==2:
                    for rest in itertools.product((0,1),repeat=4):
                        z=[1]*8
                        for j,v in zip([j for j in range(1,7) if j not in ids],rest):z[j]=v
                        ys=[]
                        for c,d in itertools.product((0,1),repeat=2):z[ids[0]]=c;z[ids[1]]=d;ys.append(latent(z,ids,pol))
                        assert ys[0]==ys[3]!=ys[1]==ys[2]
                else:
                    ys=[];z=[1]*8
                    for sel,d in itertools.product((0,1),repeat=2):z[ids[0]]=sel;z[ids[1]]=d;z[ids[2]]=1-d;ys.append(latent(z,ids,pol))
                    assert ys[0]==ys[3]!=ys[1]==ys[2]
        sizes.append(len(seen))
    return dict(train=len(TRAIN),heldout=len(TEST),coverage='3:1 for every 6-bit relevant vector',identifiable_function_counts=sizes,affine_ceiling=[.75,.875],expected_64=.75*(1-(31/32)**64),status='PASS')

def fixture():
    legacy=prev.fixture()
    for d in (-1.,-.25,0.,.25,1.):
        losses=[1+d/2,1-d/2];v=losses[:]
        for _ in range(4096):v=update(v,0.)
        assert v==losses and update(v,None)==losses
    for sign in (-1,1):
        v=[1+sign/2,1-sign/2]
        for _ in range(64):v=update(v,-sign*.25)
        assert difference(v)==0
        v=update(v,-sign*.25);assert sign*difference(v)<0
        for _ in range(512):v=update(v,-sign*2)
        assert difference(v)==-sign
    a,b=RelativeCore(CONF,31),RelativeCore(CONF,31,'RESET')
    for j in range(128):
        for m in (a,b):old.obs(m,j%2,(j//2)%2)
        c=CONF.cues[j%24];assert old.query(a,c)==old.query(b,c)
        for m in (a,b):old.obs(m,(j+1)%2,j%2);m.consequence(j%3);m.feedback(j%3-1)
        assert a.losses==b.losses and a.memory_values()==b.memory_values() and np.array_equal(a.W,b.W) and np.array_equal(a.w,b.w)
    for arm in KINDS:
        cfg=Config(('F','G'),('ask','other'),('x','y'),2);m=RelativeCore(cfg,19,arm);old.obs(m,0,1);old.obs(m,1,0);old.query(m,'ask');s=m.snapshot();n=clone(m);assert n.snapshot()==s;m.feedback(None);assert m.snapshot()==s
        for x in (m,n):x.consequence(1);x.feedback(0)
        assert m.snapshot()==n.snapshot();s=m.snapshot();assert clone(m).snapshot()==s
        bad=json.loads(s);bad['payload']['window']=[3.];bad['sha256']=digest(dump(bad['payload']))
        for v in (s[:-1]+'!',dump(bad),RelativeCore(CONF,19,arm).snapshot()):
            try:m.restore(v)
            except (ValueError,TypeError,KeyError):pass
            else:raise AssertionError('invalid snapshot')
            assert m.snapshot()==s
        m.set_learning(False);pa=m.parameters();rs=m.rng.getstate();tr=list(m.traces);old.obs(m,m.gate(),1)
        for j in range(64):old.obs(m,1-m.gate(),j%2)
        assert m.memory_values()[1]==1 and m.parameters()==pa and m.rng.getstate()==rs and m.traces==tr
    # Integration of equal predictions with stochastic outcomes and an established preference.
    m=RelativeCore(CONF,13);m.losses=[1.5,.5]
    for j in range(128):
        bit=j%2;old.obs(m,0,bit);old.obs(m,1,bit);old.query(m,CONF.cues[0]);m.consequence((j//3)%2);m.finish_without_feedback();assert m.losses==[1.5,.5]
    return dict(status='PASS',legacy=legacy,neutral_steps=4096,reversal_steps=65,parity_events=128,integrated_equal_events=128,configurations=2,arms=list(KINDS))

def build(i):
    rng=random.Random(SEED+i+1000000);cues=list(CONF.cues);rng.shuffle(cues);mapping=dict(zip(LABELS,cues));ev=[]
    for phase in range(3):
        for l,seq,y,delay,u in old.train_tape(rng,i,phase):
            if l not in OLD:continue
            noise=l.startswith('B') or l=='A' or l.startswith('Q')
            zm='p' if l.startswith('P') else 'r' if l=='A' or l.startswith('Q') else 'n'
            ev.append(('t','old'+str(phase),l,seq,y,delay,u,int(noise),zm,None))
        ev.append(('o',phase,old.tokens(rng,64),[x for x in old.probe_tape(rng,i,phase) if x[0] in OLD]))
    perm=list(range(1,7));rng.shuffle(perm);k=2 if i<4 else 3;inds=(perm[:k],perm[k:2*k]);pol=i&1;orient=(i>>1)&1;const=i&1
    def target(l,x,phase):
        y=latent(x,inds[phase],pol)
        return y if l=='S' else (y^orient) if l=='U' else (y^orient^1) if l=='V' else const
    def event(l,x,phase,stage):
        y=target(l,x,phase)
        return ('t',stage,l,prefix(x),None if l=='S' else y,[(0,rng.randrange(2)) for _ in range(8)],rng.random(),int(l!='S'),'c' if l=='S' else 'n',y if l=='S' else None)
    def source(phase):
        for _ in range(12):
            pats=list(TRAIN);rng.shuffle(pats)
            for x in pats:ev.append(event('S',x,phase,'S'+str(phase)))
    def probe(tag,phase,labels):
        tape=[(l,prefix(x),target(l,x,phase)) for x in TEST for l in labels];rng.shuffle(tape)
        ev.append(('p',tag,old.tokens(rng,64),tape))
    nr=random.Random(SEED+i+3000000)
    for _ in range(512):
        x=nr.choice(TRAIN);seq=[(1,nr.randrange(2))]+[(0,b) for b in reversed(x)]
        ev.append(('t','noise','W',seq,None,[(nr.randrange(2),nr.randrange(2)) for _ in range(8)],nr.random(),0,'c',nr.randrange(2)))
    ev.append(('g','noise_end'))
    source(0);probe('S0',0,('S',));ev.append(('reset',))
    pats={l:rng.sample(TRAIN,128) for l in ('U','W')};labs=['U','W']*128;rng.shuffle(labs)
    for l in labs:ev.append(event(l,pats[l].pop(),0,'UW'))
    probe('UW',0,('S','U','W'));pats=rng.sample(TRAIN,128)
    for j,x in enumerate(pats,1):
        ev.append(event('V',x,0,'V'))
        if j in (16,32,64,128):probe('V'+str(j),0,('S','U','V','W'))
    source(1);probe('S1',1,('S','U','V','W'))
    ev.append(('o',2,old.tokens(rng,64),[x for x in old.probe_tape(rng,i,2) if x[0] in OLD]))
    return mapping,inds,ev

def reward_out(e,i,a):
    _,stage,l,seq,y,delay,u,noise,zm,z=e
    r=None if y is None else 2*int(u<(.875 if a==y else .125))-1 if noise else 2*int(a==y)-1
    v=old.consequence_p(l,i,a) if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
    return r,v

def freeze(m,wash):
    m.set_learning(False);p=m.parameters();tr=list(m.traces);rng=m.rng.getstate();tick=m.tick
    for f,b in wash:old.obs(m,f,b)
    return p,tr,rng,tick

def guard(m,g):
    p,tr,rng,tick=g;assert m.parameters()==p and m.traces==tr and m.rng.getstate()==rng and m.tick>=tick+64

def newprobes(m,tape,mapping,only=None):
    rs=[]
    for l,seq,y in tape:
        if only and l!=only:continue
        for f,b in seq:old.obs(m,f,b)
        p=m.representation().tolist() if l=='S' else None
        a=old.query(m,mapping[l]);rs.append([l,y,a,p])
    return rs

def newmetric(records):
    z={}
    for l,y,a,p in records:
        if l not in z:z[l]=[0,0]
        z[l][0]+=int(np.argmax(p)==y if l=='S' else a==y);z[l][1]+=1
    return {k:v[0]/v[1] for k,v in z.items()}

def run_case(i):
    mapping,inds,ev=build(i);models={k:RelativeCore(CONF,SEED+i,k) for k in KINDS};raw={k:dict(actions=[],rewards=[],outcomes=[],p_h=[],p_opportunity={},old=[],new={},gate_trace=[],loss_edges={},source_equal=[0,0,0]) for k in KINDS};ca={};cm={};cg={}
    for e in ev:
        if e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e
            for k,m in models.items():
                a,h=old.play(m,seq,mapping[l]);r,v=reward_out(e,i,a)
                for f,b in delay:old.obs(m,f,b)
                if v is not None:
                    before=m.losses[:];delta=errors(m,v);m.consequence(v)
                    if stage in ('S0','S1') and delta is not None:
                        zc=raw[k]['source_equal'];zc[0]+=1;zc[1]+=int(delta==0);zc[2]+=int(delta==0 and m.losses==before)
                raw[k]['gate_trace'].append(str(m.gate()))
                if zm=='p':
                    raw[k]['p_h'].append(str(h+1));key=f'{l}:{h}:{a}';d=raw[k]['p_opportunity'];d[key]=d.get(key,0)+1
                if r is None:m.finish_without_feedback()
                else:m.feedback(r)
                raw[k]['actions'].append(str(a));raw[k]['rewards'].append('n' if r is None else str(r+1));raw[k]['outcomes'].append('n' if v is None else str(v))
        elif e[0]=='reset':models['RESET'].reset_encoder_control()
        elif e[0]=='g':
            for k,m in models.items():raw[k]['loss_edges'][e[1]]=m.losses[:]
        elif e[0]=='o':
            _,phase,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec,ps=old.probes(m,tape,mapping,i);guard(m,g);cnt,pm=old.metrics(rec,ps)
                raw[k]['old'].append(dict(gate=m.gate(),losses=m.losses[:],counts=cnt,prediction=pm,records=rec,pred_records=ps,parameters=m.parameters(),snapshot_sha=digest(m.snapshot())))
                if len(raw[k]['old'])==4 and k=='FULL':
                    s=m.snapshot();p=m.parameters()
                    for name,les in [('base',None),('sham',None),('latch','latch'),('delay','delay')]:
                        peer=clone(m);rs,_=old.probes(peer,tape,mapping,i,lesion=les,only_m=True);assert peer.parameters()==p
                        cm[name]=dict(records=rs,accuracy=sum(x[3]==x[4] for x in rs)/len(rs))
                    assert cm['base']==cm['sham'] and m.snapshot()==s
                    for name,swap in [('base',False),('sham',False),('swap',True)]:
                        peer=clone(m)
                        if swap:peer.losses=peer.losses[::-1]
                        after=peer.parameters();rs,_=old.probes(peer,tape,mapping,i,only_m=True);assert peer.parameters()==after
                        cg[name]=dict(records=rs,accuracy=sum(x[3]==x[4] for x in rs)/len(rs))
                    assert cg['base']==cg['sham'] and m.snapshot()==s
                if len(raw[k]['old'])<4:m.set_learning(True)
        elif e[0]=='p':
            _,tag,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec=newprobes(m,tape,mapping);guard(m,g)
                raw[k]['new'][tag]=dict(records=rec,metrics=newmetric(rec),gate=m.gate(),losses=m.losses[:],parameters=m.parameters(),snapshot_sha=digest(m.snapshot()))
                if tag=='V128' and k=='FULL':
                    s=m.snapshot();p=m.parameters()
                    for name,off in [('base',False),('sham',False),('zero_z',True)]:
                        peer=clone(m);peer.ablate=off;rs=newprobes(peer,tape,mapping,only='V');assert peer.parameters()==p
                        ca[name]=dict(records=rs,accuracy=newmetric(rs)['V'])
                    assert ca['base']==ca['sham'] and m.snapshot()==s
                m.set_learning(True)
    for r in raw.values():
        for key in ('actions','rewards','outcomes','p_h','gate_trace'):r[key]=''.join(r[key])
    s=models['FULL'].snapshot();return dict(case=i,seed=SEED+i,family='XOR' if i<4 else 'MUX',indices=inds,mapping=mapping,tape_sha=digest(dump(ev)),arms=raw,causal=ca,causal_memory=cm,causal_gate=cg,final_snapshot=s,final_snapshot_sha=digest(s),inspect={k:m.inspect() for k,m in models.items()})

def oldgate(r,i):
    cs=r['old'];op=all(r['p_opportunity'].get(f'{l}:{h}:{a}',0)>=24 for l in ('P0','P1') for h in (-1,1) for a in (0,1))
    def g(prefix,t):return all(v[0]/v[1]>=t for cp in cs for k,v in cp['counts'].items() if k.startswith(prefix) and not(prefix in ('A_','Q_') and '_long_' in k))
    return dict(B=g('B',.875),Tpos=g('T',.95),A=g('A_',.90),Q=g('Q_',.90),M=g('M_',.90),G=[cp['gate'] for cp in cs]==[old.truth(i,p)[0] for p in (0,1,2,2)],P=op and all(cp['prediction']['argmax'] and cp['prediction']['brier']<=.05 for cp in cs),P_opportunity=op)

def score(c):
    rs={};oldr={};curve={};n=c['arms']
    for k,r in n.items():
        x={t:p['metrics'] for t,p in r['new'].items()};y={t:x[t]['V'] for t in ('V16','V32','V64','V128')};curve[k]=y
        z=dict(E=x['S0']['S']>=.95 and x['S1']['S']>=.95,U=all(x[t]['U']>=.90 for t in ('UW','V16','V32','V64','V128')),W=all(x[t]['W']>=.875 for t in ('UW','V16','V32','V64','V128','S1')),V=x['V64']['V']>=.90 and x['V128']['V']>=.90,REORG=x['S1']['U']>=.90 and x['S1']['V']>=.90)
        z['F_no_contrast']=all(z.values());rs[k]=z;v=oldgate(r,c['case']);v['R']=all(v.values());oldr[k]=v
    tr=curve['FULL']['V64']-curve['DIRECT']['V64']>=.10 and curve['FULL']['V64']-curve['RESET']['V64']>=.10
    ca=c['causal'];cm=c['causal_memory'];C=ca['base']['accuracy']-ca['zero_z']['accuracy']>=.10 and ca['base']==ca['sham'];M=cm['base']['accuracy']>=.90 and all(cm['base']['accuracy']-cm[k]['accuracy']>=.30 for k in ('latch','delay')) and cm['base']==cm['sham']
    cg=c['causal_gate'];G=cg['base']['accuracy']>=.90 and cg['base']['accuracy']-cg['swap']['accuracy']>=.30 and cg['base']==cg['sham']
    wanted=old.truth(c['case'],2)[0];K={};E={}
    for k,r in n.items():
        l=r['loss_edges']['noise_end'];K[k]=r['old'][2]['gate']==wanted and int(l[1]<l[0])==wanted and all(r['new'][t]['gate']==wanted for t in ('S0','S1'))
        z=r['source_equal'];E[k]=z[0]>0 and z[0]==z[1]==z[2]
    F=rs['FULL']['F_no_contrast'] and tr and C
    return dict(case=c['case'],family=c['family'],new=rs,old=oldr,curve=curve,TR=tr,C=C,F=F,M_causal=M,G=G,K=K,E=E,J=F and oldr['FULL']['R'] and M and K['FULL'] and G and E['FULL'],causal={k:v['accuracy'] for k,v in ca.items()},memory_causal={k:v['accuracy'] for k,v in cm.items()},gate_causal={k:v['accuracy'] for k,v in cg.items()})

def summary(cases):
    rs=[score(c) for c in cases];return dict(cases=len(cases),arms=list(KINDS),decisions=sum(len(r['actions']) for c in cases for r in c['arms'].values()),gates={k:{q:sum(x['new'][k][q] for x in rs) for q in rs[0]['new'][k]} for k in KINDS},regression={k:{q:sum(x['old'][k][q] for x in rs) for q in rs[0]['old'][k]} for k in KINDS},primary={q:sum(x[q] for x in rs) for q in ('TR','C','F','M_causal','G','J')},K={k:sum(x['K'][k] for x in rs) for k in KINDS},E={k:sum(x['E'][k] for x in rs) for k in KINDS},F_by_family={f:sum(x['F'] for x in rs if x['family']==f) for f in ('XOR','MUX')},results=rs)

def main():
    out=Path(sys.argv[1]);mode=sys.argv[2];t=time.monotonic()
    if mode=='fixture':out.mkdir(parents=True,exist_ok=False);p=out/'fixture.json';v=fixture()
    elif mode=='summary':p=out/'summary.json';v=summary([json.loads((out/f'case{i}.json').read_text()) for i in range(8)])
    else:
        i=int(mode);assert 0<=i<8 and json.loads((out/'fixture.json').read_text())['status']=='PASS';p=out/f'case{i}.json';assert not p.exists();v=run_case(i)
    with p.open('x') as f:f.write(dump(v)+'\n')
    print(mode,'wall',round(time.monotonic()-t,3),'rss_kib',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
    if mode=='summary':print(dump({k:v[k] for k in ('gates','regression','primary','F_by_family','decisions')}),flush=True)
if __name__=='__main__':main()
