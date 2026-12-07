"""AM5.4a retrospective, frozen before access to NPZ contents."""
import os
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ[key]='1'
import pathlib,sys,json,time,hashlib,resource
import numpy as np
from threadpoolctl import threadpool_info
ROOT=pathlib.Path(sys.argv[1]); OUT=pathlib.Path(sys.argv[2]); OUT.mkdir(exist_ok=True,parents=True)
sys.path.insert(0,str(ROOT)); import am5_3 as a
assert a.SRC=='041df970daa4cb72b71f1dec7752d7bc4e741cdce19f1d550fe56b82bbd28055' and a.RECORD==a.EXPECTED and all(t['num_threads']==1 for t in threadpool_info())
SHA=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
NAMES=('EST-FLOOR','EST-SUPPORT','TRUE-FLOOR','TRUE-SUPPORT'); KS=(0,1,4,8,12); TOL=1e-8
SRC=SHA(pathlib.Path(__file__))
def close(x,y): assert np.allclose(x,y,atol=TOL,rtol=TOL)
def recover(C):
 if np.allclose(C,a.C0,atol=1e-12,rtol=0):return None,True
 P=(C-.25*a.C0)/.75; v,U=np.linalg.eigh((P+P.T)/2); assert v.min()>=-1e-12
 v=np.where(v>1e-12,v,0.); assert 1<=np.count_nonzero(v)<=4 and abs(v.sum()-1)<1e-12;v/=v.sum()
 assert np.allclose(.75*(U*v)@U.T+.25*a.C0,C,atol=1e-12,rtol=0)
 return (U,v),False
W=np.r_[np.repeat(1/6,3),.5,np.zeros(28)]
def experts(S,z,C,P,Q):
 b=a.gaussian(S,z,a.C0); T=(Q*W)@Q.T
 return b,[a.gaussian(S,z,C),a.gaussian(S,z,a.C0) if P is None else a.oracle(S,z,*P),a.gaussian(S,z,.75*T+.25*a.C0),a.oracle(S,z,Q,W)]
def mixture(b,c):
 l=c[2]-b[2];return a.mixmean(b[0],c[0],l),float(a.prob(l)),float(l)
def fixture():
 Q=a.I; T=(Q*W)@Q.T; C=.75*T+.25*a.C0; P,f=recover(C);assert not f and recover(a.C0)[1]
 S=np.zeros((32,32));z=np.zeros(32);l=np.zeros(4)
 for x,y in [(Q[0],.7),(Q[7],-.2),(Q[2],.3)]:
  b,cs=experts(S,z,C,P,Q)
  for j,c in enumerate(cs):l[j]+=a.mixlog(a.logdens(b[0],b[1],x,y),a.logdens(c[0],c[1],x,y),c[2]-b[2])-a.logdens(b[0],b[1],x,y)
  S+=np.outer(x,x);z+=x*y
 b,cs=experts(S,z,C,P,Q)
 close(cs[0][0],cs[2][0]);close(cs[1][0],cs[3][0]);close(l,[np.logaddexp(0,c[2]-b[2])-np.log(2) for c in cs]);close(a.gaussian(S,z,a.C0)[0],np.linalg.solve(S+a.VAR*32*a.I,z));assert np.isfinite(l).all()
 return {'status':'PASS','categories':['recovery','fallback','support','mixture_evidence','independent_posterior']}
def unpack(p):
 with np.load(p,allow_pickle=False) as f:
  meta=json.loads(str(f['meta']));assert meta['source']==a.SRC and meta['record']==a.RECORD; d={}
  for k in f.files:
   if k=='meta':continue
   v=f[k];m=meta['manifest'][k]
   if k in meta['delta']:v=np.bitwise_xor(v,np.ascontiguousarray(d[meta['delta'][k]]).view(np.uint8).reshape(-1)).view(np.dtype(m['dtype'])).reshape(m['shape'])
   assert m==dict(shape=list(v.shape),dtype=str(v.dtype),sha256=a.digest(v));d[k]=v
 assert set(d)==set(meta['manifest'])
 return d,meta

def world(p,f):
 assert p.stat().st_size==f['bytes'] and SHA(p)==f['sha256'];d,meta=unpack(p);s=meta['seed'];Q,R,A,X,eps,ids,op,ends,perm,b,Y,W0,probes=a.gen(s)
 assert meta['tapes']=={k:a.digest(v) for k,v in [('X',X),('eps',eps),('probes',probes)]}
 for k,v in [('Q',Q),('R',R),('A',A),('ids',ids),('op',op),('ends',ends),('perm',perm),('b',b),('Y',Y),('W',W0)]:assert a.digest(d[k])==a.digest(v)
 assert np.array_equal(d['c0_snap'],d['c3_snap']);assert np.array_equal(Y[0,:3120],Y[3,:3120]);assert np.array_equal(W0[0,28],W)
 rows=[];fallback=0;maxerr=0.
 for ci in (0,3):
  for task in range(28,32):
   j=perm[task];pr=d[f'c{ci}_snap'][j,0];assert d[f'c{ci}_init'][j,2]==.5;P,fb=recover(pr);fallback+=int(fb); S=np.zeros((32,32));z=np.zeros(32);ll=np.zeros(4);indll=0.; curves=[];ev=[];weights=[];pred=[];step_ll=[];ts=np.flatnonzero(ids==task);assert len(ts)==12
   for k in range(13):
    base,cs=experts(S,z,pr,P,Q);mix=[mixture(base,c) for c in cs];means=np.stack([m[0] for m in mix]);ww=np.array([m[1] for m in mix]);ee=np.array([m[2] for m in mix]);
    if k in KS:
     q=4+task-28;ki=KS.index(k)
     for jj,arm,wi in [(0,13,0),(3,19,4)]:
      close(means[jj],d[f'c{ci}_ksnap'][arm,q,ki]);close(ww[jj],d[f'c{ci}_kw'][wi,q,ki]);maxerr=max(maxerr,float(np.max(abs(means[jj]-d[f'c{ci}_ksnap'][arm,q,ki]))))
     curves.append(np.sum((means-b[ci,task])**2,axis=1).tolist());ev.append(ee.tolist());weights.append(ww.tolist())
    if k==12:break
    t=ts[k];x=X[t];y=Y[ci,t];ll0=a.logdens(base[0],base[1],x,y);indll+=ll0;lp=np.array([a.mixlog(ll0,a.logdens(c[0],c[1],x,y),ee[jj]) for jj,c in enumerate(cs)]);pv=means@x;ll+=lp
    for jj,arm in [(0,13),(3,19)]:close(pv[jj],d[f'c{ci}_pred'][arm,t]);close(lp[jj],d[f'c{ci}_ll'][arm,t])
    pred.append(pv.tolist());step_ll.append(lp.tolist());S+=np.outer(x,x);z+=x*y
   close(S,d[f'c{ci}_S'][j]);close(z,d[f'c{ci}_z'][j]);close(ll-indll,np.logaddexp(0,ee)-np.log(2));close(means[0],d[f'c{ci}_post'][3,13,j]);close(means[3],d[f'c{ci}_post'][3,19,j]);
   controls=[float(np.sum((d[f'c{ci}_post'][3,arm,j]-b[ci,task])**2)) for arm in (1,11)]
   rows.append(dict(condition=a.CONDS[ci],task=task,opaque_id=int(j),fallback=fb,risk=curves,log_bayes_factor=ev,weight=weights,nll=(-ll).tolist(),pred=pred,log_density=step_ll,controls=controls))
 assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024<1073741824
 return dict(seed=s,input_sha256=f['sha256'],arrays=len(d),fallback=fallback,max_mean_parity_error=maxerr,rows=rows)
def summarize(worlds):
 R=np.asarray([[np.mean([r['risk'][-1] for r in w['rows'] if r['condition']==c],axis=0) for c in ('EXPAND','SHIFT')] for w in worlds]); C=np.asarray([[np.mean([r['controls'] for r in w['rows'] if r['condition']==c],axis=0) for c in ('EXPAND','SHIFT')] for w in worlds]); out={}
 for j in range(4):
  margins=np.stack([R[:,1,0]-R[:,1,j]-.02,.02-(R[:,0,j]-R[:,0,0]),.25-R[:,0,j],C[:,0,0]-R[:,0,j]-.10],axis=1)
  local=np.stack([.05-(R[:,1,j]-C[:,1,0]),C[:,1,1]-R[:,1,j]-.05,.25-R[:,0,j],C[:,0,0]-R[:,0,j]-.10],axis=1)
  valid=np.all(margins>=0,axis=1);hits=int(valid.sum());out[NAMES[j]]=dict(mean_R=R[:,:,j].mean(axis=0).tolist(),diagnostic_mean=margins.mean(axis=0).tolist(),diagnostic_joint=hits,diagnostic_pass=bool(hits>=12 and np.all(margins.mean(axis=0)>=0)),local_mean=local.mean(axis=0).tolist(),local_joint=int(np.all(local>=0,axis=1).sum()),margins_by_world=margins.tolist(),local_by_world=local.tolist())
 F=np.stack([R[:,:,0]-R[:,:,1],R[:,:,2]-R[:,:,3],R[:,:,0]-R[:,:,2],R[:,:,1]-R[:,:,3],(R[:,:,0]-R[:,:,1])-(R[:,:,2]-R[:,:,3])],axis=-1)
 return dict(arms=out,control_mean=C.mean(axis=0).tolist(),risk_by_world=R.tolist(),effects_by_world=F.tolist(),effects_mean=F.mean(axis=0).tolist(),effect_names=['floor_est','floor_true','est_floor','est_support','interaction'],decision='CANDIDATE_PROSPECTIVE_SUPPORT' if out['EST-SUPPORT']['diagnostic_pass'] else 'STOP_ONLY_PRIVILEGED_MARGIN' if any(out[n]['diagnostic_pass'] for n in NAMES[2:]) else 'STOP_NO_DIAGNOSTIC_MARGIN')
def main():
 t=time.perf_counter();f=fixture();(OUT/'fixture.json').write_text(a.canon(f)+'\n');m=ROOT/'development/transport_manifest.json';assert SHA(m)=='9c4515e26c589e949046f6e21d6fd2392bdc6783f93e10dba41bdd01be8f443b';files=json.loads(m.read_text())['files'];assert [v['file'] for v in files]==[f'world_{s}.npz' for s in range(94000,94016)]
 worlds=[]
 for v in files:
  assert time.perf_counter()-t<80
  w=world(m.parent/v['file'],v);worlds.append(w);(OUT/f"world_{w['seed']}.json").write_text(a.canon(w)+'\n')
 report=dict(source=SRC,original_source=a.SRC,record=a.RECORD,fixture=f,worlds=worlds,n=16,arrays=sum(w['arrays'] for w in worlds),fallback=sum(w['fallback'] for w in worlds),max_parity=max(w['max_mean_parity_error'] for w in worlds),summary=summarize(worlds),rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,elapsed=time.perf_counter()-t)
 p=OUT/'result.json';p.write_text(a.canon(report)+'\n');r=json.loads(p.read_text());assert a.canon(r['summary'])==a.canon(summarize(r['worlds']));print(a.canon({k:report[k] for k in ('n','arrays','fallback','max_parity','rss','elapsed')}));print(a.canon(report['summary']['arms']));print(report['summary']['decision'])
if __name__=='__main__':main()
