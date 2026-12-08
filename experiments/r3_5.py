"""R3.5 evaluator. Fixed contract, sequential case checkpointing."""
import os,time,sys,json,hashlib,resource,itertools,copy,platform,traceback
from pathlib import Path
import numpy as np
import torch
from threadpoolctl import threadpool_info
from predictive_value_reference import PredictiveValue,HistoryTD,RidgeReadout,inputs,choose,state_hash,snapshot,require
# Frozen R3.3 generator and analytic mass/transition functions. Never pass truth to learner.
import r3_3 as ref
START=time.monotonic(); ARMS=('PRED-JOINT','RESET-P','PERM-P','DIRECT-JOINT','HISTORY-TD'); SEED=2026120803300
BASE=Path(__file__).parent
CHECKS=[]; ROW=None

def sha(x):return hashlib.sha256(x).hexdigest()
def digest(x):return sha(x.tobytes())
def guard():
    require(time.monotonic()-START<LOCAL_CAP,'local time cap');require(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss<1024**2,'RSS cap')
def ck(x,name):require(bool(x),name);CHECKS.append(name)
def atomic(p,d):
    p=Path(p);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(d,allow_nan=False,separators=(',',':'))+'\n');os.replace(t,p)
def histories(L=6):
    x=np.arange(2)[:,None];a=np.empty((2,0),int)
    for _ in range(L):
        n=len(x);x,a=np.concatenate([np.column_stack((x,np.full(n,b))) for aa,b in itertools.product(range(2),repeat=2)]),np.concatenate([np.column_stack((a,np.full(n,aa))) for aa,b in itertools.product(range(2),repeat=2)])
    return x,a
X,A=histories()
# Precomputed observed prefix only. Hidden root retained by evaluator.
def prefix(theta,t):
    f,p0,p1=theta;s=(t[:,0]>=.5).astype(int);x=[s^(t[:,1]<.25)];a=[]
    for i in range(6):
        aa=(t[:,2+3*i]>=.5).astype(int);a.append(aa);s=s^(aa==f)^(t[:,3+3*i]<np.where(aa==0,p0,p1));x.append(s^(t[:,4+3*i]<.25))
    return np.stack(x,1),np.stack(a,1),s

def env(theta,s,t,eta):
    stage=[0];root=[None];relay=[None];f,p0,p1=theta
    def transition(ar,aj):
        if aj is None:
            require(stage[0]==0,'root order');root[0]=ar.copy();relay[0]=s^(ar==f)^(t[:,20]<np.where(ar==0,p0,p1));stage[0]=1
            return (relay[0]^(t[:,21]<.25)).astype(int)
        require(stage[0]==1 and np.array_equal(root[0],ar),'relay order');stage[0]=2
        return ((ar==(s^eta))&(aj==relay[0])).astype(float)
    return transition

def model_features(m,x,a,lesion=False):
    h,o=m.encode(x,a,lesion);z=m.feature(h[:,-1],o[:,-1]);return z,h,o

def pol_net(m,c,lesion=False,reader=None):
    with torch.no_grad():
        z,h,o=model_features(m,X,A,lesion);zp=z.numpy();pp=torch.sigmoid(o[:,-1]).numpy().astype(float)
        v=torch.sigmoid(m.roots[c](z)).numpy() if reader is None else np.column_stack([reader.predict(('root',aa),zp) for aa in range(2)])
        ar=choose(v);js=[]
        for x in (0,1):
            vv,fr=m.relay(z,h,ar,np.full(len(X),x),c,lesion)
            if reader is None:j=choose(vv.numpy())
            else:
                scores=np.empty((len(X),2));f=fr.numpy()
                for aa in (0,1):
                    k=ar==aa
                    for jj in (0,1):scores[k,jj]=reader.predict(('relay',aa,jj),f[k])
                j=choose(scores)
            js.append(j)
    return ar,np.column_stack(js),pp

def suffix_codes(x,a):
    k=x[:,-1].astype(np.int64);out=[k.copy()]
    for i in range(2,x.shape[1]+1):
        k=k|(a[:,-i+1].astype(np.int64)<<(2*i-3))|(x[:,-i].astype(np.int64)<<(2*i-2));out.append(k.copy())
    return out

def history_scores(m,c,stage,ar,codes):
    v=np.full((len(codes[0]),2),.5)
    for i,k in enumerate(codes,1):
        # ephemeral dense lookup; same suffix policy as dictionary, no learned extra state
        n=1<<(2*i-1);tab=np.full((n,2),.5);ok=np.zeros(n,bool)
        for key,row in m.q.items():
            if key[:4]==(c,stage,ar,i):tab[key[4]]=row[:2];ok[key[4]]=min(row[2:])>=4
        if i==1:v=tab[k].copy()
        else:
            mask=ok[k];v[mask]=tab[k[mask]]
    return v

def pol_history(m,c):
    ar=choose(history_scores(m,c,0,-1,suffix_codes(X,A)));js=[]
    for r in (0,1):
        v=np.empty((len(X),2))
        for aa in (0,1):
            k=ar==aa;xx=np.column_stack((X[k],np.full(k.sum(),r)));ax=np.column_stack((A[k],ar[k]));v[k]=history_scores(m,c,1,aa,suffix_codes(xx,ax))
        js.append(choose(v))
    return ar,np.column_stack(js),None

def score(pol,idx,eta,e=.25):
    ar,j,pp=pol;m=(M if e==.25 else MN)[:,idx,:];total=m.sum(1);val=0.
    for aa,x,jj in itertools.product(range(2),repeat=3):
        k=(ar==aa)&(j[:,x]==jj);s=aa^eta;val+=float(m[k,s].sum()*ref.T[aa,idx,s,jj]*ref.emit(x,e)[jj])
    p={'R':val,'policy_sha':sha(ar.tobytes()+j.tobytes())}
    if pp is not None and e==.25:
        tru=m@ref.COEFF[0][1].reshape(ref.H,2,2)[idx]/total[:,None];pp=np.clip(pp,1e-7,1-1e-7);p['LL']=float(np.sum(total[:,None]*(-tru*np.log(pp)-(1-tru)*np.log1p(-pp)))/2)
    return p

def oracle(idx,eta,e=.25):
    m=(M if e==.25 else MN)[:,idx,:];p0,p1=ref.TH[idx,1:3];v=np.maximum((1-p0)*m[:,eta],(1-p1)*m[:,1^eta]).sum();last=0.
    for x in (0,1):
        mm=m[X[:,-1]==x].sum(0);last+=max((1-p0)*mm[eta],(1-p1)*mm[1^eta])
    return float(v),float(last)

def probe(m,idx,c,eta,opt=None,gate=False):
    guard();neural=isinstance(m,PredictiveValue);before=state_hash(m) if neural else sha(json.dumps(m.snapshot()).encode());r0=digest(torch.get_rng_state().numpy());oo=sha(json.dumps(snapshot(m,opt),sort_keys=True).encode()) if neural else None
    pol=pol_net(m,c) if neural else pol_history(m,c);p=score(pol,idx,eta);p['O'],p['L']=oracle(idx,eta)
    null=score(pol,idx,eta,.5)['R'];p['NULL']=null;require(null<=oracle(idx,eta,.5)[0]+1e-12,'NULL exceeded')
    if neural and gate:
        p['lesion']=score(pol_net(m,c,True),idx,eta)['R'];sham=copy.deepcopy(m);require(score(pol_net(sham,c),idx,eta)=={k:v for k,v in p.items() if k in ('R','LL','policy_sha')},'sham')
    require(before==(state_hash(m) if neural else sha(json.dumps(m.snapshot()).encode())) and r0==digest(torch.get_rng_state().numpy()),'probe mutation')
    if neural:require(oo==sha(json.dumps(snapshot(m,opt),sort_keys=True).encode()),'optimizer mutation')
    return p

def refit(m,tape,idx,eta):
    x,a,ar,xr,aj,r=tape
    with torch.no_grad():
        z,h,o=model_features(m,x,a);_,f=m.relay(z,h,ar,xr,0);z=z.numpy();f=f.numpy()
    rd=RidgeReadout()
    for aa in (0,1):
        k=ar==aa;rd.fit(('root',aa),z[k],r[k]);
        for j in (0,1):
            k=(ar==aa)&(aj==j);rd.fit(('relay',aa,j),f[k],r[k])
    p=score(pol_net(m,0,reader=rd),idx,eta);p['groups']=[int(np.sum(ar==aa)) for aa in (0,1)]+[int(np.sum((ar==aa)&(aj==j))) for aa,j in itertools.product(range(2),repeat=2)];return p

def fixtures():
    global M,MN
    M,_=ref.allmass();MN,_=ref.allmass(.5);ck(M.shape==(8192,32,2) and np.max(abs(M.sum((0,2))-1))<1e-12,'mass');ck(np.max(abs(MN.sum((0,2))-1))<1e-12,'NULL mass')
    for idx in range(32):
        row=PAIRED[idx]
        for k,c,eta in [('A0',0,int(ref.TH[idx,3])),('B1',1,int(ref.TH[idx,4])),('A2',0,1-int(ref.TH[idx,3]))]:
            o,l=oracle(idx,eta);ck(abs(o-row['probes'][k]['O'])<1e-12 and abs(l-row['probes'][k]['L'])<1e-12,'archive oracle')
        o,l=oracle(idx,0,.5);ck(abs(o-l)<1e-12,'NULL oracle')
    torch.manual_seed(0);m=PredictiveValue();ck(sum(p.numel() for p in m.parameters())==1094,'param count')
    x=np.array([[0,1,0,1,0,1,0],[1,0,1,0,1,0,1]]);a=np.array([[0,1,0,1,0,1],[1,0,1,0,1,0]]);b=inputs(x,a);ck(np.array_equal(b[0,0].numpy(),[-1,0,0]) and np.array_equal(b[0,1].numpy(),[1,1,0]),'lag')
    with torch.no_grad():
        h,o=m.encode(x,a);hl,ol=m.encode(x,a,True);hh,oo=m.encode(x[0:1],a[0:1]);ck(torch.max(abs(o[0]-oo[0]))<1e-6,'batch individual');ck(np.array_equal(choose(m.root(x,a,0)[0].numpy()),np.ones(2)),'tie')
        ck(torch.max(abs(hl[:,-1]-m.gru(b[:,-1:])[0][:,0]))<1e-6,'reset h')
    t=torch.tensor([.4,.6],requires_grad=True);y=torch.tensor([.2,.8],requires_grad=True);loss=torch.nn.functional.mse_loss(t,y.detach());loss.backward();ck(y.grad is None and torch.allclose(t.grad,torch.tensor([.2,-.2])),'TD detach')
    rd=RidgeReadout();rd.fit('a',np.array([[1.,1.],[1.,1.]]),np.array([.2,.6]));ck(np.allclose(rd.predict('a',np.array([[9.,9.]])),.4),'ridge constant')
    opt=m.opt();orig=state_hash(m);before=state_hash(m,'roots.1');gr=state_hash(m,'gru.');u=np.array([[.9,.2,.9,.2],[.9,.2,.9,.2]])
    z=np.full((2,23),.9);s=np.array([0,1]);tr=env((0,.02,.02),s,z,0)
    ar,xr,aj,r,stat=m.train_batch(x,a,0,u,tr,opt);ck(np.array_equal(ar,[1,1]) and np.array_equal(xr,[0,1]) and np.array_equal(r,[0,1]),'causal transition/reward');ck(before==state_hash(m,'roots.1') and gr!=state_hash(m,'gru.') and stat[2]>0,'active update')
    # Previously active context must not drift when inactive, even with Adam momentum.
    old_a=state_hash(m,'roots.0');old_rel=state_hash(m,'relays.1');tr=env((0,.02,.02),s,z,0);m.train_batch(x,a,1,u,tr,opt);ck(old_a==state_hash(m,'roots.0') and old_rel==state_hash(m,'relays.1'),'inactive Adam heads')
    with torch.no_grad():
        vr=m.root(x,a,0)[0].numpy();vs=np.concatenate([m.root(x[i:i+1],a[i:i+1],0)[0].numpy() for i in range(len(x))]);ck(np.max(abs(vr-vs))<1e-6 and np.array_equal(choose(vr),choose(vs)),'batched actions')
    hm=HistoryTD();ks=hm.keys(x[0],a[0],0,0);hm.update(ks,0,.8);hm.update(ks,1,0.);ck(np.allclose(hm.scores(ks),history_scores(hm,0,0,-1,suffix_codes(x[:1],a[:1]))[0]),'suffix parity')
    opt_before=sha(json.dumps(snapshot(m,opt),sort_keys=True).encode());probe(m,0,0,0,opt,True);ck(opt_before==sha(json.dumps(snapshot(m,opt),sort_keys=True).encode()),'no reward mutation');ck(state_hash(copy.deepcopy(m))==state_hash(m),'clone')
    # Permutation preserves labels within action; gather selects action only.
    logits=torch.arange(24,dtype=torch.float32).reshape(2,6,2);v=logits.gather(2,torch.from_numpy(a)[:,:,None]).squeeze(2);ck(float(v[0,1])==3,'BCE gather')
    yy=x[:,1:].copy();rng=np.random.default_rng(0);before=[sorted(yy[a==aa]) for aa in (0,1)]
    for aa in (0,1):k=a==aa;yy[k]=rng.permutation(yy[k])
    ck(before==[sorted(yy[a==aa]) for aa in (0,1)],'perm marginal')
    g=np.random.default_rng(0);st=copy.deepcopy(g.bit_generator.state);v=g.random(4);g.bit_generator.state=st;ck(np.array_equal(v,g.random(4)),'rng restore');guard()

def run_case(idx):
    global ROW
    guard();start=time.monotonic();seed=SEED+idx;theta=ref.TH[idx,:3];ea,eb=ref.TH[idx,3:].astype(int);pre=ref.tape(seed,0,256);ts=[ref.tape(seed,i+1,512) for i in range(3)];us=[ref.tape(seed,i+4,512)[:,:4] for i in range(3)];hashes=[digest(x) for x in [pre,*ts,*us]]
    require(hashes==PAIRED[idx]['tape_hashes'],'paired tape hash');ROW=dict(index=idx,seed=seed,tape_hashes=hashes,arms={});px,pa,_=prefix(theta,pre);base_seed=int(np.random.SeedSequence([seed,7]).generate_state(1)[0]);perm_model=None;refit_data=None;refit_models={}
    for name in ARMS:
        guard();st=time.monotonic();torch.manual_seed(base_seed);m=HistoryTD() if name=='HISTORY-TD' else PredictiveValue(name=='DIRECT-JOINT');neural=isinstance(m,PredictiveValue);arm=dict(status='RUNNING',probes={},curves={},states={},counts=[]);ROW['arms'][name]=arm
        opt=m.opt() if neural else None;initial=copy.deepcopy(m) if neural else None
        if neural:
            arm['states']['initial']=snapshot(m,opt);arm['LL_initial']=probe(m,idx,0,ea,opt)['LL']
            prng=np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,8]))) if name=='PERM-P' else None
            if name!='DIRECT-JOINT':
                for i in range(0,256,4):guard();m.pretrain(px[i:i+4],pa[i:i+4],opt,prng)
            arm['LL_P']=probe(m,idx,0,ea,opt)['LL'];arm['states']['P']=snapshot(m,opt)
            if name=='PRED-JOINT':refit_models={'initial':initial,'P':copy.deepcopy(m)}
            if name=='PERM-P':perm_model=copy.deepcopy(m);arm['perm_rng_state']=prng.bit_generator.state
            if name=='RESET-P':m.load_state_dict(initial.state_dict())
            opt=m.opt();arm['LL_after_reset']=probe(m,idx,0,ea,opt)['LL']
        for phase,(c,eta) in enumerate(((0,ea),(1,eb),(0,1-ea))):
            x,a,s=prefix(theta,ts[phase]);vis=np.zeros((2,2),int);rw=0;grads=[];losses=[];oldt=state_hash(m,'gru.') if neural else None;prevgru=[p.detach().clone() for p in m.gru.parameters()] if neural else None;records=[]
            for i in range(0,512,4):
                guard();sl=slice(i,i+4);tr=env(theta,s[sl],ts[phase][sl],eta);args=(x[sl],a[sl],c,us[phase][sl],tr)
                ar,xr,aj,r,stat=m.train_batch(*args,opt) if neural else m.train_batch(*args)
                np.add.at(vis,(ar,aj),1);rw+=int(r.sum())
                if stat:losses.append(stat[0]);grads.append(stat[2])
                if name=='PRED-JOINT' and phase==0:records.append((x[sl].copy(),a[sl].copy(),ar.copy(),xr.copy(),aj.copy(),r.copy()))
                if i+4 in (32,128):arm['curves'][f'{phase}_{i+4}']=probe(m,idx,c,eta,opt)
            if name=='PRED-JOINT' and phase==0:
                refit_data=tuple(np.concatenate([t[k] for t in records]) for k in range(6));refit_models['A']=copy.deepcopy(m);arm['refit_tape']=[v.tolist() for v in refit_data]
            arm['counts'].append(dict(visits=vis.tolist(),rewarded=rw,loss_mean=float(np.mean(losses)) if neural else None,grad_max=max(grads) if neural else None,gru_change=float(sum((p.detach()-q).square().sum() for p,q in zip(m.gru.parameters(),prevgru))**.5) if neural else None,gru_hash_changed=(oldt!=state_hash(m,'gru.')) if neural else None))
            arm['states'][str(phase)]=snapshot(m,opt) if neural else m.snapshot()
            if phase==0:keys=[('A0',0,ea)]
            elif phase==1:keys=[('A1',0,ea),('B1',1,eb)]
            else:keys=[('A2',0,1-ea),('B2',1,eb)]
            for k,cc,ee in keys:arm['probes'][k]=probe(m,idx,cc,ee,opt,True)
            arm['curves'][f'{phase}_512']=arm['probes'][keys[0 if phase!=1 else 1][0]]
            if phase==2:arm['old_A']=probe(m,idx,0,ea,opt)
        p=arm['probes'];g=[p[k]['R']-p[k]['O']+.02 for k in p]+[p[k]['R']-p[k]['L']-.02 for k in p]+[p['A1']['R']-p['A0']['R']+.02,p['B2']['R']-p['B1']['R']+.02,p['A1']['R']-arm['old_A']['R']-.40];arm['F_margins']=g;arm['F']=bool(min(g)>=-1e-12)
        if neural:arm['C1_margins']=[p[k]['R']-p[k]['lesion']-.02 for k in p];arm['LL_margins']=[arm['LL_initial']-arm['LL_P']-.01]+[arm['LL_P']+.02-p[k]['LL'] for k in ('A0','B1','A2')]
        arm.update(status='COMPLETE',seconds=time.monotonic()-st,rng_hash=digest(torch.get_rng_state().numpy()),torch_rng=torch.get_rng_state().tolist(),logical_weights_bytes=sum(p.numel()*p.element_size() for p in m.parameters()) if neural else None)
    pp=ROW['arms']['PRED-JOINT'];refit_models['PERM-P']=perm_model;pp['refits']={k:refit(m,refit_data,idx,ea) for k,m in refit_models.items()};pp['C2_margin']=pp['refits']['A']['R']-pp['refits']['initial']['R']-.02
    pp['C_margins']=pp['F_margins']+pp['LL_margins']+pp['C1_margins']+[pp['C2_margin']];pp['C']=bool(min(pp['C_margins'])>=-1e-12 and all(z['gru_hash_changed'] and z['grad_max']>0 and z['gru_change']>0 for z in pp['counts']))
    require(hashes==[digest(x) for x in [pre,*ts,*us]],'tape mutation');ROW['seconds']=time.monotonic()-start;ROW['status']='COMPLETE';return ROW

if __name__=='__main__':
    # one invocation per bounded lot; save every case, no overwrite
    out=Path(sys.argv[1]);out.mkdir(exist_ok=True);start_idx=int(sys.argv[2]);end_idx=int(sys.argv[3]);LOCAL_CAP=float(sys.argv[4]);assert 0<=start_idx<end_idx<=32
    PAIRED=json.loads((BASE/'paired_manifest.json').read_text());torch.set_num_threads(1);torch.set_num_interop_threads(1);torch.use_deterministic_algorithms(True)
    meta=dict(status='RUNNING',start=start_idx,end=end_idx,checks=CHECKS,environment=dict(python=platform.python_version(),torch=torch.__version__,numpy=np.__version__,pools=threadpool_info()),files={p:sha((BASE/p).read_bytes()) for p in ('predictive_value_reference.py','r3_5.py','paired_manifest.json')})
    try:
        ck(all(p['num_threads']==1 for p in threadpool_info()),'threads');fixtures()
        for idx in range(start_idx,end_idx):
            ROW=None;p=out/f'case{idx:02}.json';require(not p.exists(),'case already saved');row=run_case(idx);atomic(p,row)
        meta['status']='COMPLETE'
    except Exception as ex:
        meta['status']='STOP_INSTRUMENT';meta['error']=repr(ex);meta['traceback']=traceback.format_exc();
        if ROW is not None:atomic(out/f'partial{ROW["index"]:02}.json',ROW)
    meta['seconds']=time.monotonic()-START;meta['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss;atomic(out/f'lot{start_idx:02}.json',meta);print(meta['status'],meta.get('error'),meta['seconds'],meta['rss_kib'],flush=True)
