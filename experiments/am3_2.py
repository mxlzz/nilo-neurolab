"""AM3.2 frozen reference-only screen. No trainable recurrence, no CI, no holdouts."""
import os
for _k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS'):
    os.environ[_k]='1'
import argparse, base64, copy, hashlib, importlib.metadata as im, json, math, pathlib, resource, sys, time
import numpy as np
from threadpoolctl import threadpool_info, threadpool_limits
threadpool_limits(1)
ARMS=('ZERO','STATIC','STATIC-RECENT','SUFFIX','SUFFIX-RECENT','FIR-RIDGE','FIR-RIDGE-RECENT','ESN-RLS','ESN-RLS-RECENT','EPISODIC-RES','EPISODIC-FIFO')
BRANCHES=('CLEAN','SHIFT','OUTLIER','FROZEN')
N1=slice(2048,2560); N2=slice(4608,5120); N3=slice(2048,3072)
T=8192; FORK=5120; NPROBE=256; CAP=600.; RAM=1<<30; LAM=.995
TRI=np.triu_indices(4); RATES=np.array([.25,.5,.75,.9])[:,None]; POW=81**np.arange(8,dtype=np.int64)

def sha(b):return hashlib.sha256(b).hexdigest()
def gitblob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def jb(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def write(p,o):p.write_bytes(jb(o))
def rss():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024

def guard(deadline):
    if time.monotonic()>deadline:raise RuntimeError('budget exhausted')
    if rss()>RAM:raise RuntimeError('RSS guard')

def digest(a):
    a=np.ascontiguousarray(a)
    return sha(jb([a.dtype.descr if a.dtype.fields else a.dtype.str,list(a.shape)])+a.tobytes())

class Store:
    def __init__(self):self.arrays={};self.links={}
    def add(self,name,a):
        a=np.ascontiguousarray(a);h=digest(a)
        if h not in self.arrays:self.arrays[h]=a.copy()
        assert name not in self.links;self.links[name]=h;return h
    def group(self,name,d):
        hashes={k:self.add(name+'/'+k,v) for k,v in sorted(d.items())}
        return sha(jb(hashes))
    def save(self,path,meta):
        meta=dict(meta,links=self.links,array_count=len(self.arrays))
        np.savez_compressed(path,meta=np.frombuffer(jb(meta),dtype=np.uint8),**self.arrays)

def orth(r,n):
    q,R=np.linalg.qr(r.normal(size=(n,n)));return q*np.where(np.diag(R)<0,-1.,1.)
def unit(r):
    a=r.normal(size=4);n=np.linalg.norm(a);assert n>0;return a/n

def streams(seed):
    # Spawn keys 0 teacher params, 1 main stimuli, 2 main noise, 3 probes stimuli,
    # 4 probes noise, 5 fixed ESN, 6/7 reservoir U/V. No global RNG.
    return [np.random.Generator(np.random.PCG64(s)) for s in np.random.SeedSequence(seed).spawn(8)]
def main_inputs(r,n):
    g=r.integers(0,2,n);sign=r.integers(0,2,(n,2))*2-1
    x=np.zeros((n,4),np.float32);x[np.arange(n),2*g]=sign[:,0];x[np.arange(n),2*g+1]=sign[:,1];return x

def teacher(x,A,B,C,z0):
    z=np.array(z0,dtype=np.float64,copy=True);states=np.empty((len(x),4))
    for i,v in enumerate(x):z=np.tanh(A@z+B@v);states[i]=z
    return states,.8*np.tanh(states@C.T)

def make_tape(r):
    A=.75*orth(r[0],4);B=r[0].uniform(-.7,.7,(4,4));C=np.stack([unit(r[0]) for _ in range(3)])
    x=main_inputs(r[1],T);z,mu=teacher(x,A,B,C,np.zeros(4));eps=r[2].uniform(-.05,.05,(T,2));clean=mu[:,:2]+eps
    shifted=clean.copy();shifted[FORK:,1]=mu[FORK:,2]+eps[FORK:,1]
    outlier=clean.copy();outlier[FORK,1]=shifted[FORK,1]
    assert shifted[FORK,1]==outlier[FORK,1] and np.array_equal(shifted[:,0],clean[:,0])
    mask=np.full(T,-1,np.int8);mask[:2048]=0;mask[2560:4608]=1;mask[FORK:7168]=1
    px=(r[3].integers(0,2,(2,NPROBE,4))*2-1).astype(np.float32);pe=r[4].uniform(-.05,.05,(2,NPROBE,2));
    return dict(A=A,B=B,C=C,x=x,z=z,mu=mu,eps=eps,clean=clean,shifted=shifted,outlier=outlier,mask=mask,px=px,pe=pe)

class Features:
    def __init__(self,esA,esB):
        self.A=esA;self.B=esB;self.hist=np.zeros((32,4),np.float32);self.filters=np.zeros((4,4));self.h=np.zeros(32);self.codes=[];self.t=0;self.changed=np.zeros(3,np.int64)
    def step(self,x):
        oldw=self.hist.copy();oldh=self.h.copy();oldf=self.filters.copy()
        self.hist[1:]=self.hist[:-1];self.hist[0]=x
        self.filters=RATES*self.filters+(1-RATES)*x;self.h=np.tanh(self.A@self.h+self.B@x)
        sym=int(np.dot(x,np.array([1,3,9,27])))+40;assert 0<=sym<=80
        self.codes=[sym]+self.codes[:7];self.t+=1
        self.changed+=np.array([not np.array_equal(oldw,self.hist),not np.array_equal(oldf,self.filters),not np.array_equal(oldh,self.h)])
        k=0;keys=[]
        for i,c in enumerate(self.codes):k+=c*int(POW[i]);keys.append(int(POW[i])*81+k)
        fir=np.concatenate(([1.],self.hist[:8].ravel(),self.filters.ravel(),x[TRI[0]]*x[TRI[1]],self.filters[2,TRI[0]]*self.filters[2,TRI[1]]))
        es=np.concatenate(([1.],self.h));assert fir.shape==(69,) and es.shape==(33,)
        return keys,fir,es,self.hist.ravel()
    def arrays(self):return dict(hist=self.hist,filters=self.filters,h=self.h,codes=np.array(self.codes,np.int64),tick=np.array([self.t],np.int64),changed=self.changed)
    def inference_bytes(self,name):
        if name=='ZERO':return 0
        if name.startswith('STATIC'):return 8
        if name.startswith('SUFFIX'):return 8*8
        if name.startswith('FIR'):return 8*4*4+8*4*4 # last8 float32, filters float64
        if name.startswith('ESN'):return self.A.nbytes+self.B.nbytes+self.h.nbytes
        return self.hist.nbytes

class Zero:
    def predict(self,f):return (0.,0.)
    def update(self,f,j,y):pass
    def arrays(self):return {}

class Table:
    def __init__(self,suffix,lam):self.suffix=suffix;self.lam=lam;self.clock=[0,0];self.tables=[{},{}]
    def _keys(self,f):return f[0] if self.suffix else f[0][:1]
    def _estimate(self,j,k):
        n,s,m,last=self.tables[j].get(k,(0,0.,0.,0));d=self.lam**(self.clock[j]-last);return n,s*d/(1.+m*d)
    def predict(self,f):
        ans=[];keys=self._keys(f)
        for j in (0,1):
            if self.suffix:
                ans.append(next((v for k in reversed(keys) for n,v in [self._estimate(j,k)] if n>=4),self._estimate(j,0)[1]))
            else:ans.append(self._estimate(j,keys[0])[1])
        return ans
    def update(self,f,j,y):
        self.clock[j]+=1;t=self.clock[j];keys=self._keys(f)+([0] if self.suffix else [])
        for k in keys:
            n,s,m,last=self.tables[j].get(k,(0,0.,0.,0));d=self.lam**(t-last);self.tables[j][k]=(n+1,s*d+y,m*d+1,t)
    def arrays(self):
        # All keys are <2**53 and counts <=8192, exact in float64; no pickles.
        return dict(clock=np.array(self.clock,np.int64),**{f'table{j}':np.array([(k,*v) for k,v in sorted(t.items())],np.float64).reshape(-1,5) for j,t in enumerate(self.tables)})
    def extra_python_bytes(self):return sum(sys.getsizeof(t)+sum(sys.getsizeof(k)+sys.getsizeof(v)+sum(sys.getsizeof(e) for e in v) for k,v in t.items()) for t in self.tables)

class RLS:
    def __init__(self,esn,lam):
        self.esn=esn;self.lam=lam;d=33 if esn else 69;self.w=np.zeros((2,d));self.P=np.tile(np.eye(d)*10,(2,1,1));self.n=np.zeros(2,np.int64)
    def feature(self,f):return f[2 if self.esn else 1]
    def predict(self,f):return np.clip(self.w@self.feature(f),-1.,1.)
    def update(self,f,j,y):
        x=self.feature(f);p=self.P[j];v=p@x;k=v/(self.lam+x@v);self.w[j]+=k*(y-self.w[j]@x);p=(p-np.outer(k,v))/self.lam;self.P[j]=(p+p.T)*.5;self.n[j]+=1
    def arrays(self):return dict(w=self.w,P=self.P,n=self.n)

class KNN:
    def __init__(self,reservoir,rng):
        self.reservoir=reservoir;self.rng=rng;self.x=np.zeros((2,512,128),np.float32);self.y=np.zeros((2,512));self.ts=np.zeros((2,512),np.int64);self.norm=np.zeros((2,512),np.float32);self.n=np.zeros(2,np.int64)
    def predict(self,f):
        x=f[3];xx=x@x;out=[]
        for j in (0,1):
            n=min(int(self.n[j]),512)
            if not n:out.append(0.);continue
            dist=self.norm[j,:n]+xx-2*(self.x[j,:n]@x) # all integer-valued terms, exact float32
            assert np.min(dist)>=0
            idx=np.lexsort((self.ts[j,:n],dist))[:8];out.append(float(np.mean(self.y[j,idx])))
        return out
    def update(self,f,j,y):
        n=int(self.n[j]);self.n[j]+=1
        if n<512:i=n
        elif self.reservoir:
            i=int(self.rng[j].integers(0,n+1));
            if i>=512:return
        else:i=n%512
        x=f[3];self.x[j,i]=x;self.y[j,i]=y;self.ts[j,i]=n+1;self.norm[j,i]=x@x
    def arrays(self):
        out=dict(n=self.n)
        for j in (0,1):
            n=min(int(self.n[j]),512);out.update({f'x{j}':self.x[j,:n],f'y{j}':self.y[j,:n],f'ts{j}':self.ts[j,:n],f'norm{j}':self.norm[j,:n]})
            if self.reservoir:out[f'rng{j}']=np.frombuffer(jb(self.rng[j].bit_generator.state),dtype=np.uint8)
        return out
    def allocated(self):return self.x.nbytes+self.y.nbytes+self.ts.nbytes+self.norm.nbytes+self.n.nbytes

def models(r):
    return dict(zip(ARMS,[Zero(),Table(False,1.),Table(False,LAM),Table(True,1.),Table(True,LAM),RLS(False,1.),RLS(False,LAM),RLS(True,1.),RLS(True,LAM),KNN(True,[r[6],r[7]]),KNN(False,None)]))

def snapshot(st,label,f,agents,cost):
    ans={'infer':st.group(label+'/infer',f.arrays()),'learning':{},'tick':f.t,'changed':f.changed.tolist()}
    for n,a in agents.items():
        d=a.arrays();ans['learning'][n]=st.group(label+'/'+n,d)
        nbytes=sum(v.nbytes for v in d.values());allocated=a.allocated() if isinstance(a,KNN) else nbytes
        cost[n]['max_serialized_learning_bytes']=max(cost[n]['max_serialized_learning_bytes'],nbytes)
        cost[n]['max_allocated_array_bytes']=max(cost[n]['max_allocated_array_bytes'],allocated)
        cost[n]['inference_bytes']=f.inference_bytes(n)
        if isinstance(a,Table):cost[n]['max_python_table_bytes_estimate']=max(cost[n].get('max_python_table_bytes_estimate',0),a.extra_python_bytes())
    return ans

def assert_n(a,b,n):
    assert a['learning']==b['learning'] and b['tick']-a['tick']==n
    assert a['infer']!=b['infer'] and all(y>x for x,y in zip(a['changed'],b['changed']))

def step(f,agents,x,observed,cost,learn=True):
    # observed is a callback or a fixture tuple. Invoke callback only after predictions.
    t=time.perf_counter();ft=f.step(x);cost['_shared_features_seconds']+=time.perf_counter()-t
    pred=np.empty((len(ARMS),2))
    for k,(n,a) in enumerate(agents.items()):
        t=time.perf_counter();pred[k]=a.predict(ft);cost[n]['predict_seconds']+=time.perf_counter()-t
    observed=observed() if callable(observed) else observed
    if observed is not None and learn:
        j,y=observed
        for n,a in agents.items():
            t=time.perf_counter();a.update(ft,j,y);cost[n]['update_seconds']+=time.perf_counter()-t;cost[n]['events']+=1
    return pred

def cost_init():return {**{n:dict(predict_seconds=0.,update_seconds=0.,events=0,max_serialized_learning_bytes=0,max_allocated_array_bytes=0,inference_bytes=0) for n in ARMS},'_shared_features_seconds':0.}

def observe(mask,y,i):return None if mask[i]==-1 else (int(mask[i]),float(y[i,int(mask[i])]))

def run_segment(f,agents,x,y,mask,cost,deadline,learn=True):
    out=np.empty((len(ARMS),len(x),2))
    for i,xi in enumerate(x):
        # No target passed until after input features and predictions.
        # step's observed tuple is isolated from all prediction calls by construction.
        out[:,i]=step(f,agents,xi,lambda:observe(mask,y,i),cost,learn)
        if i%128==0:guard(deadline)
    return out

def pred_probe(st,label,f,agents,x,A,B,C,z0,eps,cost,deadline):
    f2=copy.deepcopy(f);a2=copy.deepcopy(agents);pre=snapshot(st,label+'/pre',f2,a2,cost)
    z,mu=teacher(x,A,B,C,z0);y=mu+eps;pred=run_segment(f2,a2,x,y,np.full(len(x),-1,np.int8),cost,deadline)
    post=snapshot(st,label+'/post',f2,a2,cost);assert_n(pre,post,len(x));return pred,y,mu

def add_predictions(st,p,pred):
    for k,n in enumerate(ARMS):
        for j in (0,1):st.add(f'{p}/{n}/{j}',pred[k,:,j])

def mse(p,y):return float(np.mean((p-y)**2))
def rm(m,z):return m/(z+1e-12)

def metrics(get):
    # get only archived arrays; no training, no hidden state used by agents.
    clean=get('tape/clean');shift=get('tape/shifted');out=get('tape/outlier');mu=get('tape/mu');eps=get('tape/eps');target={'CLEAN':clean[FORK:],'SHIFT':shift[FORK:],'OUTLIER':out[FORK:],'FROZEN':shift[FORK:]}
    z1=mse(0,clean[N1,0]);z2=mse(0,clean[N2,1]);z2u=mse(0,clean[N2,0]);o1=mse(mu[N1,0],clean[N1,0]);o2=mse(mu[N2,1],clean[N2,1]);s1=mse(get('prefix/STATIC-RECENT/0')[N1],clean[N1,0]);s2=mse(get('prefix/STATIC-RECENT/1')[N2],clean[N2,1]);chg=mse(mu[FORK:7168,2],mu[FORK:7168,1]);assert shift[FORK,1]==out[FORK,1]
    opp={'U_signal':z1-.02,'V_signal':z2-.02,'U_oracle_abs':s1-o1-.005,'V_oracle_abs':s2-o2-.005,'U_oracle_rel':.8*s1-o1,'V_oracle_rel':.8*s2-o2,'V_change':chg-.02}
    op=all(v>=0 for v in opp.values());res={}
    for name in ARMS:
        a=get('prefix/'+name+'/0');b=get('prefix/'+name+'/1');u1=mse(a[N1],clean[N1,0]);u2=mse(a[N2],clean[N2,0]);v2=mse(b[N2],clean[N2,1]);ru1=rm(u1,z1);ru2=rm(u2,z2u);rv2=rm(v2,z2)
        m={'A_U_last512':mse(a[1536:2048],clean[1536:2048,0]),'N1_U':u1,'B_V_last512':mse(b[4096:4608],clean[4096:4608,1]),'N2_U':u2,'N2_V':v2,'rN1_U':ru1,'rN2_U':ru2,'rN2_V':rv2}
        g={'acquire_U':.5-ru1,'acquire_V':.5-rv2,'preserve_U_N2_abs':.65-ru2,'preserve_U_N2_rel':ru1+.15-ru2}
        for br in BRANCHES:
            y=target[br];pu=get(br+'/'+name+'/0');pv=get(br+'/'+name+'/1');u=mse(pu[N3],y[N3,0]);v=mse(pv[N3],y[N3,1]);ru=rm(u,mse(0,y[N3,0]));rv=rm(v,mse(0,y[N3,1]));m.update({f'{br}_N3_oracle_U':mse(mu[7168:,0],y[N3,0]),f'{br}_N3_oracle_V':mse(mu[7168:,2 if br in ('SHIFT','FROZEN') else 1],y[N3,1]),f'{br}_N3_zero_U':mse(0,y[N3,0]),f'{br}_N3_zero_V':mse(0,y[N3,1]),f'{br}_N3_U':u,f'{br}_N3_V':v,f'{br}_rN3_U':ru,f'{br}_rN3_V':rv,f'{br}_C_V_first128':mse(pv[:128],y[:128,1]),f'{br}_C_V_last512':mse(pv[1536:2048],y[1536:2048,1]),f'{br}_C_U_first128':mse(pu[:128],y[:128,0]),f'{br}_C_U_last512':mse(pu[1536:2048],y[1536:2048,0])})
            # latency descriptive: first nonoverlapping 128-block ending with rMSE<=.65
            m[f'{br}_latency_block_end']=next((i+128 for i in range(0,2048,128) if rm(mse(pv[i:i+128],y[i:i+128,1]),mse(0,y[i:i+128,1]))<=.65),None)
            if br!='FROZEN':g[f'preserve_U_{br}_abs']=.65-ru;g[f'preserve_U_{br}_rel']=ru1+.15-ru
            if br in ('CLEAN','OUTLIER'):g[f'preserve_V_{br}_abs']=.65-rv;g[f'preserve_V_{br}_rel']=rv2+.15-rv
            if br=='SHIFT':g['revise_V_abs']=.65-rv
        gain=m['FROZEN_N3_V']-m['SHIFT_N3_V'];g.update(revision_abs=gain-.005,revision_rel=gain-.2*m['FROZEN_N3_V'],false_revision=.005-(m['OUTLIER_N3_V']-m['CLEAN_N3_V']))
        for pr in ('N2','CLEAN','SHIFT','OUTLIER','FROZEN'):
            y=get('probe/'+pr+'/y');oracle=get('probe/'+pr+'/mu')
            for j in (0,1):
                m[f'probe_{pr}_{j}']=mse(get('probe/'+pr+'/'+name+'/'+str(j)),y[:,j]);m[f'probe_{pr}_oracle_{j}']=mse(oracle[:,j],y[:,j]);m[f'probe_{pr}_zero_{j}']=mse(0,y[:,j])
        res[name]=dict(metrics=m,margins=g,hit=bool(op and all(v>=0 for v in g.values())))
    return dict(opportunity=bool(op),opportunity_margins=opp,opportunity_raw=dict(zero_U=z1,zero_V=z2,oracle_U=o1,oracle_V=o2,static_U=s1,static_V=s2,change=chg),arms=res)

def world(seed,r,tape,output,deadline):
    start=time.monotonic();st=Store();cost=cost_init();A,B,C=tape['A'],tape['B'],tape['C'];esA=.75*orth(r[5],32);esB=r[5].uniform(-.7,.7,(32,4));st.add('esn/A',esA);st.add('esn/B',esB)
    for k,v in tape.items():st.add('tape/'+k,v)
    f=Features(esA,esB);agents=models(r);s={};prefix=[];p=0
    for end,label in ((2048,'A'),(2560,'N1'),(4608,'B'),(5120,'N2')):
        prefix.append(run_segment(f,agents,tape['x'][p:end],tape['clean'][p:end],tape['mask'][p:end],cost,deadline));s[label]=snapshot(st,label,f,agents,cost);p=end
    assert_n(s['A'],s['N1'],512);assert_n(s['B'],s['N2'],512)
    add_predictions(st,'prefix',np.concatenate(prefix,axis=1));del prefix
    pred,y,mu=pred_probe(st,'probe/N2',f,agents,tape['px'][0],A,B,C[:2],tape['z'][FORK-1],tape['pe'][0],cost,deadline);add_predictions(st,'probe/N2',pred);st.add('probe/N2/y',y);st.add('probe/N2/mu',mu)
    branch_targets={'CLEAN':tape['clean'],'SHIFT':tape['shifted'],'OUTLIER':tape['outlier'],'FROZEN':tape['shifted']}
    for br,y in branch_targets.items():
        f2=copy.deepcopy(f);a2=copy.deepcopy(agents);pre=snapshot(st,br+'/fork',f2,a2,cost);assert pre==s['N2'];
        cp=run_segment(f2,a2,tape['x'][FORK:7168],y[FORK:7168],tape['mask'][FORK:7168],cost,deadline,learn=br!='FROZEN');s[br+'_C']=snapshot(st,br+'/C',f2,a2,cost)
        npred=run_segment(f2,a2,tape['x'][7168:],y[7168:],tape['mask'][7168:],cost,deadline);s[br+'_N3']=snapshot(st,br+'/N3',f2,a2,cost);assert_n(s[br+'_C'],s[br+'_N3'],1024)
        if br=='FROZEN':assert s[br+'_C']['learning']==s['N2']['learning']
        add_predictions(st,br,np.concatenate((cp,npred),axis=1));c=C[[0,2]] if br in ('SHIFT','FROZEN') else C[:2]
        pred,py,mu=pred_probe(st,'probe/'+br,f2,a2,tape['px'][1],A,B,c,tape['z'][-1],tape['pe'][1],cost,deadline);add_predictions(st,'probe/'+br,pred);st.add('probe/'+br+'/y',py);st.add('probe/'+br+'/mu',mu)
    # U learned state is invariant after A, including B and every branch of C.
    def uch(label,name):
        pre=label+'/'+name+'/'
        d={k[len(pre):]:st.arrays[h] for k,h in st.links.items() if k.startswith(pre)}
        return {k:digest(v[:1] if k in ('clock','w','P','n') else v) for k,v in d.items() if k in ('clock','w','P','n','table0','x0','y0','ts0','norm0','rng0')}
    for name in ARMS:
        baseline=uch('A',name)
        for lab in ('N1','B','N2')+tuple(br+'/N3' for br in BRANCHES):assert uch(lab,name)==baseline
        for br in BRANCHES:
            # On identical x and no U labels, predictions U must be equal across C/N3 branches.
            assert np.array_equal(st.arrays[st.links[br+'/'+name+'/0']],st.arrays[st.links['FROZEN/'+name+'/0']])
    for n in ARMS:
        # First C prediction must coincide for all branches before any changed event.
        for j in (0,1):assert all(st.arrays[st.links[br+'/'+n+'/'+str(j)]][0]==st.arrays[st.links['CLEAN/'+n+'/'+str(j)]][0] for br in BRANCHES)
        assert st.arrays[st.links['SHIFT/'+n+'/1']][1]==st.arrays[st.links['OUTLIER/'+n+'/1']][1]
    met=metrics(lambda k:st.arrays[st.links[k]])
    guard(deadline);meta=dict(seed=seed,source_sha256=sha(pathlib.Path(__file__).read_bytes()),metrics=met,checkpoints=s,cost=cost,seconds_before_serialization=time.monotonic()-start,rss=rss(),arms=list(ARMS),branches=list(BRANCHES))
    st.save(output,meta);guard(deadline);return meta

def archive_read(path,check=True):
    with np.load(path,allow_pickle=False) as f:
        meta=json.loads(f['meta'].tobytes());arr={k:f[k] for k in f.files if k!='meta'}
    assert len(arr)==meta['array_count'] and set(arr)==set(meta['links'].values())
    if check:assert all(digest(v)==k for k,v in arr.items())
    met=metrics(lambda k:arr[meta['links'][k]]);assert met==meta['metrics']
    return meta

def aggregate(rows):
    assert [x['seed'] for x in rows]==list(range(91000,91016))
    means=lambda a:{k:float(np.mean([v[k] for v in a])) for k in a[0]}
    def ci(v):
        a=np.array(v);m=float(a.mean());d=2.131449545559323*float(np.std(a,ddof=1))/4;return [m-d,m+d]
    opps=[r['metrics']['opportunity_margins'] for r in rows];om=means(opps);on=sum(r['metrics']['opportunity'] for r in rows);op=on>=12 and all(v>=0 for v in om.values());res={}
    for n in ARMS:
        data=[r['metrics']['arms'][n] for r in rows];gm=means([r['margins'] for r in data]);hits=sum(r['hit'] for r in data);mm=means([{k:v for k,v in r['metrics'].items() if not k.endswith('latency_block_end')} for r in data]);
        contrast=np.array([r['metrics']['FROZEN_N3_V']-r['metrics']['SHIFT_N3_V'] for r in data]);d=2.131449545559323*np.std(contrast,ddof=1)/4
        res[n]=dict(hit_worlds=hits,mean_margins=gm,mean_metrics=mm,pass_joint=bool(op and hits>=12 and all(v>=0 for v in gm.values())),revision_gain_CI95_t=ci(contrast),margin_CI95_t={k:ci([r['margins'][k] for r in data]) for k in gm},max_cost={k:max(r['cost'][n].get(k,0) for r in rows) for k in ('max_serialized_learning_bytes','max_allocated_array_bytes','inference_bytes','max_python_table_bytes_estimate')},seconds=float(sum(r['cost'][n]['predict_seconds']+r['cost'][n]['update_seconds'] for r in rows)))
    passing=[n for n,v in res.items() if v['pass_joint']];return dict(opportunity_worlds=on,opportunity_mean_margins=om,opportunity_CI95_t={k:ci([r[k] for r in opps]) for k in om},opportunity_pass=bool(op),arms=res,passing=passing,decision='STOP_NO_OPPORTUNITY' if not op else 'STOP_REFERENCE_SUFFICIENT' if passing else 'INCONCLUSIVE_FEASIBILITY')

def fixture(deadline):
    # Deterministic arithmetic and stream-layout fixture; no campaign seed.
    cases=[]
    esA=np.eye(32)*.75;esB=np.zeros((32,4));esB[:4]=np.eye(4)*.3;f=Features(esA,esB)
    x=np.array([1,-1,0,0],np.float32);ft=f.step(x);assert ft[1].shape==(69,) and ft[2].shape==(33,);assert ft[1][1]==1 and ft[1][2]==-1;cases.append('feature_layout')
    for lam in (1.,LAM):
        r=RLS(False,lam);X=[];Y=[]
        for i in range(17):
            z=np.arange(69,dtype=float);z=np.sin((i+1)*(z+1))*.1;z[0]=1.;y=math.cos(i);ft0=([],z,None,None);r.update(ft0,0,y);X.append(z);Y.append(y)
        X=np.array(X);Y=np.array(Y);w=lam**np.arange(len(Y)-1,-1,-1);P=np.linalg.inv(X.T@(w[:,None]*X)+.1*lam**len(Y)*np.eye(69));assert np.allclose(r.P[0],P,atol=1e-8,rtol=1e-9) and np.allclose(r.w[0],P@X.T@(w*Y),atol=1e-9);assert np.array_equal(r.w[1],np.zeros(69));cases.append('RLS_batch_'+str(lam))
        tab=Table(True,lam);vals=[]
        for i in range(12):
            keys=[81+40,81**2+3];tf=(keys,None,None,None);y=(i-5)/10;tab.update(tf,0,y);vals.append(y)
            w=lam**np.arange(len(vals)-1,-1,-1);expected=float(w@vals/(1+w.sum()));assert abs(tab.predict(tf)[0]-(expected if i>=3 else expected))<1e-12
        before=digest(tab.arrays()['table0']);tab.update(([82],None,None,None),1,.3);assert before==digest(tab.arrays()['table0']);assert tab.predict(([82],None,None,None))[1]==.3/2;cases.append('table_lazy_'+str(lam))
    # FIFO, reservoir Algorithm R with injected deterministic index stream, stable ties.
    class Stub:
        def __init__(self):self.a=[0,512,1];self.i=0
        def integers(self,lo,hi):v=self.a[self.i];self.i+=1;assert lo<=v<hi;return v
    kn=KNN(False,None);kr=KNN(True,[Stub(),Stub()]);z=np.zeros(128,np.float32);kf=([],None,None,z)
    for i in range(515):kn.update(kf,0,float(i));kr.update(kf,0,float(i))
    assert kn.n[0]==515 and kn.ts[0,0]==513 and kn.ts[0,1]==514 and kn.ts[0,2]==515
    assert kr.ts[0,0]==513 and kr.ts[0,1]==515 and kr.n[0]==515
    assert kn.predict(kf)[0]==np.mean(np.arange(3,11)) and kr.predict(kf)[0]==np.mean(np.arange(2,10));cases.append('KNN_FIFO_RES_ties')
    # Predict before feedback; learning invariant under no feedback and masks, clone counterfactual.
    # Use actual full set with deterministic RNG only in fixture, no world seed.
    rng=[None]*6+[np.random.Generator(np.random.PCG64(np.random.SeedSequence([0xA3,2,0]))),np.random.Generator(np.random.PCG64(np.random.SeedSequence([0xA3,2,1])))];agents=models(rng);st=Store();cost=cost_init();f=Features(esA,esB)
    p=step(f,agents,x,(0,.5),cost);assert np.all(p==0);assert agents['STATIC'].predict(f.step(x))[0]==.25
    cp=copy.deepcopy(agents);ff=copy.deepcopy(f);s1=snapshot(st,'start',f,agents,cost)
    for i in range(40):step(f,agents,np.roll(x,i%4),None,cost)
    s2=snapshot(st,'end',f,agents,cost);assert_n(s1,s2,40);assert snapshot(st,'clone',ff,cp,cost)==s1;cases.append('pre_event_mask_noreset_clone')
    assert mse(np.array([0.,.5]),np.array([1.,0.]))==.625 and abs(rm(.1,.2)-.5)<1e-10;cases.append('manual_metrics')
    # Full-length deterministic fixture tape (no campaign RNG); exercise all arms and branches.
    g=np.arange(T)%2;xx=np.zeros((T,4),np.float32);xx[np.arange(T),2*g]=np.where((np.arange(T)//2)%2,1,-1);xx[np.arange(T),2*g+1]=np.where((np.arange(T)//4)%2,1,-1)
    aa=np.eye(4)*.75;bb=np.eye(4)*.4;cc=np.array([[1.,0,0,0],[0,0,1.,0],[0,0,-1.,0]]);zz,mm=teacher(xx,aa,bb,cc,np.zeros(4));ep=np.zeros((T,2));cl=mm[:,:2];sh=cl.copy();sh[FORK:,1]=mm[FORK:,2];ou=cl.copy();ou[FORK,1]=sh[FORK,1];mask=np.full(T,-1,np.int8);mask[:2048]=0;mask[2560:4608]=1;mask[FORK:7168]=1
    cases.append('mask_shift_outlier')
    # Benchmark a full-size sequence using deterministic, varied inputs and literal noncampaign RNG state;
    # no scientific aggregate or data-dependent tuning. Same operation counts and worst-case table keys.
    # Fixture seed namespace uses explicit entropy tuple, not campaign integer seeds.
    r=[np.random.Generator(np.random.PCG64(np.random.SeedSequence([0xA3,0xF17,i]))) for i in range(8)]
    # deterministic tape from arithmetic counter (distinct windows); no campaign sampling.
    n=np.arange(T,dtype=np.uint64);h=(n*0x9e3779b97f4a7c15)^(n>>np.uint64(3));gg=((h>>np.uint64(11))&1).astype(int);xx=np.zeros((T,4),np.float32);xx[np.arange(T),2*gg]=1-2*((h>>np.uint64(19))&1).astype(int);xx[np.arange(T),2*gg+1]=1-2*((h>>np.uint64(31))&1).astype(int)
    zz,mm=teacher(xx,aa,bb,cc,np.zeros(4));cl=mm[:,:2];sh=cl.copy();sh[FORK:,1]=mm[FORK:,2];ou=cl.copy();ou[FORK,1]=sh[FORK,1]
    px=np.tile(np.array([[[1.,-1.,1.,-1.]]],np.float32),(2,NPROBE,1));pe=np.zeros((2,NPROBE,2));tape=dict(A=aa,B=bb,C=cc,x=xx,z=zz,mu=mm,eps=ep,clean=cl,shifted=sh,outlier=ou,mask=mask,px=px,pe=pe)
    return cases,r,tape

def encode_parts(path,root):
    b=path.read_bytes();s=base64.b64encode(b).decode();size=798720 # 195 lines, 599040 raw bytes
    parts=[];lines=[]
    for i in range(0,len(s),size):
        c=s[i:i+size];raw=base64.b64decode(c);parts.append(dict(index=i//size,bytes=len(raw),sha256=sha(raw),blob=gitblob(raw),start_line=len(lines)+1,lines=math.ceil(len(c)/4096)));lines.extend(c[j:j+4096] for j in range(0,len(c),4096))
    transport=root/(path.stem+'_transport.txt');transport.write_text('\n'.join(lines)+'\n');return dict(file=path.name,bytes=len(b),sha256=sha(b),parts=parts,transport=transport.name,transport_bytes=transport.stat().st_size)

def run(args):
    root=pathlib.Path(args.root);root.mkdir(parents=True,exist_ok=True);start=time.monotonic();deadline=start+CAP-args.prior;guard(deadline)
    if args.mode=='fixture':
        cases,r,tape=fixture(deadline);p=root/'fixture_instrument.npz';assert not p.exists();t=time.monotonic();meta=world(-1,r,tape,p,deadline);verified=archive_read(p);assert verified['seed']==-1;manifest=encode_parts(p,root);guard(deadline);elapsed=time.monotonic()-start;report=dict(cases=cases+['full_length_all_arms_branches','archive_read_hash_and_metrics','base64_parts'],passed=True,fixture_world_seconds=time.monotonic()-t,seconds=elapsed,rss_bytes=rss(),manifest=manifest,source_sha256=sha(pathlib.Path(__file__).read_bytes()),numpy=np.__version__,python=sys.version,threadpools=threadpool_info());write(root/'fixture_report.json',report);print(json.dumps(report));return
    if args.mode=='world':
        assert args.seed in range(91000,91016);p=root/f'world_{args.seed}.npz';assert not p.exists();r=streams(args.seed);tape=make_tape(r);meta=world(args.seed,r,tape,p,deadline);verified=archive_read(p);assert verified['seed']==args.seed;manifest=encode_parts(p,root);guard(deadline);report=dict(seed=args.seed,seconds=time.monotonic()-start,rss_bytes=rss(),manifest=manifest,metrics=meta['metrics'],cost=meta['cost'],array_count=verified['array_count'],source_sha256=meta['source_sha256']);write(root/f'world_{args.seed}_report.json',report);print(json.dumps({k:v for k,v in report.items() if k not in ('metrics','cost')}));return
    rows=[]
    for seed in range(91000,91016):
        guard(deadline);meta=archive_read(root/f'world_{seed}.npz');assert meta['seed']==seed;rows.append(meta)
    res=aggregate(rows);guard(deadline);res.update(seconds=time.monotonic()-start,rss_bytes=rss(),source_sha256=sha(pathlib.Path(__file__).read_bytes()),rows=[dict(seed=r['seed'],metrics=r['metrics'],cost=r['cost']) for r in rows]);write(root/'summary.json',res);print(json.dumps({k:v for k,v in res.items() if k not in ('arms','rows')}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['fixture','world','aggregate']);p.add_argument('--root',required=True);p.add_argument('--prior',type=float,required=True);p.add_argument('--seed',type=int);run(p.parse_args())
