"""Descriptive post-campaign resource fixture; no feedback/training."""
import json,sys,time,tracemalloc,resource,statistics
from pathlib import Path
from neurocore.dynamic_actions import DynamicConfig,DynamicCore

def main():
    start=time.perf_counter();rows=[]
    for k in (0,1,2,4,8,26,64):
        tracemalloc.start();base=tracemalloc.get_traced_memory()[0]
        n=DynamicCore(DynamicConfig(('ext','int'),('choice',),8,64),20261212073190)
        for i in range(k):n.register('k'+str(i),'semantic:k'+str(i))
        n.set_learning(False);current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        laps=[]
        for batch in range(5):
            b=time.perf_counter()
            for _ in range(128):
                n.observe(('cue','choice'),n.tick+1);a=n.decide();assert (a is None)==(k==0)
            laps.append((time.perf_counter()-b)/128)
        rows.append(dict(k=k,traced_current_bytes=current-base,traced_peak_bytes=peak-base,median_seconds_per_cue_decision=statistics.median(laps),samples=640,reader_array_bytes=sum(w.nbytes for w in n.readers.values()),snapshot_bytes=len(n.snapshot().encode())))
    p=dict(rows=rows,wall_seconds=time.perf_counter()-start,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    Path(sys.argv[1]).write_text(json.dumps(p,sort_keys=True,separators=(',',':'))+'\n');print(json.dumps(p,sort_keys=True))
if __name__=='__main__':main()
