"""NTR01.2 approved contract, no model tuning; ntr01.py is pinned dependency."""
import ntr01 as p
import torch, numpy as np, math, time, sys, json, hashlib, inspect, base64
from torch import nn
from torch.nn import functional as F
from pathlib import Path

PARENT='33efc4be25f7936ca9f76534a2756463c100d15c'
assert p.gitblob(Path(p.__file__).read_bytes())==PARENT
KINDS=('SHARED','ISOLATED','FIXED-W','RNN.10')
TRANSFER=['An','Bn','AB','BA']
class Bilinear(nn.Module):
    def __init__(self,kind):
        super().__init__()
        self.W=nn.Bilinear(6,6,6,bias=False)
        self.E=nn.Parameter(torch.eye(6),requires_grad=kind!='ISOLATED')
        self.D=nn.Parameter(5*torch.eye(6),requires_grad=kind!='ISOLATED')
        self.W.weight.requires_grad_(kind!='FIXED-W')
    def forward(self,x,second=None):
        h=self.E@x[0,:6]
        for i,z in enumerate(x[1:]):
            h=torch.tanh(F.bilinear(h,z[6:],second if i==1 and second is not None else self.W.weight))
        return self.D@h

def create(kind,seed):
    if kind=='RNN.10':return p.create('RNN',seed)
    torch.manual_seed(seed);return Bilinear(kind)

def train_step(m,t,y,deadline):
    assert time.perf_counter()<deadline,'budget'
    loss=F.cross_entropy(m(p.inp(t)),torch.tensor(y));loss.backward();norm={}
    with torch.no_grad():
        for name,w in m.named_parameters():
            if w.grad is not None:
                norm[name]=float(w.grad.square().sum());w.add_(w.grad,alpha=-.10);w.grad=None
    return float(loss.detach()),norm

def predicts(m,t,second=None):
    with torch.no_grad():
        x=p.inp(t);return torch.softmax(m(x) if second is None else m(x,second),0).tolist()

def checks_world(maps,groups,tapes):
    assert maps.shape==(6,6) and all(sorted(row.tolist())==list(range(6)) for row in maps)
    assert {k:len(v) for k,v in groups.items()}==dict(As=18,Av=36,An=18,Bs=18,Bv=36,Bn=18,AB=54,BA=54)
    reserved=set(sum([groups[k] for k in TRANSFER],[]))
    for tape,keys in zip(tapes,[['As','Av'],['Bs','Bv']]):
        vis=set(sum([groups[k] for k in keys],[]));assert len(tape)==1728 and set(tape)==vis and not vis&reserved
        assert all(set(tape[i:i+54])==vis for i in range(0,len(tape),54))
    assert not {t[1] for t in groups['As']}&{t[1] for t in groups['Bs']}

def preflight():
    # Same checks and RNG code as .1, exactly one range substitution.
    src=inspect.getsource(p.preflight);assert src.count('58000,60048')==1
    ns=dict(vars(p));exec(src.replace('58000,60048','63000,65048'),ns)
    out=ns['preflight']();out['range']=[63000,65047];return out

def fixture():
    t0=time.perf_counter();n=0;err=[]
    def ck(v,msg):
        nonlocal n;n+=1;assert v,msg
    m=create('SHARED',42);isol=create('ISOLATED',42);fixed=create('FIXED-W',42)
    ck(p.snapshot(m)==p.snapshot(isol)==p.snapshot(fixed),'initial equality')
    ck(sum(x.numel() for x in m.parameters())==288,'params')
    ck(sum(x.numel() for x in isol.parameters() if x.requires_grad)==216,'isol params')
    ck(sum(x.numel() for x in fixed.parameters() if x.requires_grad)==72,'fixed params')
    # Synthetic independent map fixture, no development/eval seed.
    maps,groups,tapes,seeds,target=p.world(42);checks_world(maps,groups,tapes);n+=1
    table=p.Table('FACT')
    for t in groups['As']+groups['Bs']:table.update(t,target(t))
    for k,qs in groups.items():
        for t in qs:ck(table.predict(t)[target(t)]==1,'FACT')
    for t in [(0,6),(1,7,8),(2,11,6)]:
        x=p.inp(t);h=m.E@x[0,:6]
        for u in t[1:]:h=torch.tanh(m.W.weight[:,:,u-6]@h)
        ck(torch.allclose(m(x),m.D@h,atol=1e-6,rtol=0),'tensor/matrix')
    a=p.snapshot(isol);b=p.snapshot(fixed);old=m.W.weight.detach().clone()
    for model in (m,isol,fixed):train_step(model,(0,6,7),3,t0+20)
    ck(torch.equal(old[:,:,2:],m.W.weight[:,:,2:]),'absent W invariant')
    ck(all(p.snapshot(isol)[k]==a[k] for k in ('E','D')),'isol fixed')
    ck(p.snapshot(fixed)['W.weight']==b['W.weight'],'fixed W')
    ck(p.snapshot(p.restore(create('SHARED',43),p.snapshot(m)))==p.snapshot(m),'purge')
    ck(all(x.grad is None for x in m.parameters()),'grad cleared')
    d=create('SHARED',42).double();x=p.inp((0,6,7)).double();y=torch.tensor(3);F.cross_entropy(d(x),y).backward()
    for w in d.parameters():
        q=w.reshape(-1);g=w.grad.reshape(-1);old=q[0].item();eps=1e-5
        with torch.no_grad():
            q[0]=old+eps;v=F.cross_entropy(d(x),y).item();q[0]=old-eps;z=F.cross_entropy(d(x),y).item();q[0]=old
        err.append(abs((v-z)/(2*eps)-float(g[0])))
    ck(max(err)<1e-7,'gradient')
    # Perfectly representable map; no trained model from fixture is retained.
    oracle=create('SHARED',42)
    with torch.no_grad():
        oracle.W.weight.zero_()
        for u in range(6):
            for x in range(6):oracle.W.weight[int(maps[u,x]),x,u]=2
    for k,qs in groups.items():
        for t in qs:ck(int(oracle(p.inp(t)).argmax())==target(t),'representability')
    clone=p.restore(create('SHARED',43),p.snapshot(oracle))
    with torch.no_grad():clone.W.weight[:,:,0].zero_()
    for t in sum([groups[k] for k in TRANSFER],[]):
        if 6 not in t[1:]:ck(max(abs(a-b) for a,b in zip(predicts(oracle,t),predicts(clone,t)))<=1e-6,'lesion absent')
    ck(any(6 in t[1:] for t in groups['An']+groups['Bn']+groups['AB']+groups['BA']),'lesion opportunity')
    timings={}
    for kind in KINDS:
        model=create(kind,42);tt=time.perf_counter()
        for i in range(100):train_step(model,(i%6,6+i%6,6+(i+1)%6),(i+1)%6,t0+20)
        timings[kind]=time.perf_counter()-tt
    # 2x measured train-only projection for evaluation/serialization margin.
    est=2*3456*sum(timings.values())/100
    return {'pass':est<=25 and 24*est+20<=360 and time.perf_counter()-t0<=20,'checks':n,'gradient_error':max(err),'timings100':timings,'projected_world_seconds':est,'projected_campaign_seconds':24*est+20,'seconds':time.perf_counter()-t0}

def tensor(s,k):
    v=s[k];return torch.from_numpy(np.frombuffer(base64.b64decode(v['bytes']),dtype='<f4').copy().reshape(v['shape']))
def norms(a,b):
    return {k:{'max':float((tensor(a,k)-tensor(b,k)).abs().max()),'l2':float(torch.linalg.vector_norm(tensor(a,k)-tensor(b,k)))} for k in a}
def neural(kind,seed,groups,tapes,target,maps,deadline):
    t0=time.perf_counter();m=create(kind,seed);snaps=[p.snapshot(m)];phases=[];train=[]
    for idx,tape in enumerate(tapes):
        tt=time.perf_counter();loss=0.;ng={}
        for t in tape:
            l,g=train_step(m,t,target(t),deadline);loss+=l
            for k,v in g.items():ng[k]=ng.get(k,0)+v
        assert all(w.grad is None for w in m.parameters());s=p.snapshot(m);snaps.append(s)
        train.append({'n':len(tape),'loss':loss,'grad_squared_sums':ng,'seconds':time.perf_counter()-tt,'change':norms(snaps[-2],s)})
        keys=p.AKEY if idx==0 else p.ALL
        sham=p.evaluate(lambda t:predicts(m,t),groups,keys,target,maps)
        fresh=p.restore(create(kind,seed),s);purged=p.evaluate(lambda t:predicts(fresh,t),groups,keys,target,maps)
        assert sham==purged and p.snapshot(fresh)==s
        phases.append({'sham':sham,'purged':purged})
        assert time.perf_counter()<deadline,'budget'
    lesions={};inv=[];a_unchanged=None
    if kind!='RNN.10':
        aidx=sorted({t[1]-6 for t in groups['As']});a_unchanged=bool(torch.equal(tensor(snaps[1],'W.weight')[:,:,aidx],tensor(snaps[2],'W.weight')[:,:,aidx]));assert a_unchanged
        if kind=='ISOLATED':assert all(snaps[0][k]==snaps[2][k] for k in ('E','D'))
        if kind=='FIXED-W':assert snaps[0]['W.weight']==snaps[2]['W.weight']
    if kind=='SHARED':
        for label,keys,source in [('allW',['W.weight'],0),('ED_initial',['E','D'],0),('ED_postA',['E','D'],1)]:
            s={k:snaps[source][k] if k in keys else v for k,v in snaps[2].items()};f=p.restore(create(kind,seed),s)
            lesions[label]=p.evaluate(lambda t:predicts(f,t),groups,p.ALL,target,maps)
        for u in range(6):
            f=p.restore(create(kind,seed),snaps[2]);
            with torch.no_grad():f.W.weight[:,:,u].copy_(tensor(snaps[0],'W.weight')[:,:,u])
            lesions['u'+str(u)]=p.evaluate(lambda t:predicts(f,t),groups,TRANSFER,target,maps)
            absent=[t for k in TRANSFER for t in groups[k] if u+6 not in t[1:]]
            mx=max(abs(a-b) for t in absent for a,b in zip(predicts(m,t),predicts(f,t)));assert mx<=1e-6
            inv.append({'u':u,'n':len(absent),'max':mx})
        initW=tensor(snaps[0],'W.weight');lesions['position2']=p.evaluate(lambda t:predicts(m,t,initW),groups,TRANSFER,target,maps)
    params=sum(w.numel() for w in m.parameters());trained=sum(w.numel() for w in m.parameters() if w.requires_grad)
    # Explicit conservative logical tensor accounting, not physical allocator/RSS.
    working=4*(36+12+3*16+3*16+6+6);persistent=4*params+128;grad=4*trained;fixed=576;temporary=4*(2*params+2*trained+36+3*16)
    assert persistent+grad+fixed+working+temporary<=16384
    return {'kind':kind,'params':params,'trainable':trained,'state_bytes':{'persistent':persistent,'gradient':grad,'fixed_eye':fixed,'working_allowance':working,'temporary_allowance':temporary},'snapshots':snaps,'phases':phases,'training':train,'lesions':lesions,'invariance':inv,'W_A_unchanged':a_unchanged,'seconds':time.perf_counter()-t0}

def run(seed,remaining,freeze=None):
    assert 61000<=seed<=61007 or (62000<=seed<=62015 and freeze and freeze.get('development_gate') is True and freeze.get('source_blob')==p.gitblob(Path(__file__).read_bytes())),'seed/freeze guard'
    assert remaining>0 and remaining<=360
    t0=time.perf_counter();deadline=t0+min(25,remaining);arms=[];error=None;maps,groups,tapes,seeds,target=p.world(seed);checks_world(maps,groups,tapes)
    try:
        for k in ['FACT','LITERAL']:arms.append(p.tables(k,groups,tapes,target,maps))
        for k in KINDS:
            arms.append(neural(k,seeds[0],groups,tapes,target,maps,deadline));assert time.perf_counter()<deadline,'budget'
    except Exception as e:error=repr(e)
    return {'status':'COMPLETE' if error is None else 'INSTRUMENTAL_STOP','error':error,'seed':seed,'maps':maps.tolist(),'groups':groups,'tapes':tapes,'model_seeds':seeds,'arms':arms,'seconds':time.perf_counter()-t0,'source_blob':p.gitblob(Path(__file__).read_bytes()),'parent_blob':PARENT,'runtime':{'python':sys.version,'torch':torch.__version__,'numpy':np.__version__}}

if __name__=='__main__':
    if sys.argv[1]=='preflight':
        a=preflight();p.save('NTR012_preflight',a);print('preflight',a['pass'],len(a['checks']),a['max_abs_z'],a['seconds'],flush=True)
    elif sys.argv[1]=='fixture':
        try:a=fixture()
        except Exception as e:a={'pass':False,'error':repr(e)}
        p.save('NTR012_fixture',a);print('fixture',a,flush=True)
    else:
        seed=int(sys.argv[1]);remaining=float(sys.argv[2]);f=json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv)>3 else None
        a=run(seed,remaining,f);p.save('NTR012_world_'+str(seed),a);print('world',seed,a['status'],a['error'],a['seconds'],flush=True)
