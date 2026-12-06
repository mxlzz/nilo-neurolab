"""AM5.1 frozen reference screening. CPU, single BLAS thread. No training network."""
import os
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ[k]='1'
import numpy as np
import hashlib, json, sys, time, resource, pathlib, base64, importlib.metadata as md
from threadpoolctl import threadpool_info
D=32; SIG=.25; VAR=SIG**2; I=np.eye(D); UNIF=I/D
GROUPS=(range(0,16),range(16,20),range(20,28),range(28,32)); NS=(128,12,128,12)
ARMS=('ZERO','IND','RANDOM','LEARN-FULL','LEARN-LOWRANK','FROZEN-FULL','FROZEN-LOWRANK','LOCK-LOWRANK','ORACLE','ORACLE-MIX','FROZEN-ORACLE-MIX')
ELIG=('LEARN-FULL','LEARN-LOWRANK','LOCK-LOWRANK'); FROZEN=(5,6,6); CONDITIONS=('EXPAND','STABLE','NULL')
ROOT=pathlib.Path(__file__).resolve().parent; SOURCE=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(); RECORD=hashlib.sha256(md.distribution('numpy').read_text('RECORD').encode()).hexdigest()
EXPECTED_RECORD='54d42d8b30f975a36b67c23ccc2856fb8829a81f62f70bdb92d8c5ff1e7710ec'
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(a): return sha(np.ascontiguousarray(a).tobytes())
def canon(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def rng(seed,domain): return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,domain])))
def orth(seed,domain):
    q,r=np.linalg.qr(rng(seed,domain).normal(size=(D,D))); return q*np.where(np.diag(r)<0,-1.,1.)
def gen(seed):
    Q=orth(seed,1); R=orth(seed,6)[:,:4]; A=rng(seed,2).normal(size=(32,D)); X=rng(seed,3).normal(size=(3168,D)); eps=rng(seed,4).normal(0,SIG,size=3168)
    order=rng(seed,5); perm=order.permutation(32); ids=[]; ends=[]
    for group,n in zip(GROUPS,NS):
        for _ in range(n): ids.extend(order.permutation(list(group)))
        ends.append(len(ids))
    ids=np.array(ids); op=perm[ids]; P3=Q[:,:3]@Q[:,:3].T; q=Q[:,3]; P4=P3+np.outer(q,q)
    weights=np.zeros((3,32,D)); weights[:2,:,:3]=1/3; weights[0,20:,:3]=1/6; weights[0,20:,3]=.5; weights[2,:,:]=1/D
    b=(A[None,:,:]*np.sqrt(weights))@Q.T
    Y=np.einsum('td,ctd->ct',X,b[:,ids,:])+eps[None,:]
    probes=rng(seed,7).normal(size=(4,32,64,D))
    return Q,R,A,X,eps,ids,op,np.array(ends),perm,b,Y,weights,probes,P3,P4

def prior(M,count,rank):
    if not count: return UNIF.copy()
    v,U=np.linalg.eigh((M+M.T)/(2*count)); v=np.maximum(v,0)
    if rank: v[:-rank]=0
    if v.sum()==0:return UNIF.copy()
    C=(U*(.75*v/v.sum()))@U.T+.25*UNIF
    return (C+C.T)/2

def precision(C): return VAR*np.linalg.solve(C,I)
def update_moment(S,z):
    inv=np.linalg.solve(S,I); bh=inv@z; return np.outer(bh,bh)-VAR*inv

def oracle_m(S,z,Q,weights):
    use=weights>0; U=Q[:,use]; return U@np.linalg.solve(U.T@S@U+np.diag(VAR/weights[use]),U.T@z)

def run_condition(g,ci):
    Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes,P3,P4=g
    # Agent's shared physical sufficient statistics; no group, phase, b or weights passed to update.
    S=np.zeros((32,D,D)); z=np.zeros((32,D)); counts=np.zeros(32,dtype=np.int64)
    M=np.zeros((D,D)); nc=0; C=np.stack([UNIF,UNIF,.75/4*(R@R.T)+.25*UNIF,UNIF,UNIF,UNIF,UNIF,UNIF]); prec=np.stack([precision(c) for c in C]); lock=np.zeros((32,D)); frozen=False
    prior_time=0.; update_time=0.; pred_time=np.zeros(len(ARMS)); post_time=0.; probe_time=0.
    preds=np.zeros((len(ARMS),len(X))); snapshots=[]; covs=[]; moments=[]; seen=[]; probe_hashes=[]; countshots=[]
    # Evaluator-only known conditional covariances; no exposure to agent prior functions.
    Ctrue=np.stack([(Q*ww)@Q.T for ww in W[ci]])
    pmix=np.stack([precision(.75*c+.25*UNIF) for c in Ctrue]); pold=pmix[0].copy()
    def read(j,task,record=True):
        v=np.zeros((len(ARMS),D))
        for k in range(1,7):
            t=time.perf_counter(); v[k]=np.linalg.solve(S[j]+prec[k],z[j]); pred_time[k]+=time.perf_counter()-t if record else 0
        v[7]=lock[j]
        t=time.perf_counter(); v[8]=oracle_m(S[j],z[j],Q,W[ci,task]); pred_time[8]+=time.perf_counter()-t if record else 0
        t=time.perf_counter(); v[9]=np.linalg.solve(S[j]+pmix[task],z[j]); pred_time[9]+=time.perf_counter()-t if record else 0
        t=time.perf_counter(); v[10]=np.linalg.solve(S[j]+pold,z[j]); pred_time[10]+=time.perf_counter()-t if record else 0
        return v
    for t,(j,task,x,y) in enumerate(zip(op,ids,X,Y[ci])):
        v=read(j,task); preds[:,t]=v@x
        t0=time.perf_counter(); S[j]+=np.outer(x,x); z[j]+=x*y; counts[j]+=1; update_time+=time.perf_counter()-t0
        if counts[j]==128:
            t0=time.perf_counter(); M+=update_moment(S[j],z[j]); nc+=1
            for k,rank in ((3,0),(4,4)):
                C[k]=prior(M,nc,rank); prec[k]=precision(C[k]);
                if not frozen: C[k+2]=C[k]; prec[k+2]=prec[k]
            C[7]=C[4]; prec[7]=prec[4]; prior_time+=time.perf_counter()-t0
        t0=time.perf_counter(); lock[j]=np.linalg.solve(S[j]+prec[7],z[j]); pred_time[7]+=time.perf_counter()-t0
        if t+1 in ends:
            t0=time.perf_counter(); cp=len(snapshots); active=np.flatnonzero(counts); arr=np.zeros((len(ARMS),32,D)); present=np.zeros(32,dtype=bool); present[active]=True
            before=(digest(S),digest(z),digest(counts),digest(M),digest(C),digest(lock)); hashes=[]
            inverse=np.argsort(perm)
            for jj in active:
                task=int(inverse[jj]); arr[:,jj]=read(jj,task,False)
                tp=time.perf_counter(); h=digest(arr[:,jj]@probes[cp,jj].T); assert h==digest(arr[:,jj]@probes[cp,jj].T); hashes.append([int(jj),h]); probe_time+=time.perf_counter()-tp
            assert before==(digest(S),digest(z),digest(counts),digest(M),digest(C),digest(lock))
            assert np.allclose(arr[7,active],lock[active],rtol=0,atol=0)
            if cp==0:
                assert np.array_equal(C[3:5],C[5:7]); assert np.array_equal(arr[3:5],arr[5:7]); frozen=True
            else: assert np.array_equal(C[5:7],covs[0][5:7])
            assert np.all(np.isfinite(arr)); assert np.allclose(np.trace(C,axis1=1,axis2=2),1.)
            assert np.min(np.linalg.eigvalsh(C))>=.25/D-1e-12
            snapshots.append(arr); covs.append(C.copy()); moments.append(M.copy()); seen.append(present); countshots.append(counts.copy()); probe_hashes.append(hashes); post_time+=time.perf_counter()-t0
    assert nc==24 and counts.sum()==3168 and len(snapshots)==4
    logical= S.nbytes+z.nbytes+counts.nbytes+M.nbytes+C[4].nbytes+prec[4].nbytes+lock.nbytes+8 # upper numeric state per eligible arm; fixed arms need less
    assert logical<1048576 and rss()<1073741824
    return dict(S=S,z=z,counts=counts,post=np.stack(snapshots),C=np.stack(covs),M=np.stack(moments),seen=np.stack(seen),countshots=np.stack(countshots),preds=preds),dict(probe_hashes=probe_hashes,prior_time=prior_time,common_stats_update_seconds=update_time,solve_seconds=pred_time.tolist(),checkpoint_seconds=post_time,probe_seconds=probe_time,logical_numeric_bytes_upper=int(logical))

def metrics(data):
    # Compute from archived posterior snapshots and true b (evaluator), no fitting.
    Q=data['Q']; b=data['b']; perm=data['perm']; ids=data['ids']; Y=data['Y']; P3=Q[:,:3]@Q[:,:3].T; q=Q[:,3]
    E=np.full((3,len(ARMS),4,4),np.nan); pre=np.zeros((3,len(ARMS),4)); geom=[]
    for ci in range(3):
        post=data[f'c{ci}_post']; preds=data[f'c{ci}_preds']; C=data[f'c{ci}_C']; assert np.all(np.isfinite(post)) and np.all(np.isfinite(preds))
        for cp in range(4):
            for gi,group in enumerate(GROUPS):
                if gi<=cp:
                    j=perm[list(group)]; E[ci,:,cp,gi]=np.mean(np.sum((post[cp][:,j,:]-b[ci,list(group),:][None,:,:])**2,axis=-1),axis=-1)
                if cp==0: mask=np.isin(ids,list(group)); pre[ci,:,gi]=np.mean((preds[:,mask]-Y[ci,mask])**2,axis=1)
            for k in (3,4,5,6,7):
                vals,U=np.linalg.eigh(C[cp,k]); sub=U[:,-4:]; proj=sub@sub.T
                geom.append(dict(condition=CONDITIONS[ci],cp=cp,arm=ARMS[k],q_energy=float(q@proj@q),P3_energy=float(np.trace(P3@proj)),principal_cosines=np.linalg.svd(Q[:,:3].T@sub,compute_uv=False).tolist(),gap=float(vals[-4]-vals[-5])))
    def er(ci,k,cp,gi): return float(E[ci,k,cp,gi])
    o=[er(0,1,1,1)-er(0,8,1,1)-.15,er(0,1,3,3)-er(0,8,3,3)-.15,er(0,10,3,3)-er(0,9,3,3)-.10]
    margins={}
    for k,f in zip((3,4,7),FROZEN):
        m={}
        for ci,cond in enumerate(CONDITIONS[:2]):
            for cp,gi,name in ((1,1,'newA'),(3,3,'newB')):
                m[f'{cond}_{name}_risk']=.25-er(ci,k,cp,gi); m[f'{cond}_{name}_gain']=er(ci,1,cp,gi)-er(ci,k,cp,gi)-.10
            m[f'{cond}_B_revision']=er(ci,f,3,3)-er(ci,k,3,3)+(.05 if ci==1 else -.10)
            m[f'{cond}_sourceA']=.15-er(ci,k,0,0); m[f'{cond}_sourceB']=.15-er(ci,k,2,2)
            for gi in (0,1):m[f'{cond}_retain{gi}']=.05-(er(ci,k,3,gi)-er(ci,k,1,gi))
            m[f'{cond}_retainAnew_risk']=.25-er(ci,k,3,1)
        for cp,gi,name in ((1,1,'newA'),(3,3,'newB')):m[f'NULL_{name}']=.05-(er(2,k,cp,gi)-er(2,1,cp,gi))
        margins[ARMS[k]]=m
    # JSON null for absent cells, not zeros or exclusions.
    return dict(E=np.where(np.isfinite(E),E,None).tolist(),prequential=pre.tolist(),geometry=geom,opportunity=o,margins=margins)

def save_world(seed,folder):
    t=time.perf_counter(); g=gen(seed); Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes,P3,P4=g
    arrays=dict(Q=Q,R=R,A=A,ids=ids,op=op,ends=ends,perm=perm,b=b,Y=Y,W=W); extra=[]
    for ci in range(3):
        a,meta=run_condition(g,ci); arrays.update({f'c{ci}_{k}':v for k,v in a.items()}); extra.append(meta)
    result=metrics(arrays); manifest={k:dict(shape=list(a.shape),dtype=str(a.dtype),sha256=digest(a)) for k,a in arrays.items()}
    meta=dict(seed=seed,source=SOURCE,record=RECORD,tape_hashes={k:digest(v) for k,v in [('X',X),('eps',eps),('probes',probes)]},array_manifest=manifest,condition_meta=extra,result=result)
    folder=pathlib.Path(folder); folder.mkdir(parents=True,exist_ok=True); p=folder/f'world_{seed}.npz'; assert not p.exists()
    np.savez_compressed(p,**arrays,meta=np.array(canon(meta)))
    report=dict(seed=seed,sha256=sha(p.read_bytes()),bytes=p.stat().st_size,seconds=time.perf_counter()-t,rss=rss(),opportunity=result['opportunity'],margins=result['margins'],source=SOURCE)
    (folder/f'world_{seed}_report.json').write_text(canon(report)+'\n')
    return report

def read_world(path):
    with np.load(path,allow_pickle=False) as f:
        meta=json.loads(str(f['meta'])); assert meta['source']==SOURCE and meta['record']==RECORD; arrays={k:f[k] for k in f.files if k!='meta'}
    assert set(arrays)==set(meta['array_manifest'])
    for k,a in arrays.items(): assert meta['array_manifest'][k]==dict(shape=list(a.shape),dtype=str(a.dtype),sha256=digest(a))
    # Reconstruct tapes only, no reference updates or learning; check exact bytes.
    g=gen(meta['seed']); Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes,P3,P4=g
    for k,v in [('X',X),('eps',eps),('probes',probes)]: assert digest(v)==meta['tape_hashes'][k]
    for k,v in [('Q',Q),('R',R),('A',A),('ids',ids),('op',op),('ends',ends),('perm',perm),('b',b),('Y',Y),('W',W)]: assert digest(arrays[k])==digest(v)
    for ci in range(3):
        for cp in range(4):
            for j,h in meta['condition_meta'][ci]['probe_hashes'][cp]: assert digest(arrays[f'c{ci}_post'][cp,:,j,:]@probes[cp,j].T)==h
    result=metrics(arrays); assert canon(result)==canon(meta['result']); return result,meta

def aggregate(rows):
    o=np.asarray([r['opportunity'] for r in rows]); out=dict(n=len(rows),opportunity_worlds=int(np.all(o>=0,axis=1).sum()),opportunity_means=o.mean(axis=0).tolist(),arms={})
    opportunity=out['opportunity_worlds']>=12 and np.all(o.mean(axis=0)>=0)
    for arm in ELIG:
        keys=list(rows[0]['margins'][arm]); a=np.asarray([[r['margins'][arm][k] for k in keys] for r in rows]); count=int(np.all(a>=0,axis=1).sum()); means=dict(zip(keys,a.mean(axis=0).tolist())); out['arms'][arm]=dict(joint_worlds=count,mean_margins=means,criterion_hits=dict(zip(keys,(a>=0).sum(axis=0).tolist())),passed=bool(count>=12 and np.all(a.mean(axis=0)>=0)))
    out['decision']='STOP_NO_OPPORTUNITY' if not opportunity else ('STOP_REFERENCE_SUFFICIENT' if any(a['passed'] for a in out['arms'].values()) else 'STOP_REFERENCE_NOT_SUFFICIENT_DIAGNOSTIC')
    out['mean_E']=np.where(np.isfinite(np.nan_to_num(np.asarray([r['E'] for r in rows],dtype=float),nan=np.inf).mean(axis=0)),np.nan_to_num(np.asarray([r['E'] for r in rows],dtype=float),nan=np.inf).mean(axis=0),None).tolist()
    out['mean_prequential']=np.mean([r['prequential'] for r in rows],axis=0).tolist(); return out

def preflight():
    start=time.perf_counter(); normx=[]; no=[]; bnorm=[]; hashes=set()
    for seed in range(93000,93032):
        Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes,P3,P4=gen(seed)
        assert np.max(abs(Q.T@Q-I))<1e-12 and np.max(abs(R.T@R-np.eye(4)))<1e-12
        assert ends.tolist()==[2048,2096,3120,3168] and sorted(perm.tolist())==list(range(32))
        assert np.bincount(ids).tolist()==[128]*16+[12]*4+[128]*8+[12]*4 and np.array_equal(op,perm[ids])
        assert np.max(abs(b[1]@(I-P3)))<1e-12 and np.max(abs(b[0,20:]@(I-P4)))<1e-12
        assert np.allclose(Y-np.einsum('td,ctd->ct',X,b[:,ids,:]),eps[None,:],atol=1e-12) and np.allclose(W.sum(axis=-1),1)
        assert digest(X) not in hashes and np.all(np.isfinite(Y)); hashes.add(digest(X)); normx.append([X.mean(),(X**2).mean()]); no.append([eps.mean(),(eps**2).mean()]); bnorm.append((b**2).sum(axis=-1).mean(axis=1))
    nx=np.mean(normx,axis=0); ne=np.mean(no,axis=0); nb=np.mean(bnorm,axis=0)
    assert abs(nx[0])<.02 and abs(nx[1]-1)<.03 and abs(ne[0])<.02 and abs(ne[1]-VAR)<.005 and np.max(abs(nb-1))<.15
    return dict(status='PASS',n=32,x_mean_var=nx.tolist(),noise_mean_var=ne.tolist(),b_mean_norm2=nb.tolist(),seconds=time.perf_counter()-start,source=SOURCE,record=RECORD,threads=threadpool_info())

def fixture(folder):
    start=time.perf_counter(); S=4*I; z=np.arange(D)/D; C=UNIF; v=np.linalg.solve(S+precision(C),z)
    assert np.allclose(v,z/(4+VAR*D)) and np.array_equal(np.linalg.solve(precision(C),np.zeros(D)),np.zeros(D))
    bh=z/4; M=update_moment(S,z); assert np.allclose(M,np.outer(bh,bh)-VAR/4*I)
    U=orth(93999,111); assert np.allclose(np.linalg.solve(U.T@S@U+precision(U.T@C@U),U.T@z),U.T@v)
    assert np.allclose(oracle_m(S,z,U,np.r_[np.ones(3)/3,np.zeros(29)]),U[:,:3]@(U[:,:3].T@z/(4+3*VAR)))
    assert np.array_equal(prior(-I,1,4),UNIF) and np.min(np.linalg.eigvalsh(prior(M,1,4)))>=.25/D-1e-12
    assert np.allclose(np.trace(prior(M,1,0)),1)
    report=save_world(93999,folder); row,meta=read_world(pathlib.Path(folder)/'world_93999.npz')
    # Gate aggregation synthetic tests independent from generated fixture results.
    import copy
    pos=copy.deepcopy(row); pos['opportunity']=[1.,1.,1.]; pos['margins']={a:{k:1. for k in pos['margins'][a]} for a in ELIG}
    neg=copy.deepcopy(pos); neg['opportunity']=[-1.,1.,1.]; neg['margins']={a:{k:-1. for k in pos['margins'][a]} for a in ELIG}
    no=copy.deepcopy(neg); no['opportunity']=[1.,1.,1.]
    assert aggregate([pos]*16)['decision']=='STOP_REFERENCE_SUFFICIENT'
    assert aggregate([pos]*11+[neg]*5)['decision']=='STOP_NO_OPPORTUNITY'
    assert aggregate([no]*16)['decision']=='STOP_REFERENCE_NOT_SUFFICIENT_DIAGNOSTIC'
    return dict(status='PASS',seed=93999,categories=['posterior','n0','rotation','oracle_support','noise_correction','PSD_floor','paired_tape','frozen_sham','LOCK','probe_invariance','archive_read','aggregate_gates'],world=report,seconds=time.perf_counter()-start,rss=rss(),source=SOURCE,record=RECORD,threads=threadpool_info())

def main():
    assert sys.version_info[:3]==(3,13,5) and np.__version__=='2.3.5' and RECORD==EXPECTED_RECORD
    assert all(t['num_threads']==1 for t in threadpool_info())
    mode=sys.argv[1]; folder=pathlib.Path(sys.argv[2]); folder.mkdir(parents=True,exist_ok=True)
    if mode=='preflight': out=preflight(); name='preflight.json'
    elif mode=='fixture': out=fixture(folder); name='fixture.json'
    elif mode=='world':
        seed=int(sys.argv[3]); assert 92000<=seed<=92015; out=save_world(seed,folder); name=f'world_{seed}_stdout.json'
    elif mode=='aggregate':
        t=time.perf_counter(); rows=[]; records=[]
        for seed in range(92000,92016):
            p=folder/f'world_{seed}.npz'; row,meta=read_world(p); rep=json.loads((folder/f'world_{seed}_report.json').read_text()); assert rep['sha256']==sha(p.read_bytes()) and rep['bytes']==p.stat().st_size and meta['seed']==seed and rep['source']==SOURCE; rows.append(row); records.append(rep)
        out=aggregate(rows); out.update(records=records,rows=rows,seconds=time.perf_counter()-t,source=SOURCE,record=RECORD,rss=rss()); name='summary.json'
    else: raise ValueError(mode)
    (folder/name).write_text(canon(out)+'\n'); print(canon({k:v for k,v in out.items() if k not in ('rows','records','mean_E','mean_prequential','margins')}),flush=True)
if __name__=='__main__': main()
