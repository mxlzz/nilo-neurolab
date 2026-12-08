"""Offline aggregate of recovery checkpoints. No simulation or training."""
import json,hashlib,time, pathlib
import numpy as np
start=time.monotonic()
p=pathlib.Path('.')
files=sorted(p.glob('batch*.json'))
raw=[json.loads(f.read_text()) for f in files]
assert all(d['status']=='COMPLETE' for d in raw)
rows=[r for d in raw for r in d['cases']]; assert [r['index'] for r in rows]==list(range(32))
assert all(set(r['arms'])=={'FULL','LAST','RESET-P'} for r in rows)
assert all(a['status']=='COMPLETE' for r in rows for a in r['arms'].values())
keys=['A0','A1','B1','A2','B2']
summary={}; summaries={}
for n in ('FULL','LAST','RESET-P'):
    arms=[r['arms'][n] for r in rows]; acq=[a['LL_prior']-a['LL_P'] for a in arms]; m=np.array([a['margins'] for a in arms]); counts=[sum(x['rewarded'] for x in a['counts']) for a in arms]
    assert all(len(a['curves'])==9 and list(a['probes'])==keys for a in arms)
    for a in arms:
        assert all(sum(map(sum,x['visits']))==512 for x in a['counts'])
        for k,w in a['weights'].items():
            h=hashlib.sha256(np.asarray(w,dtype=np.float64).tobytes()).hexdigest(); assert h==(a['P_hash'] if k=='P' else a['hashes'][k]);assert abs(sum(w)-1)<1e-12
        pp=a['probes']; calc=[pp[k]['R']-pp[k]['O']+.02 for k in keys]+[pp[k]['R']-pp[k]['L']-.02 for k in keys]+[pp['A1']['R']-pp['A0']['R']+.02,pp['B2']['R']-pp['B1']['R']+.02,pp['A1']['R']-a['old_A']['R']-.40];assert np.max(np.abs(np.array(calc)-np.array(a['margins'])))<1e-12;assert a['F']==(min(calc)>=-1e-12)
    s=dict(F=sum(a['F'] for a in arms),acq_count=sum(x>=.01 for x in acq),acq_mean=float(np.mean(acq)),means=m.mean(0).tolist(),gate_fail_counts=(m< -1e-12).sum(0).tolist(),probes={k:dict(R=float(np.mean([a['probes'][k]['R'] for a in arms])),O=float(np.mean([a['probes'][k]['O'] for a in arms])),L=float(np.mean([a['probes'][k]['L'] for a in arms]))) for k in keys},old_A_mean=float(np.mean([a['old_A']['R'] for a in arms])),rewarded_train=sum(counts),LL_after_reset_mean=float(np.mean([a['LL_after_reset'] for a in arms])),LL_prior_mean=float(np.mean([a['LL_prior'] for a in arms])),LL_P_mean=float(np.mean([a['LL_P'] for a in arms])))
    if n=='FULL':
        l=np.array([[a['probes'][k]['R']-a['probes'][k]['lesion'] for k in keys] for a in arms]);s.update(lesion_count=int(np.sum(l.min(1)>=.02)),lesion_mean=l.mean(0).tolist());s['passes']=s['F']>=28 and min(s['means'])>=-1e-12 and s['acq_count']>=28 and s['acq_mean']>=.01 and s['lesion_count']>=28 and min(s['lesion_mean'])>=.02
    summaries[n]=s
wall=sum(float(f.read_text()) for f in sorted(p.glob('*.time'))); elapsed=sum(d['seconds'] for d in raw)
summary=dict(status='PASS_REFERENCE' if summaries['FULL']['passes'] else 'FAIL_REFERENCE',cases=32,arms=summaries,main_training_decisions=32*3*3*512*2,pretraining_episodes=32*3*256,training_episodes=32*3*3*512,probe_histories_per_eval=8192,posterior_hashes=32*3*4,first_projection=raw[0]['projection'],seconds_inner_recovery=elapsed,seconds_outer_recovery=wall,administrative_reserve_seconds=70,peak_rss_kib=max(d['rss_kib'] for d in raw),batch_files=[dict(path=f.name,bytes=f.stat().st_size,sha256=hashlib.sha256(f.read_bytes()).hexdigest(),cases=len(d['cases']),seconds=d['seconds']) for f,d in zip(files,raw)],fixture_checks=raw[0]['checks'],source_sha256=raw[0]['source_sha256']);summary['aggregation_seconds']=time.monotonic()-start
p.joinpath('summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n');print(json.dumps(summary,indent=2))
