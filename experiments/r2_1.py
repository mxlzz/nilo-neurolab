"""R2.1 development factorial; no historical gates, no external environment."""
import hashlib, itertools, json, resource, sys, time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info
from neurocore.transition_reference import TransitionReference, VARIANTS, ALPHA, LIMIT, envelope

PAIRS=list(itertools.product((-1,1),repeat=2))
SEEDS=tuple(range(2026120702100,2026120702116))
BUDGET=290.0

def check(ok,msg):
    if not ok: raise RuntimeError(msg)

def sha(b): return hashlib.sha256(b).hexdigest()

def guard(deadline):
    check(time.monotonic()<deadline,'STOP_BUDGET')
    check(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024<2**30,'STOP_RSS')

def transition(s,a,targets):
    if s in (0,1): return 2+2*s+int(a==1),0.,False
    c=(s-2)//2; prior=(-1,1)[(s-2)%2]
    return None, .8 if (prior,a)==targets[c] else 0.,True

def learned(m):
    return (m.values.tobytes(),m.visits.tobytes(),None if m.edges is None else m.edges.tobytes())

def rngstate(m): return json.dumps(m.rng.bit_generator.state,sort_keys=True)

def episode(m,c,targets,train):
    s=c; actions=[]; margins=[]
    for _ in range(2):
        m.observe(s); token,v,a=m.decide(train); ns,r,term=transition(s,a,targets)
        m.finish(token,r if train else None,ns,term); actions.append(a); margins.append(float(v[1]-v[0])); s=ns
    return actions,r,margins

def clone(m):
    peer=TransitionReference(m.variant,0); peer.restore(m.snapshot()); return peer

def reject(fn):
    try: fn()
    except (ValueError,TypeError,OverflowError): return
    raise RuntimeError('bad input accepted')

def fixtures():
    out=[]
    for A,B in itertools.product(PAIRS,repeat=2):
        for c,target in enumerate((A,B)):
            check(transition(c,-1,(A,B))[0]!=transition(c,1,(A,B))[0],'root do')
            for pair in PAIRS:
                ns,rr,done=transition(c,pair[0],(A,B)); check(rr==0 and not done,'root reward')
                check(transition(ns,pair[1],(A,B))==(None,.8 if pair==target else 0.,True),'terminal truth')
    # Manual deterministic actions via private fixture state, no RNG or forcing in main.
    for name in VARIANTS:
        m=TransitionReference(name,0)
        def force(s, a, r, ns, terminal):
            m.observe(s); m.a=int(a==1); m.mode=True; m.tick+=1; m.phase='DECIDED'; m.finish(m.tick,r,ns,terminal)
        force(0,1,0.,3,False); force(3,1,.8,None,True)
        check(abs(m.values[3,1]-.2)<1e-15,'relay first update')
        if name=='MC90': check(abs(m.values[0,1]-.18)<1e-15,'MC return')
        elif name=='MODEL90': check(abs(m.scores(0,2)[1]-.18)<1e-15,'learned planning')
        else:
            check(m.values[0,1]==0.,'initial root zero')
            if name=='Q90':
                peer=clone(m); peer.observe(0); peer.a=1; peer.mode=True; peer.tick+=1; peer.phase='DECIDED'; peer.gamma=0.; peer.finish(peer.tick,0.,3,False)
                check(peer.values[0,1]==0. and np.array_equal(peer.values[3],m.values[3]),'bootstrap ablated')
            force(0,1,0.,3,False); check(abs(m.values[0,1]-(.045 if name=='Q90' else 0.))<1e-15,'TD target'); force(3,1,0.,None,True)
        snap=m.snapshot(); peer=clone(m); check(peer.snapshot()==snap,'snapshot restore')
        before=learned(m); rs=rngstate(m); expected=episode(m,0,((1,1),(1,1)),False); check(learned(m)==before and rngstate(m)==rs,'active no feedback')
        check(episode(peer,0,((1,1),(1,1)),False)==expected and peer.snapshot()==m.snapshot(),'restore continuation')
        p=clone(m); q=clone(m); check(episode(p,0,((1,1),(1,1)),True)==episode(q,0,((1,1),(1,1)),True) and p.snapshot()==q.snapshot(),'RNG restore')
        s=m.snapshot(); reject(lambda:m.restore(b'{}')); check(m.snapshot()==s,'atomic reject'); reject(lambda:m.decide(False)); reject(lambda:m.observe(-1))
        doc=json.loads(s)['payload']; doc['tick']=LIMIT-1; m.restore(envelope(doc)); m.observe(0); t,_,_=m.decide(False); ns,_,_=transition(0,1,((1,1),(1,1))); m.finish(t,None,ns,False); reject(lambda:m.observe(ns))
        cap=TransitionReference(name,0); cap.observe(0); token,_,act=cap.decide(True); cap.visits[0,int(act==1)]=LIMIT; before=learned(cap); reject(lambda:cap.finish(token,0.,2+int(act==1),False)); check(learned(cap)==before,'visit overflow atomic')
        n=TransitionReference(name,0); n.observe(0); tok,_,act=n.decide(True); ns=2+int(act==1); n.finish(tok,0.,ns,False); n.observe(ns); tok,_,_=n.decide(True); n.finish(tok,0.,None,True); check(np.all(n.values==0) and int(n.visits.sum())==2,'zero event null')
        out.append({'variant':name,'status':'PASS','array_bytes':n.numeric_array_bytes(),'learned_bytes':n.learned_bytes(),'snapshot_bytes':len(n.snapshot())})
    return out

def clone_from(name,snap):
    m=TransitionReference(name,0);m.restore(snap);return m

def run_arm(name,seed,A,B,deadline):
    m=TransitionReference(name,seed); initial_rng=rngstate(m); stages=[]; f=True; lesion_failure=False; count=0
    for phase,c,targets,probes in [('A',0,(A,B),(0,)),('B',1,(A,B),(0,1)),('A_REVISED',0,(tuple(-a for a in A),B),(0,1))]:
        start=time.monotonic(); before_B=m.values[[1,4,5]].copy(); train_trace=[]; reward_count=0
        for ep in range(512):
            if ep%64==0:guard(deadline)
            a,r,_=episode(m,c,targets,True);train_trace.append(str(PAIRS.index(tuple(a))));reward_count+=int(r==.8);count+=2
        if phase=='A_REVISED':check(np.array_equal(m.values[[1,4,5]],before_B),'B untouched')
        learned_before=learned(m);rs=rngstate(m); observations={str(i):[] for i in probes}; trace=[]
        for _ in range(16):
            for i in probes:
                a,r,margin=episode(m,i,targets,False);observations[str(i)].append({'actions':a,'reward':r,'margin':margin});count+=2
        check(learned(m)==learned_before and rngstate(m)==rs,'probe mutation')
        phase_pass=all(row['reward']==.8 for rows in observations.values() for row in rows);f &= phase_pass
        snap=m.snapshot(); sham=clone(m); lesion=clone(m); lesion.values.fill(0.)
        if lesion.edges is not None:lesion.edges.fill(-2)
        diag=[]
        for i in probes:
            a1,r1,_=episode(sham,i,targets,False);a2,r2,_=episode(lesion,i,targets,False)
            check(a1==observations[str(i)][0]['actions'],'sham mismatch')
            diag.append({'context':i,'sham':a1,'sham_reward':r1,'lesion':a2,'lesion_reward':r2})
            if i==0 and a2[0]!=targets[i][0]:lesion_failure=True
        if name=='Q00':check(np.all(m.values[:2]==0),'Q00 root nonzero')
        compact={k:{'episodes':len(v),'pair_codes':''.join(str(PAIRS.index(tuple(x['actions']))) for x in v),'reward_count':sum(x['reward']==.8 for x in v),'first':v[0],'all_margins_equal':all(x['margin']==v[0]['margin'] for x in v),'margins_if_different':None if all(x['margin']==v[0]['margin'] for x in v) else [x['margin'] for x in v]} for k,v in observations.items()}
        stages.append({'phase':phase,'train_actions':''.join(train_trace),'train_reward_count':reward_count,'probes':compact,'pass':phase_pass,'checkpoint':json.loads(snap),'snapshot_sha256':sha(snap),'diagnostic':diag,'seconds':time.monotonic()-start})
    check(count==3232,'decision count');check(lesion_failure,'root inversion lesion diagnostic')
    return dict(variant=name,seed=seed,F=bool(f),decisions=count,stages=stages,learned_bytes=m.learned_bytes(),numeric_array_bytes=m.numeric_array_bytes(),snapshot_bytes=len(m.snapshot()),initial_rng=initial_rng,final_rng=rngstate(m))

def main():
    start=time.monotonic();deadline=start+BUDGET;out=Path('results/r2_1.json');check(not out.exists(),'no repeat')
    report=dict(status='RUNNING',contract='R2.0',budget_seconds=BUDGET,preflight_allowance_seconds=10,source_sha256=sha(Path('neurocore/transition_reference.py').read_bytes()),runner_sha256=sha(Path(__file__).read_bytes()),cases=[])
    try:
        check(np.__version__=='2.3.5' and all(t['num_threads']==1 for t in threadpool_info()),'runtime')
        report['fixture']=fixtures();controls=time.monotonic()-start;guard(deadline)
        for i,(A,B) in enumerate(itertools.product(PAIRS,repeat=2)):
            ts=time.monotonic();case={'index':i,'A':A,'B':B,'seed':SEEDS[i],'arms':[]};report['cases'].append(case)
            for name in VARIANTS:case['arms'].append(run_arm(name,SEEDS[i],A,B,deadline))
            check(len(set(a['final_rng'] for a in case['arms']))==1,'common RNG consumption');case['seconds']=time.monotonic()-ts
            if i==0:
                report['projection_seconds']=controls+24*case['seconds']+20;check(report['projection_seconds']<=BUDGET,'STOP_BUDGET_PROJECTION')
            guard(deadline)
        report['F']={n:sum(a['F'] for c in report['cases'] for a in c['arms'] if a['variant']==n) for n in VARIANTS}
        check(report['F']['Q00']==0,'Q00 diagnostic');report['status']='COMPLETE'
    except Exception as e:report['status']='STOP';report['error']=type(e).__name__+': '+str(e)
    finally:
        report['elapsed_seconds']=time.monotonic()-start;report['rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024;report['decisions']=sum(a['decisions'] for c in report['cases'] for a in c['arms']);out.write_text(json.dumps(report,separators=(',',':'),allow_nan=False)+'\n');print({k:v for k,v in report.items() if k!='cases'},flush=True)
    return 0 if report['status']=='COMPLETE' else 1

if __name__=='__main__':sys.exit(main())
