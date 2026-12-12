"""NC-C4.2: complex 4->6 actions and dense resource fixture. Frozen core."""
import base64, collections, hashlib, itertools, json, platform, random, resource, sys, time, zipfile
from pathlib import Path
import numpy as np
from neurocore.conservative_actions import ConservativeCore, DynamicConfig
from neurocore.core_v024 import dump, digest
from neurocore.history_reference import ema
from experiments import ncc40_bank as bank, ncc40_old as old, ncc40 as cumulative

SEED=20261212103000
CASES=(0,3,4,7)
IDS=tuple('a'+str(i) for i in range(6))
ARMS=('FULL','TAB','REACT')
SOURCE_HASHES={'neurocore/conservative_actions.py':'137a9699652a2da20fe9bf8ede1b0ab334d58d9d','neurocore/dynamic_actions.py':'a2bf00711c3236eaf88be4fe68481c29b860d903','neurocore/api_v1.py':'ad9b9caaff596d3a7d427cdca3de9eeaa6292380','neurocore/relative_core.py':'9adba2e71502de0d8422bf4c33c14e4e357c7b99','neurocore/predictive_core.py':'35775036c8afeceffd151f8ae8366657e580e381','neurocore/core_v024.py':'32ac40aa9d2e7ccbfe92f5c0f7bbd8df974d80c8','neurocore/history_reference.py':'a4fe54afeff0ed99ab6d3b03c7881832f39d0166','inherited/experiments/neurolab/kernel.py':'0d836ccc88080c131829414c40e670854481a65d','experiments/ncc31.py':'a4ca16c733cc10d30d489b5a050c5f4c218f4c8e','experiments/ncc40.py':'c7d1ef881c333a34da474b427b74a35dd32ce336','experiments/ncc40_bank.py':'280b837a257bc660505fcb5f918e326d82e6a135','experiments/ncc40_old.py':'c38d60d02b0d86c83edf970dc0f44fea0756e6a5'}
ROOT=Path(__file__).resolve().parents[1]
def git(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def save(p,x):p.write_text(dump(x)+'\n')
def check_sources():
    for path,h in SOURCE_HASHES.items():assert git((ROOT/path).read_bytes())==h,path

def build(i):
    bank.SEED=SEED
    mp,inds,ev=bank.build(i)
    rng=random.Random(SEED+i+700000);a=list(IDS[:4]);b=list(IDS[4:]);rng.shuffle(a);rng.shuffle(b)
    pairs=[tuple(a[:2]),tuple(a[2:]),tuple(b)]
    target={l:pairs[j%2] for j,l in enumerate(bank.POS)}
    target.update({l:pairs[0] for l in ('B0','M')});target.update({l:pairs[1] for l in ('A','U')});target.update({l:pairs[2] for l in ('B1','Q-','Q+','V')})
    rng=random.Random(SEED+i+710000);extra=[('t','old1','P0',old.tokens(rng,8),None,old.tokens(rng,8),rng.random(),0,'p',None) for _ in range(768)]
    k=next(j for j,e in enumerate(ev) if e[0]=='t' and e[1]=='old1');ev=ev[:k]+[('add',)]+extra+ev[k:]
    return mp,inds,target,ev

def actual(target,l,y):return None if y is None or l=='S' else target[l][y]
def outcome(e,i,a,target):
    _,stage,l,seq,y,delay,u,noise,zm,z=e
    t=actual(target,l,y);r=None if t is None else 2*int(u<(.875 if a==t else .125))-1 if noise else 2*int(a==t)-1
    v=(i+IDS.index(a))%3 if zm=='p' else (r+1)//2 if zm=='r' else z if zm=='c' else None
    return r,v

def new(seed,ids=IDS[:4],cap=64):
    m=ConservativeCore(DynamicConfig(bank.CONF.families,bank.CONF.cues,8,cap),seed)
    for a in ids:m.register(a,'semantic:'+a)
    return m

class Table:
    """Cue/observed-history projected tables, no evaluator metadata."""
    def __init__(self,seed,hist):
        self.hist=hist;self.config=DynamicConfig(bank.CONF.families,bank.CONF.cues,8,64);self.tick=0;self.rng=random.Random(seed);self.learning=True;self.registry={};self.pending=None;self.ready=None
        self.lag=collections.deque([0]*8,maxlen=8);self.last=[0,0];self.traces=[None,None]
        subsets=list(itertools.chain.from_iterable(itertools.combinations(range(10),k) for k in range(4))) if hist else [()]
        self.proj=np.zeros((len(subsets),10),dtype=np.int16)
        for j,s in enumerate(subsets):
            for k,b in enumerate(s):self.proj[j,b]=1<<k
        self.n=len(subsets);self.m=self.n+int(hist);self.q=np.zeros((24,self.m,8,6));self.loss=np.ones((24,self.m));self.y=np.full((24,self.n,8,3),1/3);self.yloss=np.ones((24,self.n));self.p={};self.source=None
        for a in IDS[:4]:self.register(a,'semantic:'+a)
    def register(self,a,s):assert self.pending is None and self.ready is None and a not in self.registry;self.registry[a]=(s,True)
    def active(self):return tuple(sorted(a for a,(_,ok) in self.registry.items() if ok))
    def set_active(self,a,ok,semantic):assert self.pending is None and self.ready is None and self.registry[a][0]==semantic;self.registry[a]=(semantic,ok)
    def keys(self):return self.proj@np.asarray([*self.lag,*self.last],dtype=np.int16)
    def _representation(self,keys):
        if self.source is None:return np.ones(3)/3
        j=int(np.argmin(self.yloss[self.source]));return self.y[self.source,j,keys[j]].copy()
    def representation(self):return tuple(self._representation(self.keys()))
    def memory_values(self):return tuple(2*x-1 for x in self.lag),2*self.last[0]-1
    def observe(self,event,tick):
        assert tick==self.tick+1 and self.ready is None
        if event[0]=='token':
            f=self.config.families.index(event[1]);b=event[2];self.lag.appendleft(b);self.last[f]=b
            if self.learning:self.traces[f]=b
        else:
            assert self.pending is None
            c=self.config.cues.index(event[1]);k=self.keys();qk=np.append(k,int(np.argmax(self._representation(k)))) if self.hist else k
            self.ready=(c,k,qk);self.lag.appendleft(0)
        self.tick+=1
    def decide(self):
        c,k,qk=self.ready;ids=self.active();idx=[IDS.index(a) for a in ids];j=int(np.argmin(self.loss[c]));a=ids[int(np.argmax(self.q[c,j,qk[j],idx]))];explored=False
        if self.learning:
            u,z=self.rng.random(),self.rng.random();explored=u<.5
            if explored:a=ids[int(z*len(ids))]
            self.pending=(c,k,qk,a,None)
        self.ready=None;return a
    def consequence(self,v):
        c,k,qk,a,_=self.pending;key=(c,a);self.p[key]=ema(self.p.get(key,(128,)*3),v);j=np.arange(self.n);q=self.y[c,j,k].copy();target=np.eye(3)[v];self.yloss[c]+=(np.sum((q-target)**2,axis=1)-self.yloss[c])/64;self.y[c,j,k]+=(target-q)/8;self.pending=(c,k,qk,a,v)
    def feedback(self,r=None):
        if r is None:return
        c,k,qk,a,v=self.pending;j=np.arange(self.m);idx=IDS.index(a);q=self.q[c,j,qk,idx].copy();self.loss[c]+=((q-r)**2-self.loss[c])/64;self.q[c,j,qk,idx]+=(r-q)/8;self.pending=None
    def finish_without_feedback(self):
        c,k,qk,a,v=self.pending
        if v is not None:self.source=c
        self.pending=None
    def set_learning(self,b):assert self.pending is None and self.ready is None;self.learning=b
    def predict(self,cue,a):
        q=self.p.get((self.config.cues.index(cue),a),(128,)*3);return tuple(x/sum(q) for x in q)
    def parameter_digest(self):
        h=hashlib.sha256();[h.update(x.tobytes()) for x in (self.q,self.loss,self.y,self.yloss)];h.update(dump([self.source,sorted([list(k)+[v] for k,v in self.p.items()])]).encode());return h.hexdigest()

def full(m):return isinstance(m,ConservativeCore)
def gate(m):return m.shared.gate() if full(m) else None
def diff(m):return m.shared.losses[0]-m.shared.losses[1] if full(m) else None
def feed(m,s):cumulative.feed(m,s)
def query(m,c):m.observe(('cue',c),m.tick+1);a=m.decide();assert a in m.active();return a
def guard(m):return m.parameter_digest(),list(m.shared.traces if full(m) else m.traces),m.rng.getstate(),m.tick

def oldprobe(m,tape,mp,i,target):
    records=[];ps=[];actions=[]
    for l,seq,y,L,long in tape:
        feed(m,seq)
        if l.startswith('P'):
            h=m.memory_values()[1]
            for a in m.active():ps.append([l,h,a,(i+IDS.index(a))%3,list(m.predict(mp[l],a))])
        a=query(m,mp[l]);actions.append(a)
        if not l.startswith('P'):records.append([l,L,int(long),a,actual(target,l,y)])
    cnt,pm=old.metrics(records,ps)
    return dict(counts=cnt,prediction=pm,records=records,pred_records=ps,actions=actions,gate=gate(m),eligible=list(m.active()))

def newprobe(m,tape,mp,target):
    records=[]
    for l,seq,y in tape:
        feed(m,seq);p=list(m.representation()) if l=='S' else None;a=query(m,mp[l]);records.append([l,y if l=='S' else actual(target,l,y),a,p])
    return dict(records=records,metrics=newmetrics(records),gate=gate(m),eligible=list(m.active()))

def newmetrics(records):
    sums={}
    for l,y,a,p in records:
        r=sums.setdefault(l,[0,0]);r[0]+=int(np.argmax(p)==y if l=='S' else a==y);r[1]+=1
    return {l:a/n for l,(a,n) in sums.items()}

def behavior(o,n):return [(a,y) for _,_,_,a,y in o['records']]+[(a,y) for l,y,a,p in n['records'] if l!='S']
def acc(rows,select=lambda y:True):
    x=[a==y for a,y in rows if select(y)];return sum(x)/len(x) if x else None

def score(r,i,isfull):
    cs=r['old'];x={t:p['metrics'] for t,p in r['new'].items()};curve=[x['V'+str(n)]['V'] for n in (16,32,64,128)]
    def g(prefix,t):return all(v[0]/v[1]>=t for cp in cs for name,v in cp['counts'].items() if name.startswith(prefix))
    pgood=all(p['prediction']['argmax'] and p['prediction']['brier']<=.05 for p in cs);op=all(min(pc.get(f'{h}:{a}',0) for h in (-1,1) for a in q['eligible'])>=24 for pc,q in zip(r['p_opportunities'],cs)) if isfull else None
    v=dict(B=g('B',.875),Tpos=g('T',.95),A=g('A_',.90),Q=g('Q_',.90),M=g('M_',.90),P=pgood and (op if isfull else True),P_opportunity=op,S=x['S0']['S']>=.95 and x['S1']['S']>=.95,U=all(x[t]['U']>=.90 for t in ('U','V16','V32','V64','V128')),V=curve[2]>=.90 and curve[3]>=.90,REORG=x['S1']['U']>=.90 and x['S1']['V']>=.90,curve=curve)
    b=behavior(cs[-1],r['new']['S1']);off=behavior(r['retired']['old'],r['retired']['new']);on=behavior(r['returned']['old'],r['returned']['new']);d=dict(previous=acc(b),retired_feasible=acc(off,lambda y:y!='a5'),returned=acc(on),returned_a5=acc(on,lambda y:y=='a5'))
    assert d['returned_a5'] is not None and d['retired_feasible'] is not None
    v['D']=r['D_unchanged'] and d['retired_feasible']>=.85 and d['returned']>=.85 and d['previous']-d['returned']<=.10 and d['returned_a5']>=.75;v['D_metrics']=d;v['F']=all(v[k] for k in ('S','U','V','REORG'))
    if isfull:
        want=old.truth(i,2)[0];v.update(G=[p['gate'] for p in cs]==[old.truth(i,p)[0] for p in (0,1,2,2)],K=r['noise_gate']==want and all(r['new'][t]['gate']==want for t in ('S0','S1')),E=len(r['source_evidence'])==4608 and all(a==b for a,b in r['source_evidence']))
        v['R']=all(v[k] for k in ('B','Tpos','A','Q','M','G','P','P_opportunity'));v['J']=v['R'] and v['F'] and v['K'] and v['E'] and v['D']
    return v

def run(i,arm,mp,target,ev):
    m=new(SEED+i) if arm=='FULL' else Table(SEED+i,arm=='TAB');r=dict(actions=[],rewards=[],outcomes=[],p_h=[],p_opportunities=[],old=[],new={},gate_trace=[],source_evidence=[]);pop=collections.Counter();o_last=n_last=None
    for e in ev:
        if e[0]=='add':
            assert m.active()==IDS[:4];p=m.parameter_digest();rng=m.rng.getstate()
            # Registry changes, learned pairs/old rows unchanged; base reader allocation changes digest.
            if full(m):before=m._pair_rows()
            for a in IDS[4:]:m.register(a,'semantic:'+a)
            assert m.active()==IDS and m.rng.getstate()==rng
            if full(m):assert m._pair_rows()==before
            else:assert m.parameter_digest()==p
        elif e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e;feed(m,seq);h=m.memory_values()[1];a=query(m,mp[l]);reward,v=outcome(e,i,a,target);feed(m,delay)
            if v is not None:
                before=diff(m);m.consequence(v)
                if stage in ('S0','S1'):r['source_evidence'].append([before,diff(m)])
            if zm=='p':r['p_h'].append(h);pop[f'{h}:{a}']+=1
            if reward is None:m.finish_without_feedback()
            else:m.feedback(reward)
            r['actions'].append(a);r['rewards'].append(reward);r['outcomes'].append(v);r['gate_trace'].append(gate(m))
        elif e[0]=='g':r['noise_gate']=gate(m)
        elif e[0] in ('o','p'):
            _,tag,wash,tape=e;m.set_learning(False);g=guard(m);feed(m,wash)
            if e[0]=='o':q=oldprobe(m,tape,mp,i,target);r['old'].append(q);r['p_opportunities'].append(dict(pop));o_last=(wash,tape)
            else:q=newprobe(m,tape,mp,target);r['new'][tag]=q
            if e[0]=='p' and tag=='S1':n_last=(wash,tape)
            h=guard(m);assert h[:3]==g[:3] and h[3]>=g[3]+64;q['parameters']=h[0]
            if e is not ev[-1]:m.set_learning(True)
        else:assert e==('reset',)  # historical control marker; FULL is not reset
    assert m.active()==IDS and not m.learning and o_last and n_last
    g=guard(m)
    for label,flag in [('retired',False),('returned',True)]:
        m.set_active('a5',flag,'semantic:a5');feed(m,o_last[0]);o=oldprobe(m,o_last[1],mp,i,target);feed(m,n_last[0]);n=newprobe(m,n_last[1],mp,target);r[label]={'old':o,'new':n}
        h=guard(m);assert h[:3]==g[:3] and h[3]>g[3]
    r['D_unchanged']=True
    if full(m):
        s=m.snapshot();p=new(0,());p.restore(s);assert p.snapshot()==s
        for j in range(16):
            for v in (m,p):feed(v,[(0,j%2),(1,(j//2)%2)])
            assert query(m,bank.CONF.cues[j])==query(p,bank.CONF.cues[j]) and m.snapshot()==p.snapshot()
        r.update(final_snapshot=s,final_snapshot_sha=digest(s),replay16=True)
    else:r['final_parameters']=m.parameter_digest()
    r['score']=score(r,i,arm=='FULL');return r

def audit(i,arm,mp,target,ev,r):
    j=k=0;pop=collections.Counter();ids=IDS[:4];oldidx=0;n=0;last_o=last_n=None
    def ao(q,tape,available):
        assert q['eligible']==list(available) and len(q['actions'])==len(tape);rec=[];pi=0
        for (l,seq,y,L,long),a in zip(tape,q['actions']):
            assert a in available
            if l.startswith('P'):
                for b in available:
                    pr=q['pred_records'][pi];assert pr[0]==l and pr[2]==b and pr[3]==(i+IDS.index(b))%3 and abs(sum(pr[4])-1)<1e-12;pi+=1
            else:rec.append([l,L,int(long),a,actual(target,l,y)])
        assert rec==q['records'] and pi==len(q['pred_records']);assert old.metrics(rec,q['pred_records'])==(q['counts'],q['prediction']);return len(tape)
    def an(q,tape,available):
        assert q['eligible']==list(available) and len(q['records'])==len(tape)
        for (l,seq,y),(l2,y2,a,p) in zip(tape,q['records']):
            assert l==l2 and y2==(y if l=='S' else actual(target,l,y)) and a in available and (p is not None)==(l=='S')
            if p is not None:assert abs(sum(p)-1)<1e-12
        assert q['metrics']==newmetrics(q['records']);return len(tape)
    for e in ev:
        if e[0]=='add':ids=IDS
        elif e[0]=='t':
            a=r['actions'][j];assert a in ids and outcome(e,i,a,target)==(r['rewards'][j],r['outcomes'][j]);assert r['gate_trace'][j] in ((0,1) if arm=='FULL' else (None,))
            if e[8]=='p':h=r['p_h'][k];assert h in (-1,0,1);pop[f'{h}:{a}']+=1;k+=1
            j+=1
        elif e[0]=='o':
            _,tag,wash,tape=e;n+=ao(r['old'][oldidx],tape,ids);assert r['p_opportunities'][oldidx]==dict(pop);oldidx+=1;last_o=tape
        elif e[0]=='p':
            _,tag,wash,tape=e;n+=an(r['new'][tag],tape,ids)
            if tag=='S1':last_n=tape
    assert j==len(r['actions'])==len(r['rewards'])==len(r['outcomes'])==len(r['gate_trace']) and k==len(r['p_h']) and oldidx==len(r['old'])==4
    for label,available in [('retired',IDS[:5]),('returned',IDS)]:n+=ao(r[label]['old'],last_o,available)+an(r[label]['new'],last_n,available)
    assert score(r,i,arm=='FULL')==r['score'];assert arm!='FULL' or digest(r['final_snapshot'])==r['final_snapshot_sha'] and r['replay16']
    return j+n

def opportunity(i,target,ev):
    ids=IDS[:4];seen=set();choices=collections.Counter();tr=collections.Counter()
    for e in ev:
        if e[0]=='add':ids=IDS
        elif e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e;t=actual(target,l,y)
            if t is not None:assert t in ids;seen.add(t);choices[len(ids)]+=1;tr[(l,t)]+=1
        elif e[0]=='o':
            for l,seq,y,L,long in e[3]:
                t=actual(target,l,y)
                if t is not None:assert t in ids
        elif e[0]=='p':
            for l,seq,y in e[3]:
                t=actual(target,l,y)
                if t is not None:assert t in ids
    assert seen==set(IDS) and choices[4]>0 and choices[6]>0
    assert len(bank.TRAIN)==192 and len(bank.TEST)==64 and not set(bank.TRAIN)&set(bank.TEST) and all(sum(x[1:7]==y[1:7] for x in bank.TRAIN)==3 for y in bank.TEST)
    return dict(target_ids=sorted(seen),reward_train_choices_by_K=dict(choices),latent_coverage='3:1',train=192,test=64,oracle_structural=1,reactive_balanced_ceiling=.5)

def cost_fixture(k):
    ids=tuple(f'k{j:02d}' for j in range(k));m=new(SEED+90+k,ids,k);start=time.perf_counter()
    for j,pair in enumerate(itertools.combinations(ids,2)):
        feed(m,[(0,j%2),(1,(j//2)%2)]);m.observe(('cue',bank.CONF.cues[j%24]),m.tick+1);a=m.decide(pair);assert a in pair;m.feedback(1)
    populate=time.perf_counter()-start;assert len(m.pairs)==k*(k-1)//2
    b=sum(x.nbytes for x in m.pairs.values());assert b==k*(k-1)//2*4200
    m.set_learning(False);g=guard(m);s=m.snapshot();p=new(0,(),k);t=time.perf_counter();p.restore(s);restore=time.perf_counter()-t;assert p.snapshot()==s
    arows=[];times=[]
    for j in range(64):
        feed(m,[(0,j%2),(1,(j//2)%2)]);m.observe(('cue',bank.CONF.cues[j%24]),m.tick+1);t=time.perf_counter();a=m.decide();times.append(time.perf_counter()-t);assert a in ids;arows.append(a)
    assert guard(m)[:3]==g[:3]
    # Restore and exact continuation in the same architecture.
    q=new(0,(),k);q.restore(m.snapshot());assert q.snapshot()==m.snapshot()
    for j in range(16):
        for v in (m,q):feed(v,[(1,j%2),(0,(j//2)%2)])
        assert query(m,bank.CONF.cues[j])==query(q,bank.CONF.cues[j]) and m.snapshot()==q.snapshot()
    m.observe(('cue',bank.CONF.cues[0]),m.tick+1);cumulative.reject(m,lambda:m.decide(('absent',)));m.decide(())
    before=m._pair_rows();m.set_active(ids[-1],False,'semantic:'+ids[-1]);m.set_active(ids[-1],True,'semantic:'+ids[-1]);assert m._pair_rows()==before
    return dict(k=k,pairs=len(m.pairs),array_bytes=b,snapshot_bytes=len(s.encode()),snapshot_sha=digest(s),populate_seconds=populate,restore_seconds=restore,decision_ms_median=float(np.median(times)*1000),decision_ms_p95=float(np.percentile(times,95)*1000),decisions=arows,times_seconds=times,replay16=True,guard=True,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)

def summarize(cases):
    out={}
    for arm in ARMS:
        rs=[x['arms'][arm]['score'] for x in cases];keys=[k for k,v in rs[0].items() if type(v) is bool];g={k:sum(v[k] for v in rs) for k in keys};out[arm]=dict(gates=g)
        if arm=='FULL':
            fam={f:sum(x['arms'][arm]['score']['J'] for x in cases if x['family']==f) for f in ('XOR','MUX')};out[arm].update(families=fam,accepted=all(g[k]>=3 for k in ('J','R','F','K','D')) and g['E']==4 and min(fam.values())>=1)
    return out

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False);start=time.perf_counter();check_sources();pre=[]
    for i in CASES:
        mp,inds,target,ev=build(i);pre.append(dict(case=i,**opportunity(i,target,ev)))
    save(out/'opportunity.json',pre);print('opportunity PASS',flush=True)
    resources=[]
    for k in (26,64):resources.append(cost_fixture(k));save(out/'resources.json',resources);print('resource',k,resources[-1]['pairs'],round(time.perf_counter()-start,2),flush=True)
    cases=[]
    for i in CASES:
        mp,inds,target,ev=build(i);case=dict(case=i,seed=SEED+i,family='XOR' if i<4 else 'MUX',mapping=mp,indices=inds,target=target,tape_sha=digest(dump(ev)),arms={})
        for arm in ARMS:
            r=run(i,arm,mp,target,ev);n=audit(i,arm,mp,target,ev,r);r['audit_decisions']=n;case['arms'][arm]=dict(score=r['score'],decisions=n)
            save(out/f'case{i}_{arm}.json',dict(case=i,arm=arm,seed=SEED+i,mapping=mp,indices=inds,target=target,tape_sha=case['tape_sha'],result=r));print('case',i,arm,r['score'],n,round(time.perf_counter()-start,2),flush=True)
        cases.append(case);save(out/'progress.json',cases)
    summary=dict(cases=cases,arms=summarize(cases),decisions=sum(r['decisions'] for c in cases for r in c['arms'].values()),wall_seconds=time.perf_counter()-start,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,environment=dict(python=platform.python_version(),numpy=np.__version__,platform=platform.platform()))
    save(out/'summary.json',summary);print('DONE',summary,flush=True)

if __name__=='__main__':main()
