"""NTR02.1 frozen aggregate: paired worlds, preregistered decisions only."""
import base64,gzip,json,sys,hashlib,statistics,math
from pathlib import Path
import numpy as np
KINDS=('NLMS','DIAG','RLS','FD8');DS=(16,64);RHO=(0.,1/math.sqrt(2))
def read(path):
    raw=gzip.decompress(base64.b64decode(Path(path).read_bytes()));return json.loads(raw),hashlib.sha256(raw).hexdigest()
def arr(v):
    b=base64.b64decode(v['f64le_b64']);assert hashlib.sha256(b).hexdigest()==v['sha256'];return np.frombuffer(b,dtype='<f8').reshape(v['shape'])
def mean_ci(v):
    a=statistics.fmean(v);h=2.131449546*statistics.stdev(v)/math.sqrt(len(v));return [a,a-h,a+h]
def joint(v):return v[0]<=.02 and v[1]<=.02 and v[2]<=.02 and v[3]<=.005 and v[4]<=.03
def opportunity(v):return v[0]<=.02 and v[1]<=.02 and v[3]>=.05
def summarize(paths):
    rows=[read(p) for p in paths];assert sorted(r['seed'] for r,h in rows)==list(range(66000,66016));assert len({r['source_blob'] for r,h in rows})==1
    records=[];checks=0;out={}
    for r,h in rows:
        assert r['status']=='COMPLETE' and not r['error'];assert len(r['blocks'])==2
        world={'seed':r['seed'],'json_sha256':h,'seconds':r['seconds'],'conditions':{}}
        for block,d in zip(r['blocks'],DS):
            common=block['common'];Q=arr(common['Q']);assert Q.shape==(d,d) and common['d']==d;assert np.max(np.abs(Q.T@Q-np.eye(d)))<=1e-10;checks+=3
            assert len(block['cases'])==2
            for case,rho in zip(block['cases'],RHO):
                assert case['rho']==rho;g=case['generator'];assert g['ranks']==[d//2,d//2,d] and g['basis_condition']<=10 and g['teacher_residual']<=1e-10 and g['ortho_error']<=1e-10;checks+=4
                key=f'{d}:{rho:.6f}';world['conditions'][key]={}
                assert [a['kind'] for a in case['arms']]==list(KINDS)
                for a in case['arms']:
                    assert a['updates']==8*d and a['footprint']['total']<=256*1024;assert len(a['phases'])==2;checks+=3
                    pre,post=[p['metric']['nmse'] for p in a['phases']];pre_raw,post_raw=[p['metric']['mse'] for p in a['phases']]
                    for n,m,norm in zip(pre+post,pre_raw+post_raw,g['normalizers']*2):assert abs(n-m/norm)<1e-12;checks+=1
                    for ph in a['phases']:
                        assert arr(ph['snap']['w']).shape==(d,) and arr(ph['train_predictions']).shape==(4*d,);checks+=2
                    delta=arr(a['B_diagnostics']);assert delta.shape==(4*d,5);assert np.max(np.abs(delta[:,2]-(delta[:,1]-delta[:,0])))<1e-12;assert abs(delta[0,0]-pre[0])<1e-10 and abs(delta[-1,1]-post[0])<1e-10;assert np.max(np.abs(delta[:-1,1]-delta[1:,0]))<1e-10;checks+=4
                    if a['kind']=='RLS':assert max(a['ridge_errors'])<=1e-7;checks+=1
                    if a['kind']=='NLMS':
                        assert a['max_NLMS_formula_error']<=1e-9;checks+=1
                        if rho==0:assert a['max_old_prediction_change']<=1e-9 and post[0]-pre[0]<=1e-9;checks+=1
                    v=[pre[0],post[1],post[0],post[0]-pre[0],post[2]]
                    world['conditions'][key][a['kind']]={'v':v,'pre':pre,'post':post,'pre_mse':pre_raw,'post_mse':post_raw,'joint':joint(v),'opportunity':opportunity(v),'seconds':a['seconds'],'persistent':a['footprint']['persistent'],'total':a['footprint']['total'],'mean_positive_B_delta':float(np.maximum(delta[:,2],0).mean()),'negative_gradient_dot_fraction':float(np.mean(delta[:,3]<0)),'max_pred_change':a['max_old_prediction_change']}
        records.append(world)
    for d in DS:
        a=f'{d}:{RHO[0]:.6f}';b=f'{d}:{RHO[1]:.6f}'
        count=sum(w['conditions'][b]['NLMS']['opportunity'] for w in records)
        out[str(d)]={'opportunity_count':count,'opportunity_pass':count>=12,'paired_NLMS_A_increase_difference_ci':mean_ci([w['conditions'][b]['NLMS']['v'][3]-w['conditions'][a]['NLMS']['v'][3] for w in records]),'conditions':{}}
        for key in (a,b):
            cond={}
            for k in KINDS:
                rr=[w['conditions'][key][k] for w in records];m=[mean_ci([v['v'][i] for v in rr]) for i in range(5)];countj=sum(v['joint'] for v in rr)
                cond[k]={'mean_ci':m,'joint_count':countj,'gate':joint([v[0] for v in m]) and countj>=12,'median_seconds':statistics.median(v['seconds'] for v in rr),'sum_seconds':sum(v['seconds'] for v in rr),'persistent_bytes':rr[0]['persistent'],'total_logical_bytes':rr[0]['total']}
            out[str(d)]['conditions'][key]=cond
    # Paired resource ratio: aggregate both rho within each world at d64; report both per-rho ratios too.
    keys=[f'64:{rho:.6f}' for rho in RHO];compact={}
    for k in ('DIAG','FD8'):
        ratios=[sum(w['conditions'][key][k]['seconds'] for key in keys)/sum(w['conditions'][key]['RLS']['seconds'] for key in keys) for w in records]
        mem=records[0]['conditions'][keys[0]][k]['persistent']/records[0]['conditions'][keys[0]]['RLS']['persistent'];time_ratio=statistics.median(ratios)
        gates=all(cond[k]['gate'] for dim in out.values() for cond in dim['conditions'].values())
        compact[k]={'functional_all':gates,'memory_ratio':mem,'median_paired_time_ratio':time_ratio,'per_rho_median_time_ratio':{key:statistics.median(w['conditions'][key][k]['seconds']/w['conditions'][key]['RLS']['seconds'] for w in records) for key in keys},'compact_gate':gates and mem<=.5 and time_ratio<=2}
    return {'source_blob':rows[0][0]['source_blob'],'worlds':len(rows),'checks':checks,'results':out,'compact':compact,'world_details':records,'world_internal_seconds':sum(r['seconds'] for r,h in rows),'confirmation_opened':False}
if __name__=='__main__':print(json.dumps(summarize(sys.argv[1:]),allow_nan=False,indent=2))
