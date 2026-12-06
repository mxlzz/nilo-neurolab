"""AM1 contract 9db4a180. No development without preflight/fixture guard."""
import os
for k in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ[k]='1'
import argparse, copy, hashlib, itertools, json, math, pathlib, resource, time
import numpy as np
import torch
from torch import nn

torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.use_deterministic_algorithms(True)
ROOT=pathlib.Path('/mnt/data/am1'); BLOCK=16; N=12288; DEV=range(86000,86016); PREF=range(88000,90048)
NAMES=('PLASTIC','FIXED','FORK-FROZEN','RESET-B','PLASTIC-BRESETOPT','BAYES-BLOCK','BAYES-ONLINE','LAST','SUFFIX')
WINS={'A':(3072,4096),'N1':(4096,5120),'Bearly':(5376,6400),'Bend':(8192,9216),'N2':(10240,11264),'N3':(11264,12288)}
TH=np.array(list(itertools.product(range(2),(.02,.06),(.02,.06),range(2),range(2),range(2),range(2))),dtype=np.float64)
assert TH.shape==(128,7)
S=np.arange(2)[None,:]

def rng(seed,domain,offset=0): return np.random.default_rng(np.random.SeedSequence([seed,domain+offset]))
def params(seed,offset=0):
 r=rng(seed,0,offset); return np.array([r.integers(2),r.choice([.02,.06]),r.choice([.02,.06]),*r.integers(2,size=4)],dtype=np.float64)
def tape(seed,domain,theta,n,s0=None,offset=0):
 r=rng(seed,domain,offset); f,p0,p1,u0,u1,v0,v1=theta
 s0=int(r.integers(2)) if s0 is None else int(s0)
 a=r.integers(2,size=n,dtype=np.uint8); tr=(r.random(n)<np.where(a==0,p0,p1)).astype(np.uint8)
 flip=(a==f).astype(np.uint8)^tr
 states=np.empty(n+1,dtype=np.uint8);states[0]=s0;states[1:]=s0^np.bitwise_xor.accumulate(flip)
 noise=(r.random((3,n))<np.array([.25,.05,.05])[:,None]).astype(np.uint8)
 x=states[:-1]^noise[0]; u=states[:-1]^np.where(a==0,u0,u1).astype(np.uint8)^noise[1];v=states[:-1]^np.where(a==0,v0,v1).astype(np.uint8)^noise[2]
 return {'x':x,'a':a,'y':np.stack((u,v),axis=1),'s':states,'transition_noise':tr,'noise':noise}
def mask_main():
 m=np.zeros((N,2),bool);m[:4096,0]=True;m[5120:9216,1]=True;return m

def digest(a):return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
def rss():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024

def norm(b):
 z=b.sum();assert np.isfinite(z) and z>0;return b/z

def emission(x):return np.where(S==x,.75,.25)
def yprob(a,j):
 eta=TH[:,3+2*j+a].astype(np.int64)[:,None];return np.where((S^eta)==1,.95,.05)
YP=np.array([[yprob(a,j) for j in range(2)] for a in range(2)])
TRANS=np.array([np.where(TH[:,0]==a,1-TH[:,1+a],TH[:,1+a])[:,None] for a in range(2)])
EM=np.array([emission(0),emission(1)])
def step_bayes(prior,x,a,events):
 b=norm(prior*EM[x]);p=np.sum(b[None,:,:]*YP[a],axis=(1,2))
 for j,y in events:b=norm(b*(YP[a,j] if y else 1-YP[a,j]))
 q=TRANS[a];return p,b*(1-q)+b[:,::-1]*q

def bayes(t,m,online=False,deadline=float("inf")):
 b=np.full((128,2),1/256,dtype=np.float64);out=np.empty((len(m),2));snap={};peak=0
 for start in range(0,len(m),BLOCK):
  if time.monotonic()>deadline or rss()>=1024**3:raise RuntimeError("resource guard")
  before=b.copy();stop=min(start+BLOCK,len(m))
  events=[]
  for i in range(start,stop):
   e=[(j,int(t['y'][i,j])) for j in range(2) if m[i,j]];events.append(e)
   out[i],b=step_bayes(b,int(t['x'][i]),int(t['a'][i]),e if online else [])
  if not online and any(events):
   b=before
   for i,e in zip(range(start,stop),events):_,b=step_bayes(b,int(t['x'][i]),int(t['a'][i]),e)
  peak=max(peak,b.nbytes+before.nbytes+BLOCK*(2+2*2)+64)
  if stop in (4096,5120,9216,11264,12288):snap[str(stop)]=b.copy()
 return out,snap,peak

def suffix(t,m,kmax,deadline=float("inf")):
 # base-four symbols with a sentinel preserve sequence length; all keys at most 340.
 cnt=np.zeros((2,2,341),dtype=np.uint32);out=np.empty((len(m),2));history=[];snap={}
 # dense key index: offsets 0,4,20,84 for k=1,2,3,4
 offsets=[0,4,20,84]
 for start in range(0,len(m),BLOCK):
  if time.monotonic()>deadline or rss()>=1024**3:raise RuntimeError("resource guard")
  batch=[];stop=min(start+BLOCK,len(m))
  for i in range(start,stop):
   history=(history+[2*int(t['x'][i])+int(t['a'][i])])[-kmax:];keys=[];code=0
   for k,sym in enumerate(history[::-1]):
    code+=sym*4**k;keys.append(offsets[k]+code)
   for j in range(2):
    key=next((key for key in keys[::-1] if cnt[j,:,key].sum()),None)
    out[i,j]=.5 if key is None else (1+float(cnt[j,1,key]))/(2+float(cnt[j,:,key].sum()))
   batch.append(keys)
  for i,keys in zip(range(start,stop),batch):
   for j in range(2):
    if m[i,j]:
     for key in keys:cnt[j,int(t['y'][i,j]),key]+=1
  if stop in (4096,5120,9216,11264,12288):snap[str(stop)]=cnt.copy()
 return out,snap,cnt.nbytes+BLOCK*kmax*4+64

class Agent:
 def __init__(self,seed):
  torch.manual_seed(seed);self.gru=nn.GRU(3,16,batch_first=True);self.opt=self.optimizer();self.h=torch.zeros(1,1,16);self.w=np.zeros((2,17),np.float64);self.P=np.stack((10*np.eye(17),10*np.eye(17)));self.updates=0
 def optimizer(self):return torch.optim.Adam(self.gru.parameters(),lr=.001,betas=(.9,.999),eps=1e-8)
 def snapshot(self):
  d={'h':self.h.detach().numpy().copy(),'w':self.w.copy(),'P':self.P.copy(),'updates':np.array(self.updates,dtype=np.int64)}
  for k,p in self.gru.named_parameters():
   d['theta_'+k]=p.detach().numpy().copy()
   for j,v in self.opt.state.get(p,{}).items():d['opt_'+k+'_'+j]=v.detach().numpy().copy() if torch.is_tensor(v) else np.array(v)
  return d
 def bytes(self):return sum(x.nbytes for x in self.snapshot().values())+torch.get_rng_state().numel()+BLOCK*(3*4+17*8+2*8+2)+512
 def theta(self):return {k:v.detach().clone() for k,v in self.gru.state_dict().items()}
 def block(self,x,a,y,mask,plastic):
  inp=np.stack((2*x.astype(np.float32)-1,a==0,a==1),axis=1).astype(np.float32)
  train=bool(mask.any() and plastic)
  with torch.set_grad_enabled(train):
   hs,h=self.gru(torch.from_numpy(inp)[None],self.h);self.h=h.detach()
   z=torch.cat((torch.ones((len(x),1)),hs[0]),dim=1).to(torch.float64)
   w=torch.from_numpy(self.w.copy());scores=z@w.T;pred=np.clip((1+scores.detach().numpy())/2,0,1)
   if train:
    self.opt.zero_grad(set_to_none=True);target=torch.from_numpy(2*y.astype(np.float64)-1);m=torch.from_numpy(mask)
    loss=((scores-target)[m]**2).mean();loss.backward()
    assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in self.gru.parameters())
    nn.utils.clip_grad_norm_(self.gru.parameters(),1);self.opt.step();self.updates+=1
  zz=z.detach().numpy()
  for i,vec in enumerate(zz):
   for j in range(2):
    if mask[i,j]:
     q=self.P[j]@vec;gain=q/(1+vec@q);self.w[j]+=gain*(2*float(y[i,j])-1-self.w[j]@vec);self.P[j]-=np.outer(gain,q);self.P[j]=(self.P[j]+self.P[j].T)/2
  assert np.isfinite(pred).all() and np.isfinite(self.w).all() and np.isfinite(self.P).all()
  return pred,zz[:,1:].copy()

def run_agent(ag,t,m,start,stop,plastic,out,raw,name,deadline):
 peak=ag.bytes();active_changes=0;interval_hash=None
 for pos in range(start,stop,BLOCK):
  if time.monotonic()>deadline or rss()>=1024**3:raise RuntimeError('instrumental resource guard')
  end=min(stop,pos+BLOCK);mm=m[pos:end];prev=ag.h.detach().numpy().copy();p,h=ag.block(t['x'][pos:end],t['a'][pos:end],np.where(mm,t['y'][pos:end],0),mm,plastic);out[pos:end]=p
  if not mm.any():active_changes+=int(not np.array_equal(prev,ag.h.numpy()))
  if end in (4096,5120,9216,11264,12288):
   s=ag.snapshot();raw.update({f'{name}_at{end}_{k}':v for k,v in s.items()});peak=max(peak,ag.bytes());assert peak<=65536
  if pos in (4096,9216,11264):
   # caller checks exact non-h state hashes at interval boundaries via archived snapshots
   pass
 return peak,active_changes

def nonh_equal(a,b):return set(a)==set(b) and all(np.array_equal(a[k],b[k]) for k in a if k!='h')
def diag(ag,tc,tt,tr,deadline):
 a=copy.deepcopy(ag);b=copy.deepcopy(ag);b.w[0]=0;b.P[0]=10*np.eye(17);m=np.zeros((len(tc['x']),2),bool);m[:,0]=True
 for i in range(0,len(m),BLOCK):
  assert time.monotonic()<deadline and rss()<1024**3
  sl=slice(i,i+BLOCK);p,h=a.block(tc['x'][sl],tc['a'][sl],np.zeros((BLOCK,2),np.uint8),np.zeros((BLOCK,2),bool),False);p2,h2=b.block(tc['x'][sl],tc['a'][sl],np.where(m[sl],tc['y'][sl],0),m[sl],False);assert np.array_equal(h,h2)
 pa=[];pb=[];ha=[]
 for i in range(0,len(tt['x']),BLOCK):
  assert time.monotonic()<deadline and rss()<1024**3
  sl=slice(i,i+BLOCK);m0=np.zeros((BLOCK,2),bool);p,h=a.block(tt['x'][sl],tt['a'][sl],m0.astype(np.uint8),m0,False);p2,h2=b.block(tt['x'][sl],tt['a'][sl],m0.astype(np.uint8),m0,False);assert np.array_equal(h,h2);pa.append(p);pb.append(p2);ha.append(h)
 # history reset vs intact, same continuation
 aa=copy.deepcopy(ag);bb=copy.deepcopy(ag);pr=[];ps=[]
 for i in range(len(tr['x'])):
  assert time.monotonic()<deadline and rss()<1024**3
  sl=slice(i,i+1);m0=np.zeros((1,2),bool);p,_=aa.block(tr['x'][sl],tr['a'][sl],m0.astype(np.uint8),m0,False);bb.h.zero_();p2,_=bb.block(tr['x'][sl],tr['a'][sl],m0.astype(np.uint8),m0,False);pr.append(p);ps.append(p2)
 return {'original':np.concatenate(pa),'recalibrated':np.concatenate(pb),'features':np.concatenate(ha),'recalibrated_w':b.w.copy(),'recalibrated_P':b.P.copy(),'reset_intact':np.concatenate(pr),'reset_zero':np.concatenate(ps)}

def brier(p,y):return np.mean((p-y.astype(np.float64))**2,axis=0)
def logloss(p,y):
 y=y.astype(np.float64);p=np.clip(p,1e-6,1-1e-6);return -np.mean(y*np.log(p)+(1-y)*np.log1p(-p),axis=0)
def metrics(raw):
 y=raw['main_y'];d={}
 for name in NAMES:
  p=raw['pred_'+name];d[name]={win:{'brier':brier(p[i:j],y[i:j]).tolist(),'ll':logloss(p[i:j],y[i:j]).tolist()} for win,(i,j) in WINS.items() if np.isfinite(p[i:j]).all()}
 return d

def world(seed,offset=0,deadline=None):
 if deadline is None:deadline=time.monotonic()+600
 begin=time.monotonic();theta=params(seed,offset);t=tape(seed,1,theta,N,offset=offset);m=mask_main();ts=int(rng(seed,5,offset).integers(0,2**31-1));raw={'theta_true':theta,'mask':m,'torch_seed':np.array(ts,dtype=np.int64)};raw.update({'main_'+k:v for k,v in t.items()})
 p0=Agent(ts);theta0=p0.theta();raw.update({'initial_'+k:v for k,v in p0.snapshot().items()});fixed=Agent(ts);pp=np.full((N,2),np.nan);pf=pp.copy();peaks={};activity={}
 p,ac=run_agent(p0,t,m,0,5120,True,pp,raw,'PLASTIC',deadline);peaks['PLASTIC']=p;activity['PLASTIC']=ac
 fork=copy.deepcopy(p0);reset=copy.deepcopy(p0);sham=copy.deepcopy(p0);reset.gru.load_state_dict(theta0);reset.opt=reset.optimizer();sham.opt=sham.optimizer()
 # identical clone check before intervention; not compare mismatched reset weights
 a=copy.deepcopy(p0);b=copy.deepcopy(p0);sp=[];sq=[]
 for pos in (5120,5136):
  sl=slice(pos,pos+16);q,_=a.block(t['x'][sl],t['a'][sl],np.where(m[sl],t['y'][sl],0),m[sl],True);r,_=b.block(t['x'][sl],t['a'][sl],np.where(m[sl],t['y'][sl],0),m[sl],True);sp.append(q);sq.append(r)
 assert np.array_equal(sp,sq) and all(np.array_equal(a.snapshot()[k],b.snapshot()[k]) for k in a.snapshot())
 p,ac=run_agent(p0,t,m,5120,N,True,pp,raw,'PLASTIC',deadline);peaks['PLASTIC']=max(peaks['PLASTIC'],p);activity['PLASTIC']+=ac;raw['pred_PLASTIC']=pp
 p,ac=run_agent(fixed,t,m,0,N,False,pf,raw,'FIXED',deadline);peaks['FIXED']=p;activity['FIXED']=ac;raw['pred_FIXED']=pf
 for name,ag,plastic in [('FORK-FROZEN',fork,False),('RESET-B',reset,True),('PLASTIC-BRESETOPT',sham,True)]:
  out=pp.copy();p,ac=run_agent(ag,t,m,5120,N,plastic,out,raw,name,deadline);peaks[name]=p;activity[name]=ac;raw['pred_'+name]=out
 for name,fn in [('BAYES-BLOCK',lambda:bayes(t,m,deadline=deadline)),('BAYES-ONLINE',lambda:bayes(t,m,True,deadline=deadline)),('LAST',lambda:suffix(t,m,1,deadline=deadline)),('SUFFIX',lambda:suffix(t,m,4,deadline=deadline))]:
  out,snap,peak=fn();raw['pred_'+name]=out;peaks[name]=peak
  for k,v in snap.items():raw[name+'_at'+k]=v
 # no training in N intervals; activity and theta/reader invariants on stored states
 for name in ('PLASTIC','FIXED'):
  for start,end in ((4096,5120),(9216,11264),(11264,12288)):
   aa={k.split(f'{name}_at{start}_',1)[1]:v for k,v in raw.items() if k.startswith(f'{name}_at{start}_')};bb={k.split(f'{name}_at{end}_',1)[1]:v for k,v in raw.items() if k.startswith(f'{name}_at{end}_')};assert nonh_equal(aa,bb)
 assert all(np.array_equal(v,raw['FIXED_at12288_'+k]) for k,v in fixed.snapshot().items() if k.startswith('theta_'))
 assert all(np.array_equal(raw['initial_'+k],v) for k,v in fixed.snapshot().items() if k.startswith('theta_'))
 assert all(np.array_equal(raw['PLASTIC_at5120_'+k],v) for k,v in fork.snapshot().items() if k.startswith('theta_'))
 assert activity['PLASTIC']>0 and p0.updates==512 and fixed.updates==0 and reset.updates==sham.updates==512 and fork.updates==256
 tc=tape(seed,2,theta,1024,t['s'][-1],offset);tt=tape(seed,3,theta,1024,tc['s'][-1],offset);tr=tape(seed,4,theta,256,t['s'][-1],offset)
 for name,ag in [('PLASTIC',p0),('FORK-FROZEN',fork)]:raw.update({name+'_diag_'+k:v for k,v in diag(ag,tc,tt,tr,deadline).items()})
 for prefix,z in [('cal',tc),('test',tt),('reset',tr)]:raw.update({prefix+'_'+k:v for k,v in z.items()})
 assert max(peaks.values())<=65536 and rss()<1024**3 and time.monotonic()<deadline
 meta={'seed':seed,'domain_offset':offset,'peaks':peaks,'active_changes':activity,'theta_updates':1024,'sham_updates_instrumental':4,'rss_bytes':rss(),'metrics':metrics(raw),'calc_seconds_before_serialization':time.monotonic()-begin}
 return raw,meta,begin

def save_world(seed,offset,deadline,prefix):
 raw,meta,begin=world(seed,offset,deadline);path=ROOT/(prefix+'.npz');assert not path.exists();np.savez_compressed(path,**raw)
 meta['npz_bytes']=path.stat().st_size;meta['sha256']=hashlib.sha256(path.read_bytes()).hexdigest();meta['array_hashes']={k:digest(v) for k,v in raw.items()};meta['rss_bytes']=rss();meta['calc_seconds']=time.monotonic()-begin
 (ROOT/(prefix+'.json')).write_text(json.dumps(meta,sort_keys=True,separators=(',',':'))+'\n')
 print(json.dumps({k:meta[k] for k in ('seed','calc_seconds','npz_bytes','rss_bytes','peaks','active_changes','sha256')}),flush=True);return meta

def preflight():
 begin=time.monotonic();checks={};counts=np.zeros((2,7),np.int64);rates=[]
 for seed in PREF:
  th=params(seed);z=tape(seed,1,th,128);rates.append([z['a'].mean(),z['noise'][0].mean(),z['noise'][1].mean(),z['noise'][2].mean(),z['transition_noise'].mean()]);counts[0]+=np.array([th[0]==0,th[1]==.02,th[2]==.02,*list(th[3:]==0)],dtype=int)
  assert np.array_equal(z['s'][1:],z['s'][:-1]^(z['a']==th[0]).astype(np.uint8)^z['transition_noise'])
  assert np.array_equal(z['x'],z['s'][:-1]^z['noise'][0])
 rates=np.array(rates);p=np.array([.5,.25,.05,.05,.04]);zscore=(rates.mean(0)-p)/(rates.std(0,ddof=1)/np.sqrt(2048));assert np.max(np.abs(zscore))<5;assert np.max(np.abs(counts[0]-1024)/np.sqrt(512))<5;checks['generator']=True
 m=mask_main();assert m.sum(0).tolist()==[4096,4096] and not m[4096:5120].any() and not m[9216:].any();checks['mask']=True
 # exact Bayes step vs explicit enumeration of theta and hidden state paths, length 3
 prior=np.full((128,2),1/256);xs=[1,0,1];aa=[0,1,0];es=[[(0,1)],[],[(1,0)]];b=prior.copy()
 for x,a,e in zip(xs,aa,es):_,b=step_bayes(b,x,a,e)
 exact=np.zeros((128,2))
 for hi,(f,p0,p1,u0,u1,v0,v1) in enumerate(TH):
  for s in itertools.product(range(2),repeat=4):
   pr=1/256
   for i,(x,a,e) in enumerate(zip(xs,aa,es)):
    pr*=.75 if s[i]==x else .25
    for j,y in e:pr*=.95 if y==(s[i]^int(TH[hi,3+2*j+a])) else .05
    pr*= (1-(p0,p1)[a]) if (s[i]^s[i+1])==int(a==f) else (p0,p1)[a]
   exact[hi,s[-1]]+=pr
 assert np.allclose(b,norm(exact),atol=1e-15);checks['bayes_enumeration']=True
 # deterministic fixture, explicit no-leak labels during block and causal prefixes
 th=params(90047,1000);t=tape(90047,1,th,32,offset=1000);m=np.ones((32,2),bool);tt=copy.deepcopy(t);tt['y'][:16]^=1
 pb,_,_=bayes(t,m);qb,_,_=bayes(tt,m);assert np.array_equal(pb[:16],qb[:16]);assert not np.array_equal(pb[16:],qb[16:]);checks['bayes_block_latency']=True
 a=Agent(19);b=copy.deepcopy(a);m=np.zeros((16,2),bool);m[:,0]=True;sl=slice(0,16);p,h=a.block(t['x'][sl],t['a'][sl],t['y'][sl],m,True);q,h2=b.block(t['x'][sl],t['a'][sl],tt['y'][sl],m,True);assert np.array_equal(p,q) and np.array_equal(h,h2);checks['neural_no_label_leak']=True
 # future observations cannot affect prior predictions within a unidirectional block
 c=Agent(19);d=Agent(19);x2=t['x'][:16].copy();x2[8:]^=1
 pp,hh=c.block(t['x'][:16],t['a'][:16],np.zeros((16,2),np.uint8),np.zeros((16,2),bool),False);qq,hq=d.block(x2,t['a'][:16],np.zeros((16,2),np.uint8),np.zeros((16,2),bool),False);assert np.array_equal(pp[:8],qq[:8]) and np.array_equal(hh[:8],hq[:8]);checks['causal_prefix']=True
 zz=np.column_stack((np.ones(16),h));yy=2*t['y'][:16,0].astype(float)-1;ridge=np.linalg.solve(.1*np.eye(17)+zz.T@zz,zz.T@yy);assert np.max(np.abs(ridge-a.w[0]))<1e-10;checks['rls_ridge']=True
 assert np.allclose(brier(np.array([[.25,.75]]),np.array([[0,1]],np.uint8)),[.0625,.0625]);assert np.allclose(logloss(np.array([[.25,.75]]),np.array([[0,1]],np.uint8)),[-math.log(.75)]*2);assert np.allclose(logloss(np.array([[.5,.5]]),np.array([[1,0]],np.uint8)),[math.log(2)]*2);checks['metrics_uint8']=True
 # compare autograd derivative with independent central finite difference on double GRU fixture
 g=nn.GRU(3,2,batch_first=True).double();inp=torch.tensor([[[1.,0.,1.],[-1.,1.,0.]]],dtype=torch.float64);o,_=g(inp);loss=o.square().sum();loss.backward();param=g.weight_ih_l0;analytic=param.grad[0,0].item();orig=param[0,0].item();vals=[]
 with torch.no_grad():
  for delta in (-1e-6,1e-6):param[0,0]=orig+delta;vals.append(g(inp)[0].square().sum().item())
  param[0,0]=orig
 assert abs(analytic-(vals[1]-vals[0])/2e-6)<1e-7;checks['gradient']=True
 # coordinate fixture for reader and RLS inverse covariance
 A=np.array([[2.,.1],[.3,1.]]);w=np.array([.2,.7]);P=np.array([[1.,.2],[.2,.5]]);v=np.array([.4,.5]);inv=np.linalg.inv(A);assert np.allclose(w@v,(w@inv)@(A@v));assert np.allclose(v@P@v,(A@v)@(inv.T@P@inv)@(A@v));checks['coordinate_fixture']=True
 result={'checks':checks,'generator_worlds':2048,'counts':counts[0].tolist(),'noise_means':rates.mean(0).tolist(),'z_scores':zscore.tolist(),'seconds':time.monotonic()-begin,'rss_bytes':rss()};(ROOT/'preflight.json').write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n');print(json.dumps(result),flush=True)

def margins(d):
 def b(n,w,j):return d[n][w]['brier'][j]
 p='PLASTIC';f='FIXED';q='FORK-FROZEN';v='BAYES-BLOCK';l='LAST';s='PLASTIC-BRESETOPT';r='RESET-B'
 return {'op_U':b(l,'N1',0)-b(v,'N1',0)-.01,'op_V':b(l,'N2',1)-b(v,'N2',1)-.01,'op_Bayes_U':.20-b(v,'N1',0),'op_Bayes_V':.20-b(v,'N2',1),'acq_U':.20-b(p,'A',0),'acq_V':.20-b(p,'Bend',1),'retain_U_N2':.02-(b(p,'N2',0)-b(p,'N1',0)),'retain_U_N3':.02-(b(p,'N3',0)-b(p,'N1',0)),'retain_V_N2':.02-(b(p,'N2',1)-b(p,'Bend',1)),'retain_V_N3':.02-(b(p,'N3',1)-b(p,'Bend',1)),'adv_FIXED_V':b(f,'Bearly',1)-b(p,'Bearly',1)-.01,'adv_FIXED_U':.01-(b(p,'N2',0)-b(f,'N2',0)),'adv_FORK_V':b(q,'Bearly',1)-b(p,'Bearly',1)-.005,'causal_theta':b(r,'Bearly',1)-b(s,'Bearly',1)-.01}
def aggregate():
 begin=time.monotonic();rows=[];ds=[];diagnostics=[];cost=0
 for seed in DEV:
  meta=json.loads((ROOT/f'world_{seed}.json').read_text());path=ROOT/f'world_{seed}.npz';assert meta['sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
  with np.load(path,allow_pickle=False) as raw:
   assert all(digest(raw[k])==v for k,v in meta['array_hashes'].items());d=metrics(raw);assert d==meta['metrics'];ds.append(d);row=margins(d);row['seed']=seed;rows.append(row)
   di={'seed':seed};
   for n in ('PLASTIC','FORK-FROZEN'):
    z=lambda k:raw[n+'_diag_'+k];di[n]={'original_U':float(brier(z('original'),raw['test_y'])[0]),'recalibrated_U':float(brier(z('recalibrated'),raw['test_y'])[0]),'reset_delta':(brier(z('reset_zero'),raw['reset_y'])-brier(z('reset_intact'),raw['reset_y'])).tolist()}
   di['feature_drift_between_branches_rms']=float(np.sqrt(np.mean((raw['PLASTIC_diag_features']-raw['FORK-FROZEN_diag_features'])**2)));diagnostics.append(di)
  cost+=meta['calc_seconds']
 keys=[k for k in rows[0] if k!='seed'];mean={k:float(np.mean([r[k] for r in rows])) for k in keys};ci={k:[mean[k]-2.13144955*float(np.std([r[k] for r in rows],ddof=1))/4,mean[k]+2.13144955*float(np.std([r[k] for r in rows],ddof=1))/4] for k in keys};op=[k for k in keys if k.startswith('op_')];h1=[k for k in keys if not k.startswith('op_')];opn=sum(all(r[k]>=0 for k in op) for r in rows);hn=sum(all(r[k]>=0 for k in h1) for r in rows);op_pass=opn>=12 and all(mean[k]>=0 for k in op);h_pass=op_pass and hn>=12 and all(mean[k]>=0 for k in h1)
 result={'worlds':16,'rows':rows,'diagnostics':diagnostics,'mean_margins':mean,'ci95_t_descriptive':ci,'pass_counts':{k:sum(r[k]>=0 for r in rows) for k in keys},'opportunity_worlds':opn,'h1_worlds':hn,'opportunity_pass':bool(op_pass),'h1_pass':bool(h_pass),'decision':'LOCAL_CAUSAL_WITNESS' if h_pass else 'H1_FAIL' if op_pass else 'STOP_NO_OPPORTUNITY','mean_brier':{n:{w:np.mean([d[n][w]['brier'] for d in ds],axis=0).tolist() for w in WINS} for n in NAMES},'world_calculation_seconds':cost,'aggregate_seconds':time.monotonic()-begin};(ROOT/'summary.json').write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n');print(json.dumps(result),flush=True)

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['preflight','fixture','world','aggregate']);parser.add_argument('--seed',type=int);parser.add_argument('--remaining',type=float,default=600);args=parser.parse_args();deadline=time.monotonic()+args.remaining
 if args.mode=='preflight':preflight()
 elif args.mode=='fixture':save_world(90047,1000,deadline,'fixture')
 elif args.mode=='world':
  assert args.seed in DEV and (ROOT/'guard.json').exists();g=json.loads((ROOT/'guard.json').read_text());assert g['pass'] and g['source_sha256']==hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest();save_world(args.seed,0,deadline,f'world_{args.seed}')
 else:aggregate()
