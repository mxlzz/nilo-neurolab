"""R3.3 technical transport recovery; original algorithm/seed/criteria unchanged."""
import hashlib,json,sys,time,resource,platform
from pathlib import Path
import numpy as np
import r3_3 as r
start=time.monotonic()
mode=sys.argv[1]; out=Path(sys.argv[2]); r.CAP=float(sys.argv[3]); assert not out.exists()
status='COMPLETE';error=None
try:
    if mode=='first':
        r.check(all(p['num_threads']==1 for p in r.threadpool_info()),'one thread')
        r.fixtures();r.run_case(0)
        projection=60+10+(time.monotonic()-start)+1.5*31*r.ROWS[0]['seconds']+20
        if projection>300:status='STOP_BUDGET'
    else:
        r.M,r.XL=r.allmass();r.ML=np.stack([np.broadcast_to(.5*r.emit(x),(r.H,2)) for x in (0,1)])
        for i in map(int,sys.argv[4:]):
            r.guard();r.run_case(i)
            # Atomic partial checkpoint, including incomplete batch if host terminates.
            tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(dict(status='PARTIAL',cases=r.ROWS,seconds=time.monotonic()-start),allow_nan=False));tmp.replace(out)
except Exception as ex:
    status='STOP_INSTRUMENT';error=repr(ex)
d=dict(status=status,error=error,cases=r.ROWS,checks=r.CHECKS,seconds=time.monotonic()-start,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,environment=dict(python=platform.python_version(),numpy=np.__version__,pools=r.threadpool_info()),projection=locals().get('projection'),source_sha256={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in ('r3_3.py','belief_reference.py','resume_batches.py')})
tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(d,allow_nan=False,separators=(',',':'))+'\n');tmp.replace(out)
print(status,error,len(r.ROWS),d['seconds'],d['projection'])
