"""Predeclared aggregation: world is the analysis unit, no selecting alternative model."""
import sys, json, base64, gzip, hashlib, math, statistics
from pathlib import Path

KS=['An','Bn','AB','BA']
KINDS=['FACT','LITERAL','SHARED','ISOLATED','FIXED-W','RNN.10']

def mean(xs):return statistics.fmean(xs)
def interval(xs):
    # descriptive paired t intervals for the two planned sizes
    t={8:2.364624251,16:2.131449546}[len(xs)];m=mean(xs);h=t*statistics.stdev(xs)/math.sqrt(len(xs));return [m,m-h,m+h]
def acc(g,ks):return sum(g[k]['correct'] for k in ks)/sum(g[k]['n'] for k in ks)
def loss(g,ks):return sum(g[k]['loss'] for k in ks)/sum(g[k]['n'] for k in ks)
def read(path):
    raw=gzip.decompress(base64.b64decode(Path(path).read_bytes()));return json.loads(raw),hashlib.sha256(raw).hexdigest()
def agg(paths):
    rr=[read(x) for x in paths];n=len(rr);assert n in (8,16)
    expect=list(range(61000,61008) if n==8 else range(62000,62016));assert sorted(r['seed'] for r,h in rr)==expect
    source={r['source_blob'] for r,h in rr};assert len(source)==1
    data={k:[] for k in KINDS};details=[];checks=0
    for r,h in rr:
        assert r['status']=='COMPLETE' and r['error'] is None
        arms={a['kind']:a for a in r['arms']};assert set(arms)==set(KINDS);assert len(r['arms'])==6
        for k,a in arms.items():
            for ph in a['phases']:
                assert ph['sham']==ph['purged'];checks+=1
                for g,v in ph['sham'].items():
                    assert v['n']==len(r['groups'][g])==len(v['records'])
                    assert v['correct']==sum(z[0] for z in v['records'])
                    assert abs(v['loss']-sum(-math.log(max(1e-12,z[1])) for z in v['records']))<1e-8
                    assert v['noncommuting_n']==sum(z[3] for z in v['records']);assert v['noncommuting_correct']==sum(z[0]*z[3] for z in v['records']);checks+=5
            a0=a['phases'][0]['sham'];b=a['phases'][1]['sham']
            metrics={'As_pre':acc(a0,['As']),'An_pre':acc(a0,['An']),'An_post':acc(b,['An']),'An_change':acc(b,['An'])-acc(a0,['An']),'Bn_post':acc(b,['Bn']),'AB':acc(b,['AB']),'BA':acc(b,['BA']),'cross':acc(b,['AB','BA']),'transfer':acc(b,KS),'purge_loss':0.,'transfer_logloss':loss(b,KS),'noncommuting_n':sum(b[g]['noncommuting_n'] for g in KS),'noncommuting_correct':sum(b[g]['noncommuting_correct'] for g in KS)}
            data[k].append(metrics)
            if k=='FACT':assert all(v['correct']==v['n'] for ph in a['phases'] for v in ph['sham'].values())
            if k in ['SHARED','ISOLATED','FIXED-W']:assert a['W_A_unchanged']
            if k in ['SHARED','ISOLATED','FIXED-W','RNN.10']:assert sum(a['state_bytes'].values())<=16384 and sum(x['n'] for x in a['training'])==3456
        s=arms['SHARED'];b=s['phases'][1]['sham'];ls=s['lesions'];u_losses=[]
        for u in range(6):
            v=ls['u'+str(u)]; diffs=[a[0]-z[0] for g in KS for q,a,z in zip(r['groups'][g],b[g]['records'],v[g]['records']) if u+6 in q[1:]];assert diffs;u_losses.append(mean(diffs));assert s['invariance'][u]['u']==u and s['invariance'][u]['max']<=1e-6;checks+=2
        details.append({'seed':r['seed'],'json_sha256':h,'seconds':r['seconds'],'allW_loss':acc(b,KS)-acc(ls['allW'],KS),'fixed_gain':acc(b,KS)-data['FIXED-W'][-1]['transfer'],'selective_loss':mean(u_losses),'operator_losses':u_losses,'position2_loss':acc(b,KS)-acc(ls['position2'],KS),'ED_A_loss':acc(b,['An'])-acc(ls['ED_initial'],['An']),'ED_B_loss':acc(b,['Bn'])-acc(ls['ED_initial'],['Bn']),'E_change_B':s['training'][1]['change']['E']['max'],'D_change_B':s['training'][1]['change']['D']['max'],'ED_postA_exchange':{g:acc(ls['ED_postA'],[g])-acc(b,[g]) for g in KS},'shared_grad_squared':[{k:t['grad_squared_sums'].get(k,0) for k in ['E','D','W.weight']} for t in s['training']]})
    stats={k:{m:interval([a[m] for a in vs]) for m in vs[0]} for k,vs in data.items()};s=stats['SHARED'];d={k:interval([a[k] for a in details]) for k in ['allW_loss','fixed_gain','selective_loss','position2_loss','ED_A_loss','ED_B_loss']}
    gates={'As_pre':s['As_pre'][0]>=.95,'An_pre':s['An_pre'][0]>=.90,'An_post':s['An_post'][0]>=.90,'An_change':s['An_change'][0]>=-.05,'Bn_post':s['Bn_post'][0]>=.90,'cross':s['cross'][0]>=.85,'purge':s['purge_loss'][0]<=.02,'allW':d['allW_loss'][0]>=.10,'fixed':d['fixed_gain'][0]>=.05,'selective':d['selective_loss'][0]>=.10,'E_D_change':all(a['E_change_B']>1e-6 and a['D_change_B']>1e-6 for a in details),'ED_A':d['ED_A_loss'][0]>=.05,'ED_B':d['ED_B_loss'][0]>=.05}
    return {'source_blob':next(iter(source)),'worlds':n,'checks':checks,'stats_mean_ci':stats,'causal_mean_ci':d,'details':details,'gates':gates,'development_gate':n==8 and all(gates.values()),'confirmation_gate':n==16 and all(gates.values()),'seconds':sum(a['seconds'] for a in details)}
if __name__=='__main__':
    a=agg(sys.argv[1:]);print(json.dumps(a,allow_nan=False,indent=2))
