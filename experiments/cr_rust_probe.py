"""CR-RUST-0: synthetic technical cost diagnostic; no scientific outcomes."""
import importlib.metadata as md
import json
import platform
import shutil
import statistics
import time
from neurocore.plastic_reference import PlasticReference
from neurocore.brain_reference import NeuronSpec, SynapseSpec
from experiments.cr3_1 import N,S,D,history


def make(size):
    ns=list(N); ss=list(S); n=size-len(ns)
    for i in range(n):
        ns.append(NeuronSpec(f"R{i}",decay=255))
        for j in range(1,5):
            ss.append(SynapseSpec(f"R{(i-j)%n}",f"R{i}",255))
    return PlasticReference(ns,ss,D,range(4),mode="ACT"),len(ss)


def timed(size,mode):
    m,edges=make(size)
    history(m,0,2)
    inputs=[{"X0":255},{},{"X1":255},{}]*50
    start=time.perf_counter_ns()
    if mode=="step":
        state=m._state
        for x in inputs: state=m._brain.step(state,x)
        n=len(inputs)
    elif mode=="tick":
        for x in inputs: m.tick(x)
        n=len(inputs)
    else:
        for j in range(60):
            m.emit(0.,0.); m.feedback(1 if j%2==0 else -1)
        n=60
    return edges,(time.perf_counter_ns()-start)/n/1000


def version(p):
    try: return md.version(p)
    except md.PackageNotFoundError:return None


if __name__=="__main__":
    results=[]
    for size in (7,128,512):
        row={"neurons":size}
        for mode in ("step","tick","feedback"):
            samples=[timed(size,mode) for _ in range(3)]
            row["edges"]=samples[0][0]
            row[mode+"_us"]=round(statistics.median(x[1] for x in samples),3)
            row[mode+"_samples_us"]=[round(x[1],3) for x in samples]
        results.append(row)
    print(json.dumps(dict(python=platform.python_version(),arch=platform.machine(),rustc=shutil.which("rustc"),cargo=shutil.which("cargo"),maturin=version("maturin"),numpy=version("numpy"),numba=version("numba"),results=results),sort_keys=True,separators=(",",":")))
