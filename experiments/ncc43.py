"""One candidate; reuse NC-C4.2 and NC-C4.0 exact bank/metrics/audits."""
import collections,hashlib,itertools,json,platform,resource,sys,time
from pathlib import Path
import numpy as np
from neurocore.dynamic_actions import DynamicConfig,DynamicCore
from neurocore.projected_actions import ProjectedCore
from neurocore.core_v024 import dump,digest
from experiments import ncc42 as multi,ncc40 as binary,ncc40_bank as bank

SEED=20261212112000
CASES=(0,3,4,7)
ARMS=('PROJ','PAIR','TAB')
ORIG_MULTI=multi.new;ORIG_BIN=binary.new

def save(path,obj):path.write_text(dump(obj)+'\n')
class Adapter(ProjectedCore):
    # Existing multi.run checks old learned values during catalog addition.
    def _pair_rows(self):return self.learned_rows()
def make(seed,ids=multi.IDS[:4],cap=64,c=bank.CONF):
    m=Adapter(DynamicConfig(c.families,c.cues,c.depth,cap),seed)
    for a in ids:m.register(a,'semantic:'+a)
    return m

def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except ValueError:assert m.snapshot()==s
    else:raise AssertionError('invalid accepted')

def feed(m,seq):binary.feed(m,seq)
def cue(m,c,available=None):m.observe(('cue',c),m.tick+1);return m.decide(available)

def technical():
    checks=[]
    for d,cs in ((2,('c0','c1')),(8,bank.CONF.cues)):
        cfg=DynamicConfig(('left','right'),cs,d,64);m=Adapter(cfg,SEED+90+d)
        for a in ('a','b'):m.register(a,'semantic:'+a)
        feed(m,[(0,1),(1,0),(0,1)]);m.observe(('cue',cs[0]),m.tick+1)
        s=m.snapshot();peer=Adapter(cfg,0);peer.restore(s);assert peer.snapshot()==s
        reject(m,lambda:m.decide(('bad',)));reject(m,lambda:m.decide(('a','a')));reject(m,lambda:m.register('c','semantic:c'))
        a=m.decide();assert peer.decide()==a
        c,a,v,tr,e,y,z=m.pending;j=np.arange(m.F);k=m.keys(v,z);q=m.q[a].copy();l=m.loss.copy();old=q[c,j,k].copy();q[c,j,k]+=(1-old)/8;l[c]+=((old-1)**2-l[c])/64
        other=m.q['b' if a=='a' else 'a'].copy();feed(m,[(1,1)]*8);assert m.shared._v()!=v;m.consequence(2)
        s=m.snapshot();peer.restore(s);assert peer.snapshot()==s
        reject(m,lambda:m.feedback(2));reject(m,lambda:m.consequence(2));reject(m,lambda:m.set_active(a,False,'semantic:'+a))
        m.feedback(1);peer.feedback(1);assert m.snapshot()==peer.snapshot();assert np.array_equal(q,m.q[a]) and np.array_equal(l,m.loss) and np.array_equal(other,m.q['b' if a=='a' else 'a'])
        before=m.learned_rows();m.register('c','semantic:c');assert before==m.learned_rows();m.set_active(a,False,'semantic:'+a);m.set_active(a,True,'semantic:'+a);assert before==m.learned_rows()
        m.set_learning(False);g=multi.guard(m);feed(m,[(0,0),(1,1)]*32);cue(m,cs[0]);assert multi.guard(m)[:3]==g[:3];reject(m,lambda:m.feedback(1));reject(m,lambda:m.consequence(1));reject(m,lambda:m.restore(m.snapshot()[:-1]));s=m.snapshot();peer.restore(s);assert peer.snapshot()==s
        for i in range(16):
            for n in (m,peer):feed(n,[(0,i%2),(1,i//2%2)])
            assert cue(m,cs[i%len(cs)])==cue(peer,cs[i%len(cs)]) and m.snapshot()==peer.snapshot()
        checks.append(dict(depth=d,cues=len(cs),credit=True,freeze=True,restore=True,replay16=True,guard=True))
    # Catalogue sizes, no RNG for 0/1, isolation, capacity.
    sizes=[]
    for k in (0,1,2,4,8,26,64):
        cfg=DynamicConfig(('left','right'),('c0',),8,64);m=Adapter(cfg,SEED+91);peer=Adapter(cfg,SEED+91);ids=tuple(f'k{j:02d}' for j in range(k))
        for a in ids:m.register(a,'semantic:'+a);peer.register(a,'semantic:'+a)
        s=peer.snapshot();g=m.rng.getstate();a=cue(m,'c0');assert (a in ids if k else a is None)
        if k<=1:assert m.rng.getstate()==g
        if k:m.feedback(0)
        assert peer.snapshot()==s;peer.restore(m.snapshot());assert peer.snapshot()==m.snapshot()
        sizes.append(k)
    m=Adapter(DynamicConfig(('left','right'),('c0',),2,3),0)
    for a in ('a','b','c'):m.register(a,'semantic:'+a)
    reject(m,lambda:m.register('d','semantic:d'));reject(m,lambda:m.register('a','semantic:a'));reject(m,lambda:m.set_active('a',False,'wrong'))
    return dict(configs=checks,sizes=sizes,capacity=True)

def cost(k):
    ids=tuple(f'k{j:02d}' for j in range(k));m=make(SEED+100+k,ids,k);t=time.perf_counter()
    for j,a in enumerate(ids):feed(m,[(0,j%2),(1,j//2%2)]);assert cue(m,bank.CONF.cues[j%24],(a,))==a;m.feedback(1)
    populate=time.perf_counter()-t;assert all(np.any(v) for v in m.q.values());m.set_learning(False);g=multi.guard(m);s=m.snapshot();peer=make(0,(),k);t=time.perf_counter();peer.restore(s);restore=time.perf_counter()-t;assert peer.snapshot()==s
    times=[];choices=[]
    for j in range(64):
        feed(m,[(0,j%2),(1,j//2%2)]);m.observe(('cue',bank.CONF.cues[j%24]),m.tick+1);t=time.perf_counter();a=m.decide();times.append(time.perf_counter()-t);assert a in ids;choices.append(a)
    assert multi.guard(m)[:3]==g[:3];peer.restore(m.snapshot())
    for j in range(16):
        for n in (m,peer):feed(n,[(1,j%2),(0,j//2%2)])
        assert cue(m,bank.CONF.cues[j])==cue(peer,bank.CONF.cues[j]) and m.snapshot()==peer.snapshot()
    before=m.learned_rows();m.set_active(ids[-1],False,'semantic:'+ids[-1]);m.set_active(ids[-1],True,'semantic:'+ids[-1]);assert m.learned_rows()==before
    return dict(k=k,q_bytes=sum(v.nbytes for v in m.q.values()),loss_bytes=m.loss.nbytes,unused_lms_bytes=sum(v.nbytes for v in m.readers.values()),snapshot_bytes=len(s.encode()),snapshot_sha=digest(s),populate_seconds=populate,restore_seconds=restore,decision_ms_median=float(np.median(times)*1000),decision_ms_p95=float(np.percentile(times,95)*1000),times_seconds=times,choices=choices,replay16=True,guard=True)

def multi_mode(arm):
    multi.new=make if arm=='PROJ' else ORIG_MULTI
    multi.full=lambda m:isinstance(m,DynamicCore)

def aggregate(cases,arms,keys):
    out={}
    for arm in arms:
        rows=[c['arms'][arm]['score'] for c in cases];g={k:sum(r[k] for r in rows) for k in rows[0] if type(rows[0][k]) is bool};q=dict(gates=g)
        if 'J' in g:
            fam={f:sum(c['arms'][arm]['score']['J'] for c in cases if c['family']==f) for f in ('XOR','MUX')};q.update(families=fam,accepted=len(cases)==4 and all(g[k]>=3 for k in keys) and g['E']==4 and min(fam.values())>=1)
        out[arm]=q
    return out

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False);start=time.perf_counter();multi.check_sources();multi.SEED=SEED;multi.full=lambda m:isinstance(m,DynamicCore)
    pre=[dict(case=i,**multi.opportunity(i,t,e)) for i in CASES for m,ind,t,e in [multi.build(i)]];save(out/'opportunity.json',pre)
    t=technical();save(out/'technical.json',t);print('T PASS',flush=True)
    resources=[cost(k) for k in (26,64)];save(out/'resources.json',resources);print('cost PASS',round(time.perf_counter()-start,2),flush=True)
    cases=[]
    for i in CASES:
        mp,inds,target,ev=multi.build(i);c=dict(case=i,family='XOR' if i<4 else 'MUX',seed=SEED+i,tape_sha=digest(dump(ev)),arms={})
        for arm in ARMS:
            multi_mode(arm);alias='TAB' if arm=='TAB' else 'FULL';r=multi.run(i,alias,mp,target,ev);n=multi.audit(i,alias,mp,target,ev,r);r['audit_decisions']=n;c['arms'][arm]=dict(score=r['score'],decisions=n)
            save(out/f'M{i}_{arm}.json',dict(case=i,arm=arm,seed=SEED+i,mapping=mp,indices=inds,target=target,tape_sha=c['tape_sha'],result=r));print('M',i,arm,r['score'],round(time.perf_counter()-start,2),flush=True)
        cases.append(c);save(out/'multi_progress.json',cases)
    agg=aggregate(cases,ARMS,('J','R','F','K','D'));bs=[];ba=None;losses=None
    if agg['PROJ']['accepted']:
        bank.SEED=SEED+20;binary.new=lambda arm,seed,c=bank.CONF: ORIG_BIN('V1',seed,c) if arm=='V1' else make(seed,c.actions,64,c)
        for i in CASES:
            mp,inds,ev=bank.build(i);c=dict(case=i,family='XOR' if i<4 else 'MUX',seed=bank.SEED+i,tape_sha=digest(dump(ev)),arms={})
            for arm in ('V1','PROJ'):
                r=binary.run(i,arm,mp,ev);n=binary.audit(i,mp,ev,r);r['audit_decisions']=n;c['arms'][arm]=dict(score=r['score'],decisions=n)
                save(out/f'B{i}_{arm}.json',dict(case=i,arm=arm,seed=bank.SEED+i,mapping=mp,indices=inds,tape_sha=c['tape_sha'],result=r));print('B',i,arm,r['score'],round(time.perf_counter()-start,2),flush=True)
            bs.append(c);save(out/'binary_progress.json',bs)
        ba=aggregate(bs,('V1','PROJ'),('J','R','F','K'));losses={k:sum(c['arms']['V1']['score'][k] and not c['arms']['PROJ']['score'][k] for c in bs) for k in ('B','Tpos','A','Q','M','G','P','S','U','V','REORG','K','E','J')}
    summary=dict(multi_cases=cases,multi=agg,binary_cases=bs,binary=ba,binary_paired_losses=losses,binary_status='executed' if bs else 'not_executed_conditional_stop',accepted=bool(ba and all(a['accepted'] for a in ba.values()) and max(losses.values())<=1),decisions=sum(a['decisions'] for c in cases+bs for a in c['arms'].values()),wall_seconds=time.perf_counter()-start,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,environment=dict(python=platform.python_version(),numpy=np.__version__,platform=platform.platform()))
    save(out/'summary.json',summary);print('DONE',summary,flush=True)
if __name__=='__main__':main()
