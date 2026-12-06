"""AM5.3 frozen diagnostic; generator/legacy policy adapted from AM5.1 blob 14b0a99c."""
import os
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ[k]='1'
import numpy as np
import hashlib,json,sys,time,resource,pathlib,importlib.metadata as md
from threadpoolctl import threadpool_info
D=32; SIG=.25; VAR=SIG**2; I=np.eye(D); C0=I/D; LOG2PI=np.log(2*np.pi)
GROUPS=(range(0,16),range(16,20),range(20,28),range(28,32)); NS=(128,12,128,12)
CONDS=('EXPAND','STABLE','NULL','SHIFT')
ARMS=('ZERO','IND','RANDOM','LEARN-FULL','LEARN-LOWRANK','FROZEN-FULL','FROZEN-LOWRANK','LOCK-LOWRANK','ORACLE','ORACLE-MIX','FROZEN-ORACLE-MIX','CAPTURE','GLOBAL','LOCAL','COMBINED','F-CAPTURE','F-GLOBAL','F-LOCAL','F-COMBINED','ORACLE-LOCAL-MIX','ORACLE-COHORT-MIX')
ELIG=(12,13,14); FROZEN={3:5,4:6,7:6,12:16,13:17,14:18}; MIX=(13,14,17,18,19,20)
LAM=np.array([0,.25,.5,.75,1.]); WGRID=np.array([.05,.25,.5,.75,.95]); KS=(0,1,4,8,12)
SRC=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(); RECORD=hashlib.sha256(md.distribution('numpy').read_text('RECORD').encode()).hexdigest()
EXPECTED='54d42d8b30f975a36b67c23ccc2856fb8829a81f62f70bdb92d8c5ff1e7710ec'
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(a):return sha(np.ascontiguousarray(a).tobytes())
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def rss():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def rng(s,d):return np.random.Generator(np.random.PCG64(np.random.SeedSequence([s,d])))
def orth(s,d):
 q,r=np.linalg.qr(rng(s,d).normal(size=(D,D)));return q*np.where(np.diag(r)<0,-1.,1.)
def gen(s):
 Q=orth(s,1);R=orth(s,6)[:,:4];A=rng(s,2).normal(size=(32,D));X=rng(s,3).normal(size=(3168,D));eps=rng(s,4).normal(0,SIG,size=3168)
 order=rng(s,5);perm=order.permutation(32);ids=[];ends=[]
 for group,n in zip(GROUPS,NS):
  for _ in range(n):ids.extend(order.permutation(list(group)))
  ends.append(len(ids))
 ids=np.array(ids);op=perm[ids];W=np.zeros((4,32,D));W[:2,:,:3]=1/3;W[0,20:,:3]=1/6;W[0,20:,3]=.5;W[2,:,:]=1/D;W[3]=W[0];W[3,28:,:]=1/D
 b=(A[None,:,:]*np.sqrt(W))@Q.T;Y=np.einsum('td,ctd->ct',X,b[:,ids,:])+eps[None,:]
 probes=rng(s,7).normal(size=(4,32,64,D));return Q,R,A,X,eps,ids,op,np.array(ends),perm,b,Y,W,probes

def prior(M,n,rank):
 if not n:return C0.copy()
 v,U=np.linalg.eigh((M+M.T)/(2*n));v=np.maximum(v,0)
 if rank:v[:-rank]=0
 if v.sum()==0:return C0.copy()
 C=(U*(.75*v/v.sum()))@U.T+.25*C0;return (C+C.T)/2

def prec(C):return VAR*np.linalg.solve(C,I)
def moment(S,z):
 inv=np.linalg.solve(S,I);b=inv@z;return np.outer(b,b)-VAR*inv

def gaussian(S,z,C):
 # Return posterior mean, covariance and marginal log evidence up to common terms.
 A=S+prec(C);V=np.linalg.solve(A,I);m=V@z
 sign,ld=np.linalg.slogdet(A);sc,lc=np.linalg.slogdet(C);assert sign==sc==1
 return m,VAR*V,.5*(z@m/VAR-ld-lc+D*np.log(VAR))
def evidence(S,z,C):return gaussian(S,z,C)[2]
def oracle(S,z,Q,w):
 use=w>0;U=Q[:,use];c=w[use];A=U.T@S@U+np.diag(VAR/c);V=np.linalg.solve(A,np.eye(len(c)));m=V@(U.T@z)
 return U@m,VAR*(U@V@U.T),.5*((U.T@z)@m/VAR-np.linalg.slogdet(A)[1]-np.log(c).sum()+len(c)*np.log(VAR))
def logit(w):return np.log(w)-np.log1p(-w)
def prob(l):return np.exp(-np.logaddexp(0.,-l))
def mixmean(m0,m1,l):
 w=prob(l);return (1-w)*m0+w*m1

def logdens(m,V,x,y):
 v=VAR+x@V@x;assert v>0 and np.isfinite(v)
 return -.5*(LOG2PI+np.log(v)+(y-x@m)**2/v)
def mixlog(a,b,l):return np.logaddexp(a-np.logaddexp(0.,l),b-np.logaddexp(0.,-l))
def pick(values,grid):
 best=np.max(values);return float(grid[np.flatnonzero(values>=best-1e-10)[0]])
def calibrate(S,z,M,done):
 # Sorted opaque IDs for exact order invariance and stable summation. Exclude j.
 js=np.flatnonzero(done);K=len(js);total=M[js].sum(axis=0) if K else np.zeros((D,D));C=prior(total,K,4)
 scores=np.zeros((32,5));valid=np.zeros(32,dtype=bool)
 if K<4:return C,0.,.5,scores,valid
 for j in js:
  other=js[js!=j];P=prior(M[other].sum(axis=0),K-1,4);base=evidence(S[j],z[j],C0)
  scores[j]=[0.]+[evidence(S[j],z[j],(1-l)*C0+l*P)-base for l in LAM[1:]];valid[j]=True
 ll=scores[js].sum(axis=0);delta=scores[js,-1];ww=np.array([np.logaddexp(np.log1p(-w),np.log(w)+delta).sum() for w in WGRID]);return C,pick(ll,LAM),pick(ww,WGRID),scores,valid

def run_condition(g,ci):
 Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes=g;N=len(ARMS); S=np.zeros((32,D,D));z=np.zeros((32,D));counts=np.zeros(32,dtype=np.int64)
 M=np.zeros_like(S);done=np.zeros(32,dtype=bool);Cfull=C0.copy();C1=C0.copy();lam=0.;w=.5;Ffull=C0.copy();F1=C0.copy();Flam=0.;Fw=.5;frozen=False
 random=.75/4*(R@R.T)+.25*C0;lock=np.tile(C0,(32,1,1));snap=np.zeros((32,8,D,D));init=np.zeros((32,8));versions=np.full((32,8),-1,dtype=np.int16);cohort_ll=np.zeros(32);pool_ver=0;fver=0
 # snap order capture/global/local/combined and F variants; no evaluator condition in selection.
 pred=np.zeros((N,len(X)));ll=np.zeros_like(pred);wp=np.zeros((6,len(X)));wa=np.zeros_like(wp);posts=[];probeh=[];pool=[];pool_scores=[];pool_valid=[];pool_C=[];cs=[];ksnap=np.zeros((N,8,len(KS),D));kw=np.zeros((6,8,len(KS)));kdone=np.zeros((8,len(KS)),dtype=bool)
 Ctrue=np.stack([(Q*ww)@Q.T for ww in W[ci]]);pmix=.75*Ctrue+.25*C0;pold=pmix[0].copy();newids=list(range(16,20))+list(range(28,32));newindex={j:i for i,j in enumerate(newids)}
 Cb_w=np.r_[np.repeat(1/6,3),.5,np.zeros(28)];timeparts=dict(population=0.,read=0.,update=0.,probes=0.);maxlogical=0
 # Identical posterior components reused within event; keys identify exact prior bytes.
 def get(j,task,cohort_override=None):
  cache={};m=np.zeros((N,D));vg=[None]*N;mix={};evs={}
  def ga(C):
   key=C.tobytes()
   if key not in cache:cache[key]=gaussian(S[j],z[j],C)
   return cache[key]
  def setg(k,C):
   m[k],vg[k],evs[k]=ga(C)
  for k,C in ((1,C0),(2,random),(3,Cfull),(4,C1),(5,Ffull),(6,F1),(7,lock[j]),(9,pmix[task]),(10,pold)):setg(k,C)
  m[8],vg[8],evs[8]=oracle(S[j],z[j],Q,W[ci,task]);a=ga(C0)
  for k in (11,12,15,16):setg(k,snap[j,k-11 if k<15 else k-11])
  # indices 0..3 and 4..7, shared prior capture for mix; odds use exact marginal evidence.
  for k,si in ((13,2),(14,3),(17,6),(18,7)):
   c=ga(snap[j,si]);l=logit(init[j,si])+c[2]-a[2];m[k]=mixmean(a[0],c[0],l);mix[k]=(a,c,l)
  # local/coalition oracles applicable only to new B in EXPAND/SHIFT; other events use label oracle for descriptive completeness.
  if ci in (0,3) and task>=28:
   c=oracle(S[j],z[j],Q,Cb_w);l=c[2]-a[2];lc=cohort_ll.sum() if cohort_override is None else cohort_override
   for k,od in ((19,l),(20,lc)):m[k]=mixmean(a[0],c[0],od);mix[k]=(a,c,od)
  else:
   for k in (19,20):m[k]=m[8];vg[k]=vg[8];evs[k]=evs[8]
  return m,vg,mix
 def weightv(mix):return np.array([prob(mix[k][2]) if k in mix else np.nan for k in MIX])
 def snapshot(j):
  snap[j]=np.stack([C1,(1-lam)*C0+lam*C1,C1,C1,F1,(1-Flam)*C0+Flam*F1,F1,F1]);init[j]=[1.,1.,.5,w,1.,1.,.5,Fw];versions[j]=[pool_ver]*4+[fver]*4
 def fingerprint():return tuple(digest(v) for v in (S,z,counts,M,done,Cfull,C1,Ffull,F1,snap,init,versions,lock,cohort_ll))
 for t,(j,task,x,y) in enumerate(zip(op,ids,X,Y[ci])):
  st=time.perf_counter()
  if counts[j]==0:snapshot(j)
  mv,vg,mix=get(j,task);pred[:,t]=mv@x;wp[:,t]=weightv(mix)
  for k in range(1,N):
   if k in mix:
    a,c,l=mix[k];ll[k,t]=mixlog(logdens(a[0],a[1],x,y),logdens(c[0],c[1],x,y),l)
   else:ll[k,t]=logdens(mv[k],vg[k],x,y)
  if task in newindex and counts[j]==0:
   q=newindex[task];ksnap[:,q,0]=mv;kw[:,q,0]=weightv(mix);kdone[q,0]=True
  timeparts['read']+=time.perf_counter()-st;st=time.perf_counter();S[j]+=np.outer(x,x);z[j]+=x*y;counts[j]+=1
  if ci in (0,3) and task>=28:cohort_ll[j]=oracle(S[j],z[j],Q,Cb_w)[2]-evidence(S[j],z[j],C0)
  timeparts['update']+=time.perf_counter()-st
  if counts[j]==128:
   st=time.perf_counter();assert not done[j];M[j]=moment(S[j],z[j]);done[j]=True;pool_ver+=1;Cfull=prior(M[done].sum(axis=0),int(done.sum()),0);C1,lam,w,score,valid=calibrate(S,z,M,done)
   if not frozen:Ffull=Cfull.copy();F1=C1.copy();Flam=lam;Fw=w;fver=pool_ver
   pool.append([t,j,lam,w]);pool_scores.append(score);pool_valid.append(valid);pool_C.append(np.stack([Cfull,C1]));timeparts['population']+=time.perf_counter()-st
  lock[j]=C1
  if task in newindex and counts[j] in KS[1:]:
   q=newindex[task];ki=KS.index(int(counts[j]));mm,_,mi=get(j,task);ksnap[:,q,ki]=mm;kw[:,q,ki]=weightv(mi);kdone[q,ki]=True
  # All mixture post weights, not only targets. Same priors after feedback.
  a=gaussian(S[j],z[j],C0)[2]
  for wi,si in enumerate((2,3,6,7)):
   wa[wi,t]=prob(logit(init[j,si])+evidence(S[j],z[j],snap[j,si])-a)
  wa[4,t]=prob(cohort_ll[j]) if ci in (0,3) and task>=28 else np.nan
  wa[5,t]=prob(cohort_ll.sum()) if ci in (0,3) and task>=28 else np.nan
  if t+1 in ends:
   st=time.perf_counter();cp=len(posts);state=fingerprint();mm=np.zeros((N,32,D));hh=[];inverse=np.argsort(perm)
   for jj in np.flatnonzero(counts):
    mm[:,jj]=get(jj,int(inverse[jj]))[0];hh.append([int(jj),digest(mm[:,jj]@probes[cp,jj].T)])
   assert fingerprint()==state and np.all(np.isfinite(mm));posts.append(mm);probeh.append(hh);cs.append(np.stack([Cfull,C1,Ffull,F1]))
   if cp==0:
    assert np.array_equal(mm[3:5],mm[5:7]) and np.array_equal(mm[11:15],mm[15:19]);frozen=True
   else:assert np.array_equal(cs[0][2:],cs[-1][2:])
   if cp>0:
    # previously ended tasks unchanged for captured variants
    previous_ids=perm[np.concatenate([np.array(list(gr)) for gr in GROUPS[:cp]])];assert np.array_equal(mm[11:19,previous_ids],posts[-2][11:19,previous_ids])
   timeparts['probes']+=time.perf_counter()-st
 assert done.sum()==24 and counts.sum()==3168 and kdone.all() and np.all(np.isfinite(pred)) and np.all(np.isfinite(ll))
 # logical per arm upper includes S,z,count, M cache, Cfull/C1/frozen (conservative), snapshot per ID, lambda/w, versions, pool membership, lock if applicable, metadata allowance; archive-only instrumentation excluded.
 logical_base=S.nbytes+z.nbytes+counts.nbytes+M.nbytes+done.nbytes+4*C0.nbytes+4096
 logical={ARMS[k]:int(logical_base+(snap[:,0].nbytes+init[:,0].nbytes+versions[:,0].nbytes if 11<=k<=18 else lock.nbytes if k==7 else 0)) for k in range(8) if k!=0}
 for k in range(11,19):logical[ARMS[k]]=int(logical_base+snap[:,0].nbytes+init[:,0].nbytes+versions[:,0].nbytes)
 assert max(logical.values())<=2097152 and rss()<1073741824
 # Per-task regret for fixed captured expert trajectory; compare mixture NLL to both actual component log scores reconstructed by final marginal evidence.
 regret=[]
 for j in range(32):
  mask=op==j;a=evidence(S[j],z[j],C0);ind=ll[1,mask].sum()
  for k,si in ((13,2),(14,3),(17,6),(18,7)):
   delta=evidence(S[j],z[j],snap[j,si])-a;mixll=ll[k,mask].sum();expected=ind+np.logaddexp(np.log1p(-init[j,si]),np.log(init[j,si])+delta)
   assert abs(mixll-expected)<1e-8 and mixll>=ind+np.log1p(-init[j,si])-1e-8 and mixll>=ind+delta+np.log(init[j,si])-1e-8
   regret.append([j,k,float(mixll-ind),float(mixll-ind-delta),float(mixll-expected)])
 return dict(S=S,z=z,counts=counts,M=M,done=done,snap=snap[:,[0,1,4,5]],init=init,versions=versions,lock=lock,post=np.stack(posts),C=np.stack(cs),pool=np.array(pool),scores=np.stack(pool_scores),valid=np.stack(pool_valid),pool_C=np.stack(pool_C),pred=pred,ll=ll,wp=wp,wa=wa,ksnap=ksnap,kw=kw,regret=np.array(regret)),dict(probeh=probeh,logical=logical,time=timeparts)

def finite_list(a):return np.where(np.isfinite(a),a,None).tolist()
def metrics(d):
 b=d['b'];Y=d['Y'];perm=d['perm'];ids=d['ids'];N=len(ARMS);E=np.full((4,N,4,4),np.nan);MSE=np.zeros((4,N,4));NLL=np.full((4,N,4),np.nan);curves=np.zeros((4,N,8,5));weights=np.full((4,6,8,5),np.nan);fn=np.full((4,N,4,32),np.nan);task_ll=np.full((4,N,32),np.nan)
 for c in range(4):
  post=d[f'c{c}_post'];p=d[f'c{c}_pred'];ll=d[f'c{c}_ll'];ks=d[f'c{c}_ksnap'];weights[c]=d[f'c{c}_kw'];new=list(GROUPS[1])+list(GROUPS[3]);curves[c]=np.sum((ks-b[c,new][None,:,None,:])**2,axis=-1)
  for t in range(32):task_ll[c,1:,t]=-ll[1:,ids==t].sum(axis=1)
  for cp in range(4):
   for gi,group in enumerate(GROUPS):
    idx=list(group);mask=np.isin(ids,idx)
    if gi<=cp:
     risk=np.sum((post[cp][:,perm[idx],:]-b[c,idx,:][None,:,:])**2,axis=-1);E[c,:,cp,gi]=risk.mean(axis=1);fn[c, :,cp,idx]=risk.T
    if cp==0:MSE[c,:,gi]=np.mean((p[:,mask]-Y[c,mask])**2,axis=1);NLL[c,1:,gi]=-ll[1:,mask].mean(axis=1)
 def e(c,k,cp,gi):return float(E[c,k,cp,gi])
 opp=[e(0,1,1,1)-e(0,8,1,1)-.15,e(0,1,3,3)-e(0,8,3,3)-.15,e(0,10,3,3)-e(0,9,3,3)-.10]
 localopp=[e(0,1,3,3)-e(0,8,3,3)-.15,e(3,11,3,3)-e(3,1,3,3)-.10]
 def old(k):
  f=FROZEN[k];m={}
  for ci,cond in enumerate(CONDS[:2]):
   for cp,gi,name in ((1,1,'newA'),(3,3,'newB')):
    m[f'{cond}_{name}_risk']=.25-e(ci,k,cp,gi);m[f'{cond}_{name}_gain']=e(ci,1,cp,gi)-e(ci,k,cp,gi)-.10
   m[f'{cond}_B_revision']=e(ci,f,3,3)-e(ci,k,3,3)+(.05 if ci==1 else -.10)
   m[f'{cond}_sourceA']=.15-e(ci,k,0,0);m[f'{cond}_sourceB']=.15-e(ci,k,2,2)
   for gi in (0,1):m[f'{cond}_retain{gi}']=.05-(e(ci,k,3,gi)-e(ci,k,1,gi))
   m[f'{cond}_retainAnew_risk']=.25-e(ci,k,3,1)
  for cp,gi,name in ((1,1,'newA'),(3,3,'newB')):m[f'NULL_{name}']=.05-(e(2,k,cp,gi)-e(2,1,cp,gi))
  return m
 def local(k):
  m={'SHIFT_excess':.05-(e(3,k,3,3)-e(3,1,3,3)),'SHIFT_improve':e(3,11,3,3)-e(3,k,3,3)-.05,'EXPAND_B_risk':.25-e(0,k,3,3),'EXPAND_B_gain':e(0,1,3,3)-e(0,k,3,3)-.10,'SHIFT_retainAnew_risk':.25-e(3,k,3,1)}
  for gi in (0,1):m[f'SHIFT_retain{gi}']=.05-(e(3,k,3,gi)-e(3,k,1,gi))
  return m
 return dict(opportunity=opp,local_opportunity=localopp,replica={ARMS[k]:old(k) for k in FROZEN},local={ARMS[k]:local(k) for k in (*ELIG,19,20,8)},E=finite_list(E),MSE=MSE.tolist(),NLL=finite_list(NLL),risk_curves=curves.tolist(),weights=finite_list(weights),function_risks=finite_list(fn),task_NLL=finite_list(task_ll))

def aggregate(rows):
 def summary(mat):
  a=np.asarray(mat,dtype=float);n=int(np.all(a>=0,axis=1).sum());return dict(joint=n,mean=a.mean(axis=0).tolist(),hits=(a>=0).sum(axis=0).tolist(),passed=bool(n>=12 and np.all(a.mean(axis=0)>=0)))
 o=summary([r['opportunity'] for r in rows]);lo=summary([r['local_opportunity'] for r in rows]);arms={}
 for a in rows[0]['replica']:
  keys=list(rows[0]['replica'][a]);rep=[[r['replica'][a][k] for k in keys] for r in rows];arms[a]=dict(replica_keys=keys,replica=summary(rep))
  if a in rows[0]['local']:
   lk=list(rows[0]['local'][a]);loc=[[r['local'][a][k] for k in lk] for r in rows];arms[a].update(local_keys=lk,local=summary(loc),combined=summary([r+l for r,l in zip(rep,loc)]))
 for a in ('ORACLE-LOCAL-MIX','ORACLE-COHORT-MIX','ORACLE'):
  lk=list(rows[0]['local'][a]);arms[a]=dict(local_keys=lk,local=summary([[r['local'][a][k] for k in lk] for r in rows]))
 passing=[ARMS[k] for k in ELIG if arms[ARMS[k]]['combined']['passed']]
 decision='STOP_NO_OPPORTUNITY' if not o['passed'] else 'STOP_NO_LOCAL_OPPORTUNITY' if not lo['passed'] else 'STOP_REFERENCE_SUFFICIENT_SELECTIVE' if passing else 'STOP_REFERENCE_NOT_SUFFICIENT_DIAGNOSTIC'
 def avg(key):
  a=np.asarray([r[key] for r in rows],dtype=float);valid=np.isfinite(a);n=valid.sum(axis=0);return finite_list(np.divide(np.where(valid,a,0).sum(axis=0),n,out=np.full(n.shape,np.nan),where=n>0))
 E=np.asarray([r['E'] for r in rows],float);NLL=np.asarray([r['NLL'] for r in rows],float);diff={}
 for a,b in ((12,11),(13,11),(14,13),(14,12)):
  diff[f'{ARMS[a]}-{ARMS[b]}']={'risk_B_by_world':(E[:,:,a,3,3]-E[:,:,b,3,3]).tolist(),'NLL_B_by_world':(NLL[:,:,a,3]-NLL[:,:,b,3]).tolist()}
 return dict(n=len(rows),opportunity=o,local_opportunity=lo,arms=arms,passing=passing,decision=decision,mean_E=avg('E'),mean_MSE=avg('MSE'),mean_NLL=avg('NLL'),mean_risk_curves=avg('risk_curves'),mean_weights=avg('weights'),paired_differences=diff)

def archive(s,folder):
 t=time.perf_counter();g=gen(s);Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes=g;d=dict(Q=Q,R=R,A=A,ids=ids,op=op,ends=ends,perm=perm,b=b,Y=Y,W=W);mds=[]
 for c in range(4):
  out,meta=run_condition(g,c);d.update({f'c{c}_{k}':v for k,v in out.items()});mds.append(meta)
 # exact matching prefixes and ordinary prior at first event of each novel B; compare NaNs explicitly.
 for k in ('pred','ll','wp','wa'):
  assert np.array_equal(d[f'c0_{k}'][...,:ends[2]],d[f'c3_{k}'][...,:ends[2]],equal_nan=True)
 for k in ('post','C'):
  assert np.array_equal(d[f'c0_{k}'][:3],d[f'c3_{k}'][:3],equal_nan=True)
 for k in ('pool','scores','valid','pool_C','snap','init','versions','M','done'):
  assert np.array_equal(d[f'c0_{k}'],d[f'c3_{k}'],equal_nan=True)
 # At first occurrence of each new B, predictive means and weights match (oracle excluded where privileged).
 for task in GROUPS[3]:
  t0=np.flatnonzero(ids==task)[0];assert np.array_equal(d['c0_pred'][:8,t0],d['c3_pred'][:8,t0]);assert np.array_equal(d['c0_pred'][11:19,t0],d['c3_pred'][11:19,t0]);assert np.array_equal(d['c0_wp'][:4,t0],d['c3_wp'][:4,t0])
 row=metrics(d);manifest={k:dict(shape=list(v.shape),dtype=str(v.dtype),sha256=digest(v)) for k,v in d.items()};tapes={k:digest(v) for k,v in [('X',X),('eps',eps),('probes',probes)]}
 # Encode paired arrays as bytewise XOR with c0 before zip compression. Exact reversible transport, no quantization.
 packed={};delta={}
 for k,a in d.items():
  base='c0_'+k[3:] if k.startswith(('c1_','c2_','c3_')) else None
  if base in d and a.shape==d[base].shape and a.dtype==d[base].dtype:
   packed[k]=np.bitwise_xor(np.ascontiguousarray(a).view(np.uint8).reshape(-1),np.ascontiguousarray(d[base]).view(np.uint8).reshape(-1));delta[k]=base
  else:packed[k]=a
 meta=dict(seed=s,source=SRC,record=RECORD,manifest=manifest,tapes=tapes,delta=delta,conditions=mds,metrics=row)
 folder=pathlib.Path(folder);folder.mkdir(parents=True,exist_ok=True);p=folder/f'world_{s}.npz';assert not p.exists();np.savez_compressed(p,**packed,meta=np.array(canon(meta)))
 report=dict(seed=s,sha256=sha(p.read_bytes()),bytes=p.stat().st_size,seconds=time.perf_counter()-t,rss=rss(),arrays=len(d),opportunity=row['opportunity'],local_opportunity=row['local_opportunity'],replica=row['replica'],local=row['local']);(folder/f'world_{s}_report.json').write_text(canon(report)+'\n');return report

def read(p):
 with np.load(p,allow_pickle=False) as f:
  meta=json.loads(str(f['meta']));assert meta['source']==SRC and meta['record']==RECORD;d={}
  for k in f.files:
   if k=='meta':continue
   a=f[k];m=meta['manifest'][k]
   if k in meta['delta']:
    a=np.bitwise_xor(a,np.ascontiguousarray(d[meta['delta'][k]]).view(np.uint8).reshape(-1)).view(np.dtype(m['dtype'])).reshape(m['shape'])
   assert m==dict(shape=list(a.shape),dtype=str(a.dtype),sha256=digest(a));d[k]=a
  assert set(d)==set(meta['manifest'])
 Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes=gen(meta['seed']);assert meta['tapes']=={k:digest(v) for k,v in [('X',X),('eps',eps),('probes',probes)]}
 for k,a in [('Q',Q),('R',R),('A',A),('ids',ids),('op',op),('ends',ends),('perm',perm),('b',b),('Y',Y),('W',W)]:assert digest(d[k])==digest(a)
 for c in range(4):
  for cp,hs in enumerate(meta['conditions'][c]['probeh']):
   for j,h in hs:assert h==digest(d[f'c{c}_post'][cp,:,j,:]@probes[cp,j].T)
 row=metrics(d);assert canon(row)==canon(meta['metrics']);return row,meta

def preflight():
 nx=[];ne=[];nb=[];hs=set()
 for s in range(95000,95032):
  Q,R,A,X,eps,ids,op,ends,perm,b,Y,W,probes=gen(s);P3=Q[:,:3]@Q[:,:3].T;P4=Q[:,:4]@Q[:,:4].T
  assert np.max(abs(Q.T@Q-I))<1e-12 and np.max(abs(R.T@R-np.eye(4)))<1e-12 and ends.tolist()==[2048,2096,3120,3168]
  assert sorted(perm.tolist())==list(range(32)) and np.bincount(ids).tolist()==[128]*16+[12]*4+[128]*8+[12]*4 and np.array_equal(op,perm[ids])
  assert np.max(abs(b[1]@(I-P3)))<1e-12 and np.max(abs(b[0,20:]@(I-P4)))<1e-12
  assert np.array_equal(b[0,:28],b[3,:28]) and np.array_equal(Y[0,:3120],Y[3,:3120]) and np.array_equal(W[3,28:],W[2,28:])
  assert np.allclose(Y-np.einsum('td,ctd->ct',X,b[:,ids,:]),eps[None,:],atol=1e-12) and np.allclose(W.sum(axis=-1),1)
  assert digest(X) not in hs and np.all(np.isfinite(Y));hs.add(digest(X));nx.append([X.mean(),(X**2).mean()]);ne.append([eps.mean(),(eps**2).mean()]);nb.append((b**2).sum(axis=-1).mean(axis=1))
 nx=np.mean(nx,axis=0);ne=np.mean(ne,axis=0);nb=np.mean(nb,axis=0);assert abs(nx[0])<.02 and abs(nx[1]-1)<.03 and abs(ne[0])<.02 and abs(ne[1]-VAR)<.005 and np.max(abs(nb-1))<.15
 return dict(status='PASS',n=32,x_mean_var=nx.tolist(),noise_mean_var=ne.tolist(),b_mean_norm2=nb.tolist())

def fixture(folder):
 S=4*I;z=np.arange(D)/D;m,V,l=gaussian(S,z,C0);assert np.allclose(m,z/(4+VAR*D));assert np.allclose(gaussian(0*I,0*z,C0)[0],0);assert abs(gaussian(0*I,0*z,C0)[2])<1e-10
 assert np.allclose(moment(S,z),np.outer(z/4,z/4)-VAR/4*I);Q=orth(95999,111);assert np.allclose(gaussian(Q.T@S@Q,Q.T@z,Q.T@C0@Q)[0],Q.T@m)
 w=np.r_[np.ones(3)/3,np.zeros(29)];assert np.allclose(oracle(S,z,Q,w)[0],Q[:,:3]@(Q[:,:3].T@z/(4+3*VAR)))
 assert np.array_equal(prior(-I,1,4),C0) and np.min(np.linalg.eigvalsh(prior(moment(S,z),1,4)))>=.25/D-1e-12 and np.allclose(np.trace(prior(moment(S,z),1,0)),1)
 # Analytic sequential evidence, shared/ambient and singular. Two tasks same hypotheses, sum log odds.
 C=prior(moment(S,z),1,4);sx=np.zeros_like(S);sz=np.zeros_like(z);cum=0.;cumO=0.;ls=[]
 for x,y in ((I[0],.8),(I[1],-.2),(I[0],.3)):
  a=gaussian(sx,sz,C0);c=gaussian(sx,sz,C);o=oracle(sx,sz,Q,w);cum+=logdens(c[0],c[1],x,y)-logdens(a[0],a[1],x,y);cumO+=logdens(o[0],o[1],x,y)-logdens(a[0],a[1],x,y);sx+=np.outer(x,x);sz+=x*y
  assert abs(cum-(evidence(sx,sz,C)-evidence(sx,sz,C0)))<1e-10;assert abs(cumO-(oracle(sx,sz,Q,w)[2]-evidence(sx,sz,C0)))<1e-10;ls.append(cumO)
 assert np.isclose(prob(2*cumO),1/(1+np.exp(-2*cumO))) and np.isfinite(mixlog(-1000.,-2000.,10000.));assert np.allclose(mixmean(m,m,0.),m) and np.isclose(mixlog(-2.,-2.,3.),-2.)
 ss=np.tile(S,(32,1,1));zz=np.tile(z,(32,1));mm=np.tile(moment(S,z),(32,1,1));done=np.arange(32)<4
 c,l,w0,scores,valid=calibrate(ss,zz,mm,done);assert valid.sum()==4 and pick(np.zeros(5),LAM)==0 and pick(np.zeros(5),WGRID)==.05
 mm2=mm.copy();mm2[0]=100*I;assert np.array_equal(calibrate(ss,zz,mm2,done)[3][0],scores[0]);assert np.array_equal(calibrate(ss,zz,mm,done)[3],scores)
 # full technical fixture, archive roundtrip and synthetic aggregation
 r=archive(95999,folder);row,meta=read(pathlib.Path(folder)/'world_95999.npz');import copy
 yes=copy.deepcopy(row);yes['opportunity']=[1.]*3;yes['local_opportunity']=[1.]*2
 for key in ('replica','local'):
  for a in yes[key]:yes[key][a]={k:1. for k in yes[key][a]}
 no=copy.deepcopy(yes);no['opportunity']=[-1.]*3;nol=copy.deepcopy(yes);nol['local_opportunity']=[-1.]*2;fail=copy.deepcopy(yes)
 for a in fail['replica']:fail['replica'][a]={k:-1. for k in fail['replica'][a]}
 assert aggregate([yes]*16)['decision']=='STOP_REFERENCE_SUFFICIENT_SELECTIVE';assert aggregate([yes]*11+[no]*5)['decision']=='STOP_NO_OPPORTUNITY';assert aggregate([nol]*16)['decision']=='STOP_NO_LOCAL_OPPORTUNITY';assert aggregate([fail]*16)['decision']=='STOP_REFERENCE_NOT_SUFFICIENT_DIAGNOSTIC'
 return dict(status='PASS',seed=95999,categories=['posterior','n0','rotation','support_oracle','moment','PSD_floor','sequential_evidence','cohort_odds','extreme_mixture','identical_components','LOO_exclusion','ties','full_regret','prefix','capture_frozen','probes','risk_checkpoints','archive','gates','cap'],report=r)

def main():
 assert RECORD==EXPECTED and all(t['num_threads']==1 for t in threadpool_info());mode=sys.argv[1];folder=pathlib.Path(sys.argv[2]);folder.mkdir(parents=True,exist_ok=True);t=time.perf_counter()
 if mode=='preflight':out=preflight()
 elif mode=='fixture':out=fixture(folder)
 elif mode=='world':
  s=int(sys.argv[3]);assert 94000<=s<=94015;out=archive(s,folder)
 elif mode=='aggregate':
  rows=[];reports=[];narrays=0
  for s in range(94000,94016):
   p=folder/f'world_{s}.npz';r=json.loads((folder/f'world_{s}_report.json').read_text());assert r['sha256']==sha(p.read_bytes());row,meta=read(p);rows.append(row);reports.append(r);narrays+=len(meta['manifest'])
  out=aggregate(rows);out.update(arrays_verified=narrays,archive_bytes=sum(r['bytes'] for r in reports),reports=reports)
 else:raise ValueError(mode)
 out.update(source=SRC,record=RECORD,elapsed=time.perf_counter()-t,rss=rss());(folder/(mode+('_'+sys.argv[3] if mode=='world' else '')+'.json')).write_text(canon(out)+'\n');print(canon({k:out[k] for k in ('status','seed','decision','elapsed','rss','arrays_verified','archive_bytes') if k in out}))
if __name__=='__main__':main()
