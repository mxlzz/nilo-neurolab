# P-D.1 approved contract blob 3464c9327dcc5d7d2565b1161863bd120044a87a
# No confirmation seeds accepted by CLI. No tuning.
import os,sys,time,hashlib,json,struct,math,resource,itertools,collections,io,zipfile,base64
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torch.autograd.graph import saved_tensors_hooks
DEV=range(81000,81016); PRE=range(83000,85048); CPS=(0,4,8,16,32,64); CAP=32768
ARMS=('FROZEN','RESET-FROZEN','PERM-FROZEN','JOINT','RESET-JOINT','BAYES-JOINT','BAYES-BONLY','SUFFIX','LAST','LITERAL')
TH=np.array(list(itertools.product((0,1),(.02,.06),(.02,.06),(0,1),(0,1))),dtype=np.float64)
EPS=.001

def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def rng(seed,d):return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,d])))
def rss():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

def setup():
 assert torch.__version__=='2.10.0+cpu' and np.__version__=='2.3.5'
 torch.set_num_threads(1);torch.set_num_interop_threads(1);torch.use_deterministic_algorithms(True)
 assert os.environ.get('PYTHONHASHSEED')=='0' and os.environ.get('OPENBLAS_NUM_THREADS')=='1'

def params(seed):
 r=rng(seed,0);return (int(r.integers(2)),(.02,.06)[int(r.integers(2))],(.02,.06)[int(r.integers(2))],int(r.integers(2)),int(r.integers(2)))
def tape(g,th,N,L,kind,consequence):
 f,p0,p1,e0,e1=th;s=np.empty((N,L+1),np.uint8)
 s[:,0]=g.integers(2,size=N,dtype=np.uint8)
 if kind=='blocks': a=(g.integers(2,size=(N,1),dtype=np.uint8)^((np.arange(L)//8)%2).astype(np.uint8))
 else:a=g.integers(2,size=(N,L),dtype=np.uint8)
 nr=g.random((N,L))<np.where(a==0,p0,p1)
 for t in range(L):s[:,t+1]=s[:,t]^(a[:,t]==f)^nr[:,t]
 nx=g.random((N,L+1))<.25;x=s^nx
 ny=(g.random((N,L))<.05) if consequence else None
 y=s[:,:-1]^np.where(a==0,e0,e1).astype(np.uint8)^ny if consequence else None
 return {'x':x,'a':a,'y':y,'s':s,'nr':nr,'nx':nx,'ny':ny}
def make(seed):
 th=params(seed);A=tape(rng(seed,1),th,4096,24,'iid',False);B=tape(rng(seed,2),th,64,24,'iid',True)
 T=[tape(rng(seed,3),th,32,48,'iid',True),tape(rng(seed,4),th,32,48,'blocks',True)]
 return th,A,B,T,rng(seed,5),int(rng(seed,6).integers(0,2**31))
def inp(d):
 x=d['x'][:,:-1];a=d['a'];v=np.zeros((*a.shape,3),np.float32);v[:,:,0]=2*x.astype(np.float32)-1
 v[:,1:,1]=(a[:,:-1]==0);v[:,1:,2]=(a[:,:-1]==1)
 return torch.from_numpy(v),torch.from_numpy(a.astype(np.int64)),torch.from_numpy(d['x'][:,1:].astype(np.float32)),None if d['y'] is None else torch.from_numpy(d['y'].astype(np.float32))
def slice_d(d,idx):return {k:(None if v is None else v[idx]) for k,v in d.items()}
class Net(nn.Module):
 def __init__(self):
  super().__init__();self.gru=nn.GRU(3,16,batch_first=True);self.o=nn.Linear(16,2);self.y=nn.Linear(16,2);nn.init.zeros_(self.y.weight);nn.init.zeros_(self.y.bias)
 def forward(self,v,a,reset=False):
  if reset: h,_=self.gru(v.reshape(-1,1,3));h=h.reshape(*v.shape[:2],16)
  else:h,_=self.gru(v)
  return self.o(h).gather(-1,a[...,None]).squeeze(-1),self.y(h).gather(-1,a[...,None]).squeeze(-1)
def copy_state(m):return {k:v.detach().clone() for k,v in m.state_dict().items()}
def clone(s):
 # Initialization is overwritten; do not advance persistent RNG when copying.
 with torch.random.fork_rng(devices=[]):m=Net()
 m.load_state_dict(s);return m

def restore_weights(raw,template):
 # Inverse of the weight portion of the canonical byte stream; no optimizer needed for test sham.
 pos=4;out={}
 assert raw[:4]==b'PD1M'
 for k,v in template.items():
  n,l=struct.unpack_from('<HI',raw,pos);pos+=6;name=raw[pos:pos+n].decode();pos+=n;assert name==k
  out[k]=torch.from_numpy(np.frombuffer(raw[pos:pos+l],dtype=v.numpy().dtype).copy().reshape(v.shape));pos+=l
 return out

def raw_state(m,opt=None):
 # canonical fixed order names, lengths and raw arrays, including optimizer steps/moments, RNG/context.
 out=bytearray(b'PD1M');
 def put(k,t):
  b=t.detach().cpu().contiguous().numpy().tobytes();kb=k.encode();out.extend(struct.pack('<HI',len(kb),len(b)));out.extend(kb);out.extend(b)
 for k,v in m.state_dict().items():put(k,v)
 if opt is not None:
  for i,p in enumerate(m.parameters()):
   for k,v in sorted(opt.state.get(p,{}).items()):put(f'{i}:{k}',v)
 put('rng',torch.get_rng_state());out.extend(bytes(64+64)) # zero recurrent initial state and fixed config header
 assert len(out)<=CAP
 return bytes(out)
def subset_hash(m,prefix):return sha(b''.join(v.detach().numpy().tobytes() for k,v in m.state_dict().items() if k.startswith(prefix)))
def makeopt(m,lr):return torch.optim.Adam([p for p in m.parameters() if p.requires_grad],lr=lr,betas=(.9,.999),eps=1e-8,weight_decay=0,amsgrad=False,foreach=False)
class Mem:
 def __init__(self):self.saved=0;self.maxsaved=0;self.max_input=0
 def pack(self,t):self.saved+=t.untyped_storage().nbytes();return t
 def unpack(self,t):return t
 def check(self,ts):self.maxsaved=max(self.maxsaved,self.saved);self.saved=0;self.max_input=max(self.max_input,sum(t.untyped_storage().nbytes() for t in ts if t is not None));assert rss()<1048576

def update(m,opt,ts,mode,mem,ytarget=None):
 v,a,o,y=ts;opt.zero_grad(set_to_none=True)
 with saved_tensors_hooks(mem.pack,mem.unpack):
  lo,ly=m(v,a);loss=F.binary_cross_entropy_with_logits(lo,o if ytarget is None else ytarget) if mode=='A' else F.binary_cross_entropy_with_logits(ly,y)
  if mode=='JOINT':loss=loss+F.binary_cross_entropy_with_logits(lo,o)
  loss.backward()
 mem.check(ts);nn.utils.clip_grad_norm_([p for p in m.parameters() if p.requires_grad],1.);opt.step()
 return float(loss.detach())
@torch.no_grad()
def predict(m,ts,reset=False):
 lo,ly=m(ts[0],ts[1],reset);return np.stack([torch.sigmoid(lo).numpy(),torch.sigmoid(ly).numpy()],axis=-1)

def trainA(m,ats,perm,mem):
 m.y.requires_grad_(False);opt=makeopt(m,.003);loss=[]
 for i in range(0,len(ats[0]),16):
  ts=tuple(None if v is None else v[i:i+16] for v in ats);p=None
  if perm is not None:
   a=ts[1].numpy().reshape(-1);q=ts[2].numpy().reshape(-1).copy()
   for z in (0,1):
    ids=np.flatnonzero(a==z);q[ids]=q[perm.permutation(ids)]
   p=torch.from_numpy(q.reshape(ts[2].shape))
  loss.append(update(m,opt,ts,'A',mem,p))
 return opt,loss

# Bayesian parameter posterior shared over episodes, exact finite normalized filtering.
def trans(th,a):
 return np.where(a[:,None]==th[None,:,0],1.-np.where(a[:,None]==0,th[None,:,1],th[None,:,2]),np.where(a[:,None]==0,th[None,:,1],th[None,:,2]))
def emission(b,x):return np.where(x[:,None]==1,.25+.5*b,.75-.5*b)
def observe(b,x):
 z=emission(b,x);return np.where(x[:,None]==1,.75*b,.25*b)/z,z

def loglik(th,d,with_y):
 x,a,y=d['x'],d['a'],d['y'];N,L=a.shape;b=np.full((N,len(th)),.5);b,z=observe(b,x[:,0]);ll=np.log(z)
 for t in range(L):
  if with_y:
   eta=np.where(a[:,t,None]==0,th[None,:,3],th[None,:,4]);yv=y[:,t,None]^eta.astype(np.uint8)
   prob=np.where(yv==1,.05+.9*b,.95-.9*b);b=np.where(yv==1,.95*b,.05*b)/prob;ll+=np.log(prob)
  flip=trans(th,a[:,t]);b=flip+(1-2*flip)*b;b,z=observe(b,x[:,t+1]);ll+=np.log(z)
 return ll

def norm(logp):
 q=logp-np.max(logp,axis=-1,keepdims=True);return q-np.log(np.exp(q).sum(axis=-1,keepdims=True))

def bayes_predict(th,lp,d,last=False):
 x,a=d['x'],d['a'];N,L=a.shape;b=np.full((N,len(th)),.5);w=np.broadcast_to(lp,(N,len(th))).copy();out=np.empty((N,L,2),np.float64)
 for t in range(L):
  if last:b.fill(.5);w[:]=lp
  b,z=observe(b,x[:,t]);w=norm(w+np.log(z));p=np.exp(w)
  flip=trans(th,a[:,t]);bn=flip+(1-2*flip)*b
  eta=np.where(a[:,t,None]==0,th[None,:,3],th[None,:,4]);py=.05+.9*np.where(eta==0,b,1-b)
  out[:,t,0]=(p*(.25+.5*bn)).sum(axis=1);out[:,t,1]=(p*py).sum(axis=1);b=bn
 return out

def bayes_update(lp,d,with_y):return norm(lp+loglik(TH,d,with_y).sum(axis=0))

# Prefix counts. 2 bits per (x_t,a_t). Sentinel encodes length, causal only.
class Counts:
 def __init__(self,kind):self.kind=kind;self.d=collections.OrderedDict();self.tick=0;self.limit=(CAP-128)//28 if kind=='LITERAL' else 340
 def keys(self,x,a):
  k=0;out=[]
  for u,v in zip(x,a):
   k=(k<<2)|(int(u)<<1)|int(v);n=len(out)+1
   if self.kind=='LITERAL':out.append((1<<(2*n))|k)
   else:out.append(tuple((1<<(2*i))|(k&((1<<(2*i))-1)) for i in range(1,min(n,1 if self.kind=='LAST' else 4)+1)))
  return out
 def fit(self,d):
  for x,a,o,y in zip(d['x'][:,:-1],d['a'],d['x'][:,1:],d['y'] if d['y'] is not None else [None]*len(d['a'])):
   for t,ks in enumerate(self.keys(x,a)):
    for k in ((ks,) if self.kind=='LITERAL' else ks):
     self.tick+=1
     if k not in self.d:
      if len(self.d)==self.limit:self.d.popitem(last=False)
      self.d[k]=[0,0,0,0]
     c=self.d[k];c[int(o[t])]+=1
     if y is not None:c[2+int(y[t])]+=1
     self.d.move_to_end(k)
 def predict(self,d):
  out=np.full((*d['a'].shape,2),.5)
  for i,(x,a) in enumerate(zip(d['x'][:,:-1],d['a'])):
   for t,ks in enumerate(self.keys(x,a)):
    for j in (0,1):
     for k in ((ks,) if self.kind=='LITERAL' else reversed(ks)):
      c=self.d.get(k)
      if c is not None and c[2*j]+c[2*j+1]>0:out[i,t,j]=(c[2*j+1]+1)/(c[2*j]+c[2*j+1]+2);break
  return out
 def serialize(self):
  # Ordered records encode recency, index counts, keys fit <=49 bits in train.
  out=struct.pack('<4sII',b'PD1C',self.tick,len(self.d))+bytes(116)
  for k,c in self.d.items():out+=struct.pack('<Q4II',k,*c,0)
  assert len(out)<=CAP;return out

def metrics(p,d,oracle):
 result={}
 for name,sl in [('main',slice(8,None)),('prefix',slice(0,8))]:
  a=p[:,sl,:].astype(float);q=oracle[:,sl,:];y=np.stack((d['x'][:,1:],d['y']),-1)[:,sl,:];pr=np.clip(a,EPS,1-EPS);pred=a>.5
  for j,k in enumerate(('O','Y')):
   yy=y[...,j];z=pred[...,j];pp=pr[...,j];qq=q[...,j]
   result[f'{name}_{k}']={'ll':float(np.mean(-yy*np.log(pp)-(1-yy)*np.log1p(-pp))),'exp':float(np.mean(-qq*np.log(pp)-(1-qq)*np.log1p(-pp))),'ba':float(.5*((z[yy==1]==1).mean()+(z[yy==0]==0).mean())) if yy.min()!=yy.max() else None,'acc':float((z==yy).mean()),'brier':float(np.mean((a[...,j]-yy)**2)),'labels':[int((yy==0).sum()),int((yy==1).sum())]}
 return result

class Archive:
 def __init__(self):self.arr={};self.meta={};self.caps=collections.defaultdict(int)
 def add(self,k,a):self.arr[k]=np.asarray(a)
 def bytes(self,k,b,arm=None):self.add(k,np.frombuffer(b,np.uint8).copy());self.meta.setdefault('state_hashes',{})[k]=sha(b);self.meta.setdefault('state_sizes',{})[k]=len(b)
 # binary prediction arrays preserve dtype exactly, no rounding, per checkpoint and stratum
 def save(self,path):
  self.add('meta',np.frombuffer(enc(self.meta),np.uint8));np.savez_compressed(path,**self.arr)

def world(seed,fixture=False):
 t0=time.perf_counter();th,A,B,T,gperm,ts=make(seed);a=Archive();mem=Mem();a.meta={'seed':seed,'theta':th,'source_sha256':sha(Path(__file__).read_bytes()),'metrics':{},'state_hashes':{},'state_sizes':{},'losses':{},'seconds_parts':{},'updates':{}}
 for k,d in [('A',A),('B',B),('Ti',T[0]),('Tb',T[1])]:
  for n,v in d.items():
   if v is not None:a.add(k+'_'+n,v);a.meta.setdefault('tape_hashes',{})[k+'_'+n]=sha(v.tobytes())
 ats=inp(A);bts=inp(B);tts=[inp(d) for d in T];true=np.asarray([th],float);of=[bayes_predict(true,np.zeros(1),d) for d in T];ol=[bayes_predict(true,np.zeros(1),d,True) for d in T]
 def record(k,ps):
  a.meta['metrics'][k]=[metrics(p,d,o) for p,d,o in zip(ps,T,of)]
  for i,p in enumerate(ps):a.add(k+'_'+str(i),p)
 record('ORACLE-FULL',of);record('ORACLE-LAST',ol)
 torch.manual_seed(ts);m=Net();assert sum(p.numel() for p in m.parameters())==1076;init=copy_state(m);a.bytes('A0',raw_state(m));record('A0',[predict(m,t) for t in tts]);a0hash=subset_hash(m,'gru')
 start=time.perf_counter();opt,l=trainA(m,ats,None,mem);pred=copy_state(m);a.bytes('A-PRED',raw_state(m,opt));a.meta['losses']['A-PRED']=l;a.meta['updates']['A-PRED']=len(l);record('A-PRED',[predict(m,t) for t in tts]);a.meta['seconds_parts']['A-PRED']=time.perf_counter()-start
 m=clone(init);start=time.perf_counter();opt,l=trainA(m,ats,gperm,mem);perm=copy_state(m);a.bytes('A-PERM',raw_state(m,opt));a.meta['losses']['A-PERM']=l;a.meta['updates']['A-PERM']=len(l);record('A-PERM',[predict(m,t) for t in tts]);a.meta['seconds_parts']['A-PERM']=time.perf_counter()-start
 for arm in ARMS[:5]:
  start=time.perf_counter();joint=arm.endswith('JOINT');m=clone(perm if arm=='PERM-FROZEN' else pred)
  if arm.startswith('RESET'):
   m.load_state_dict({**m.state_dict(),**{k:v for k,v in init.items() if k.startswith('gru') or joint and k.startswith('o.')}});assert subset_hash(m,'gru')==a0hash
  if not joint:m.gru.requires_grad_(False);m.o.requires_grad_(False)
  opt=makeopt(m,.01);before=[subset_hash(m,'gru'),subset_hash(m,'o.')];loss=[];bp=[]
  for cp in range(65):
   if cp in CPS:
    k=f'{arm}-{cp}';raw=raw_state(m,opt);ps=[predict(m,t) for t in tts];assert raw_state(m,opt)==raw;record(k,ps);a.bytes(k+'_state',raw)
    if arm in ('FROZEN','JOINT') and cp in (0,64):
     raw=raw_state(m,opt);sh=clone(restore_weights(raw,copy_state(m)));assert all(torch.equal(v,sh.state_dict()[k]) for k,v in m.state_dict().items());assert all(np.array_equal(p,predict(sh,t)) for p,t in zip(ps,tts));a.meta.setdefault('sham_checks',{}).setdefault(arm,[]).append(cp)
   if cp==64:break
   tsb=tuple(v[cp:cp+1] for v in bts);bp.append(predict(m,tsb)[0]);loss.append(update(m,opt,tsb,'JOINT' if joint else 'B',mem))
   if not joint:assert all(p.grad is None for p in itertools.chain(m.gru.parameters(),m.o.parameters()))
  after=[subset_hash(m,'gru'),subset_hash(m,'o.')];a.meta.setdefault('hash_checks',{})[arm]={'gru_changed':before[0]!=after[0],'o_changed':before[1]!=after[1]}
  if not joint:assert before==after
  if arm in ('FROZEN','JOINT'):
   assert a.meta['sham_checks'][arm]==[0,64];record(arm+'-hRESET',[predict(m,t,True) for t in tts]);a.meta.setdefault('sham',{})[arm]=True
  a.add(arm+'_B_pre',bp);a.meta['losses'][arm]=loss;a.meta['updates'][arm]=len(loss);a.meta['seconds_parts'][arm]=time.perf_counter()-start
  assert time.perf_counter()-t0< (60 if fixture else 32)
 for arm in ('BAYES-JOINT','BAYES-BONLY'):
  start=time.perf_counter();lp=np.full(32,-math.log(32))
  if arm=='BAYES-JOINT':lp=bayes_update(lp,A,False);assert np.allclose(np.exp(lp).reshape(8,4).sum(axis=0),.25)
  bp=[]
  for cp in range(65):
   if cp in CPS:
    k=f'{arm}-{cp}';record(k,[bayes_predict(TH,lp,d) for d in T]);a.bytes(k+'_state',lp.tobytes()+bytes(128))
   if cp==64:break
   d=slice_d(B,slice(cp,cp+1));bp.append(bayes_predict(TH,lp,d)[0]);lp=bayes_update(lp,d,True)
  a.add(arm+'_B_pre',bp);a.meta['seconds_parts'][arm]=time.perf_counter()-start
 for arm in ('SUFFIX','LAST','LITERAL'):
  start=time.perf_counter();c=Counts(arm);c.fit(A);bp=[]
  for cp in range(65):
   if cp in CPS:
    k=f'{arm}-{cp}';before=sha(c.serialize());record(k,[c.predict(d) for d in T]);assert sha(c.serialize())==before;a.bytes(k+'_state',c.serialize())
   if cp==64:break
   d=slice_d(B,slice(cp,cp+1));bp.append(c.predict(d)[0]);c.fit(d)
  a.add(arm+'_B_pre',bp);a.meta['seconds_parts'][arm]=time.perf_counter()-start
 assert time.perf_counter()-t0<(60 if fixture else 32)
 a.meta['memory']={'saved_tensor_storage_upper_sum_per_update':mem.maxsaved,'max_input_storage_sum':mem.max_input,'tape_bytes':sum(v.nbytes for d in (A,B,*T) for v in d.values() if v is not None),'archive_array_bytes':sum(v.nbytes for v in a.arr.values()),'max_state_bytes':max(a.meta['state_sizes'].values()),'rss_kib':rss()};assert rss()<1048576
 a.meta['seconds_before_serialization']=time.perf_counter()-t0
 return a,t0

def avg(m,key,target,metric='ll'):
 return float(np.mean([x['main_'+target][metric] for x in m[key]]))
def gates(m):
 def L(k,t,v='ll'):return avg(m,k,t,v)
 go=L('ORACLE-LAST','O')-L('ORACLE-FULL','O');gy=L('ORACLE-LAST','Y')-L('ORACLE-FULL','Y')
 eo=L('ORACLE-LAST','O','exp')-L('ORACLE-FULL','O','exp');ey=L('ORACLE-LAST','Y','exp')-L('ORACLE-FULL','Y','exp')
 opp=eo>=.02 and ey>=.04 and all(x['main_'+t]['labels'][0]>0 and x['main_'+t]['labels'][1]>0 for x in m['ORACLE-FULL'] for t in ('O','Y')) and all(m['ORACLE-LAST'][i]['main_'+t]['exp']>m['ORACLE-FULL'][i]['main_'+t]['exp'] for i in (0,1) for t in ('O','Y'))
 infoO=(L('ORACLE-LAST','O','exp')-L('BAYES-JOINT-0','O','exp'));infoY=L('ORACLE-LAST','Y','exp')-L('BAYES-JOINT-64','Y','exp')
 info=eo>0 and ey>0 and infoO>=.5*eo and infoY>=.5*ey
 acq=[go,L('ORACLE-LAST','O')-.5*go-L('A-PRED','O'),L('A0','O')-L('A-PRED','O')-.03,L('A-PRED','O','ba')-.60]
 def E(a):return np.mean([L(f'{a}-{c}','Y') for c in (4,8,16,32)])
 primary=[*acq,gy,E('RESET-FROZEN')-E('FROZEN')-.02,E('PERM-FROZEN')-E('FROZEN')-.02,L('ORACLE-LAST','Y')-.25*gy-L('FROZEN-64','Y'),L('FROZEN-64','Y','ba')-.70,.01-L('FROZEN-64','O')+L('A-PRED','O'),.01-L('A-PRED','O','ba')+L('FROZEN-64','O','ba'),L('FROZEN-hRESET','Y')-L('FROZEN-64','Y')-.02,L('FROZEN-hRESET','O')-L('FROZEN-64','O')-.02]
 secondary=[*acq,gy,E('RESET-JOINT')-E('JOINT')-.02,L('ORACLE-LAST','Y')-.25*gy-L('JOINT-64','Y'),L('JOINT-64','Y','ba')-.70,.03-L('JOINT-64','O')+L('A-PRED','O'),.03-L('A-PRED','O','ba')+L('JOINT-64','O','ba'),L('JOINT-hRESET','Y')-L('JOINT-64','Y')-.02,L('JOINT-hRESET','O')-L('JOINT-64','O')-.02]
 def strat(a,b,i):return float(np.mean([m[f'{a}-{c}'][i]['main_Y']['ll']-m[f'{b}-{c}'][i]['main_Y']['ll'] for c in (4,8,16,32)]))
 return dict(opp=bool(opp),info=bool(info),eo=eo,ey=ey,infoO=infoO-.5*eo,infoY=infoY-.5*ey,acq=[float(x) for x in acq],primary=[float(x) for x in primary],secondary=[float(x) for x in secondary],strat_primary=[[strat('RESET-FROZEN','FROZEN',i),strat('PERM-FROZEN','FROZEN',i),m['FROZEN-hRESET'][i]['main_Y']['ll']-m['FROZEN-64'][i]['main_Y']['ll'],m['FROZEN-hRESET'][i]['main_O']['ll']-m['FROZEN-64'][i]['main_O']['ll']] for i in (0,1)],strat_secondary=[[strat('RESET-JOINT','JOINT',i),m['JOINT-hRESET'][i]['main_Y']['ll']-m['JOINT-64'][i]['main_Y']['ll'],m['JOINT-hRESET'][i]['main_O']['ll']-m['JOINT-64'][i]['main_O']['ll']] for i in (0,1)])
def aggregate(rows):
 assert [r['seed'] for r in rows]==list(DEV);gs=[gates(r['metrics']) for r in rows]
 result={};result['opportunity_n']=sum(g['opp'] for g in gs);result['information_n']=sum(g['info'] for g in gs)
 result['info_margins_mean']={k:float(np.mean([g[k] for g in gs])) for k in ('eo','ey','infoO','infoY')}
 for k in ('acq','primary','secondary'):
  v=np.array([g[k] for g in gs]);result[k+'_n']=int(np.sum(np.all(v>=-1e-12,axis=1)));result[k+'_mean_margins']=v.mean(0).tolist();result[k+'_ci95']=np.stack([v.mean(0)-1.96*v.std(0,ddof=1)/4,v.mean(0)+1.96*v.std(0,ddof=1)/4],1).tolist()
  result[k+'_pass']=result[k+'_n']>=12 and min(v.mean(0))>=-1e-12
  if k!='acq':result[k+'_strat_mean']=np.mean([g['strat_'+k] for g in gs],0).tolist();result[k+'_pass'] &= bool(np.min(result[k+'_strat_mean'])>=0)
 result['secondary_pass'] &= all(r['hash_checks']['JOINT']['gru_changed'] for r in rows)
 result['primary_pass'] &= all(not r['hash_checks']['FROZEN']['gru_changed'] and not r['hash_checks']['FROZEN']['o_changed'] and r['sham']['FROZEN'] for r in rows)
 info=result['info_margins_mean'];ok=result['opportunity_n']>=14 and result['information_n']>=12 and info['eo']>=.02 and info['ey']>=.04 and info['infoO']>=0 and info['infoY']>=0
 result['decision']='STOP_INFO' if not ok else 'STOP_ACQUISITION' if not result['acq_pass'] else 'LOCAL_CAUSAL_WITNESS' if result['primary_pass'] else 'PRIMARY_NEGATIVE_SECONDARY_POSITIVE' if result['secondary_pass'] else 'STOP_HYPOTHESIS_NEGATIVE'
 result['means']={k:{t:{v:float(np.mean([avg(r['metrics'],k,t,v) for r in rows])) for v in ('ll','exp','ba','acc','brier')} for t in ('O','Y')} for k in rows[0]['metrics']};return result

def preflight():
 # Fixed six values from NumPy PCG64 test vector.
 assert np.random.PCG64(0xdeadbeaf).random_raw(6).tolist()==[0x60d24054e17a0698,0xd5e79d89856e4f12,0xd254972fe64bd782,0xf1e3072a53c72571,0xd7c1d7393d4115c9,0x77b75928b763e1e2]
 z={};indices=[];ds=[]
 for seed in PRE:
  p=params(seed);indices.append(int(np.flatnonzero(np.all(TH==p,axis=1))[0]));ds.append([int(rng(seed,i).integers(2)) for i in range(1,7)])
 N=len(indices);ds=np.array(ds);indices=np.array(indices)
 def check(name,arr,k):
  counts=np.bincount(arr,minlength=k);p=1/k;z[name]=float(np.max(np.abs(counts-N*p)/math.sqrt(N*p*(1-p))));assert z[name]<=5
 check('theta32',indices,32)
 for i in range(6):check(f'domain{i+1}',ds[:,i],2);check(f'joint_theta_domain{i+1}',2*(indices%2)+ds[:,i],4)
 for i in range(5):check(f'domain_pair{i}',2*ds[:,i]+ds[:,i+1],4)
 # fixed synthetic RNG unrelated to development; likelihood check against explicit paths
 th=(0,.02,.06,1,0);d=tape(rng(991,0),th,64,24,'iid',True)
 for name,p in [('nx',.25),('ny',.05)]:
  v=d[name];z[name]=float(abs(v.sum()-v.size*p)/math.sqrt(v.size*p*(1-p)));assert z[name]<=5
 for i,p in enumerate((.02,.06)):
  v=d['nr'][d['a']==i];z[f'nr{i}']=float(abs(v.sum()-v.size*p)/math.sqrt(v.size*p*(1-p)));assert z[f'nr{i}']<=5
 v=d['a'];z['actions']=float(abs(v.sum()-v.size*.5)/math.sqrt(v.size*.25));assert z['actions']<=5
 q={'x':np.array([[0,1,0]],np.uint8),'a':np.array([[1,0]],np.uint8),'y':np.array([[1,0]],np.uint8)};t=np.array([th]);total=0
 for s in itertools.product((0,1),repeat=3):
  p=.5
  for i in range(3):p*=.75 if s[i]==q['x'][0,i] else .25
  for i in range(2):
   a=int(q['a'][0,i]);p*=.95 if s[i]^(th[3+a])==q['y'][0,i] else .05;flip=(a==th[0]);p*=1-th[1+a] if (s[i]^s[i+1])==flip else th[1+a]
  total+=p
 assert np.allclose(np.exp(loglik(t,q,True))[0,0],total,rtol=1e-12)
 p=bayes_predict(TH,np.full(32,-math.log(32)),d);assert np.allclose(p[...,1],.5)
 d2={k:None if v is None else v.copy() for k,v in d.items()};d2['x'][:,9:]^=1;d2['y']^=1
 assert np.array_equal(p[:,:9],bayes_predict(TH,np.full(32,-math.log(32)),d2)[:,:9])
 torch.manual_seed(19);m=Net();s=copy_state(m);mem=Mem();ts=inp(d);assert np.array_equal(predict(m,ts)[:,:9],predict(m,inp(d2))[:,:9])
 def short():
  a=clone(s);opt=makeopt(a,.003);update(a,opt,tuple(v[:16] for v in ts),'A',mem);return raw_state(a,opt)
 assert short()==short()
 # synthetic metrics, and one gate failure from no opportunity (no development data)
 of=bayes_predict(t,np.zeros(1),d);mm=metrics(of,d,of);assert all(np.isfinite(x['ll']) for x in mm.values())
 # Exercise aggregator gate paths with constructed metric records, no model fitting.
 def row(l,b=.8):
  return [{'main_O':{'ll':l,'exp':l,'ba':b,'labels':[4,4],'acc':b,'brier':.1},'main_Y':{'ll':l,'exp':l,'ba':b,'labels':[4,4],'acc':b,'brier':.1}} for _ in range(2)]
 mm={'ORACLE-FULL':row(.2),'ORACLE-LAST':row(.4),'A-PRED':row(.24),'A0':row(.7),'BAYES-JOINT-0':row(.2),'BAYES-JOINT-64':row(.2),'FROZEN-hRESET':row(.4),'JOINT-hRESET':row(.4)}
 for k in ARMS[:5]:
  for cp in CPS:mm[f'{k}-{cp}']=row(.24 if k in ('FROZEN','JOINT') else .5)
 gg=gates(mm);assert gg['opp'] and gg['info'] and min(gg['primary'])>=0 and min(gg['secondary'])>=0
 mm['ORACLE-LAST']=row(.2);assert not gates(mm)['opp']
 return {'z':z,'vector6':True,'n':N,'prefix_invariance':True,'enumeration':True,'determinism':True,'rss_kib':rss()}

if __name__=='__main__':
 setup();mode=sys.argv[1];out=Path(sys.argv[2]);t0=time.perf_counter()
 if mode=='preflight':
  q=preflight();q['seconds']=time.perf_counter()-t0;out.write_bytes(enc(q)+b'\n');print(q,flush=True)
 elif mode in ('fixture','world'):
  seed=99101 if mode=='fixture' else int(sys.argv[3]);assert mode=='fixture' or seed in DEV
  a,t=world(seed,mode=='fixture');a.meta['gates']=gates(a.meta['metrics']);a.save(out);elapsed=time.perf_counter()-t;ledger={'seed':seed,'seconds':elapsed,'sha256':sha(out.read_bytes()),'bytes':out.stat().st_size,'source_sha256':a.meta['source_sha256'],'rss_kib':rss(),'meta':a.meta};out.with_suffix('.ledger.json').write_bytes(enc(ledger)+b'\n');print(json.dumps({k:v for k,v in ledger.items() if k!='meta'}),a.meta['memory'],flush=True)
 elif mode=='aggregate':
  rows=[]
  for path in sys.argv[3:]:
   with np.load(path,allow_pickle=False) as a:
    m=json.loads(a['meta'].tobytes());assert m['source_sha256']==sha(Path(__file__).read_bytes());rows.append(m)
    # independently reconstruct metrics from archived predictions and actual tapes
    for k,ms in m['metrics'].items():
     for i,tag in enumerate(('Ti','Tb')):
      d={n:a[tag+'_'+n] for n in ('x','a','y')};assert metrics(a[k+'_'+str(i)],d,a['ORACLE-FULL_'+str(i)])==ms[i]
    for k,h in m['state_hashes'].items():assert sha(a[k].tobytes())==h
    for k,h in m['tape_hashes'].items():assert sha(a[k].tobytes())==h
  result=aggregate(rows);out.write_bytes(enc(result)+b'\n');print(result['decision'],time.perf_counter()-t0,flush=True)
 else:raise ValueError(mode)
