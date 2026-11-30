import sys, json, gzip, base64, hashlib, math, time, copy, platform
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

torch.set_num_threads(1)
torch.use_deterministic_algorithms(True)
OUT=Path(__file__).parent
MASK=(1<<64)-1
U=1<<32

def pcg(seed,seq):
    state=0; inc=2*seq+1
    def step():
        nonlocal state
        old=state; state=(old*6364136223846793005+inc)&MASK
        x=(((old^(old>>18))>>27)&0xffffffff); rot=old>>59
        return ((x>>rot)|(x<<((-rot)&31)))&0xffffffff
    step(); state=(state+seed)&MASK; step(); return step

def streams(s):return [pcg(0x853c49e6748fea9b+s,8*s+d) for d in range(8)]
def uniform(r,n):
    lim=U//n*n; x=r()
    while x>=lim:x=r()
    return x%n

def shuffle(a,r):
    a=list(a)
    for i in range(len(a)-1,0,-1):
        j=uniform(r,i+1);a[i],a[j]=a[j],a[i]
    return a

def world(seed):
    s=streams(seed); p=shuffle(range(6),s[0]); q=shuffle(range(6),s[1]); maps=np.zeros((6,6),dtype=np.uint8)
    for i in range(6):
        m=shuffle(range(6),s[2])
        for x in range(6):maps[q[i],p[x]]=p[m[x]]
    def target(t):
        y=t[0]
        for u in t[1:]:y=int(maps[u-6,y])
        return y
    def query(x,*ops):return (p[x],*(q[i]+6 for i in ops))
    groups={};tapes=[]
    for name,start,stream in [('A',0,s[3]),('B',3,s[4])]:
        groups[name+'s']=[query(x,u) for x in range(6) for u in range(start,start+3)]
        groups[name+'v']=[query(x,u,v) for x in range(6) for u in range(start,start+3) for v in [u,start+(u-start-1)%3]]
        groups[name+'n']=[query(x,u,start+(u-start+1)%3) for x in range(6) for u in range(start,start+3)]
        visible=groups[name+'s']+groups[name+'v'];tapes.append([t for _ in range(32) for t in shuffle(visible,stream)])
    for a,b in [('A','B'),('B','A')]:
        i=0 if a=='A' else 3;j=0 if b=='A' else 3
        groups[a+b]=[query(x,u,v) for x in range(6) for u in range(i,i+3) for v in range(j,j+3)]
    for k,g in groups.items():assert len(set(g))==len(g)
    assert not set(tapes[0]+tapes[1])&set(groups['An']+groups['Bn']+groups['AB']+groups['BA'])
    assert all(len(t)==1728 for t in tapes)
    return maps,groups,tapes,[s[6](),s[7]()],target

class RNN(nn.Module):
    def __init__(self):
        super().__init__();self.cell=nn.RNNCell(12,16,nonlinearity='tanh');self.readout=nn.Linear(16,6)
    def forward(self,x):
        h=x.new_zeros(16)
        for z in x:h=self.cell(z,h)
        return self.readout(h)

class MLP(nn.Module):
    def __init__(self):
        super().__init__();self.net=nn.Sequential(nn.Linear(36,13),nn.Tanh(),nn.Linear(13,6))
    def forward(self,x):return self.net(F.pad(x.flatten(),(0,36-x.numel())))

EYE=torch.eye(12,dtype=torch.float32)
def inp(t):return EYE[list(t)]
def create(kind,seed):
    torch.manual_seed(seed);m=MLP() if kind=='MLP' else RNN()
    if kind=='FIXED':
        for p in m.cell.parameters():p.requires_grad_(False)
    return m

def snapshot(m):return {k:{'shape':list(v.shape),'bytes':base64.b64encode(v.detach().numpy().astype('<f4',copy=False).tobytes()).decode()} for k,v in m.state_dict().items()}
def restore(m,s):
    m.load_state_dict({k:torch.from_numpy(np.frombuffer(base64.b64decode(v['bytes']),dtype='<f4').copy().reshape(v['shape'])) for k,v in s.items()});return m

def step(m,t,y,lr):
    p=m(inp(t));loss=F.cross_entropy(p,torch.tensor(y));loss.backward()
    with torch.no_grad():
        for w in m.parameters():
            if w.grad is not None:w.add_(w.grad,alpha=-lr)
            w.grad=None
    return float(loss.detach())

def predict(m,t):
    with torch.no_grad():return torch.softmax(m(inp(t)),dim=0).tolist()

class Table:
    def __init__(self,kind):self.kind=kind;self.state=np.full((6,6),255,dtype=np.uint8) if kind=='FACT' else np.zeros((252,6),dtype=np.uint16)
    def key(self,t):return t[0]*6+t[1]-6 if len(t)==2 else 36+(t[0]*6+t[1]-6)*6+t[2]-6
    def predict(self,t):
        if self.kind=='FACT':
            x=t[0]
            for u in t[1:]:
                x=int(self.state[u-6,x])
                if x==255:return [1/6]*6
            return [float(i==x) for i in range(6)]
        c=self.state[self.key(t)].astype(float);return ((c+.5)/(c.sum()+3)).tolist()
    def update(self,t,y):
        if self.kind=='FACT':
            if len(t)==2:self.state[t[1]-6,t[0]]=y
        else:self.state[self.key(t),y]+=1
    def snap(self):return {'shape':list(self.state.shape),'dtype':str(self.state.dtype),'bytes':base64.b64encode(self.state.tobytes()).decode()}

def evaluate(fn,groups,keys,target,maps):
    result={}
    for k in keys:
        a=[];non=[]
        for t in groups[k]:
            p=fn(t);y=target(t);assert len(p)==6 and all(math.isfinite(x) and x>=0 for x in p) and abs(sum(p)-1)<1e-5
            pred=max(range(6),key=lambda x:p[x]);nc=len(t)==3 and int(maps[t[2]-6,maps[t[1]-6,t[0]]])!=int(maps[t[1]-6,maps[t[2]-6,t[0]]]);v=[int(pred==y),p[y],pred,int(nc)];a.append(v)
            if nc:non.append(v[0])
        result[k]={'n':len(a),'correct':sum(v[0] for v in a),'loss':sum(-math.log(max(1e-12,v[1])) for v in a),'noncommuting_n':len(non),'noncommuting_correct':sum(non),'records':a}
    return result

AKEY=['As','Av','An'];ALL=AKEY+['Bs','Bv','Bn','AB','BA']
def neural(kind,lr,seed,groups,tapes,target,maps):
    t0=time.perf_counter();m=create(kind,seed);initial=snapshot(m);params=sum(p.numel() for p in m.parameters());trained=sum(p.numel() for p in m.parameters() if p.requires_grad)
    assert params==(565 if kind=='MLP' else 582);assert 4*params+128<16384
    phases=[];snaps=[initial];train=[]
    for idx,tape in enumerate(tapes):
        tt=time.perf_counter();loss=0.
        for t in tape:loss+=step(m,t,target(t),lr)
        train.append({'n':len(tape),'loss':loss,'seconds':time.perf_counter()-tt})
        assert all(p.grad is None for p in m.parameters());s=snapshot(m);snaps.append(s);keys=AKEY if idx==0 else ALL
        if kind=='FIXED':assert all(s[k]==initial[k] for k in s if k.startswith('cell.'))
        sham=evaluate(lambda t:predict(m,t),groups,keys,target,maps)
        fresh=restore(create(kind,seed),s);purged=evaluate(lambda t:predict(fresh,t),groups,keys,target,maps);assert sham==purged and snapshot(fresh)==s
        phases.append({'sham':sham,'purged':purged})
    lesions={}
    if kind!='MLP':
        for name,prefix in [('cell','cell.'),('readout','readout.')]:
            lesion={k:initial[k] if k.startswith(prefix) else v for k,v in snaps[-1].items()};f=restore(create(kind,seed),lesion)
            lesions[name]=evaluate(lambda t:predict(f,t),groups,ALL,target,maps)
    return {'kind':kind,'lr':lr,'params':params,'trainable':trained,'logical_bytes':params*4+128,'gradient_bytes_max':trained*4,'snapshots':snaps,'phases':phases,'lesions':lesions,'training':train,'seconds':time.perf_counter()-t0}

def tables(kind,groups,tapes,target,maps):
    start=time.perf_counter();m=Table(kind);phases=[];snaps=[m.snap()]
    for idx,tape in enumerate(tapes):
        for t in tape:m.update(t,target(t))
        s=m.snap();snaps.append(s);q=Table(kind);q.state=np.frombuffer(base64.b64decode(s['bytes']),dtype=s['dtype']).copy().reshape(s['shape']);keys=AKEY if idx==0 else ALL
        a=evaluate(m.predict,groups,keys,target,maps);b=evaluate(q.predict,groups,keys,target,maps);assert a==b
        if kind=='FACT':assert all(v['correct']==v['n'] for v in a.values())
        phases.append({'sham':a,'purged':b})
    return {'kind':kind,'lr':None,'logical_bytes':m.state.nbytes+128,'snapshots':snaps,'phases':phases,'seconds':time.perf_counter()-start}

def gitblob(data):return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\x00'+data).hexdigest()
def save(name,obj):
    raw=json.dumps(obj,separators=(',',':'),allow_nan=False).encode();compressed=gzip.compress(raw,mtime=0);b64=base64.b64encode(compressed).decode();data=('\n'.join(b64[i:i+256] for i in range(0,len(b64),256))+'\n').encode();path=OUT/(name+'.txt');path.write_bytes(data)
    print(json.dumps({'path':str(path),'git_blob':gitblob(data),'json_sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(data),'lines':len(data.splitlines())}),flush=True)

def preflight():
    t0=time.perf_counter();r=pcg(42,54);expected=['a15c02b7','7b47f409','ba1d3330','83d2f293','bfa4784b','cbed606e'];actual=[f'{r():08x}' for _ in expected];counts=np.zeros((8,6,6),int);bits=np.zeros(8,int);pairs=np.zeros((8,8),int);lag=np.zeros(8,int)
    for seed in range(58000,60048):
        s=streams(seed)
        for i in range(8):
            for j,v in enumerate(shuffle(range(6),s[0] if i==0 else s[1] if i==1 else s[2])):counts[i,j,v]+=1
        prev=None
        for _ in range(16):
            b=np.array([int(r()<U//2) for r in s]);bits+=b;pairs+=np.outer(b,b)
            if prev is not None:lag+=prev*b
            prev=b
    checks=[]
    def check(k,n,c,p):
        z=(int(c)-n*p)/math.sqrt(n*p*(1-p));checks.append([k,n,int(c),p,z,abs(z)<=5])
    for i in range(8):
        for j in range(6):
            for k in range(6):check(f'perm{i}_{j}_{k}',2048,counts[i,j,k],1/6)
        check(f'half{i}',2048*16,bits[i],.5);check(f'lag{i}',2048*15,lag[i],.25)
        for j in range(i+1,8):check(f'pair{i}_{j}',2048*16,pairs[i,j],.25)
    return {'pass':actual==expected and all(c[-1] for c in checks),'expected':expected,'actual':actual,'checks':checks,'max_abs_z':max(abs(c[-2]) for c in checks),'seconds':time.perf_counter()-t0}

def fixtures():
    t0=time.perf_counter();n=0
    def ck(v,msg):
        nonlocal n;n+=1;assert v,msg
    m=create('RNN',42);f=create('FIXED',42);ck(snapshot(m)==snapshot(f),'init equality');before=snapshot(f);step(f,(0,6,7),3,.05);ck(all(v==snapshot(f)[k] for k,v in before.items() if k.startswith('cell.')),'fixed');ck(all(p.grad is None for p in f.parameters()),'clear grad')
    ck(snapshot(restore(create('RNN',43),snapshot(m)))==snapshot(m),'purge')
    md=create('RNN',42).double();x=inp((0,6,7)).double();target=torch.tensor(3);loss=F.cross_entropy(md(x),target);loss.backward();errors=[]
    for p in md.parameters():
        q=p.reshape(-1);g=p.grad.reshape(-1);i=0;old=q[i].item();eps=1e-5
        with torch.no_grad():
            q[i]=old+eps;a=F.cross_entropy(md(x),target).item();q[i]=old-eps;b=F.cross_entropy(md(x),target).item();q[i]=old
        errors.append(abs((a-b)/(2*eps)-g[i].item()))
    ck(max(errors)<1e-7,'gradient')
    # Deterministic non-cohort table fixture with explicit maps.
    a=Table('FACT');maps=np.array([[(x+u+1)%6 for x in range(6)] for u in range(6)]);g={}
    for u in range(6):
        for x in range(6):a.update((x,u+6),int(maps[u,x]))
    for x in range(6):
        for u in range(6):
            for v in range(6):ck(a.predict((x,u+6,v+6))[maps[v,maps[u,x]]]==1,'composition')
    # 100 synthetic updates per architecture, worst observed cost projected conservatively.
    timings={}
    for kind in ['RNN','FIXED','MLP']:
        model=create(kind,42);tt=time.perf_counter()
        for i in range(100):step(model,(i%6,6+(i%6),6+((i+1)%6)),(i+1)%6,.05)
        timings[kind]=time.perf_counter()-tt
    world_est=2*3456*sum(timings.values())/100;campaign_est=8*world_est+16*world_est/2
    return {'pass':world_est<25 and campaign_est+20<240,'checks':n,'max_gradient_error':max(errors),'benchmark_seconds_100':timings,'projected_world_seconds':world_est,'projected_total_seconds':campaign_est,'seconds':time.perf_counter()-t0}

def run(seed,rate=None):
    assert 39000<=seed<=39007 or (40000<=seed<=40015 and rate in [.05,.10]),'seed guard'
    t0=time.perf_counter();maps,groups,tapes,seeds,target=world(seed);arms=[];error=None
    try:
        for kind in ['FACT','LITERAL']:
            arms.append(tables(kind,groups,tapes,target,maps))
        for lr in ([.05,.10] if rate is None else [rate]):
            for kind in ['RNN','FIXED','MLP']:
                arms.append(neural(kind,lr,seeds[1 if kind=='MLP' else 0],groups,tapes,target,maps))
                assert time.perf_counter()-t0<=25,'unit budget'
    except Exception as e:error=repr(e)
    return {'status':'COMPLETE' if error is None else 'INSTRUMENTAL_STOP','error':error,'seed':seed,'maps':maps.tolist(),'groups':groups,'tapes':tapes,'model_seeds':seeds,'arms':arms,'seconds':time.perf_counter()-t0,'runtime':{'python':sys.version,'torch':torch.__version__,'numpy':np.__version__,'platform':platform.machine()}}

if __name__=='__main__':
    if sys.argv[1]=='preflight':
        p=preflight();save('NTR01_preflight',p);print('preflight',p['pass'],len(p['checks']),p['max_abs_z'],p['seconds'],flush=True)
        if p['pass']:
            try:f=fixtures()
            except Exception as e:f={'pass':False,'error':repr(e)}
            save('NTR01_fixture',f);print('fixture',f,flush=True)
    else:
        seed=int(sys.argv[1]);r=run(seed,float(sys.argv[2]) if len(sys.argv)>2 else None);save('NTR01_world_'+str(seed),r);print('world',seed,r['status'],r['error'],r['seconds'],flush=True)
