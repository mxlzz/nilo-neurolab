"""NC-U4-F technical characterization only; independent process per size."""
import sys,time,hashlib,json,platform,resource,os
from pathlib import Path
import numpy as np
from experiments import ncu4d as d
from experiments.ncu4e import clone,sha,WANT,EXPECTED
def save(p,v):d.json_file(p,v)
def main():
    n=int(sys.argv[1]);assert n in (1,4,16)
    s=Path(sys.argv[2]).read_text();assert sha(s)==EXPECTED
    out=Path(sys.argv[3]);out.mkdir();begin=time.monotonic()
    e=d.environment(202612200200)
    a=clone(s); assert a.b.config==d.CONFIG
    rows,dig=d.collect(a,e,d.CUES);assert d.summarize(rows)==WANT
    save(out/'preflight.json',dict(summary=d.summarize(rows),digest=dig,source_sha256=EXPECTED))
    instances=[];restore_times=[]
    for i in range(n):
        t=time.perf_counter_ns();a=clone(s);restore_times.append((time.perf_counter_ns()-t)/1e6);instances.append(a)
    rounds=[]
    for rnd in range(2):
        start=time.perf_counter();p=[];snaps=[]
        for i,a in enumerate(instances):
            a.latencies=[];rows,dd=d.collect(a,e,d.CUES);assert d.summarize(rows)==WANT and dd==dig
            p.append(dict(i=i,rows=rows,digest=dd,latencies_ms=a.latencies.copy(),tick=a.b.tick))
            snaps.append(a.snapshot())
        seconds=time.perf_counter()-start
        assert all(x==snaps[0] for x in snaps)
        assert all(z['rows']==p[0]['rows'] for z in p)
        save(out/f'round{rnd}.json',dict(seconds=seconds,instances=p,snapshot_sha256=sha(snaps[0])))
        rounds.append(dict(seconds=seconds,decisions=sum(len(z['latencies_ms']) for z in p),median_ms=float(np.median([v for z in p for v in z['latencies_ms']])),max_ms=max(v for z in p for v in z['latencies_ms']),snapshot_sha256=sha(snaps[0])))
    snapshots=[];serialize_times=[]
    for i,a in enumerate(instances):
        t=time.perf_counter_ns();snap=a.snapshot();serialize_times.append((time.perf_counter_ns()-t)/1e6)
        (out/f'final_{i}.json').write_text(snap);snapshots.append(snap)
    a=instances[0];a.b.advance(3);a.b.set_active(d.TEMP[0],False,d.TEMP[0]);assert a.snapshot()!=snapshots[0]
    assert all(x.snapshot()==snapshots[i] for i,x in enumerate(instances) if i!=0)
    a.restore(snapshots[0]);assert a.snapshot()==snapshots[0]
    ref=clone(snapshots[0])
    for x in (a,ref):x.b.advance(3);x.step('sense',d.TRAIN[0],diagnostic=True)
    assert a.snapshot()==ref.snapshot()
    save(out/'summary.json',dict(n=n,passed=True,rounds=rounds,restore_ms=restore_times,serialize_ms=serialize_times,snapshot_bytes=[len(x.encode()) for x in snapshots],rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,seconds=time.monotonic()-begin,isolation=True,continuation=True,python=platform.python_version(),numpy=np.__version__,platform=platform.platform()))
if __name__=='__main__':main()
