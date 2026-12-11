"""NC1 fixed development campaign; execute only after technical preflight."""
from collections import deque
from itertools import product
from pathlib import Path
import hashlib,json,random,resource,sys,time
from neurocore.core_v01 import Core,demo_config,dump,digest
from neurocore.history_reference import ema

def event(c):return {"X"+str(c):255}
def pulse(m,c):
    m.observe(event(c),m.tick+1);m.advance()
def act(m,c):
    pulse(m,c);return int(m.decide()[-1])
def params(m):return m.weights,m.inspect()["rows"]
def reject(m,fn):
    s=m.snapshot()
    try:fn()
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):pass
    else:raise AssertionError("expected rejection")
    assert m.snapshot()==s
def edit(s,fn):
    d=json.loads(s);fn(d["payload"]);d["sha256"]=digest(d["payload"]);return dump(d)

def fixture():
    timings={}
    for n in (4,6):
        a,b=Core(demo_config(n),9),Core(demo_config(n),9)
        for i in range(64):
            for m in (a,b):
                act(m,i%n);m.consequence(i%3);m.feedback((-1,0,1)[i%3])
            assert a.snapshot()==b.snapshot()
        other=Core(a.config,10);assert other._rng.getstate()!=a._rng.getstate()
        saved=b.snapshot();act(a,1);a.consequence(2);assert b.snapshot()==saved
        for pending in (True,False):
            if not pending:a.finish_without_feedback()
            peer=Core(a.config,0);peer.restore(a.snapshot());assert peer.snapshot()==a.snapshot()
            if pending:
                a.feedback(1);peer.feedback(1)
            for i in range(64):
                for m in (a,peer):
                    act(m,i%n);m.consequence(i%3);m.feedback((-1,0,1)[i%3])
                assert peer.snapshot()==a.snapshot()
            if pending:act(a,1)
        reject(a,lambda:a.restore("bad"))
        reject(a,lambda:a.restore(edit(a.snapshot(),lambda p:p.update(config_hash="bad"))))
        reject(a,lambda:a.restore(edit(a.snapshot(),lambda p:p["core"].update(e=[2]*len(a.weights)))))
        reject(a,lambda:a.restore(edit(a.snapshot(),lambda p:p.update(extra=1))))
        reject(a,lambda:a.restore(edit(a.snapshot(),lambda p:p.update(rng=[3,[0],None]))))
        reject(a,lambda:a.restore(edit(a.snapshot(),lambda p:p.update(rows=[[[0]*n,"D0",[0,0,0]]]))))
        reject(a,lambda:a.observe({"unknown":1},a.tick+1))
        reject(a,lambda:a.observe({"X0":256},a.tick+1))
        reject(a,lambda:a.observe({"X0":1},a.tick))
        reject(a,lambda:a.decide())
        pulse(a,0);a.decide()
        reject(a,lambda:a.decide());reject(a,lambda:a.set_learning(False))
        s=a.snapshot();a.feedback(None);assert a.snapshot()==s
        w=a.weights;a.feedback(0);assert a.weights==w and a.inspect()["pending"] is None
        act(a,0);a.finish_without_feedback();assert a.weights==w and not any(a._core.e)
        reject(a,lambda:a.feedback(1))
        a.set_learning(False);before=params(a);tick=a.tick;rng=a._rng.getstate()
        activity=a.inspect()["activity"];alive=False
        for _ in range(32):
            pulse(a,0);alive|=any(a.inspect()["activity"]["neurons"][k]["output"] for k in ("R","S"))
        assert a.tick==tick+64 and a.inspect()["activity"]!=activity and alive
        for i in range(8):act(a,i%n)
        assert params(a)==before and a._rng.getstate()==rng and a.inspect()["pending"] is None and not any(a._core.e)
        a.set_learning(True);act(a,0);assert any(a._core.e);a.feedback(1)
        assert a.inspect()["pending"] is None
        before=a.snapshot();a.inspect()["weights"][0]=999;assert a.snapshot()==before
        t=time.perf_counter();a.advance(10000);elapsed=time.perf_counter()-t
        assert elapsed<=30
        timings[str(n)]={"ticks":10000,"seconds":elapsed,"snapshot_bytes":len(a.snapshot().encode()),"neurons":len(a.config.neurons),"synapses":len(a.config.synapses),"predictor_rows":len(a.inspect()["rows"]),"plastic_weights":len(a.weights)}
    return timings

def bitstr(bits):
    return bytes(sum(v<<(7-j) for j,v in enumerate(bits[i:i+8])) for i in range(0,len(bits),8)).hex()
def h(s):return hashlib.sha256(s.encode()).hexdigest()

class Table:
    def __init__(self,seed,mode):
        self.rng=random.Random(seed);self.w=[[128,128] for _ in range(4)];self.v=[deque(maxlen=9) for _ in range(4)];self.mode=mode
    def greedy(self,c):
        if self.mode=="VOTE9":return int(sum(self.v[c])*2>len(self.v[c]))
        return int(self.w[c][1]>self.w[c][0])
    def train(self,c):
        u,v=self.rng.random(),self.rng.random()
        return int(v>=.5) if u<.25 else self.greedy(c)
    def reward(self,c,a,r):
        if self.mode=="VOTE9":self.v[c].append(a if r==1 else 1-a)
        elif self.mode=="TAB":self.w[c][a]=max(0,min(255,self.w[c][a]+16*r))
    def weights(self):return tuple(v for row in self.w for v in row)

def bcase(i,mapping):
    seed=20261211010100+i
    arms={k:Core(demo_config(),seed) if k in ("CORE","NULL") else Table(seed,k) for k in ("CORE","TAB","FIX","VOTE9","NULL")}
    raw={k:{"a":[],"r":[],"probe":[],"checkpoints":[],"curve":[]} for k in arms}
    noise=random.Random(seed+1000000);target=list(mapping);parity=0
    for phase,cues in enumerate(((0,1),(2,3),(0,1))):
        if phase==2:
            for c in cues:target[c]^=1
        for t in range(128):
            c=cues[t%2];u=noise.random()
            for k,m in arms.items():
                a=act(m,c) if isinstance(m,Core) else m.train(c)
                r=1 if u<(.5 if k=="NULL" else (.875 if a==target[c] else .125)) else -1
                if isinstance(m,Core):m.feedback(r)
                else:m.reward(c,a,r)
                raw[k]["a"].append(a);raw[k]["r"].append(int(r==1))
                if t%32==31:
                    a0=raw[k]["a"][-32:]
                    raw[k]["curve"].append(sum(a0[j]==target[cues[j%2]] for j in range(32)))
            assert raw["CORE"]["a"][-1]==raw["TAB"]["a"][-1] and raw["CORE"]["r"][-1]==raw["TAB"]["r"][-1]
            assert arms["CORE"].weights==arms["TAB"].weights();parity+=1
        for k,m in arms.items():
            counts=[];app=(0,1) if phase==0 else (0,1,2,3)
            if isinstance(m,Core):
                m.set_learning(False);before=params(m);tick=m.tick;alive=False
                for t in range(32):
                    pulse(m,t%2);alive|=any(m.inspect()["activity"]["neurons"][v]["output"] for v in ("R","S"))
                assert m.tick==tick+64 and alive and params(m)==before
                for c in app:counts.append(sum(act(m,c)==target[c] for _ in range(8)))
                assert params(m)==before and not any(m._core.e)
                m.set_learning(True);raw[k]["checkpoints"].append(h(m.snapshot()))
            else:
                counts=[8*int(m.greedy(c)==target[c]) for c in app]
                raw[k]["checkpoints"].append(digest({"w":m.w,"v":[list(v) for v in m.v],"rng":m.rng.getstate()}))
            raw[k]["probe"].append(counts)
        assert raw["CORE"]["probe"][-1]==raw["TAB"]["probe"][-1]
    for k,m in arms.items():
        d=raw[k];d["F"]=all(x>=7 for p in d["probe"] for x in p)
        d["a"]=bitstr(d["a"]);d["r"]=bitstr(d["r"])
        d["weights"]=list(m.weights if isinstance(m,Core) else m.weights())
        if k=="VOTE9":d["votes"]=[list(v) for v in m.v]
    assert raw["CORE"]["weights"]==raw["TAB"]["weights"]
    return {"case":i,"seed":seed,"map":mapping,"parity":parity,"arms":raw}

def pcase(i):
    seed=20261211010200+i;m=Core(demo_config(exploration="uniform"),seed)
    offset=(i%3,(i//3)%3);target=lambda c,a:(c+a+offset[c])%3
    counts=[[0,0],[0,0]];rows={};marg={};acts=[];before=m.weights
    for t in range(256):
        c=t%2;a=act(m,c);y=target(c,a);counts[c][a]+=1;acts.append(a)
        rows[c,a]=ema(rows.get((c,a),(128,)*3),y);marg[c]=ema(marg.get(c,(128,)*3),y)
        m.consequence(y);m.feedback(None);m.finish_without_feedback()
    assert m.weights==before
    m.set_learning(False);s=m.snapshot();errs=[];merrs=[];hits=0
    for c,a in product(range(2),repeat=2):
        q=m.predict(event(c),"D"+str(a));w=rows[c,a];assert q==tuple(x/sum(w) for x in w)
        y=target(c,a);hits+=int(max(range(3),key=lambda j:q[j])==y)
        errs.append(sum((x-int(j==y))**2 for j,x in enumerate(q)))
        w=marg[c];merrs.append(sum((x/sum(w)-int(j==y))**2 for j,x in enumerate(w)))
    assert m.snapshot()==s
    opp=min(v for row in counts for v in row)>=32
    return {"case":i,"seed":seed,"offset":offset,"counts":counts,"actions":bitstr(acts),"rows":[[c,a,list(w)] for (c,a),w in sorted(rows.items())],"marginal":[[c,list(w)] for c,w in sorted(marg.items())],"hits":hits,"brier":sum(errs)/4,"marginal_brier":sum(merrs)/4,"status":"PASS" if opp and hits==4 and sum(errs)/4<=.05 else "FAIL" if opp else "NO_OPPORTUNITY","snapshot":h(s)}

def main(out):
    out=Path(out);out.mkdir(exist_ok=False);t=time.perf_counter()
    def save(name,x):(out/name).write_text(json.dumps(x,sort_keys=True,separators=(",",":"))+"\n")
    f=fixture();save("fixture.json",f)
    bs=[];ps=[]
    for i,m in enumerate(product((0,1),repeat=4)):
        d=bcase(i,m);save(f"B{i:02}.json",d);bs.append(d)
    for i in range(8):
        d=pcase(i);save(f"P{i:02}.json",d);ps.append(d)
    counts={k:sum(d["arms"][k]["F"] for d in bs) for k in bs[0]["arms"]}
    ppass=sum(d["status"]=="PASS" for d in ps);opp=sum(d["status"]!="NO_OPPORTUNITY" for d in ps)
    summary={"T":"PASS","B":counts,"P_pass":ppass,"P_opportunity":opp,"parity":sum(d["parity"] for d in bs),"B_decisions":16*5*384,"P_decisions":8*256,"gate":counts["CORE"]>=14 and counts["FIX"]==0 and ppass>=7,"seconds":time.perf_counter()-t,"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    save("summary.json",summary);print(dump(summary))
if __name__=="__main__":main(sys.argv[1])
