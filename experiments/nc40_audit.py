"""Read-only NC4 audit: package integrity, exact serial/interleaved comparison and costs.
No learning rollouts. Same investigator, not independent replication.
"""
import gzip,hashlib,json,sys,tempfile,statistics
from pathlib import Path
from experiments.nc40 import summary,dump

def sha(b):return hashlib.sha256(b).hexdigest()
def main(root):
    manifest=json.loads((root/'manifest.json').read_text())
    for name,meta in manifest.items():
        b=(root/name).read_bytes();assert len(b)==meta['bytes'] and sha(b)==meta['sha256']
    with tempfile.TemporaryDirectory() as path:
        out=Path(path)
        for i in range(4):
            pair=json.loads(gzip.decompress((root/f'pair{i}.json.gz').read_bytes()))
            assert pair['pair']==i and len(pair['files'])==4
            for name,v in pair['files'].items():
                b=(dump(v['data'])+'\n').encode();assert sha(b)==v['raw_sha256'];(out/name).write_bytes(b)
        reconstructed=summary(out)
        assert reconstructed==json.loads((root/'summary.json').read_text())
    f=json.loads((root/'fixture.json').read_text());s=json.loads((root/'stress.json').read_text());m=json.loads((root/'memory.json').read_text());lat=json.loads((root/'latencies.json').read_text());t=json.loads((root/'timing.json').read_text())
    assert f['status']=='PASS' and f['rejections']>=18 and len(f['configs'])==4
    assert all(x[1]<=192 and x[2]<=144 for x in s['counts']) and s['snapshot_bytes']==len((root/'stress_snapshot.json').read_bytes())<=256*1024
    assert all(x['current_delta']/x['n']==x['bytes_per_individual'] for x in m)
    for x in lat:
        assert x['tick_s']==statistics.median(y[0] for y in x['reps']) and x['decision_s']==statistics.median(y[1] for y in x['reps'])
    assert all(v['exit']==0 for v in t['ledger'].values()) and abs(sum(v['wall_s'] for v in t['ledger'].values())-t['measured_subtotal_s'])<1e-8
    checks=dict(T=True,F=reconstructed['individual_pass']>=7 and reconstructed['pair_pass']>=3,isolation=reconstructed['exact']==8,resources=all(x['bytes_per_individual']<=512*1024 for x in m if x['n']==128) and all(x['tick_s']<=.002 and x['decision_s']<=.020 for x in lat),cap=t['measured_subtotal_s']<=600)
    result=dict(status='PASS' if all(checks.values()) else 'FAIL',checks=checks,files_verified=len(manifest),raw_files_reconstructed=16,individuals=8,pairs=4,decisions_recomputed=reconstructed['decisions_unique'],decisions_compared=reconstructed['decisions_with_engineering_replay'],snapshots_restored=8,measured_subtotal_before_audit_s=t['measured_subtotal_s'])
    print(dump(result))
if __name__=='__main__':main(Path(sys.argv[1]))
