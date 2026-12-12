"""NC-C2 technical fixture; run only after verifying frozen source hashes."""
import hashlib
import itertools
import json
import platform
import sqlite3
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
import numpy as np
from neurocore.api_v1 import NeuroCore
from compatibility.ncc2_adapter import Adapter, CONFIG, canonical

def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()

def event(eid, kind, **kw):
    return dict(eid=eid, kind=kind, **kw)

def result(prefix, action, minute, status="verified_success", delta=1, c=True, r=True, origin="core", mid="m"):
    return event(prefix, "result", action_id=action["action_id"], op=action["op"], minute=minute,
                 status=status, delta=delta, consequence=c, feedback=r, origin=origin, measurement_id=mid)

def direct_observe(core, token, minute):
    core.advance(minute-core.tick-1)
    core.observe(tuple(token), minute)

def open_choice(a, p="x", h=1):
    t = a.core.tick
    a.apply(event(p+"1", "observe", minute=t+1, token=["token","external",h]))
    a.apply(event(p+"2", "observe", minute=t+2, token=["token","internal",0]))
    a.apply(event(p+"3", "observe", minute=t+3, token=["cue","choice"]))
    return a.apply(event(p+"4","decide"))

def reject(a, e):
    before = a.snapshot(), a.journal()
    try:
        a.apply(e)
    except (ValueError, TypeError):
        assert (a.snapshot(), a.journal()) == before
    else:
        raise AssertionError("accepted invalid event: "+str(e))

def technical(root):
    rows=[]
    cases=[
        ("both","verified_success",1,True,True,True,"m"),
        ("reward","verified_failure",-1,False,True,True,"m"),
        ("consequence","verified_success",0,True,False,True,"m"),
        ("neither","verified_success",1,False,False,True,"m"),
        ("frozen","verified_success",1,True,True,False,"m"),
        ("precondition","precondition_failed",1,True,True,True,"m"),
        ("no_evaluable","no_evaluable",1,True,True,True,"m"),
        ("interrupted","interrupted",1,True,True,True,"m"),
        ("missing_measurement","verified_success",None,True,True,True,None),
        ("zero_reward","verified_success",0,True,True,True,"m"),
    ]
    for name,status,delta,c,r,learning,mid in cases:
        a=Adapter(root/(name+".db"),name,101)
        a.apply(event("learning","learning",enabled=learning))
        act=open_choice(a); assert act["op"] in CONFIG.actions and act["minutes"]==30
        before=a.core.parameter_digest()
        measured=status in ("verified_success","verified_failure") and mid is not None
        minute=a.core.tick+(10 if status=="interrupted" else 30)
        e=result("out",act,minute,status,delta,c,r,mid=mid)
        ans=a.apply(e)
        assert ans["measured"]==measured and ans["consequence"]==(measured and c and learning)
        assert ans["reward"]==(((delta>0)-(delta<0)) if measured and r and learning else None)
        snap=a.snapshot(); journal=a.journal()
        assert a.apply(e)==ans and a.snapshot()==snap and a.journal()==journal
        reject(a,dict(e,eid="duplicate_different_id"))
        a.apply(event("finish","finish",action_id=act["action_id"]))
        assert a.admin["pending"] is None and a.core.inspect()["status"]=="idle"
        assert a.admin["effects"]==int(measured)
        if not (measured and learning and (c or r)):
            assert a.core.parameter_digest()==before
        rows.append(dict(case=name,action=act,answer=ans,effects=a.admin["effects"],digest=a.core.parameter_digest(),snapshot=sha(a.core.snapshot()),journal=a.journal()))
        a.close()
    a=Adapter(root/"guard.db","guard",101)
    reject(a,event("bad","finish",action_id="guard:1"))
    reject(a,event("bad2","advance",minute=-1))
    reject(a,event("bad3","advance",minute=1.5))
    reject(a,event("bad4","observe",minute=True,token=["token","external",1]))
    act=open_choice(a)
    reject(a,event("early","finish",action_id=act["action_id"]))
    reject(a,event("other_decide","decide"))
    reject(a,event("other_cue","observe",minute=4,token=["cue","choice"]))
    reject(a,event("clock","advance",minute=34))
    reject(a,event("old","observe",minute=2,token=["token","external",0]))
    reject(a,result("premature",act,4))
    reject(a,result("wrong_op",dict(act,op="wait" if act["op"]=="rest" else "rest"),33))
    before=a.snapshot()
    assert a.apply(result("foreign",act,33,origin="routine"))=={"ignored":"foreign or stale"}
    assert a.apply(result("foreign_id",dict(act,action_id="other:1"),33))=={"ignored":"foreign or stale"}
    assert a.apply(event("pause","clock_metadata",paused=True,speed=0))=={"ignored":"wall clock"}
    assert a.apply(event("speed","clock_metadata",paused=False,speed=60))=={"ignored":"wall clock"}
    assert a.snapshot()==before
    reject(a,event("pause","clock_metadata",paused=False,speed=2))
    a.apply(event("pending_token","observe",minute=8,token=["token","internal",1]))
    a.apply(result("out",act,33))
    a.apply(event("finish","finish",action_id=act["action_id"]))
    assert a.apply(result("stale",act,33))=={"ignored":"foreign or stale"}
    assert a.admin["effects"]==1 and a.core.tick==33
    rows.append(dict(case="guards",rejections=12,ignored=5,journal=a.journal(),snapshot=sha(a.core.snapshot())))
    a.close()
    return rows

def opportunity():
    main=list(itertools.product(range(2),range(2)))
    null=list(itertools.product(range(2),range(2),range(2)))
    hist=sum((a==h)==(a==h) for h,a in main)/len(main)
    react=sum((a==0)==(a==h) for h,a in main)/len(main)
    nh=sum((a==h)==(a==z) for h,a,z in null)/len(null)
    nr=sum((a==0)==(a==z) for h,a,z in null)/len(null)
    assert hist-react>=.20 and abs(nh-nr)<=.05
    return dict(hist=hist,react=react,null_hist=nh,null_react=nr,main_rows=main,null_rows=null)

def equivalence(root):
    pairs=[(Adapter(root/"pairs.db",str(seed),seed),NeuroCore(CONFIG,seed)) for seed in (101,102)]
    rows=[]
    for i in range(16):
        for a,d in pairs:
            h=(i//2+i)%2; start=d.tick; p=str(i)+":"
            for dt,token in [(1,["token","external",h]),(2,["token","internal",0]),(3,["cue","choice"])]:
                a.apply(event(p+str(dt),"observe",minute=start+dt,token=token))
                direct_observe(d,token,start+dt)
            act=a.apply(event(p+"decide","decide"))
            assert act["op"]==d.decide()
            assert a.core.snapshot()==d.snapshot()
            for dt,token in [(8,["token","internal",1]),(22,["token","external",1-h])]:
                a.apply(event(p+str(dt),"observe",minute=start+dt,token=token))
                direct_observe(d,token,start+dt)
            delta=1 if CONFIG.actions.index(act["op"])==h else -1
            e=result(p+"out",act,start+33,delta=delta)
            a.apply(e);d.advance(start+33-d.tick);d.consequence(delta+1)
            assert a.core.snapshot()==d.snapshot()
            a.apply(event(p+"finish","finish",action_id=act["action_id"]));d.feedback(delta)
            assert a.core.snapshot()==d.snapshot() and a.core.parameter_digest()==d.parameter_digest()
            rows.append(dict(actor=a.actor,case=i,action=act["op"],h=h,delta=delta,tick=d.tick,adapter=sha(a.core.snapshot()),direct=sha(d.snapshot()),digest=d.parameter_digest()))
    output=dict(rows=rows,journals={a.actor:a.journal() for a,d in pairs},final={a.actor:sha(d.snapshot()) for a,d in pairs})
    for a,d in pairs:
        assert a.admin["effects"]==16
        a.close()
    return output

def recovery(root):
    def tape(a):
        return [event("1","observe",minute=1,token=["token","external",1]),
                event("2","observe",minute=2,token=["token","internal",0]),
                event("3","observe",minute=3,token=["cue","choice"]),
                event("4","decide")]
    ref=Adapter(root/"reference.db","recover",101)
    seq=tape(ref)
    for e in seq:
        answer=ref.apply(e)
    seq.extend([event("5","observe",minute=8,token=["token","internal",1]),
                result("6",answer,33),event("7","finish",action_id=answer["action_id"])])
    for e in seq[4:]:ref.apply(e)
    expected=ref.snapshot(),ref.journal()
    ref.close()
    rows=[]
    for cut in range(len(seq)+1):
        a=Adapter(root/("cut"+str(cut)+".db"),"recover",101)
        for e in seq[:cut]:a.apply(e)
        a.close();a=Adapter(root/("cut"+str(cut)+".db"),"recover",102)
        for e in seq[max(0,cut-1):]:a.apply(e)
        assert (a.snapshot(),a.journal())==expected
        rows.append(dict(kind="restart",cut=cut,snapshot=sha(a.snapshot()),effects=a.admin["effects"]))
        a.close()
    for cut in range(len(seq)):
        path=root/("fault"+str(cut)+".db")
        a=Adapter(path,"recover",101)
        for e in seq[:cut]:a.apply(e)
        before=a.snapshot(),a.journal()
        try:a.apply(seq[cut],fault=True)
        except sqlite3.OperationalError:pass
        else:raise AssertionError("fault did not fire")
        assert (a.snapshot(),a.journal())==before
        a.close();a=Adapter(path,"recover",102)
        assert (a.snapshot(),a.journal())==before
        for e in seq[cut:]:a.apply(e)
        assert (a.snapshot(),a.journal())==expected
        rows.append(dict(kind="rollback",cut=cut,snapshot=sha(a.snapshot()),effects=a.admin["effects"]))
        a.close()
    return dict(rows=rows,expected_snapshot=sha(expected[0]),expected_journal=expected[1])

def main():
    start=time.perf_counter();tracemalloc.start()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        out=dict(O=opportunity(),T=technical(root),P=recovery(root),F=equivalence(root))
    current,peak=tracemalloc.get_traced_memory()
    out.update(environment=dict(python=platform.python_version(),numpy=np.__version__,sqlite=sqlite3.sqlite_version,platform=platform.platform()),wall_seconds=time.perf_counter()-start,peak_traced_bytes=peak)
    Path(sys.argv[1]).write_text(canonical(out)+"\n",encoding="utf-8")
    print(json.dumps(dict(T=len(out["T"]),P=len(out["P"]["rows"]),F=len(out["F"]["rows"]),O=out["O"],wall=out["wall_seconds"],peak=peak)))

if __name__=="__main__":main()
