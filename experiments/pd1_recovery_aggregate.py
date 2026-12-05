# Offline P-D.1b instrument correction. Never regenerate tapes or fit models.
import json,sys,time,hashlib,math
from pathlib import Path
import numpy as np
import pd1 as d
FROZEN_SHA='6ef9929816cf39cd4350763017c20e2eb78cb359bf25d8c2ed9ce46b9c0b8c16'

def corrected_metrics(p,tape,oracle):
 result=d.metrics(p,tape,oracle) # retain exact original non-LL metrics and diagnostic raw LL
 for name,sl in [('main',slice(8,None)),('prefix',slice(0,8))]:
  a=p[:,sl,:].astype(np.float64)
  y=np.stack((tape['x'][:,1:],tape['y']),-1)[:,sl,:].astype(np.float64)
  assert np.all(np.isfinite(a)) and np.all((a>=0)&(a<=1)) and np.all((y==0)|(y==1))
  pr=np.clip(a,d.EPS,1-d.EPS)
  # Signed floating labels BEFORE negation; avoids uint8 wrap.
  ll=-(y*np.log(pr)+(1-y)*np.log1p(-pr))
  assert np.all(ll>=0) and np.all(ll<=-math.log(d.EPS)+1e-10)
  for j,k in enumerate(('O','Y')):result[f'{name}_{k}']['ll']=float(ll[...,j].mean())
 return result

def check():
 # Balanced all-one/all-zero labels, constant p=.5, exact logloss ln2.
 x=np.tile(np.array([0,1],dtype=np.uint8),(2,13))[:,:25];y=x[:,:-1];tape={'x':x,'y':y,'a':np.zeros((2,24),np.uint8)}
 p=np.full((2,24,2),.5);m=corrected_metrics(p,tape,p);assert all(abs(v['ll']-math.log(2))<1e-12 for v in m.values())
 yy=np.stack((x[:,1:],y),-1);p=np.where(yy==1,.8,.2);m=corrected_metrics(p,tape,p);assert all(abs(v['ll']+math.log(.8))<1e-12 for v in m.values())
 p=np.where(yy==1,1.,0.);m=corrected_metrics(p,tape,p);assert all(abs(v['ll']+math.log(.999))<1e-12 for v in m.values())
 return 12

def plain(v):
 if isinstance(v,np.generic):return v.item()
 if isinstance(v,dict):return {k:plain(x) for k,x in v.items()}
 if isinstance(v,(list,tuple)):return [plain(x) for x in v]
 return v

def main():
 assert d.sha(Path(d.__file__).read_bytes())==FROZEN_SHA
 start=time.perf_counter();tests=check();rows=[];nmetrics=0;oldnegative=0;ns=0;nt=0;detail=[]
 for seed in d.DEV:
  path=Path(f'world_{seed}.npz');mf=json.loads(Path(f'world_{seed}_manifest.txt').read_text());raw=path.read_bytes();assert d.sha(raw)==mf['sha256'] and len(raw)==mf['bytes']
  with np.load(path,allow_pickle=False) as a:
   m=json.loads(a['meta'].tobytes());assert m['seed']==seed and m['source_sha256']==FROZEN_SHA
   for k,h in m['state_hashes'].items():assert d.sha(a[k].tobytes())==h and len(a[k])==m['state_sizes'][k]<=d.CAP;ns+=1
   for k,h in m['tape_hashes'].items():assert d.sha(a[k].tobytes())==h;nt+=1
   assert m['sham_checks']=={'FROZEN':[0,64],'JOINT':[0,64]} and all(m['sham'].values());assert m['memory']['rss_kib']<1048576
   for k,ms in m['metrics'].items():
    for i,tag in enumerate(('Ti','Tb')):
     tape={n:a[tag+'_'+n] for n in ('x','a','y')};p=a[k+'_'+str(i)];oracle=a['ORACLE-FULL_'+str(i)];old=d.metrics(p,tape,oracle);assert old==ms[i]
     new=corrected_metrics(p,tape,oracle)
     for v in old:
      for metric in old[v]:
       if metric!='ll':assert old[v][metric]==new[v][metric]
      oldnegative+=int(old[v]['ll']<0);nmetrics+=1
     ms[i]=new
   m['gates']=d.gates(m['metrics']);rows.append(m);detail.append({'seed':seed,'gates':m['gates'],'metrics':m['metrics']})
 report=d.aggregate(rows);report['offline_audit']={'source_sha256':FROZEN_SHA,'adapter_sha256':d.sha(Path(__file__).read_bytes()),'metric_records_recomputed':nmetrics,'invalid_negative_ll_original':oldnegative,'state_hash_checks':ns,'tape_hash_checks':nt,'synthetic_ll_checks':tests,'worlds':len(rows),'training_repeated':False,'seconds':time.perf_counter()-start}
 Path('summary_corrected.json').write_bytes(d.enc(plain(report))+b'\n');Path('world_metrics_corrected.json').write_bytes(d.enc(plain(detail))+b'\n');print(report['decision'],report['offline_audit'],flush=True)
if __name__=='__main__':main()
