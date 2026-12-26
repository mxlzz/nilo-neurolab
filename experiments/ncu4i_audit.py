"""Offline arithmetic/hash audit of I commits and HTTP journal, no candidate imports."""
import hashlib,json,sys
from pathlib import Path
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def read(p):return json.loads(p.read_text())
def main(p):
    steps=read(p/'steps.json');j=read(p/'journal.json');s=read(p/'summary.json')
    assert len(steps)==8 and sum(a['reward'] is not None for a in steps)==6
    assert s['passed'] and len(j)==s['http_requests'] and sum(a['status']>=400 for a in j)==s['rejections']
    assert sum(a['status']==500 for a in j)==1 and sum(a['status']==403 for a in j)==2
    result=[a for a in j if a['route']=='/result' and a['status']==200];assert len(result)==8
    chooses=[a for a in j if a['route']=='/choose' and a['status']==200];assert len(chooses)==10
    for i,(a,r,c) in enumerate(zip(steps,result,chooses),1):
        raw=(p/f'commit{i}.json').read_text();obj=json.loads(raw);v=obj['payload']
        assert v['revision']==i==a['i']==r['response']['revision'] and sha(raw)==a['committed']==r['response']['committed_sha256']
        assert sha(v['h'])==a['snapshot'] and r['response']['parameter_digest']==a['after']
        assert c['response']['pending']['action']==a['action'] and c['response']['pending']['explored']==a['explored']
        assert r['body']['effect']==a['effect'] and r['body']['reward']==a['reward']
        assert (a['before']==a['after'])==(a['reward'] is None)
        if i>1:assert a['before']==steps[i-2]['after']
    final=read(p/'work.json')['payload'];assert final['revision']==9 and s['final_revision']==9 and s['final_digest']==steps[-1]['after']
    audit=dict(passed=True,commits=8,feedback=6,noresult=2,requests=68,rejections=50,final_revision=9,limits='journal and hashes only, direct H parity measured by original runner')
    assert s['http_requests']==68 and s['rejections']==50
    (p/'audit.json').write_text(json.dumps(audit,indent=2)+'\n');print(audit)
if __name__=='__main__':main(Path(sys.argv[1]))
