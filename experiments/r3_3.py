"""R3.3 frozen evaluator, all histories, no training labels from hidden states."""
import hashlib,itertools,json,os,platform,resource,sys,time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info
from belief_reference import *
START=time.monotonic(); CAP=290.; SEED=2026120803300
ROWS=[]; CHECKS=[]
def guard():
    require(time.monotonic()-START<CAP and resource.getrusage(resource.RUSAGE_SELF).ru_maxrss<1024**2,'resource cap')
def check(ok,name): require(ok,name); CHECKS.append(name)
def hashw(w): return hashlib.sha256(w.tobytes()).hexdigest()
def allmass(e=.25,L=6):
    # each row represents the same causal history for every hypothesis
    m=np.stack([np.broadcast_to(.5*emit(x,e),(H,2)) for x in (0,1)])
    last=np.arange(2)
    for _ in range(L):
        guard(); children=[]; xs=[]
        for a in range(2):
            p=.5*np.einsum('nhs,hst->nht',m,T[a])
            for x in range(2): children.append(p*emit(x,e)); xs.append(np.full(len(m),x))
        m=np.concatenate(children); last=np.concatenate(xs)
    return m,last
M=None; XL=None; ML=None
def evaluate(w,idx,c,eta,last=False,e=.25,cache=None):
    masses,xlast,ml=cache if cache is not None else (M,XL,ML)
    # idx is evaluator's true hypothesis; only select true masses for scoring
    true=masses[:,idx,:]; total=true.sum(1); ww=masses*w[None,:,None]
    jcoef,dcoef=COEFF[c] if e==.25 else weights(c,e)
    pm=ml[xlast]*w[None,:,None] if last else ww
    v=(pm.reshape(-1,H*2)@jcoef).reshape(-1,2,2,2)
    # Normalize root score by policy evidence mass, relay by x marginal
    vv=v.max(axis=-1).sum(axis=-1)/pm.sum(axis=(1,2))[:,None]
    a=choose(vv); k=np.arange(len(a)); vsel=v[k,a]
    # denominator for observed x, computed from pm and learned transition
    pred=(pm.reshape(-1,H*2)@dcoef)[k,a]/pm.sum(axis=(1,2))
    denom=np.stack([1-pred,pred],axis=1)
    j=choose(vsel/(pm.sum(axis=(1,2))[:,None,None]*denom[:,:,None]))
    tv=0.
    for aa,x,jj in itertools.product(range(2),repeat=3):
        ix=(a==aa)&(j[:,x]==jj); sr=aa^eta
        tv+=float(true[ix,sr].sum()*T[aa,idx,sr,jj]*emit(x,e)[jj])
    # expected log loss uses entire learned history, even LAST (policy restriction only)
    probs=(ww.reshape(-1,H*2)@dcoef)/ww.sum(axis=(1,2))[:,None]
    tru=(true@dcoef.reshape(H,2,2)[idx])/total[:,None]
    ll=float(np.sum(total[:,None]*(-tru*np.log(probs)-(1-tru)*np.log1p(-probs)))/2)
    return dict(R=tv,LL=ll,policy_sha=hashlib.sha256(a.tobytes()+j.tobytes()).hexdigest())
def fixtures():
    global M,XL,ML
    M,XL=allmass(); ML=np.stack([np.broadcast_to(.5*emit(x),(H,2)) for x in (0,1)])
    check(M.shape==(8192,H,2) and np.max(abs(M.sum(axis=(0,2))-1))<1e-12,'mass/history')
    check(np.allclose(start(PRIOR,1).sum(axis=0),[.25,.75]),'emission')
    m=start(PRIOR,1); aa=advance(m,0,0); raw=np.array([[sum(m[h,s]*T[0,h,s,t]*emit(0)[t] for s in range(2)) for t in range(2)] for h in range(H)])
    check(np.max(abs(aa-norm(raw)))<1e-12,'manual posterior')
    for c in range(2):
        w=np.arange(1,H+1,dtype=float);w/=w.sum();q=hazard(w,c);check(abs(q.sum()-1)<1e-12 and np.array_equal(PERM[PERM[:,c],c],np.arange(H)) and abs(q[TH[:,4-c]==1].sum()-w[TH[:,4-c]==1].sum())<1e-12,'hazard')
        for L in (0,1):
            mm,_=allmass(L=L)
            for m0 in mm:
                m0=norm(m0*PRIOR[:,None]);jv=jvals(m0,c)[0]
                for a,x,j in itertools.product(range(2),repeat=3):
                    z=sum(m0[h,s]*T[a,h,s,j]*emit(x)[j] for h in range(H) for s in range(2) if a==s^int(TH[h,3+c]))
                    require(abs(z-jv[a,x,j])<1e-12,'manual J')
                require(abs(root_scores(m0,c)[0]-sum(max(jv[0,x]) for x in range(2)))<1e-12,'manual Q')
        CHECKS.append('manual J/Q L0/L1')
    b=Belief(); w=b.snapshot(); b.begin(0,0,False)
    try: b.relay(0); raise AssertionError('order accepted')
    except ValueError: pass
    for _ in range(6): b.prefix(0,1)
    b.root();b.relay(0);b.finish(None);check(np.array_equal(w,b.w),'no feedback')
    b.restore(w);check(np.array_equal(w,b.snapshot()),'snapshot')
    for reward in (0.,.8):
        b.begin(1,0,True)
        for _ in range(6):b.prefix(0,1)
        a=b.root();j=b.relay(0); joint=b.joint.copy(); expected=np.array([sum(joint[h,s,t] for s,t in itertools.product(range(2),repeat=2) if (a==s^int(TH[h,3]) and j==t)==(reward==.8)) for h in range(H)])
        b.finish(reward);check(np.allclose(b.w,norm(expected),rtol=0,atol=1e-12),'reward likelihood')
    try:norm(np.zeros(H));raise AssertionError('zero mass accepted')
    except ValueError:CHECKS.append('zero mass')
    nm,nx=allmass(.5);nml=np.stack([np.broadcast_to(.5*emit(x,.5),(H,2)) for x in (0,1)])
    for i in range(0,H,2):
        w=np.eye(H)[i];eta=int(TH[i,3]); f,p0,p1=TH[i,:3];t=M[:,i,:]
        o=np.maximum((1-p0)*t[:,eta],(1-p1)*t[:,1^eta]).sum()
        check(abs(evaluate(w,i,0,eta)['R']-o)<1e-12,'R3.1 oracle')
        check(abs(evaluate(w,i,0,eta,e=.5,cache=(nm,nx,nml))['R']-evaluate(w,i,0,eta,last=True,e=.5,cache=(nm,nx,nml))['R'])<1e-12,'NULL')
    g=np.random.Generator(np.random.PCG64(0)); state=g.bit_generator.state; u=g.random(2);g.bit_generator.state=state;check(np.array_equal(u,g.random(2)),'RNG restore')
    v=evaluate(PRIOR,0,0,0);check(v==evaluate(PRIOR.copy(),0,0,0),'sham')
    check(int(choose(np.array([1.,0.])))==0 and int(choose(np.array([0.,0.])))==1,'action mapping')

def tape(seed,d,N):
    g=np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,d])))
    return g.random((N,23))
def episode(b,theta,z,c=None,eta=None,u=None):
    f,p0,p1=theta; s=int(z[0]>=.5);x=s^int(z[1]<.25);b.begin(x,c,True)
    for i in range(6):
        a=int(z[2+3*i]>=.5);p=(p0,p1)[a]; b.prediction(a)
        s^=int(a==f)^int(z[3+3*i]<p);x=s^int(z[4+3*i]<.25);b.prefix(a,x)
    if c is None:b.end_prefix();return None
    sr=s;a=b.root(u[:2]);s^=int(a==f)^int(z[20]<(p0,p1)[a]);b.prediction(a);x=s^int(z[21]<.25);j=b.relay(x,u[2:]);r=.8 if a==sr^eta and j==s else 0.;b.finish(r);return a,j,r

def run_case(idx):
    start_time=time.monotonic(); seed=SEED+idx; theta=TH[idx,:3]; ea,eb=TH[idx,3:].astype(int); pre=tape(seed,0,256); ts=[tape(seed,i+1,512) for i in range(3)]; us=[tape(seed,i+4,512)[:,:4] for i in range(3)]
    tape_hashes=[hashw(x) for x in [pre,*ts,*us]]
    row=dict(index=idx,seed=seed,params=TH[idx].tolist(),arms={},tape_hashes=tape_hashes); ROWS.append(row)
    for name in ('FULL','LAST','RESET-P'):
        b=Belief(name=='LAST'); arm=dict(status='RUNNING',probes={},curves={},counts=[],weights={});row['arms'][name]=arm
        prior=evaluate(b.w,idx,0,ea)['LL']
        for z in pre:guard();episode(b,theta,z)
        arm['LL_prior']=prior;arm['LL_P']=evaluate(b.w,idx,0,ea)['LL'];arm['weights']['P']=b.w.tolist(); arm['P_hash']=hashw(b.w)
        if name=='RESET-P':b.restore(PRIOR.copy())
        arm['LL_after_reset']=evaluate(b.w,idx,0,ea)['LL']
        def probe(key,c,eta,gate=False):
            guard(); h=hashw(b.w);w=b.snapshot();q=evaluate(w,idx,c,eta,b.last);o=evaluate(np.eye(H)[idx if eta==int(TH[idx,3+c]) else idx^int((2,1)[c])],idx,c,eta);l=evaluate(np.eye(H)[idx if eta==int(TH[idx,3+c]) else idx^int((2,1)[c])],idx,c,eta,True)
            q.update(O=o['R'],L=l['R']);
            if name=='FULL' and gate:
                q['lesion']=evaluate(w,idx,c,eta,True)['R'];require(q['R']==evaluate(w.copy(),idx,c,eta)['R'],'sham')
            require(hashw(b.w)==h,'probe mutation');return q
        for phase,(c,eta) in enumerate(((0,ea),(1,eb),(0,1-ea))):
            visits=np.zeros((2,2),int); rewards=0
            for i,(z,u) in enumerate(zip(ts[phase],us[phase])):
                guard();a,j,r=episode(b,theta,z,c,eta,u);visits[a,j]+=1;rewards+=int(r>.0)
                if i+1 in (32,128):arm['curves'][f'{phase}_{i+1}']=probe('',c,eta)
            arm['counts'].append(dict(visits=visits.tolist(),rewarded=rewards));arm['weights'][str(phase)]=b.w.tolist(); arm.setdefault('hashes',{})[str(phase)]=hashw(b.w)
            if phase==0:arm['probes']['A0']=probe('',0,ea,True);arm['curves']['0_512']=arm['probes']['A0']
            if phase==1:
                arm['probes']['A1']=probe('',0,ea,True);arm['probes']['B1']=probe('',1,eb,True);arm['curves']['1_512']=arm['probes']['B1']
            if phase==2:
                arm['probes']['A2']=probe('',0,1-ea,True);arm['probes']['B2']=probe('',1,eb,True);arm['curves']['2_512']=arm['probes']['A2'];arm['old_A']=probe('',0,ea)
        p=arm['probes']; gaps=[p[k]['R']-p[k]['O']+.02 for k in p]+[p[k]['R']-p[k]['L']-.02 for k in p]+[p['A1']['R']-p['A0']['R']+.02,p['B2']['R']-p['B1']['R']+.02,p['A1']['R']-arm['old_A']['R']-.40];arm['margins']=gaps;arm['F']=bool(min(gaps)>=-1e-12);arm['status']='COMPLETE'
    require(tape_hashes==[hashw(x) for x in [pre,*ts,*us]],'tape mutation');row['seconds']=time.monotonic()-start_time

def main():
    check(all(p['num_threads']==1 for p in threadpool_info()),'one thread');fixtures();run_case(0)
    projected=time.monotonic()-START+1.5*31*ROWS[0]['seconds']+20
    require(projected<=CAP,'projection cap')
    for idx in range(1,H):run_case(idx)
    full=[r['arms']['FULL'] for r in ROWS];acq=[a['LL_prior']-a['LL_P'] for a in full];m=np.array([a['margins'] for a in full]);l=np.array([[v['R']-v['lesion'] for v in a['probes'].values()] for a in full]);F=sum(a['F'] for a in full)
    summary=dict(F={n:sum(r['arms'][n]['F'] for r in ROWS) for n in ('FULL','LAST','RESET-P')},acq_count=sum(x>=.01 for x in acq),acq_mean=float(np.mean(acq)),means=m.mean(0).tolist(),lesion_count=int(np.sum(l.min(1)>=.02)),lesion_mean=l.mean(0).tolist(),projection=projected)
    ok=F>=28 and min(summary['means'])>=-1e-12 and summary['acq_count']>=28 and summary['acq_mean']>=.01 and summary['lesion_count']>=28 and min(summary['lesion_mean'])>=.02
    return ('PASS_REFERENCE' if ok else 'FAIL_REFERENCE'),summary
if __name__=='__main__':
    out=Path(sys.argv[1]);require(not out.exists(),'output exists');summary={}
    try:status,summary=main();error=None
    except Exception as ex:status='STOP_INSTRUMENT';error=repr(ex)
    result=dict(status=status,error=error,summary=summary,cases=ROWS,checks=CHECKS,learned_bytes=PRIOR.nbytes,transient_belief_bytes=H*2*8,transient_pair_bytes=H*4*8,history_mass_bytes=0 if M is None else M.nbytes,source_sha256={p:hashlib.sha256(Path(__file__).with_name(p).read_bytes()).hexdigest() for p in ('belief_reference.py','r3_3.py')},seconds=time.monotonic()-START,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,environment=dict(python=platform.python_version(),numpy=np.__version__,pools=threadpool_info()))
    out.write_text(json.dumps(result,allow_nan=False,indent=2)+'\n'); print(status,error,summary,result['seconds'])
