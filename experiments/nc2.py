"""NC2 experimental temporal profile: E01 delay state and adapted R0 RLS."""
import hashlib, json, random, sys, time, resource, zlib, base64
from itertools import product
from pathlib import Path
import numpy as np
from inherited.experiments.neurolab.kernel import Brain, BrainState, NeuronSpec, SynapseSpec, NeuronState

MODES=('FULL','BUF','REACT','LATE','FIX','NULL')
A=tuple((n,q) for n in (2,4,8) for q in range(n))
N=18

def dump(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(x):return hashlib.sha256(x.encode()).hexdigest()
def need(ok):
    if not ok:raise ValueError('invalid state/event')
def tup(x):return tuple(tup(v) for v in x) if isinstance(x,list) else x

def make():
    ns=[NeuronSpec('X',kind='input',decay=255)]+[NeuronSpec('H'+str(i),decay=255) for i in range(8)]
    ss=[SynapseSpec('X' if i==0 else 'H'+str(i-1),'H'+str(i),255) for i in range(8)]
    return Brain(ns,ss)

class TemporalProfile:
    def __init__(self,mode,seed):
        need(mode in MODES and type(seed) is int)
        self.mode=mode;self.net=make();self.state=self.net.initial();self.buf=(0,)*8;self.last=0;self.tick=0
        self.rng=random.Random(seed);self.w=np.zeros((N,9));self.P=np.tile(np.eye(9)*10,(N,1,1));self.pending=None;self.learning=True
    def observe(self,b):
        need(type(b) is int and b in (0,1))
        if self.mode=='BUF':self.buf=(self.last,*self.buf[:7]);self.last=b
        else:self.state=self.net.step(self.state,{'X':255*b})
        self.tick+=1
    def phi(self):
        if self.mode=='REACT':return np.array([1.]+[0.]*8)
        bits=self.buf if self.mode=='BUF' else tuple(self.state.neurons['H'+str(i)].output//255 for i in range(8))
        return np.array([1.]+[float(2*b-1) for b in bits])
    def query(self,c):
        need(type(c) is int and 0<=c<N and self.pending is None)
        self.observe(0);x=self.phi();score=float(self.w[c]@x);need(np.isfinite(score))
        a=int(score>1e-10)
        if self.learning:
            u,v=self.rng.random(),self.rng.random();a=int(v>=.5) if u<.25 else a
            self.pending=(c,a,x)
        return a
    def feedback(self,r=None):
        if r is None:return
        need(self.learning and self.pending is not None and type(r) is int and r in (-1,0,1))
        c,a,x=self.pending
        if self.mode=='LATE':x=self.phi()
        if self.mode!='FIX':
            w,P=self.w[c],self.P[c];v=P@x;den=.995+x@v;need(np.isfinite(den) and den>0)
            k=v/den;wn=w+k*((2*a-1)*r-w@x);pn=(P-np.outer(k,v))/.995;pn=(pn+pn.T)*.5
            need(np.isfinite(wn).all() and np.isfinite(pn).all());self.w[c]=wn;self.P[c]=pn
        self.pending=None
    def finish_without_feedback(self):
        need(self.pending is not None);self.pending=None
    def set_learning(self,b):
        need(type(b) is bool and self.pending is None);self.learning=b
    def parameters(self):return sha(dump([self.w.tolist(),self.P.tolist()]))
    def snapshot(self):
        p={'version':'NC2-exp1','mode':self.mode,'configuration':self.net.configuration_hash,'tick':self.tick,'kernel':None if self.mode=='BUF' else self.net.checkpoint(self.state),'buf':self.buf if self.mode=='BUF' else None,'last':self.last if self.mode=='BUF' else None,'w':self.w.tolist(),'P':self.P.tolist(),'rng':self.rng.getstate(),'pending':None if self.pending is None else [self.pending[0],self.pending[1],self.pending[2].tolist()],'learning':self.learning}
        return dump({'payload':p,'sha256':sha(dump(p))})
    def restore(self,s):
        need(type(s) is str and len(s.encode())<=262144);d=json.loads(s);p=d['payload'];need(set(d)=={'payload','sha256'} and sha(dump(p))==d['sha256'])
        t=TemporalProfile(self.mode,0);base=json.loads(t.snapshot())['payload'];need(set(p)==set(base) and all(p[k]==base[k] for k in ('version','mode','configuration')))
        need(type(p['tick']) is int and p['tick']>=0 and type(p['learning']) is bool)
        t.tick=p['tick'];t.learning=p['learning']
        if self.mode=='BUF':
            need(p['kernel'] is None and type(p['buf']) is list and len(p['buf'])==8 and all(type(b) is int and b in (0,1) for b in p['buf']) and type(p['last']) is int and p['last'] in (0,1));t.buf=tuple(p['buf']);t.last=p['last']
        else:
            need(p['buf'] is None and p['last'] is None);t.state=t.net.restore(p['kernel']);need(t.state.tick==t.tick)
        w,P=np.array(p['w'],dtype=float),np.array(p['P'],dtype=float);need(w.shape==(N,9) and P.shape==(N,9,9) and np.isfinite(w).all() and np.isfinite(P).all() and np.array_equal(P,P.transpose(0,2,1)) and np.min(np.linalg.eigvalsh(P))>0)
        t.w=w;t.P=P;t.rng.setstate(tup(p['rng']))
        if p['pending'] is not None:
            c,a,x=p['pending'];need(t.learning and type(c) is int and 0<=c<N and type(a) is int and a in (0,1) and len(x)==9 and x[0]==1 and all(v in (-1,0,1) for v in x));t.pending=(c,a,np.array(x,dtype=float))
        need(t.snapshot()==dump(d));self.__dict__.update(t.__dict__)
    def lesion(self):
        need(self.mode=='FULL' and not self.learning and self.pending is None)
        self.state=BrainState(self.tick,{k:NeuronState() if k.startswith('H') else v for k,v in self.state.neurons.items()})

# Lesion must be applied AFTER query tick and BEFORE scoring (query without update).
def lesion_query(m,c):
    m.observe(0);m.lesion();return int(float(m.w[c]@m.phi())>1e-10)

def fixture():
    a,b=TemporalProfile('FULL',9),TemporalProfile('BUF',9)
    a.set_learning(False);b.set_learning(False)
    for bits in product((0,1),repeat=8):
        for v in bits:a.observe(v);b.observe(v)
        assert a.query(0)==b.query(0) and np.array_equal(a.phi(),b.phi()) and tuple(a.phi()[1:])==tuple(2*v-1 for v in reversed(bits))
    assert a.tick==b.tick==256*9
    a.set_learning(True);b.set_learning(True);a.query(0);b.query(0)
    for v in (1,0,1,1):a.observe(v);b.observe(v)
    s=a.snapshot();a.feedback(None);assert a.snapshot()==s
    peer=TemporalProfile('FULL',0);peer.restore(s);assert peer.snapshot()==s
    for v in (1,1,0,1):a.observe(v);peer.observe(v);b.observe(v)
    for m in (a,b,peer):m.feedback(1)
    assert a.snapshot()==peer.snapshot() and np.array_equal(a.w,b.w) and np.array_equal(a.P,b.P)
    a.query(1);a.feedback(0);assert a.pending is None
    a.query(1);a.finish_without_feedback();assert a.pending is None
    s=a.snapshot();peer.restore(s);assert peer.snapshot()==s
    try:peer.restore(s[:-1]+'!')
    except (ValueError,KeyError,TypeError):pass
    else:raise AssertionError('invalid snapshot accepted')
    assert peer.snapshot()==s
    a.set_learning(False);p=a.parameters();old=a.tick
    for i in range(64):a.observe(i%2)
    a.query(0);assert a.parameters()==p and a.tick==old+65 and a.pending is None and peer.snapshot()==s
    return {'patterns':256,'ticks':a.tick,'logical_reader_bytes':a.w.nbytes+a.P.nbytes,'snapshot_bytes':len(a.snapshot().encode()),'neurons':9,'synapses':8,'status':'PASS'}

def packed(bits):return bytes(sum(b<<(7-j) for j,b in enumerate(bits[i:i+8])) for i in range(0,len(bits),8)).hex()
def run_case(i):
    seed=20261211020100+i;g=random.Random(seed+1000000);m={k:TemporalProfile(k,seed) for k in MODES};target=[(i>>j)&1 for j in range(3)]+[i.bit_count()%2]
    raw={k:{'actions':[],'rewards':[],'A':[],'B':[],'hashes':[]} for k in MODES};paired=0
    def bits(n):return [g.randrange(2) for _ in range(n)]
    def event(c,seq,y,stochastic):
        nonlocal paired
        distract=bits(8);u=g.random()
        for k,a in m.items():
            for v in seq:a.observe(v)
            decision=a.query(c)
            r=int(u<(.5 if k=='NULL' else (.875 if decision==y else .125) if stochastic else float(decision==y)))
            for v in distract:a.observe(v)
            a.feedback(2*r-1);raw[k]['actions'].append(decision);raw[k]['rewards'].append(r)
        assert raw['FULL']['actions'][-1]==raw['BUF']['actions'][-1] and raw['FULL']['rewards'][-1]==raw['BUF']['rewards'][-1] and np.array_equal(m['FULL'].w,m['BUF'].w) and np.array_equal(m['FULL'].P,m['BUF'].P)
        paired+=1
    def probes(app,final=False):
        wash=bits(64);before={k:a.parameters() for k,a in m.items()}
        for a in m.values():
            a.set_learning(False);t=a.tick
            for v in wash:a.observe(v)
            assert a.tick==t+64
        acases=[]
        for c,(n,q) in enumerate(A):
            for _ in range(8):
                s=bits(n)
                for seq in (s,[1-v for v in s]):acases.append((c,seq,seq[q]))
        bcases=[(14+c,bits(8),target[c]) for c in app for _ in range(16)]
        if final:
            sham,lesion=TemporalProfile('FULL',0),TemporalProfile('FULL',0)
            sham.restore(m['FULL'].snapshot());lesion.restore(m['FULL'].snapshot());sham_hits=lesion_hits=0
            for c,seq,y in acases:
                for a in (sham,lesion):
                    for v in seq:a.observe(v)
                sham_hits+=sham.query(c)==y;lesion_hits+=lesion_query(lesion,c)==y
            assert sham.parameters()==lesion.parameters()==before['FULL']
        for k,a in m.items():
            ah=[0]*14;bh=[0]*len(app)
            for c,seq,y in acases:
                for v in seq:a.observe(v)
                ah[c]+=a.query(c)==y
            for idx,(c,seq,y) in enumerate(bcases):
                for v in seq:a.observe(v)
                bh[idx//16]+=a.query(c)==y
            raw[k]['A'].append(ah);raw[k]['B'].append(bh);raw[k]['hashes'].append(a.parameters());assert a.parameters()==before[k] and a.pending is None
            a.set_learning(True)
        assert raw['FULL']['A'][-1]==raw['BUF']['A'][-1] and raw['FULL']['B'][-1]==raw['BUF']['B'][-1]
        if final:
            assert sham_hits==sum(raw['FULL']['A'][-1]);return [int(sham_hits),int(lesion_hits)]
    for _ in range(64):
        order=list(range(14));g.shuffle(order)
        for c in order:
            n,q=A[c];s=bits(n);event(c,s,s[q],False)
    probes(())
    for phase,cues in enumerate(((0,1),(2,3),(0,1))):
        if phase==2:
            for c in cues:target[c]^=1
        for j in range(512):
            c=cues[j%2];event(14+c,bits(8),target[c],True)
        les=probes((0,1) if phase==0 else (0,1,2,3),phase==2)
    for k,d in raw.items():
        d['actions']=packed(d['actions']);d['rewards']=packed(d['rewards'])
    assert paired==2432 and raw['FULL']['actions']==raw['BUF']['actions'] and raw['FULL']['rewards']==raw['BUF']['rewards']
    # BUF raw decisions deduplicated only after exact parity; checkpoint and probes retained.
    raw['BUF']['actions']='=FULL';raw['BUF']['rewards']='=FULL'
    def fA(k):return all(sum(p[j] for j,(n,q) in enumerate(A) if n==n0)>=.95*16*n0 for p in raw[k]['A'] for n0 in (2,4,8))
    def fB(k):return all(v>=14 for p in raw[k]['B'] for v in p)
    assert all(v==8 for p in raw['REACT']['A'] for v in p) and all(v==8 for p in raw['FIX']['A'] for v in p)
    c=(les[0]-les[1])/224;d=(sum(raw['FULL']['A'][-1])-sum(raw['LATE']['A'][-1]))/224
    return {'case':i,'seed':seed,'paired':paired,'arms':raw,'lesion':les,'F_A':{k:fA(k) for k in MODES},'F_B':{k:fB(k) for k in MODES},'C_gap':c,'D_gap':d,'final_A':{k:sum(raw[k]['A'][-1])/224 for k in MODES},'snapshot_bytes':len(m['FULL'].snapshot().encode()),'tick':m['FULL'].tick}

def main(out):
    p=Path(out);p.mkdir(exist_ok=False);start=time.perf_counter();f=fixture();(p/'fixture.json').write_text(dump(f)+'\n');print('fixture',dump(f),flush=True)
    ds=[]
    for i in range(8):
        d=run_case(i);ds.append(d);b=dump(d)+'\n';(p/f'case{i}.json').write_text(b);print('case',i,dump({k:d[k] for k in ('F_A','F_B','C_gap','D_gap','final_A')}),flush=True)
    s={'F_A':{k:sum(d['F_A'][k] for d in ds) for k in MODES},'F_B':{k:sum(d['F_B'][k] for d in ds) for k in MODES},'C':sum(d['C_gap']>=.30 for d in ds),'D':sum(d['D_gap']>=.30 for d in ds),'mean_final_A':{k:sum(d['final_A'][k] for d in ds)/8 for k in MODES},'paired':sum(d['paired'] for d in ds),'train_decisions':8*2432*6,'cases':8,'seconds':time.perf_counter()-start,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'snapshots':[d['snapshot_bytes'] for d in ds]}
    s['gate']=s['F_A']['FULL']>=7 and s['F_B']['FULL']>=7 and s['C']>=7 and s['D']>=7
    (p/'summary.json').write_text(dump(s)+'\n');print('summary',dump(s),flush=True)
if __name__=='__main__':main(sys.argv[1])
