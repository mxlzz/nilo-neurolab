"""Offline aggregate and parity checks on CR8.0 original/recovered archives.
Does not execute a learner, alter data, or change prospective thresholds.
"""
import hashlib, json, statistics, sys
from pathlib import Path


def audit(root):
    cases=[]; n=0
    for i in range(8):
        path=root/str(i)
        c=json.loads((path/'archive.json').read_bytes())
        raw=(path/'raw.json').read_bytes(); d=json.loads(raw)
        assert c['i']==d['i']==i and c['raw_bytes']==len(raw)
        assert hashlib.sha256(raw).hexdigest()==c['raw_sha256']
        compact=json.loads((path/'compact.json').read_bytes())
        assert compact['archive_sha256']==hashlib.sha256((path/'archive.json').read_bytes()).hexdigest()
        assert all(compact[k]==c[k] for k in compact if k!='archive_sha256')
        for a,b in zip(d['arms']['FULL']['snapshots'],d['arms']['TAB']['snapshots']):
            a,b=json.loads(a),json.loads(b)
            for k in ('models','losses','traces','last','chosen','explored'):assert a[k]==b[k],(i,k)
            a,b=json.loads(a['base']),json.loads(b['base'])
            for k in ('rows','beta','open','action','queue'):assert a[k]==b[k],(i,k)
            n+=1
        cases.append(c)
    assert n==48
    modes=list(cases[0]['summary']);gates='FHGAPU'
    counts={k:{m:sum(c['summary'][m][k] for c in cases) for m in modes} for k in gates}
    les=[]
    for c in cases:
        f=c['summary']['FULL'];l=f['lesions'];assert l['sham']==f['probes'][4]
        les.append([sum(l[k]['hist']) for k in ('sham','memory','gate')]);assert f['off']==0
    passes={k:counts[k]['FULL']>=7 for k in gates}
    passes['C']=all(passes.values()) and counts['H']['LAST']==counts['H']['FIXG']==counts['F']['FIXVAL']==0 and sum(s>=15 and m<=8 and g<=8 for s,m,g in les)>=7
    return dict(cases=8,counts=counts,gates=passes,decisions=sum(c['decisions'] for c in cases),feedbacks=sum(c['feedbacks'] for c in cases),paired_decisions=sum(c['decisions'] for c in cases)//6,lesions=les,mean_P={m:statistics.mean(c['summary'][m]['probes'][i]['P'] for c in cases for i in (0,2,4)) for m in modes},mean_U={m:statistics.mean(x for c in cases for x in c['summary'][m]['U_values']) for m in modes},mean_RMSE={m:statistics.mean(x[0] for c in cases for x in c['summary'][m]['errors']) for m in modes},full_max_distractor=max(x[1] for c in cases for x in c['summary']['FULL']['errors']),full_U_per_case=[c['summary']['FULL']['U_values'] for c in cases],full_H_per_case=[[sum(x['hist']) for x in c['summary']['FULL']['probes']] for c in cases],full_G_per_case=[[x['gate'] for x in c['summary']['FULL']['probes']] for c in cases],off=sum(c['summary']['FULL']['off'] for c in cases),raw_total=sum(c['raw_bytes'] for c in cases))

if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1])),sort_keys=True,separators=(',',':')))
