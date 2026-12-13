"""NC-B2 synchronous case driver; scientific functions unchanged."""
import gzip,json,sys,time
from pathlib import Path
from experiments.ncb2 import MODES,fixture,bank,run,audit,sha,dump
OUT=Path('results')
LIMIT=490.
def load(p):return json.loads(p.read_text())
def write(p,x):p.write_text(dump(x))
def record(ledger,t):
    ledger.append(time.monotonic()-t);write(OUT/'ledger.json',ledger)
def main(arg):
    t=time.monotonic()
    if arg=='fixture':
        OUT.mkdir(exist_ok=False);f=fixture();assert sum(x['checks'] for x in f)==885
        write(OUT/'fixture.json',f);record([],t);print('FIXTURE 885',flush=True);return
    ledger=load(OUT/'ledger.json');assert sum(ledger)<LIMIT
    i=int(arg);assert 0<=i<8
    assert (OUT/'fixture.json').is_file()
    assert all((OUT/f'case_{j}.json').is_file() for j in range(i))
    assert not (OUT/f'case_{i}.json').exists() and not (OUT/f'partial_{i}.json').exists()
    ids,cues,ys,tape=bank(i);case=dict(i=i,tape_hash=sha(dump([ids,cues,ys,tape])),arms={})
    for mode in MODES:
        assert sum(ledger)+time.monotonic()-t<LIMIT
        x=run(i,mode);assert audit(i,mode,x);case['arms'][mode]=x;write(OUT/f'partial_{i}.json',case)
        print('ARM',i,mode,x['passed'],x['checks'],x['min_coverage'],flush=True)
    a=case['arms'];parity=a['H']['actions']==a['T']['actions'] and a['H']['probes']==a['T']['probes'] and all(x['value_digest']==y['value_digest'] for x,y in zip(a['H']['checkpoints'],a['T']['checkpoints']))
    case['parity']=parity;raw=dump(case);(OUT/f'case_{i}.json').write_text(raw);(OUT/f'case_{i}.json.gz').write_bytes(gzip.compress(raw.encode(),mtime=0));(OUT/f'partial_{i}.json').unlink()
    record(ledger,t);print('CASE',i,parity,'ledger',sum(ledger),flush=True);assert parity
    if i==7:
        results=[]
        for j in range(8):
            raw=(OUT/f'case_{j}.json').read_text();x=json.loads(raw)
            results.append(dict(i=j,parity=x['parity'],arms={k:{z:v[z] for z in ('checks','passed','min_coverage')} for k,v in x['arms'].items()},sha256=sha(raw)))
        counts={k:sum(x['arms'][k]['passed'] for x in results) for k in MODES};joint=sum(x['arms']['H']['passed'] and x['arms']['T']['passed'] for x in results);parity=sum(x['parity'] for x in results)
        summary=dict(counts=counts,joint=joint,parity=parity,passed=joint>=7 and parity==8,fixture_checks=885,decisions=189440,results=results,wall_s=sum(ledger))
        write(OUT/'summary.json',summary);print('SUMMARY',counts,joint,parity,summary['passed'],flush=True)
if __name__=='__main__':main(sys.argv[1])
