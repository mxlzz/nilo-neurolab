"""Technical parity of extracted v2 configuration; no new scientific cases."""
from experiments.cr3_1 import make, history, pulse
from neurocore.temporal_reference import make_temporal_reference

for mode in ("ACT","FIX","PERM"):
    a,b=make(mode),make_temporal_reference(mode)
    assert a.snapshot()==b.snapshot()
    for c,d,r in ((0,2,1),(1,4,-1),(0,8,1)):
        for m in (a,b): history(m,c,d)
        assert a.snapshot()==b.snapshot()
        assert a.emit(0.8,0.1)==b.emit(0.8,0.1)
        for m in (a,b): pulse(m,1-c)
        saved=b.snapshot()
        restored=make_temporal_reference(mode); restored.restore(saved); b=restored
        assert a.snapshot()==b.snapshot()
        assert a.feedback(r)==b.feedback(r)
        assert a.snapshot()==b.snapshot()
print("PASS: ACT/FIX/PERM exact snapshots, actions, pending restore and feedback")
