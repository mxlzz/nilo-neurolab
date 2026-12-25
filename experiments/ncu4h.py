"""No training: compare partitioned G snapshots with original D and G."""
import json,sys,time,hashlib
from pathlib import Path
from experiments import ncu4d as d
from experiments import ncu4g as g
from experiments.ncu4e import clone,sha,WANT,EXPECTED
from neurocore.partitioned_port import PartitionedPort
from neurocore.selective_port import SelectivePort
def compare(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        for k in a:
            if k!='tick':compare(a[k],b[k])
    elif isinstance(a,(list,tuple)):
        assert len(a)==len(b)
        for x,y in zip(a,b):compare(x,y)
    elif isinstance(a,float):assert abs(a-b)<=1e-12,(a,b)
    else:assert a==b,(a,b)
def main():
    base=Path(sys.argv[1]).read_text();src=Path(sys.argv[2]);out=Path(sys.argv[3]);out.mkdir();start=time.monotonic()
    assert sha(base)==EXPECTED
    a=clone(base);rows,_=d.collect(a,d.environment(202612200200),d.CUES);assert d.summarize(rows)==WANT
    d.json_file(out/'baseline.json',rows);report={}
    for rel in (0,2):
        for mode in g.MODES:
            nm=f'{rel}_{mode}';folder=src/nm;f=out/nm;f.mkdir()
            s=(folder/'checkpoint.json').read_text();sr=json.loads((folder/'summary.json').read_text());assert sha(s)==sr['checkpoint_sha256']
            p=g.make(base,mode);p.restore(s);assert p.snapshot()==s
            h=PartitionedPort(p);q=h.port;assert q.snapshot()==s and q.digest()==p.digest() and q.core.tables()==p.core.tables()
            assert q.core._same((1,-1),(1,-1)) and not q.core._same((1,1),(1,-1))
            old=g.probe(p,rel);new=g.probe(q,rel)
            expected=json.loads((folder/'probes.json').read_text())['hold'];compare(old,expected);compare(old,new)
            reg,sc=g.regression(q);compare(rows,reg);assert sc==WANT and p.digest()==q.digest()
            snap=h.snapshot();(f/'checkpoint.json').write_text(snap)
            t=PartitionedPort(p);t.restore(snap);assert t.snapshot()==snap
            try:t.restore(snap.replace('"sha256":"','"sha256":"x',1))
            except ValueError:pass
            else:raise AssertionError('bad checksum')
            assert t.snapshot()==snap
            for z in (h,t):g.run_episode(z.port,g.BITS[0],g.HOLD[0],rel,False)
            assert h.snapshot()==t.snapshot()
            assert sha((folder/'checkpoint.json').read_text())==sr['checkpoint_sha256']
            d.json_file(f/'probes.json',dict(d=reg,g=new,old_g=old))
            report[nm]=dict(passed=True,checkpoint_sha256=sha(snap),original_sha256=sha(s),regression=sc,hold=sum(r['strict'] for r in new),tables_exact=True,restore=True)
            d.json_file(f/'summary.json',report[nm])
    d.json_file(out/'summary.json',dict(passed=True,arms=report,seconds=time.monotonic()-start))
if __name__=='__main__':main()
