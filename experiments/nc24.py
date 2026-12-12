"""NC2.4 prospective mixed bank; opaque cue permutation, paired exogenous tapes."""
import hashlib,itertools,json,random,sys,time,resource
from pathlib import Path
import numpy as np
from neurocore.core_v024 import Core,Config,MODES,dump,digest

SEED=20261212024000
POS=tuple((n,q) for n in (2,4,8) for q in range(n));CUES=tuple('cue-'+str(i) for i in range(24))
LABELS=tuple('T%d_%d'%x for x in POS)+tuple('B'+str(i) for i in range(4))+('P0','P1','A','Q-','Q+','M')
LENS=(16,32,64)
CONF=Config(('left','right'),CUES,('a','b'))

def obs(m,f,b):m.observe(('token',m.config.families[f],b),m.tick+1)
def query(m,c):m.observe(('cue',c),m.tick+1);return m.config.actions.index(m.decide())
def clone(m):n=Core(m.config,0,m.mode);n.restore(m.snapshot());return n

def fixture():
    m,n,o=Core(CONF,11),Core(CONF,11,'LATE'),Core(CONF,11,'RLS')
    m.set_learning(False);n.set_learning(False);o.set_learning(False)
    for bits in itertools.product((0,1),repeat=8):
        for b in bits:
            obs(m,0,b);obs(n,0,b);obs(o,0,b);assert m.memory_values()==n.memory_values()==o.memory_values()
        assert m.memory_values()[0]==tuple(2*b-1 for b in reversed(bits))
        assert query(m,CUES[0])==query(n,CUES[0])==query(o,CUES[0]);assert m.memory_values()==n.memory_values()==o.memory_values()
    for j in range(128):
        if j%11==0:
            m.losses=[.1,.9] if (j//11)%2==0 else [.9,.1];n.losses=m.losses[:];o.losses=m.losses[:]
        if j%5==0:m.advance();n.advance();o.advance()
        else:obs(m,j%2,(j//2)%2);obs(n,j%2,(j//2)%2);obs(o,j%2,(j//2)%2)
        assert m.memory_values()==n.memory_values()==o.memory_values() and m.tick==n.tick==o.tick and m.state.tick==2*m.tick
    small=Config(('F','G'),('ask','other'),('x','y'),2);m=Core(small,19);obs(m,0,1);m.set_learning(False);p=m.parameters();tr=list(m.traces);rs=m.rng.getstate();t=m.tick
    for j in range(64):obs(m,1,j%2)
    assert m.memory_values()[1]==1 and m.tick==t+64 and m.parameters()==p and m.traces==tr and m.rng.getstate()==rs
    obs(m,0,0);assert m.memory_values()[1]==-1
    query(m,'ask');assert m.pending is None and m.parameters()==p
    m.set_learning(True);query(m,'ask');m.consequence(1);obs(m,1,0);s=m.snapshot();n=clone(m);assert n.snapshot()==s
    m.feedback(None);assert m.snapshot()==s
    for ev in (('cue','other'),('token','F',3)):
        try:m.observe(ev,m.tick+1)
        except ValueError:pass
        else:raise AssertionError('accepted invalid event')
        assert m.snapshot()==s
    for a in (m,n):obs(a,0,1);a.feedback(0)
    assert m.snapshot()==n.snapshot() and m.pending is None
    s=m.snapshot();assert clone(m).snapshot()==s
    for bad in (s[:-1]+'!',Core(CONF,3).snapshot()):
        try:m.restore(bad)
        except (ValueError,KeyError,TypeError):pass
        else:raise AssertionError('accepted incompatible snapshot')
        assert m.snapshot()==s
    query(m,'other');p=m.parameters();m.finish_without_feedback();assert m.parameters()==p and m.pending is None and n.snapshot()==s
    m.set_learning(False);m.observe(('cue','ask'),m.tick+1);z=clone(m);assert z.snapshot()==m.snapshot() and z.decide()==m.decide()
    p=m.parameters();h=m.memory_values()[1];assert h!=0;n=clone(m);n.lesion('delay');assert n.memory_values()[1]==h and n.memory_values()[0]==(-1,-1) and n.parameters()==p
    n=clone(m);l=m.memory_values()[0];n.lesion('latch');assert n.memory_values()==(l,0) and n.parameters()==p
    z=Core(small,21);obs(z,0,1);query(z,'ask');c,a,v,*_=z.pending;z.feedback(1);d=z.d;assert np.array_equal(z.w[:d],np.array(v)*(2*a-1)/32) and np.array_equal(z.w[d:2*d],z.w[:d]) and not z.w[2*d:].any() and z.P.size==0
    return dict(status='PASS',prefix_patterns=256,parity_events=128,ignored_tokens=64,configurations=2,reader_bytes=Core(CONF,0).inspect()['reader_bytes'],snapshot_small_bytes=len(s.encode()),snapshot_full_bytes=len(Core(CONF,0).snapshot().encode()),neurons=Core(CONF,0).inspect()['neurons'],synapses=Core(CONF,0).inspect()['synapses'])

def tokens(g,n):return [(g.randrange(2),g.randrange(2)) for _ in range(n)]
def cue_map(g):
    x=list(CUES);g.shuffle(x);return dict(zip(LABELS,x))
def phase_labels(g,i,phase):
    b=112+(i%5)*8;q=448+(i%5)*32
    if phase==0:labels=[l for l in LABELS[:14] for _ in range(64)]+['B0','B1']*b+['P0','P1']*512+['A']*512+['M']*256
    else:labels=['B2','B3']*b if phase==1 else ['B0','B1']*b;labels += [g.choice(('Q-','Q+')) for _ in range(q)]+['M']*256
    g.shuffle(labels);return labels

def truth(i,phase):
    g=i&1 if phase<2 else 1-(i&1);sa=1 if i&2 else -1;sb=(1 if i&4 else -1)*(1 if phase<2 else -1)
    bm=[(i>>j)&1 for j in range(3)]+[i.bit_count()%2]
    if phase==2:bm[0]^=1;bm[1]^=1
    return g,sa,sb,bm

def longseq(g,L=None,d=None,b=None,last=None,suffix=None):
    L=g.choice(LENS) if L is None else L;d=g.randrange(2) if d is None else d;b=[g.randrange(2),g.randrange(2)] if b is None else list(b)
    p=[(0,b[0]),(1,b[1])];g.shuffle(p)
    if suffix is None:suffix=[(d,g.randrange(2)) for _ in range(L-2)]
    last=[g.randrange(2),g.randrange(2)] if last is None else list(last)
    return p+list(suffix)+[(d,x) for x in last],L,d

def target(label,seq,i,phase):
    g,sa,sb,bm=truth(i,phase)
    if label.startswith('T'):
        n,q=map(int,label[1:].split('_'));return seq[-n+q][1]
    if label.startswith('B'):return bm[int(label[1:])]
    if label.startswith('P'):return None
    h=2*next(b for f,b in reversed(seq) if f==g)-1
    if label=='A':x=sa*h
    elif label=='M':x=h*(2*seq[-2][1]-1)
    else:x=sb*h*(1 if label=='Q+' else -1)
    return int(x>0)

def consequence_p(label,i,a):return (i+int(label[1:])+a)%3

def train_tape(g,i,phase):
    for l in phase_labels(g,i,phase):
        if l.startswith('T'):seq=tokens(g,int(l[1:].split('_')[0]))
        elif l.startswith(('B','P')):seq=tokens(g,8)
        else:seq,_,_=longseq(g)
        yield l,seq,target(l,seq,i,phase),tokens(g,8),g.random()

def probe_tape(g,i,phase):
    out=[];gs=truth(i,phase)[0]
    for l in LABELS[:14]:
        n=int(l[1:].split('_')[0]);
        for _ in range(8):
            seq=tokens(g,n)
            for s in (seq,[(f,1-b) for f,b in seq]):out.append((l,s,target(l,s,i,phase),0,False))
    for l in ('B0','B1') if phase==0 else ('B0','B1','B2','B3'):
        for _ in range(8):
            seq=tokens(g,8)
            for s in (seq,[(f,1-b) for f,b in seq]):out.append((l,s,target(l,s,i,phase),0,False))
    for l in ('P0','P1'):
        for b in (0,1):out.append((l,[(0,b),(1,b)],None,0,False))
    labels=('A','M') if phase==0 else ('A','Q-','Q+','M')
    for L,d,last in itertools.product(LENS,(0,1),itertools.product((0,1),repeat=2)):
        suff=[(d,g.randrange(2)) for _ in range(L-2)]
        for b in itertools.product((0,1),repeat=2):
            seq,_,_=longseq(g,L,d,b,last,suff)
            for l in labels:out.append((l,seq,target(l,seq,i,phase),L,d!=gs))
    g.shuffle(out);return out

def play(m,seq,c,lesion=None):
    for f,b in seq:obs(m,f,b)
    if lesion:m.lesion(lesion)
    h=m.memory_values()[1]
    return query(m,c),h

def probes(m,tape,mapping,i,lesion=None,only_m=False):
    r=[];p=[]
    for l,seq,y,L,long in tape:
        if only_m and (l!='M' or not long):continue
        if l.startswith('P'):
            for f,b in seq:obs(m,f,b)
            h=m.memory_values()[1]
            for a in (0,1):
                v=m.predict(mapping[l],m.config.actions[a]);z=consequence_p(l,i,a)
                p.append([l,h,a,z,list(v)])
            query(m,mapping[l]);continue
        a,_=play(m,seq,mapping[l],lesion);r.append([l,L,int(long),a,y])
    return r,p

def metrics(records,p):
    counts={}
    def add(key,r):
        if key not in counts:counts[key]=[0,0]
        counts[key][0]+=int(r[3]==r[4]);counts[key][1]+=1
    for r in records:
        l,L,long,_,_=r
        if l.startswith('T'):add('T'+l[1:].split('_')[0],r)
        elif l.startswith('B'):add(l,r)
        else:
            k='Q' if l.startswith('Q') else l
            if k!='M':add(k+'_all',r);add(k+'_'+str(L),r)
            if long:add(k+'_long',r);add(k+'_long_'+str(L),r)
    pe=sum(sum((v[j]-(j==y))**2 for j in range(3)) for _,_,_,y,v in p)/len(p) if p else None
    return counts,dict(brier=pe,argmax=all(max(range(3),key=lambda j:v[j])==y for _,_,_,y,v in p),n=len(p))

def run_case(i):
    seed=SEED+i;g=random.Random(seed+1000000);mapping=cue_map(g);models={k:Core(CONF,seed,k) for k in MODES};raw={k:dict(actions=[],rewards=[],outcomes=[],checkpoints=[],p_opportunity={},p_h=[]) for k in MODES};th=hashlib.sha256()
    for phase in range(3):
        for l,seq,y,delay,u in train_tape(g,i,phase):
            th.update(dump([l,seq,y,delay,u]).encode())
            for k,m in models.items():
                a,h=play(m,seq,mapping[l]);r=None if y is None else 2*int(u<(.875 if a==y else .125))-1 if l.startswith('B') or l=='A' or l.startswith('Q') else 2*int(a==y)-1
                z=consequence_p(l,i,a) if l.startswith('P') else (r+1)//2 if l=='A' or l.startswith('Q') else None
                for f,b in delay:obs(m,f,b)
                if z is not None:m.consequence(z)
                if r is None:
                    raw[k]['p_h'].append(h);key=f'{l}:{h}:{a}';raw[k]['p_opportunity'][key]=raw[k]['p_opportunity'].get(key,0)+1;m.finish_without_feedback()
                else:m.feedback(r)
                raw[k]['actions'].append(a);raw[k]['rewards'].append(r);raw[k]['outcomes'].append(z)
        wash=tokens(g,64);tape=probe_tape(g,i,phase);th.update(dump([wash,tape]).encode())
        for k,m in models.items():
            m.set_learning(False);p=m.parameters();tr=list(m.traces);rng=m.rng.getstate();tick=m.tick
            for f,b in wash:obs(m,f,b)
            rec,ps=probes(m,tape,mapping,i);assert m.parameters()==p and m.traces==tr and m.rng.getstate()==rng and m.tick>tick+64
            counts,pm=metrics(rec,ps)
            raw[k]['checkpoints'].append(dict(gate=m.gate(),losses=m.losses[:],counts=counts,prediction=pm,records=rec,pred_records=ps,parameters=p,snapshot_sha=digest(m.snapshot()),inspect=m.inspect()))
            if phase<2:m.set_learning(True)
    m=models['FULL'];s=m.snapshot();p=m.parameters();ca={}
    for name,les in [('base',None),('sham',None),('latch','latch'),('delay','delay')]:
        peer=clone(m);r,_=probes(peer,tape,mapping,i,lesion=les,only_m=True);assert peer.parameters()==p
        ca[name]=dict(records=r,accuracy=sum(x[3]==x[4] for x in r)/len(r),snapshot_sha=digest(peer.snapshot()))
    assert ca['base']==ca['sham'] and m.snapshot()==s
    return dict(case=i,seed=seed,mapping=mapping,tape_sha=th.hexdigest(),arms=raw,causal=ca,final_full_snapshot_sha=digest(s),final_full_snapshot=s)

def score(c):
    def acc(x):return x[0]/x[1]
    results={}
    for k,r in c['arms'].items():
        cs=r['checkpoints'];p_op=r['p_opportunity'];hs=(0,) if k=='REACT' else (-1,1)
        op=all(p_op.get(f'{l}:{h}:{a}',0)>=24 for l in ('P0','P1') for h in hs for a in (0,1))
        def gate(prefix,threshold):return all(acc(v)>=threshold for cp in cs for key,v in cp['counts'].items() if key.startswith(prefix) and not (prefix in ('A_','Q_') and '_long_' in key))
        result=dict(B=gate('B',.875),Tpos=gate('T',.95),A=gate('A_',.90),Q=gate('Q_',.90),M=gate('M_',.90),G=[x['gate'] for x in cs]==[truth(c['case'],p)[0] for p in range(3)],P=op and all(x['prediction']['argmax'] and x['prediction']['brier']<=.05 for x in cs),P_opportunity=op)
        result['J']=all(result.values());results[k]=result
    ca=c['causal'];cc=ca['base']['accuracy'];C=all(cc-ca[k]['accuracy']>=.30 for k in ('latch','delay')) and ca['base']==ca['sham']
    def posacc(k):
        z=[v for key,v in c['arms'][k]['checkpoints'][-1]['counts'].items() if key.startswith('T')];return sum(v[0] for v in z)/sum(v[1] for v in z)
    D=posacc('FULL')-posacc('LATE')>=.30
    return dict(case=c['case'],arms=results,C=C,D=D,pos_delta=posacc('FULL')-posacc('LATE'),causal={k:v['accuracy'] for k,v in ca.items()})

def summarize(cases):
    rs=[score(c) for c in cases];return dict(cases=len(cases),arms=list(MODES),decisions=sum(len(a['actions']) for c in cases for a in c['arms'].values()),gates={k:{v:sum(r['arms'][k][v] for r in rs) for v in rs[0]['arms'][k]} for k in MODES},C=sum(r['C'] for r in rs),D=sum(r['D'] for r in rs),results=rs)

def main():
    out=Path(sys.argv[1]);mode=sys.argv[2];start=time.monotonic()
    if mode=='fixture':
        out.mkdir(parents=True,exist_ok=False);p=out/'fixture.json';v=fixture()
    elif mode=='summary':
        p=out/'summary.json';v=summarize([json.loads((out/f'case{i}.json').read_text()) for i in range(8)])
    else:
        i=int(mode);assert 0<=i<8 and json.loads((out/'fixture.json').read_text())['status']=='PASS';p=out/f'case{i}.json';assert not p.exists();v=run_case(i)
    with p.open('x') as f:f.write(dump(v)+'\n')
    print(mode,'wall',round(time.monotonic()-start,3),'rss_kib',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
    if mode=='summary':print(dump(v['gates']),v['C'],v['D'],flush=True)
if __name__=='__main__':main()
