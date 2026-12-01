"""Frozen world-level paired NTR03.1 decision; no post hoc selection."""
import ntr03 as p
import sys, json, gzip, base64, statistics, math
from pathlib import Path
import numpy as np

def read(path):
    raw=gzip.decompress(base64.b64decode(Path(path).read_bytes()));return json.loads(raw),p.p.sha(raw)
def ci(a):
    m=statistics.fmean(a);h=2.131449546*statistics.stdev(a)/math.sqrt(16);return [m,m-h,m+h]
def metric(a):
    A=a['A']['points']['128'];B=a['B']['points']['128'];S=a['branches']['SHIFT']['points']['384'];C=a['branches']['CLEAN']['points']['384'];O=a['branches']['OUTLIER']['points']['384'];OP=a['branches']['OUTLIER']['points']
    return dict(Apre=A['A'][0],BA=B['A'][0],BB=B['B'][0],BM1=B['MIX'][0],BM2=B['MIX'][1],SS=S['S'][0],SA=S['A'][0],SR=S['R'][0],SB=S['B'][0],SM2=S['MIX'][1],CS=C['S'][0],CR=C['R'][0],CM2=C['MIX'][1],OS=O['S'][0],OR=O['R'][0],OM2=O['MIX'][1],Oim=statistics.fmean(OP[str(i+1)]['R'][0] for i in p.ANOM),O8=statistics.fmean(OP[str(i+9)]['R'][0] for i in p.ANOM))
LIMITS=dict(Apre=.02,BA=.02,BB=.02,BM1=.02,BM2=.03,SS=.02,SA=.02,SR=.03,SB=.03,SM2=.04,CS=.03,CR=.03,CM2=.03,OS=.03,OR=.03,OM2=.03,Oim=.10,O8=.03)
def validate_part(a,n,kind):
    assert a['updates']==n and a['solves']==(0 if kind=='NLMS' else n)
    tr=p.p.unarr(a['trace']);assert tr.shape==(n,10) and np.isfinite(tr).all()
    checks=2
    if kind not in ('NLMS','WINDOW64'):
        d=p.p.unarr(a['diagnostics']);assert d.shape==(n,12) and np.isfinite(d).all() and np.all(d[:,3]>=1-1e-10);checks+=1
        if kind in ('DIR','GLOBAL-MATCH'):assert np.max(np.abs(d[:,1]-d[:,0]-math.log(.95)))<=1e-8;checks+=1
    for st in a['states'].values():
        for key,v in st.items():
            if isinstance(v,dict):assert p.p.hash_arr(p.p.unarr(v))==v['sha256'];checks+=1
    if kind=='RLS' and a['ridge_errors']:assert max(a['ridge_errors'])<=1e-7;checks+=1
    return checks

def main(paths):
    rr=[read(x) for x in paths];assert sorted(a['seed'] for a,h in rr)==list(range(71000,71016));assert all(a['source_blob']==p.source() and a['status']=='COMPLETE' and a['error'] is None for a,h in rr)
    out={};checks=0;updates=0;solves=0;details=[]
    for rho in p.RHOS:
        data={k:[] for k in p.KINDS};op=[];contrasts=[];rows=[]
        for a,h in rr:
            b=next(b for b in a['blocks'] if b['rho']==rho);assert b['generator']['ranks']==[4,4,8,8];arms={x['kind']:x for x in b['arms']};assert tuple(arms)==p.KINDS;g=b['generator']['change'];assert abs(g['R'][0]-4)<1e-10;checks+=3
            metrics={}
            for k,v in arms.items():
                assert v['footprint']['total']<=p.MEM;checks+=1
                for part,n in [(v['A'],128),(v['B'],128)]+[(x,384) for x in v['branches'].values()]:checks+=validate_part(part,n,k);updates+=part['updates'];solves+=part['solves']
                for c,part in v['clones'].items():checks+=validate_part(part,384,'RLS' if c=='DIR-OFF' else 'GLOBAL-MATCH');updates+=part['updates'];solves+=part['solves']
                m=metric(v);data[k].append(m);metrics[k]=m
            m=metrics['RLS'];op.append(dict(Apre=m['Apre'],BA=m['BA'],BB=m['BB'],BM2=m['BM2'],truthR=g['R'][0],truthM2=g['MIX'][1],SR=m['SR'],diff=m['SR']-m['CR']))
            v=arms['DIR'];d=metrics['DIR'];off=v['clones']['DIR-OFF']['points']['384'];match=v['clones']['DIR-MATCH']['points']['384'];contrasts.append(dict(off_R=off['R'][0]-d['SR'],match_S=match['S'][0]-d['SS'],match_R=match['R'][0]-d['SR'],match_M2=match['MIX'][1]-d['SM2']))
            rows.append({'seed':a['seed'],'json_sha256':h,'metrics':metrics,'opportunity':op[-1],'causal':contrasts[-1]})
        def opgate(x):return x['Apre']<=.02 and max(x['BA'],x['BB'],x['BM2'])<=.03 and x['truthR']>=.5 and x['truthM2']>=.05 and x['SR']>=.05 and x['diff']>=.05
        os={k:ci([x[k] for x in op]) for k in op[0]};oc=sum(opgate(x) for x in op);og=oc>=12 and opgate({k:v[0] for k,v in os.items()});func={}
        for k,vals in data.items():
            stats={m:ci([x[m] for x in vals]) for m in LIMITS};count=sum(all(v[m]<=limit for m,limit in LIMITS.items()) for v in vals);failed=[m for m,limit in LIMITS.items() if stats[m][0]>limit];func[k]={'stats':stats,'joint_count':count,'failed_means':failed,'gate':count>=12 and not failed}
        c={k:ci([x[k] for x in contrasts]) for k in contrasts[0]};cg=og and func['DIR']['gate'] and c['off_R'][0]>=.05 and c['match_S'][0]>=.01 and c['match_R'][0]>=-.01
        out[str(rho)]={'opportunity':os,'opportunity_count':oc,'opportunity_gate':og,'functional':func,'causal':c,'causal_gate':cg,'worlds':rows}
    passes=[k for k in p.KINDS if all(x['functional'][k]['gate'] for x in out.values())];opp=all(x['opportunity_gate'] for x in out.values());return {'source_blob':p.source(),'worlds':16,'checks':checks,'updates':updates,'solves':solves,'results':out,'all_opportunity':opp,'passes':passes,'decision':'STOP_NO_OPPORTUNITY' if not opp else 'STOP_REFERENCE_SUFFICIENT' if passes else 'STOP_NEGATIVE_HITO','seconds_internal':sum(a['seconds'] for a,h in rr)}
if __name__=='__main__':print(json.dumps(main(sys.argv[1:]),indent=2,allow_nan=False))
