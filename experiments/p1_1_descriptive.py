"""Post-run descriptive diagnostics of archived P1.1; does not execute agents or alter gates."""
from pathlib import Path
import json, time, numpy as np
start=time.monotonic()
rows=[json.loads(Path(f'world_{s}.json').read_text()) for s in range(2026120601000,2026120601016)]
assert [r['seed'] for r in rows]==list(range(2026120601000,2026120601016))
rng=np.random.default_rng(202612070001)
idx=rng.integers(0,len(rows),size=(10000,len(rows)))
def stat(xs):
    x=np.asarray(xs,dtype=np.float64); ci=np.quantile(x[idx].mean(1),[.025,.975]);return {'mean':float(x.mean()),'ci95_percentile':[float(v) for v in ci],'worlds':len(x),'positive':int((x>0).sum()),'values':x.tolist()}
res={'scope':'post-run descriptive, no new scientific worlds, no gate changes','bootstrap_seed':202612070001,'bootstrap_draws':10000,'unit':'world; same resample indices for all contrasts','conditions':{},'feature_geometry':{}}
primary='ESN-SHARED-RECENT'
for c in ['COMPAT','CONFLICT']:
    a={k:[r['conditions'][c]['arms'][k] for r in rows] for k in rows[0]['conditions'][c]['arms']}
    E=lambda rs,ph,k:np.array([x['metrics'][ph][k]['E'] for x in rs])
    block={}
    for k,rs in a.items():
        block[k]={'A_error_increase_after_B':stat(E(rs,'PREFIX/N2','1')-E(rs,'PREFIX/N1','1')),'B_error_increase_after_shift':stat(E(rs,'SHIFT/N3','-1')-E(rs,'PREFIX/N2','-1')),'A_B_gain_unconditional':stat([x['contrast']['B_gain'] for x in rs]),'A_revision_gain_unconditional':stat([x['contrast']['rev_gain'] for x in rs]),'E_differences_vs_ESN_primary':{ph+'_'+cl:stat(E(a[primary],ph,cl)-E(rs,ph,cl)) for ph,cl in [('PREFIX/N1','1'),('PREFIX/N2','1'),('PREFIX/N2','-1'),('SHIFT/N3','1'),('SHIFT/N3','-1')]}}
    res['conditions'][c]=block
for typ in ['ESN','FIR','STATIC']:
    d=[r['feature_gram'][typ] for r in rows]; res['feature_geometry'][typ]={'rank_A':[x['rank_A'] for x in d],'rank_B':[x['rank_B'] for x in d],'cross_frobenius':stat([x['cross_frobenius'] for x in d]),'normalized_overlap':stat([x['cross_frobenius']/(x['norm_A']*x['norm_B']) for x in d])}
res['note']='Intervals for unconditional raw contrasts are descriptive, not contract opportunity-gated estimates; see frozen aggregate for those. Not simultaneous confidence intervals and not a causal ablation.'
res['seconds_internal']=time.monotonic()-start
Path('descriptive.json').write_text(json.dumps(res,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
