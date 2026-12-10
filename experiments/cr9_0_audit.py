"""Offline verification and lossless packaging; no learner evaluation."""
import base64, hashlib, json, statistics, sys, zlib
from pathlib import Path

def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def audit(root):
    cases=[];compact=[];params=0
    for i in range(6):
        d=root/str(i);a=json.loads((d/'archive.json').read_bytes());c=json.loads((d/'compact.json').read_bytes());raw=(d/'raw.json').read_bytes();r=json.loads(raw)
        assert a['i']==c['i']==r['i']==i and len(raw)==a['raw_bytes'] and sha(raw)==a['raw_sha256']
        assert sha(canon(r['tape']))==a['tape_sha256'] and sha(canon(a))==c['archive_sha256'] and all(c[k]==a[k] for k in c if k!='archive_sha256')
        f,t=r['arms']['FULL'],r['arms']['TAB']
        for k in ('raw','probes','F','H','G','A','P','U','U_values','errors','curves','off','checkpoints'):assert f[k]==t[k]
        params+=len(f['checkpoints']);assert f['off']==0 and f['lesions']['sham']==f['probes'][4]
        cases.append(a);compact.append(c)
    assert params==36
    modes=list(cases[0]['summary']);keys='FHGPAU';counts={k:{m:sum(a['summary'][m][k] for a in cases) for m in modes} for k in keys}
    lesions=[[sum(a['summary']['FULL']['lesions'][k]['hist']) for k in ('sham','memory','gate')] for a in cases]
    gates={k:counts[k]['FULL']>=5 for k in keys}
    gates['C']=all(gates.values()) and counts['H']['FIXG']==counts['H']['PERM']==counts['F']['FIXVAL']==0 and sum(s>=15 and m<=8 and g<=8 for s,m,g in lesions)>=5
    result=dict(cases=6,counts=counts,gates=gates,decisions=sum(a['decisions'] for a in cases),feedbacks=sum(a['feedbacks'] for a in cases),paired_decisions=sum(a['decisions'] for a in cases)//6,raw_total=sum(a['raw_bytes'] for a in cases),checkpoint_pairs=params,lesions=lesions,off=0,mean_P={m:statistics.mean(a['summary'][m]['probes'][j]['P'] for a in cases for j in (0,2,4)) for m in modes},mean_RMSE={m:statistics.mean(x[0] for a in cases for x in a['summary'][m]['errors']) for m in modes},mean_U={m:statistics.mean(x for a in cases for x in a['summary'][m]['U_values']) for m in modes},full_U_per_case=[a['summary']['FULL']['U_values'] for a in cases],full_H_per_case=[[sum(x['hist']) for x in a['summary']['FULL']['probes']] for a in cases],full_G_per_case=[[x['gates'][0] for x in a['summary']['FULL']['probes']] for a in cases],full_max_distractor=max(x[1] for a in cases for x in a['summary']['FULL']['errors']))
    return result,compact

def unpack(encoded,out):
    d=json.loads(zlib.decompress(base64.b64decode(encoded,validate=True)));assert d['format']=='CR9.0-bundle-v1'
    out.mkdir(parents=True,exist_ok=False)
    for c in d['cases']:(out/f"case_{c['i']}.json").write_bytes(canon(c))
    (out/'aggregate.json').write_bytes(canon(d['aggregate'])+b'\n')
    (out/'execution.log').write_text(d['log'])

if __name__=='__main__':
    if sys.argv[1]=='unpack':unpack(Path(sys.argv[2]).read_bytes(),Path(sys.argv[3]))
    else:
        a,c=audit(Path(sys.argv[2]));out=Path(sys.argv[3]);logdir=Path(sys.argv[4]);log=''.join(f'--- {p.name} ---\n'+p.read_text() for p in sorted(logdir.glob('*')) if p.name.startswith(('run','replay')))
        out.mkdir(parents=True,exist_ok=False);(out/'aggregate.json').write_bytes(canon(a)+b'\n');(out/'execution.log').write_text(log)
        (out/'bundle.b64').write_bytes(base64.b64encode(zlib.compress(canon(dict(format='CR9.0-bundle-v1',cases=c,aggregate=a,log=log)),9)))
        print(json.dumps(a,sort_keys=True))
