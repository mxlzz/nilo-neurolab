import os
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='1'
import am5_3 as m
import numpy as np,json,pathlib,collections
root=pathlib.Path('development');s=json.loads((root/'aggregate.json').read_text());conditions=[]
for c in range(4):conditions.append(dict(lambda_A=[],lambda_B=[],w_A=[],w_B=[],logical_max=0,regret_max_abs=0.,risk_B_by_world={a:[] for a in m.ARMS if a in ('IND','CAPTURE','GLOBAL','LOCAL','COMBINED','ORACLE','ORACLE-LOCAL-MIX','ORACLE-COHORT-MIX')}))
for seed in range(94000,94016):
 p=root/f'world_{seed}.npz';row,meta=m.read(p)
 with np.load(p,allow_pickle=False) as f:
  for c,d in enumerate(conditions):
   k=f'c{c}_pool';a=f[k]
   if k in meta['delta']:
    base=f[meta['delta'][k]];a=np.bitwise_xor(a,np.ascontiguousarray(base).view(np.uint8).reshape(-1)).view(np.dtype(meta['manifest'][k]['dtype'])).reshape(meta['manifest'][k]['shape'])
   d['lambda_A'].append(float(a[15,2]));d['lambda_B'].append(float(a[23,2]));d['w_A'].append(float(a[15,3]));d['w_B'].append(float(a[23,3]));d['logical_max']=max(d['logical_max'],max(meta['conditions'][c]['logical'].values()))
   k=f'c{c}_regret';a=f[k]
   if k in meta['delta']:
    base=f[meta['delta'][k]];a=np.bitwise_xor(a,np.ascontiguousarray(base).view(np.uint8).reshape(-1)).view(np.dtype(meta['manifest'][k]['dtype'])).reshape(meta['manifest'][k]['shape'])
   d['regret_max_abs']=max(d['regret_max_abs'],float(np.max(np.abs(a[:,-1]))))
   for a in d['risk_B_by_world']:d['risk_B_by_world'][a].append(row['E'][c][m.ARMS.index(a)][3][3])
for c,d in enumerate(conditions):
 d['condition']=m.CONDS[c];d['parameter_counts']={k:dict(collections.Counter(d[k])) for k in ('lambda_A','lambda_B','w_A','w_B')};print(d['condition'],d['parameter_counts'],'max bytes',d['logical_max'],'regret residual',d['regret_max_abs'])
print('weights B mean curves:',[(m.CONDS[c],np.asarray(s['mean_weights'][c][:4][0],dtype=float)[4:].mean(axis=0).tolist(),np.asarray(s['mean_weights'][c][1],dtype=float)[4:].mean(axis=0).tolist()) for c in range(4)])
print('risk B mean curves:',[(m.CONDS[c],{m.ARMS[a]:np.asarray(s['mean_risk_curves'][c][a])[4:].mean(axis=0).tolist() for a in [1,11,12,13,14,19,20]}) for c in (0,3)])
(root/'closure_check.json').write_text(json.dumps(dict(conditions=conditions,source=m.SRC,scope='retrospective descriptive read of frozen artifacts; no learning or seed generation beyond read reconstruction'),indent=2)+'\n')
