"""Offline R3.5 audit, no learner imports or training. Preserve original files."""
import pathlib,json,hashlib,sys,time,gzip,base64,textwrap
import numpy as np
START=time.monotonic();p=pathlib.Path('results');A=('PRED-JOINT','RESET-P','PERM-P','DIRECT-JOINT','HISTORY-TD');keys=('A0','A1','B1','A2','B2');hashes=[]
def sha(b):return hashlib.sha256(b).hexdigest()
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def chk(x,msg):
 if not x:raise ValueError(msg)
def digest_state(w,prefix=''):
 h=hashlib.sha256()
 for k,v in w.items():
  if k.startswith(prefix):h.update(k.encode());h.update(np.array(v,np.float32).tobytes())
 return h.hexdigest()
paired=json.loads(pathlib.Path('paired_manifest.json').read_text());rows=[];manifest=[];checks=0;state_count=0
for i in range(32):
 f=p/f'case{i:02}.json';b=f.read_bytes();r=json.loads(b);chk(r['index']==i and r['status']=='COMPLETE' and r['seed']==paired[i]['seed'] and r['tape_hashes']==paired[i]['tape_hashes'],'paired row');chk(tuple(r['arms'])==A,'arms');rows.append(r)
 for name,a in r['arms'].items():
  chk(a['status']=='COMPLETE' and tuple(a['probes'])==keys and len(a['curves'])==9,'coverage');chk(all(np.sum(c['visits'])==512 and 0<=c['rewarded']<=512 for c in a['counts']),'visits');q=a['probes'];
  chk(all(abs(q[k]['O']-paired[i]['probes'][k]['O'])<1e-12 and abs(q[k]['L']-paired[i]['probes'][k]['L'])<1e-12 for k in keys),'oracle')
  g=[q[k]['R']-q[k]['O']+.02 for k in keys]+[q[k]['R']-q[k]['L']-.02 for k in keys]+[q['A1']['R']-q['A0']['R']+.02,q['B2']['R']-q['B1']['R']+.02,q['A1']['R']-a['old_A']['R']-.4]
  chk(np.array_equal(g,a['F_margins']) and a['F']==(min(g)>=-1e-12),'F')
  if name!='HISTORY-TD':
   for st in a['states'].values():
    chk(digest_state(st['weights'])==st['hash'] and digest_state(st['weights'],'gru.')==st['gru_hash'],'state hash');state_count+=1
   chk(sha(np.array(a['torch_rng'],np.uint8).tobytes())==a['rng_hash'],'rng hash')
   l=[a['LL_initial']-a['LL_P']-.01]+[a['LL_P']+.02-q[k]['LL'] for k in ('A0','B1','A2')];c1=[q[k]['R']-q[k]['lesion']-.02 for k in keys];chk(np.array_equal(l,a['LL_margins']) and np.array_equal(c1,a['C1_margins']),'LL/C1')
   if name=='PRED-JOINT':
    c2=a['refits']['A']['R']-a['refits']['initial']['R']-.02;chk(c2==a['C2_margin'],'C2');c=g+l+c1+[c2];chk(np.array_equal(c,a['C_margins']) and a['C']==(min(c)>=-1e-12 and all(t['gru_hash_changed'] and t['grad_max']>0 and t['gru_change']>0 for t in a['counts'])),'C');chk(len(a['refit_tape'])==6 and all(len(t)==512 for t in a['refit_tape']),'refit tape')
 # compress exact raw, no rewrite of JSON. Case00 existing gzip must match decompressed original.
 gz=p/f'case{i:02}.json.gz';z=gz.read_bytes() if gz.exists() else gzip.compress(b,compresslevel=6,mtime=0);chk(gzip.decompress(z)==b,'gzip raw');gz.write_bytes(z);enc=base64.b64encode(z).decode();f64=p/f'case{i:02}.gz.b64.txt';f64.write_text('\n'.join(textwrap.wrap(enc,2048))+'\n');manifest.append(dict(index=i,path=f'evidence/R3_5/case{i:02}.json.gz',raw_bytes=len(b),raw_sha256=sha(b),gzip_bytes=len(z),gzip_sha256=sha(z),blob=blob(z),base64_chars=len(enc)))
meta=[];total=0
for f in sorted(p.glob('lot*.json')):
 d=json.loads(f.read_text());chk(d['status']=='COMPLETE' and len(d['checks'])==148,'fixture lot');checks+=len(d['checks']);tm=f.with_suffix('.time').read_text().split();total+=float(tm[0]);meta.append(dict(metadata=d,outer_seconds=float(tm[0]),outer_rss_kib=int(tm[1]),log=f.with_suffix('.log').read_text()))
chk(sum(m['metadata']['end']-m['metadata']['start'] for m in meta)==32,'lot coverage');stats={}
for n in A:
 a=[r['arms'][n] for r in rows];f=np.array([z['F_margins'] for z in a]);v=np.array([[z['probes'][k]['R'] for k in keys] for z in a]);s=dict(F=int(sum(z['F'] for z in a)),F_margin_means=f.mean(0).tolist(),F_margin_fail_counts=(f< -1e-12).sum(0).tolist(),probe_mean=dict(zip(keys,v.mean(0).tolist())),old_A_mean=float(np.mean([z['old_A']['R'] for z in a])),rewarded_train=sum(sum(q['rewarded'] for q in z['counts']) for z in a),curve_mean={k:float(np.mean([z['curves'][k]['R'] for z in a])) for k in a[0]['curves']},mean_case_seconds=float(np.mean([z['seconds'] for z in a])))
 if n!='HISTORY-TD':
  ll=np.array([z['LL_margins'] for z in a]);c1=np.array([z['C1_margins'] for z in a]);s.update(acq_count=int((ll[:,0]>=-1e-12).sum()),LL_preservation_count=int((ll[:,1:].min(1)>=-1e-12).sum()),LL_margin_means=ll.mean(0).tolist(),C1_count=int((c1.min(1)>=-1e-12).sum()),C1_margin_means=c1.mean(0).tolist(),C1_margin_fail_counts=(c1< -1e-12).sum(0).tolist(),encoder_changed_count=sum(all(q['gru_hash_changed'] and q['grad_max']>0 and q['gru_change']>0 for q in z['counts']) for z in a),LL_initial_mean=float(np.mean([z['LL_initial'] for z in a])),LL_P_mean=float(np.mean([z['LL_P'] for z in a])))
 if n=='PRED-JOINT':
  c=np.array([z['C_margins'] for z in a]);s.update(C=sum(z['C'] for z in a),C_margin_means=c.mean(0).tolist(),C2_count=sum(z['C2_margin']>=-1e-12 for z in a),C2_margin_mean=float(np.mean([z['C2_margin'] for z in a])),refit_means={k:float(np.mean([z['refits'][k]['R'] for z in a])) for k in a[0]['refits']})
 stats[n]=s
summary=dict(status='FAIL_FUNCTIONAL_AND_CAUSAL',cases=32,arms=stats,main_training_decisions=32*5*512*3*2,fixtures_checks=checks,state_hashes_verified=state_count,rng_hashes_verified=128,outer_seconds=total,case_seconds=sum(r['seconds'] for r in rows),lot_inner_seconds=sum(m['metadata']['seconds'] for m in meta),first_projection=meta[0]['outer_seconds']+1.5*31*rows[0]['seconds']+20,peak_rss_kib=max(m['outer_rss_kib'] for m in meta),raw_bytes=sum(m['raw_bytes'] for m in manifest),gzip_bytes=sum(m['gzip_bytes'] for m in manifest),aggregate_internal_seconds=time.monotonic()-START)
for name,d in [('summary.json',summary),('manifest.json',manifest),('lot_metadata.json',meta)]:
 f=pathlib.Path(name);f.write_text(json.dumps(d,indent=2,allow_nan=False)+'\n')
for name in ['summary.json','manifest.json','lot_metadata.json','aggregate_r35.py']:
 f=pathlib.Path(name);b=f.read_bytes();f.with_name(name+'.b64.txt').write_text('\n'.join(textwrap.wrap(base64.b64encode(b).decode(),1024))+'\n');print(name,len(b),blob(b),sha(b))
print(json.dumps(summary,indent=2))
