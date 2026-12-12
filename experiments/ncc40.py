"""NC-C4.0: frozen paired NC5 cumulative regression; no algorithm changes."""
import base64,collections,copy,hashlib,json,platform,random,resource,sys,time
from pathlib import Path
import numpy as np
from neurocore.api_v1 import Config,NeuroCore
from neurocore.dynamic_actions import DynamicConfig,DynamicCore
from neurocore.core_v024 import dump,digest
from experiments import ncc40_bank as bank,ncc40_old as old

ARMS=('V1','DYN')
def new(arm,seed,c=bank.CONF):
    if arm=='V1':return NeuroCore(c,seed)
    m=DynamicCore(DynamicConfig(c.families,c.cues,c.depth,64),seed)
    for a in c.actions:m.register(a,'semantic:'+a)
    return m
def shared(m):return m._core if isinstance(m,NeuroCore) else m.shared
def rng(m):return shared(m).rng if isinstance(m,NeuroCore) else m.rng
def gate(m):return shared(m).gate()
def evdiff(m):return shared(m).losses[0]-shared(m).losses[1]
def obs(m,f,b):m.observe(('token',m.config.families[f],b),m.tick+1)
def feed(m,seq):
    for f,b in seq:obs(m,f,b)
def query(m,c):
    m.observe(('cue',c),m.tick+1);a=m.decide();assert a in ('a','b');return int(a=='b')
def guard_state(m):return (m.parameter_digest(),list(shared(m).traces),rng(m).getstate(),m.tick)
def freeze(m,wash):
    m.set_learning(False);g=guard_state(m);feed(m,wash);return g
def guard(m,g):
    h=guard_state(m);assert h[:3]==g[:3] and h[3]>=g[3]+64
def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except ValueError:assert m.snapshot()==s
    else:raise AssertionError('invalid accepted')

def preflight():
    assert len(bank.TRAIN)==192 and len(bank.TEST)==64 and not(set(bank.TRAIN)&set(bank.TEST))
    assert all(sum(x[1:7]==y[1:7] for x in bank.TRAIN)==3 for y in bank.TEST)
    out=[]
    for d,cues in [(2,('c0','c1')),(8,bank.CONF.cues)]:
        cfg=Config(('left','right'),cues,('a','b'),d)
        for arm in ARMS:
            m=new(arm,42,cfg);feed(m,[(0,1),(1,0),(0,1)]);a=query(m,cues[0]);s=shared(m)
            if arm=='V1':
                c,ai,v,tr,explored,y=copy.deepcopy(s.pending);z=np.array(s.rep_pending);w=s.w.copy();extra=s.extra.copy();vv=np.array(v);j=(c+1)*s.d
                w[:s.d]+=((2*ai-1)*vv-w[:s.d])/32;w[j:j+s.d]+=((2*ai-1)*vv-w[j:j+s.d])/32
                extra[0]+=((2*ai-1)*z-extra[0])/32;extra[c+1]+=((2*ai-1)*z-extra[c+1])/32
            else:
                c,ai,v,tr,explored,y,z=copy.deepcopy(m.pending);x=m._x(c,v,z);w=m.readers[ai].copy();w+=.5*(1-float(np.sum(w*x)))*x/float(np.sum(x*x));other=m.readers['b' if ai=='a' else 'a'].copy()
            feed(m,[(1,1)]*8);assert s._v()!=v;m.consequence(2);pending=m.snapshot();peer=new(arm,43,cfg);peer.restore(pending);assert peer.snapshot()==pending
            reject(m,lambda:m.consequence(2));reject(m,lambda:m.feedback(2));reject(m,lambda:m.observe(('cue',cues[0]),m.tick+1))
            m.feedback(1);peer.feedback(1);assert m.snapshot()==peer.snapshot()
            if arm=='V1':assert np.array_equal(s.w,w) and np.array_equal(s.extra,extra)
            else:assert np.array_equal(m.readers[ai],w) and np.array_equal(m.readers['b' if ai=='a' else 'a'],other)
            g=freeze(m,[(0,0),(1,1)]*32);query(m,cues[0]);guard(m,g)
            reject(m,lambda:m.observe(('token','left',1),m.tick));reject(m,lambda:m.feedback(1))
            out.append(dict(arm=arm,depth=d,cues=len(cues),credit=True,restore=True,freeze=True,rejections=5,snapshot_sha=digest(m.snapshot())))
    return dict(train=192,test=64,coverage='3:1',HIST=1,REACT_balanced=.5,affine_XOR=.75,affine_MUX=.875,technical=out)

def oldprobe(m,tape,mp,i):
    records=[];ps=[];actions=[]
    for l,seq,y,L,long in tape:
        feed(m,seq)
        if l.startswith('P'):
            h=m.memory_values()[1]
            for a in (0,1):ps.append([l,h,a,old.consequence_p(l,i,a),list(m.predict(mp[l],('a','b')[a]))])
        a=query(m,mp[l]);actions.append(a)
        if not l.startswith('P'):records.append([l,L,int(long),a,y])
    cnt,pm=old.metrics(records,ps)
    return dict(counts=cnt,prediction=pm,records=records,pred_records=ps,actions=actions,gate=gate(m))
def newprobe(m,tape,mp):
    records=[]
    for l,seq,y in tape:
        feed(m,seq);p=list(m.representation()) if l=='S' else None;a=query(m,mp[l]);records.append([l,y,a,p])
    sums={}
    for l,y,a,p in records:
        r=sums.setdefault(l,[0,0]);r[0]+=int(np.argmax(p)==y if l=='S' else a==y);r[1]+=1
    return dict(records=records,metrics={l:a/n for l,(a,n) in sums.items()},gate=gate(m))

def score(r,i):
    cs=r['old'];op=all(r['p_opportunity'].get(f'{h}:{a}',0)>=24 for h in (-1,1) for a in (0,1))
    def g(prefix,t):return all(v[0]/v[1]>=t for cp in cs for name,v in cp['counts'].items() if name.startswith(prefix))
    v=dict(B=g('B',.875),Tpos=g('T',.95),A=g('A_',.90),Q=g('Q_',.90),M=g('M_',.90),G=[p['gate'] for p in cs]==[old.truth(i,p)[0] for p in (0,1,2,2)],P=op and all(p['prediction']['argmax'] and p['prediction']['brier']<=.05 for p in cs),P_opportunity=op)
    v['R']=all(v.values());x={t:p['metrics'] for t,p in r['new'].items()};curve=[x['V'+str(n)]['V'] for n in (16,32,64,128)]
    want=old.truth(i,2)[0]
    v.update(S=x['S0']['S']>=.95 and x['S1']['S']>=.95,U=all(x[t]['U']>=.90 for t in ('U','V16','V32','V64','V128')),V=curve[2]>=.90 and curve[3]>=.90,REORG=x['S1']['U']>=.90 and x['S1']['V']>=.90,K=r['noise_gate']==want and all(r['new'][t]['gate']==want for t in ('S0','S1')),E=len(r['source_evidence'])==4608 and all(a==b for a,b in r['source_evidence']),curve=curve)
    v['F']=all(v[q] for q in ('S','U','V','REORG'));v['J']=v['R'] and v['F'] and v['K'] and v['E'];return v

def run(i,arm,mp,ev):
    m=new(arm,bank.SEED+i);r=dict(actions=[],rewards=[],outcomes=[],p_h=[],p_opportunity={},old=[],new={},gate_trace=[],source_evidence=[])
    for e in ev:
        if e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e
            feed(m,seq);h=m.memory_values()[1];a=query(m,mp[l]);reward,v=bank.reward_out(e,i,a)
            feed(m,delay)
            if v is not None:
                before=evdiff(m);m.consequence(v)
                if stage in ('S0','S1'):r['source_evidence'].append([before,evdiff(m)])
            if zm=='p':
                r['p_h'].append(h);key=f'{h}:{a}';r['p_opportunity'][key]=r['p_opportunity'].get(key,0)+1
            if reward is None:m.finish_without_feedback()
            else:m.feedback(reward)
            r['actions'].append(a);r['rewards'].append(reward);r['outcomes'].append(v);r['gate_trace'].append(gate(m))
        elif e[0]=='g':r['noise_gate']=gate(m)
        elif e[0] in ('o','p'):
            _,tag,wash,tape=e;g=freeze(m,wash)
            q=oldprobe(m,tape,mp,i) if e[0]=='o' else newprobe(m,tape,mp)
            guard(m,g);q.update(parameters=m.parameter_digest(),snapshot_sha=digest(m.snapshot()))
            if e[0]=='o':r['old'].append(q)
            else:r['new'][tag]=q
            if e is not ev[-1]:m.set_learning(True)
    s=m.snapshot();peer=new(arm,0);peer.restore(s);assert peer.snapshot()==s
    for j in range(16):
        for n in (m,peer):feed(n,[(0,j%2),(1,(j//2)%2)])
        assert query(m,bank.CONF.cues[j])==query(peer,bank.CONF.cues[j]) and m.snapshot()==peer.snapshot()
    r.update(final_snapshot=s,final_snapshot_sha=digest(s),replay16=True,score=score(r,i))
    return r

def audit(i,mp,ev,r):
    j=0;k=0;counts=collections.Counter();ph=[];newkeys=[]
    for e in ev:
        if e[0]=='t':
            a=r['actions'][j];assert a in (0,1)
            reward,v=bank.reward_out(e,i,a);assert reward==r['rewards'][j] and v==r['outcomes'][j];assert r['gate_trace'][j] in (0,1)
            if e[8]=='p':
                h=r['p_h'][k];assert h in (-1,0,1);counts[f'{h}:{a}']+=1;k+=1
            j+=1
        elif e[0]=='o':
            _,tag,wash,tape=e;q=r['old'][len(ph)];ph.append(tag);rec=[];pi=0
            assert len(q['actions'])==len(tape)
            for (l,seq,y,L,long),a in zip(tape,q['actions']):
                assert a in (0,1)
                if l.startswith('P'):
                    for b in (0,1):
                        pr=q['pred_records'][pi];assert pr[0]==l and pr[2]==b and pr[3]==old.consequence_p(l,i,b) and abs(sum(pr[4])-1)<1e-12;pi+=1
                else:rec.append([l,L,int(long),a,y])
            assert rec==q['records'] and pi==len(q['pred_records'])
            assert old.metrics(rec,q['pred_records'])==(q['counts'],q['prediction'])
        elif e[0]=='p':
            _,tag,wash,tape=e;q=r['new'][tag];newkeys.append(tag);c=collections.Counter();h=collections.Counter()
            assert len(tape)==len(q['records'])
            for (l,seq,y),(l2,y2,a,p) in zip(tape,q['records']):
                assert (l,y)==(l2,y2) and a in (0,1)
                assert (p is not None)==(l=='S')
                if p is not None:assert abs(sum(p)-1)<1e-12
                c[l]+=1;h[l]+=int(np.argmax(p)==y if l=='S' else a==y)
            assert {l:h[l]/n for l,n in c.items()}==q['metrics']
    assert j==len(r['actions'])==len(r['rewards'])==len(r['outcomes'])==len(r['gate_trace']) and k==len(r['p_h']) and dict(counts)==r['p_opportunity']
    assert len(ph)==len(r['old'])==4 and set(newkeys)==set(r['new']) and score(r,i)==r['score']
    assert digest(r['final_snapshot'])==r['final_snapshot_sha'] and r['replay16']
    return j+sum(len(q['actions']) for q in r['old'])+sum(len(q['records']) for q in r['new'].values())

def summarize(cases):
    out={}
    for arm in ARMS:
        rs=[x['arms'][arm]['score'] for x in cases]
        g={k:sum(v[k] for v in rs) for k in rs[0] if k!='curve'}
        family={f:sum(x['arms'][arm]['score']['J'] for x in cases if x['family']==f) for f in ('XOR','MUX')}
        accepted=all(g[k]>=7 for k in ('J','R','F','K')) and g['E']==8 and min(family.values())>=3
        out[arm]=dict(gates=g,families=family,accepted=accepted)
    losses={k:sum(x['arms']['V1']['score'][k] and not x['arms']['DYN']['score'][k] for x in cases) for k in ('B','Tpos','A','Q','M','G','P','S','U','V','REORG','K','E','J')}
    return dict(arms=out,paired_losses=losses,accepted=all(x['accepted'] for x in out.values()) and max(losses.values())<=1)

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False);start=time.perf_counter()
    def save(path,obj):path.write_text(dump(obj)+'\n')
    pre=preflight();save(out/'preflight.json',pre);print('preflight PASS',flush=True)
    cases=[]
    for i in range(8):
        mp,inds,ev=bank.build(i);case=dict(case=i,seed=bank.SEED+i,family='XOR' if i<4 else 'MUX',mapping=mp,indices=inds,tape_sha=digest(dump(ev)),arms={})
        for arm in ARMS:
            r=run(i,arm,mp,ev);r['audit_decisions']=audit(i,mp,ev,r);case['arms'][arm]=r
            save(out/f'case{i}_{arm}.json',dict(case=i,seed=case['seed'],mapping=mp,indices=inds,tape_sha=case['tape_sha'],arm=arm,result=r));print(i,arm,r['score'],round(time.perf_counter()-start,2),flush=True)
        cases.append(case)
    summary=summarize(cases);summary.update(decisions=sum(r['audit_decisions'] for c in cases for r in c['arms'].values()),cases=[dict(case=c['case'],family=c['family'],seed=c['seed'],tape_sha=c['tape_sha'],arms={a:r['score'] for a,r in c['arms'].items()}) for c in cases],environment=dict(python=platform.python_version(),numpy=np.__version__,platform=platform.platform()),wall_seconds=time.perf_counter()-start,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    save(out/'summary.json',summary);print('DONE',summary,flush=True)
if __name__=='__main__':main()
