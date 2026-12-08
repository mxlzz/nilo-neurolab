"""R3.1 exact finite-history opportunity screen; no simulation, training or RNG."""
import hashlib
import itertools
import json
import os
import platform
import resource
import sys
import time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info

TOL = 1e-12
MARGIN = .02
L = 6
CAP = 60.
THETAS = list(itertools.product((0, 1), (.02, .06), (.02, .06)))
START = time.monotonic()


def guard():
    if time.monotonic() - START >= CAP or resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >= 1024**2:
        raise RuntimeError('resource cap')


def check(ok, name):
    if not ok:
        raise AssertionError(name)


def emission(s, x, e):
    return 1-e if s == x else e


def transition(s, a, sp, f, p):
    return 1-p if sp == (s ^ int(a == f)) else p


def masses(f, p0, p1, e, length):
    # Row represents a unique history; columns are joint masses for S=0,1.
    m = np.array([[.5*emission(s,x,e) for s in (0,1)] for x in (0,1)])
    last = np.arange(2)
    for _ in range(length):
        guard()
        children, symbols = [], []
        for a,p in enumerate((p0,p1)):
            trans = np.array([[transition(s,a,sp,f,p) for sp in (0,1)] for s in (0,1)])
            pred = .5 * (m @ trans)
            for x in (0,1):
                children.append(pred * np.array([emission(s,x,e) for s in (0,1)]))
                symbols.append(np.full(len(m),x,dtype=np.int8))
        m,last = np.concatenate(children),np.concatenate(symbols)
    check(len(m)==2*4**length, 'history count')
    check(np.isfinite(m).all() and (m>=0).all() and abs(m.sum()-1)<=TOL,'joint mass')
    collapsed = np.array([m[last==x].sum(axis=0) for x in (0,1)])
    expected = np.array([[.5*emission(s,x,e) for s in (0,1)] for x in (0,1)])
    check(np.max(np.abs(collapsed-expected))<=TOL,'last marginal')
    return m,last,collapsed


def values(m, p0, p1, eta):
    return np.maximum((1-p0)*m[:,eta], (1-p1)*m[:,1^eta]).sum()


def explicit_terminal(f,p,e,a,eta):
    # Conditional on successful root, sum the terminal reward success mass
    # using the best decision separately for every possible observation.
    s=a^eta
    return sum(max(transition(s,a,sp,f,p)*emission(sp,x,e) for sp in (0,1)) for x in (0,1))


def direct_one_step(f,p0,p1,e):
    # Independent enumeration of every initial state and successor; no matrix recursion.
    groups={}
    for x0,a,x1 in itertools.product((0,1),repeat=3):
        groups[(x0,a,x1)]=[sum(.25*emission(s,x0,e)*transition(s,a,sp,f,(p0,p1)[a])*emission(sp,x1,e) for s in (0,1)) for sp in (0,1)]
    return np.array(list(groups.values()))


def run():
    pools=threadpool_info()
    check(all(x.get('num_threads',1)==1 for x in pools),'thread count')
    rows=[]; controls=0; status='RUNNING'
    for f,p0,p1 in THETAS:
        for e in (.25,.5):
            m0,_,last0=masses(f,p0,p1,e,0)
            m1,_,_=masses(f,p0,p1,e,1)
            direct=direct_one_step(f,p0,p1,e)
            # Compare sorted pairs to avoid depending on enumeration order.
            check(np.max(np.abs(np.array(sorted(map(tuple,m1)))-np.array(sorted(map(tuple,direct)))))<=TOL,'direct one step')
            m,_,last=masses(f,p0,p1,e,L)
            for eta in (0,1):
                for a,p in enumerate((p0,p1)):
                    check(abs(explicit_terminal(f,p,e,a,eta)-(1-p))<=TOL,'terminal oracle')
                    controls+=1
                check(abs(values(m0,p0,p1,eta)-values(last0,p0,p1,eta))<=TOL,'L0 equality')
                full=float(values(m,p0,p1,eta)); reactive=float(values(last,p0,p1,eta)); gap=full-reactive
                rows.append(dict(f=f,p0=p0,p1=p1,eta=eta,e=e,histories=len(m),mass=float(m.sum()),full_normalized=full,last_normalized=reactive,gap_normalized=gap,full_return=.72*full,last_return=.72*reactive,gap_return=.72*gap))
                controls+=1
            guard()
    signal=[r for r in rows if r['e']==.25]; null=[r for r in rows if r['e']==.5]
    check(len(signal)==len(null)==16,'factorial coverage')
    null_pass=all(abs(r['gap_normalized'])<=TOL for r in null)
    opportunity_pass=all(r['gap_normalized']>=MARGIN for r in signal)
    status='PASS_OPPORTUNITY' if null_pass and opportunity_pass else 'STOP_NO_OPPORTUNITY' if null_pass else 'STOP_INSTRUMENT_NULL'
    return dict(status=status,controls_checked=controls,signal_pass=sum(r['gap_normalized']>=MARGIN for r in signal),null_pass=sum(abs(r['gap_normalized'])<=TOL for r in null),min_gap=min(r['gap_normalized'] for r in signal),max_gap=max(r['gap_normalized'] for r in signal),mean_gap=float(np.mean([r['gap_normalized'] for r in signal])),rows=rows,margin=MARGIN,tolerance=TOL,prefix_length=L,environment=dict(python=platform.python_version(),numpy=np.__version__,threadpools=pools),source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


if __name__=='__main__':
    out=Path(sys.argv[1]); check(not out.exists(),'output exists')
    try:
        result=run()
    except Exception as ex:
        result=dict(status='STOP_INSTRUMENT',error=repr(ex))
    result['elapsed_inside_seconds']=time.monotonic()-START
    result['rss_peak_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n')
    print(result['status'],result.get('signal_pass'),result.get('null_pass'),result.get('min_gap'),result['elapsed_inside_seconds'])
    sys.exit(0 if result['status']=='PASS_OPPORTUNITY' else 1)
