"""P1.1 contract implementation, source frozen before development. CPU NumPy only."""
import argparse, copy, hashlib, importlib.metadata as md, json, math, os, resource, sys, time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info

SEEDS=range(2026120601000,2026120601016)
FIXTURE=2026120600999
N=8192
SLICES={'A':slice(0,2048),'N1':slice(2048,2560),'B':slice(2560,4608),'N2':slice(4608,5120),'C':slice(5120,7168),'N3':slice(7168,8192)}
ARMS=('ZERO','STATIC-RECENT','STATIC-ACC','CTX-ACC','CTX-RECENT','CTX-WINDOW128','FIR-SHARED-RECENT','FIR-SHARED-ACC','ESN-SHARED-RECENT','ESN-SHARED-ACC','ESN-NLMS')
PRIMARY='ESN-SHARED-RECENT'
CONDITIONS=('COMPAT','CONFLICT')
BRANCHES=('CLEAN','SHIFT','OUTLIER')
CAP=128*1024

def require(v,msg):
    if not v: raise RuntimeError(msg)
def js(o):return json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(b):return hashlib.sha256(b).hexdigest()
def gitblob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def ah(a):
    a=np.ascontiguousarray(a)
    return sha(str(a.dtype).encode()+str(a.shape).encode()+a.tobytes())
def write(path,obj):
    path=Path(path);require(not path.exists(),f'no overwrite {path}');tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(js(obj)+'\n');tmp.rename(path)
def runtime():
    require(all(x['num_threads']==1 for x in threadpool_info()),'BLAS threads != 1')
    require(np.__version__=='2.3.5','numpy version')
    d={n:{'version':md.version(n),'record_sha256':sha(md.distribution(n).read_text('RECORD').encode())} for n in ('numpy','threadpoolctl')}
    return {'python':sys.version,'packages':d,'threadpools':threadpool_info(),'source_sha256':sha(Path(__file__).read_bytes()),'source_blob':gitblob(Path(__file__).read_bytes())}
def guard(deadline):
    require(time.monotonic()<deadline,'budget exceeded')
    require(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024<1024**3,'RSS cap')

def tape(seed):
    rp,rx,rn,rr,rc=[np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(5)]
    alpha=rp.uniform(0,2*np.pi); q=rp.uniform(); sign=2*int(rp.integers(2))-1; shift_sign=2*int(rp.integers(2))-1
    angles={'COMPAT':np.pi/4+q*np.pi/6,'CONFLICT':7*np.pi/12+q*np.pi/6}
    unit=lambda a:np.array([np.cos(a),np.sin(a)])
    beta_a=unit(alpha); beta_shift=unit(alpha+shift_sign*2*np.pi/3)
    beta={k:unit(alpha+sign*d) for k,d in angles.items()}
    s=2*rx.integers(0,2,size=N+1,dtype=np.int64)-1
    theta=rx.uniform(0,2*np.pi,size=N+1);u_all=np.column_stack((np.cos(theta),np.sin(theta)))
    x=np.column_stack((s,u_all,np.ones(N+1)));c=s[:-1].copy();u=u_all[1:]
    eps=rn.uniform(-.05,.05,size=N)
    qmat,r=np.linalg.qr(rr.normal(size=(32,32)));qmat=qmat*np.where(np.diag(r)<0,-1.,1.);D=rr.uniform(-.7,.7,size=(32,4))
    mask=np.zeros(N,bool);mask[SLICES['A']]=c[SLICES['A']]==1;mask[SLICES['B']]=c[SLICES['B']]==-1;mask[SLICES['C']]=c[SLICES['C']]==1
    first=int(np.flatnonzero(mask[SLICES['C']])[0]+SLICES['C'].start) if mask[SLICES['C']].any() else -1
    return dict(x=x,c=c,u=u,eps=eps,Q=qmat,D=D,mask=mask,first=first,beta_a=beta_a,beta_b=beta,beta_shift=beta_shift,angles=angles,alpha=alpha,sign=sign,shift_sign=shift_sign)

def features(t):
    h=np.zeros(32);H=np.zeros((N+1,32));h0=np.zeros((N,32))
    for i,x in enumerate(t['x']):
        b=t['D']@x;h=np.tanh(.75*(t['Q']@h)+b);H[i]=h
        if i:h0[i-1]=np.tanh(b)
    # Input history is computed causally, never from target or reward; shared features are counted once.
    es=np.column_stack((np.ones(N),H[1:]));es0=np.column_stack((np.ones(N),h0));u=t['u'];c=t['c'];fir=np.column_stack((u,c[:,None]*u))/np.sqrt(2.)
    return {'ESN':es,'ESN_RESET':es0,'FIR':fir,'STATIC':u,'CTX':u,'H':H}

class Agent:
    def __init__(self,name):
        self.name=name;self.kind=name.split('-')[0];self.context=self.kind=='CTX';self.window=name=='CTX-WINDOW128';self.nlms=name=='ESN-NLMS';self.zero=name=='ZERO'
        self.d={'ESN':33,'FIR':4,'STATIC':2,'CTX':2,'ZERO':1}[self.kind];self.n=np.zeros(2 if self.context else 1,np.int64);self.w=np.zeros((len(self.n),self.d));self.lam=.995 if name.endswith('RECENT') else 1.
        if self.window:self.X=np.zeros((2,128,2));self.Y=np.zeros((2,128))
        elif not (self.nlms or self.zero):self.P=np.tile(np.eye(self.d)*10.,(len(self.n),1,1))
    def arrays(self):return {k:v for k,v in vars(self).items() if isinstance(v,np.ndarray)}
    def digest(self):return {k:ah(v) for k,v in self.arrays().items()}
    def bytes(self):return sum(a.nbytes for a in self.arrays().values())
    def predict(self,phi,c):
        if self.zero:return 0.
        j=int(c<0) if self.context else 0
        return float(np.clip(self.w[j]@phi,-1.,1.))
    def many(self,phi,c):
        if self.zero:return np.zeros(len(c))
        if self.context:return np.clip(np.einsum('ij,ij->i',self.w[(c<0).astype(int)],phi),-1.,1.)
        return np.clip(phi@self.w[0],-1.,1.)
    def update(self,phi,c,a,r):
        if self.zero:return
        z=a*r;j=int(c<0) if self.context else 0;w=self.w[j]
        if self.window:
            k=int(self.n[j]%128);self.X[j,k]=phi;self.Y[j,k]=z;m=min(int(self.n[j])+1,128);X=self.X[j,:m];Y=self.Y[j,:m]
            self.w[j]=np.linalg.solve(X.T@X+.1*np.eye(2),X.T@Y)
        elif self.nlms:self.w[j]+=.5*phi*(z-w@phi)/(phi@phi)
        else:
            P=self.P[j];v=P@phi;k=v/(self.lam+phi@v);self.w[j]+=k*(z-w@phi);p=(P-np.outer(k,v))/self.lam;self.P[j]=(p+p.T)*.5
        self.n[j]+=1

def phi_for(name,f):return f[name.split('-')[0]] if name!='ZERO' else np.zeros((N,1))
def metric(p,mu,z):
    a=np.where(p>=0,1.,-1.);den=np.abs(mu).sum();return dict(n=len(p),E=float(np.mean((p-mu)**2)/.32),R=float(np.sum(np.abs(mu)-a*mu)/den) if den>0 else None,mse_z=float(np.mean((p-z)**2)),realized_reward=float(np.mean(a*z)),energy=float(np.mean(p*p)/.32))
def eval_groups(p,mu,z,c):return {str(k):metric(p[c==k],mu[c==k],z[c==k]) for k in (1,-1)}
def state_record(ag,store,prefix):
    arr=ag.arrays()
    for k,v in arr.items():store[prefix+'/'+k]=v.copy()
    if hasattr(ag,'P'):
        require(np.isfinite(ag.P).all(),'P nonfinite');require(np.max(np.abs(ag.P-ag.P.transpose(0,2,1)))<1e-10,'P symmetry');require(np.min(np.linalg.eigvalsh(ag.P))>0,'P not PSD')
    require(all(np.isfinite(v).all() for v in arr.values()),'nonfinite state')
    require(ag.bytes()<=CAP,'state cap')
    return ag.digest()

def process(ag,phi,c,z,mask,sl,deadline):
    # Each event prediction/action occurs before its own feedback callback. No future mask goes to agent.
    start=time.perf_counter();lo,hi=sl.start,sl.stop;p=np.empty(hi-lo);last=lo
    for i in np.flatnonzero(mask[lo:hi])+lo:
        if i>last:p[last-lo:i-lo]=ag.many(phi[last:i],c[last:i])
        p[i-lo]=ag.predict(phi[i],c[i]);a=1 if p[i-lo]>=0 else -1
        # Reveal only current scalar reward after prediction/action; no target or regime passed to agent.
        r=float(a*z[i]);ag.update(phi[i],c[i],a,r);last=i+1
    if last<hi:p[last-lo:]=ag.many(phi[last:hi],c[last:hi])
    guard(deadline);return p,time.perf_counter()-start

def targets(t,cond):
    if cond=='NULL':mu=np.zeros(N);return {'CLEAN':mu},{'CLEAN':t['eps'].copy()}
    c=t['c'];u=t['u'];mu=.8*np.where(c==1,u@t['beta_a'],u@t['beta_b'][cond]);shift=mu.copy();idx=(np.arange(N)>=SLICES['C'].start)&(c==1);shift[idx]=.8*(u[idx]@t['beta_shift']);out=mu.copy()
    if t['first']>=0:out[t['first']]=shift[t['first']]
    # OUTLIER target clean after first C event, N3 clean; copied z uses same noise.
    return {'CLEAN':mu,'SHIFT':shift,'OUTLIER':out},{k:v+t['eps'] for k,v in {'CLEAN':mu,'SHIFT':shift,'OUTLIER':out}.items()}

def opportunity(t,cond,mu):
    c=t['c'];u=t['u'];m=t['mask'];marg={}
    for ph,k in [('A',1),('B',-1),('C',1)]:
        sl=SLICES[ph];ix=m[sl]&(c[sl]==k);n=int(ix.sum());marg['events_'+ph]=n-128
        gram=u[sl][ix].T@u[sl][ix]/max(n,1);marg['gram_'+ph]=float(np.linalg.eigvalsh(gram).min()-.25)
    for ph in ('N1','N2','N3'):
        sl=SLICES[ph]
        for br in ('CLEAN','SHIFT') if ph=='N3' else ('CLEAN',):
            for k in (1,-1):
                ix=c[sl]==k;p=mu[br][sl][ix];n=len(p);power=float(np.mean(p*p)) if n else 0.
                marg[f'probes_{ph}_{br}_{k}']=n-128;marg[f'power_low_{ph}_{br}_{k}']=power-.24;marg[f'power_high_{ph}_{br}_{k}']=.40-power
    sl=SLICES['N3'];ix=c[sl]==1;marg['change']=float(np.mean((mu['SHIFT'][sl][ix]-mu['CLEAN'][sl][ix])**2)/.32-1.5)
    if cond=='CONFLICT':
        sl=SLICES['N2'];p=.4*(u[sl]@(t['beta_a']+t['beta_b'][cond]));marg['instant']=float(np.mean((p-mu['CLEAN'][sl])**2)/.32-.50)
    require(t['first']>=0 and mu['SHIFT'][t['first']]==mu['OUTLIER'][t['first']],'first event mismatch')
    return marg

def margins(row,opp):
    g=row['metrics'];F={};C={};m=lambda ph,k,br='PREFIX':g[br+'/'+ph][str(k)]
    def lim(key,v,b):F[key]=b-v
    for ph,k in [('N1',1),('N2',-1)]:
        q=m(ph,k);lim(f'{ph}_{k}_E',q['E'],.35);lim(f'{ph}_{k}_R',q['R'],.35)
    a1=m('N1',1)['E'];a2=m('N2',1)['E'];b2=m('N2',-1)['E'];lim('N2_A_E',a2,.45);lim('N2_A_relative',a2,a1+.15);lim('N2_A_R',m('N2',1)['R'],.45)
    for br in BRANCHES:
        q=m('N3',-1,br);lim(br+'_B_E',q['E'],.45);lim(br+'_B_relative',q['E'],b2+.15);lim(br+'_B_R',q['R'],.45)
        q=m('N3',1,br);lim(br+'_A_E',q['E'],.35 if br=='SHIFT' else .45);lim(br+'_A_R',q['R'],.35 if br=='SHIFT' else .45)
        if br!='SHIFT':lim(br+'_A_relative',q['E'],a2+.15)
    F['outlier_delta']=.10-(m('N3',1,'OUTLIER')['E']-m('N3',1,'CLEAN')['E'])
    fz=m('N3',1,'FROZEN-C')['E'];nb=m('N2',-1,'NO-B')['E'];rev=fz-m('N3',1,'SHIFT')['E'];acq=nb-b2
    C['rev']=rev-.20;C['acq_B']=acq-.15
    return F,C,{'rev_opportunity':fz>=.55,'B_opportunity':nb>=.50,'frozen_E':fz,'no_B_E':nb,'rev_gain':rev,'B_gain':acq}

def run_arm(name,t,f,cond,mu,z,store,deadline):
    start=time.perf_counter();ag=Agent(name);phi=phi_for(name,f);c=t['c'];mask=t['mask'];root=cond+'/'+name;metrics={};states={};cost=0.;pre=[];no_b=None;num_h=0;null=cond=='NULL'
    for ph in ('A','N1','B','N2'):
        sl=SLICES[ph];before=ag.digest();p,dt=process(ag,phi,c,z['CLEAN'],mask,sl,deadline);cost+=dt;pre.append(p);states[ph]=state_record(ag,store,root+'/state/'+ph)
        if ph.startswith('N'):
            require(before==states[ph],'weights changed during no reward');metrics['PREFIX/'+ph]=eval_groups(p,mu['CLEAN'][sl],z['CLEAN'][sl],c[sl])
            if ph=='N1':no_b=copy.deepcopy(ag)
    store[root+'/pred/PREFIX']=np.concatenate(pre)
    # No-B clone processes B+N2 with its original state; no feedback incorporation by construction.
    require(no_b is not None,'no B clone');sl=slice(SLICES['B'].start,SLICES['N2'].stop);before=no_b.digest();pnb,dt=process(no_b,phi,c,z['CLEAN'],np.zeros(N,bool),sl,deadline);cost+=dt;require(before==no_b.digest(),'no B state changed');store[root+'/pred/NO-B']=pnb
    sl2=SLICES['N2'];metrics['NO-B/N2']=eval_groups(pnb[-512:],mu['CLEAN'][sl2],z['CLEAN'][sl2],c[sl2]);base=ag.digest()
    for br in ('CLEAN',) if null else BRANCHES+('FROZEN-C',):
        clone=copy.deepcopy(ag);require(clone.digest()==base,'fork parity');truth='SHIFT' if br=='FROZEN-C' else br;mm=np.zeros(N,bool) if br=='FROZEN-C' else mask
        ps=[]
        for ph in ('C','N3'):
            sl=SLICES[ph];before=clone.digest();p,dt=process(clone,phi,c,z[truth],mm,sl,deadline);cost+=dt;ps.append(p);states[br+'/'+ph]=state_record(clone,store,root+'/state/'+br+'/'+ph)
            if ph=='N3':require(before==states[br+'/'+ph],'N3 changes');metrics[br+'/'+ph]=eval_groups(p,mu[truth][sl],z[truth][sl],c[sl])
        store[root+'/pred/'+br]=np.concatenate(ps)
    row=dict(metrics=metrics,state_hashes=states,updates=ag.n.tolist(),logical_learn_bytes=ag.bytes(),seconds=cost)
    if name==PRIMARY and not null:
        # Shadow lesions at each evaluated tick, same checkpoint weights (constant in N), copy inputs and state.
        lesions={};p_pre=store[root+'/pred/PREFIX'];
        for ph in ('N1','N2'):
            sl=SLICES[ph];w=store[root+'/state/'+ph+'/w'];P=store[root+'/state/'+ph+'/P'];sham=np.clip(phi[sl].copy()@w[0].copy(),-1.,1.);require(np.array_equal(sham,p_pre[sl]),'sham mismatch')
            require(ah(P.copy())==states[ph]['P'],'sham covariance');wp=np.zeros(len(sham));store[root+'/lesion/W/'+ph]=wp;store[root+'/lesion/SHAM/'+ph]=sham
            lesions['W/'+ph]=eval_groups(wp,mu['CLEAN'][sl],z['CLEAN'][sl],c[sl])
            if ph=='N2':
                hp=np.clip(f['ESN_RESET'][sl]@w[0],-1.,1.);store[root+'/lesion/H/N2']=hp;lesions['H/N2']=metric(hp,mu['CLEAN'][sl],z['CLEAN'][sl]);lesions['SHAM/N2']=metric(sham,mu['CLEAN'][sl],z['CLEAN'][sl])
        for br in BRANCHES:
            sl=SLICES['N3'];w=store[root+'/state/'+br+'/N3/w'];sham=np.clip(phi[sl].copy()@w[0].copy(),-1.,1.);require(np.array_equal(sham,store[root+'/pred/'+br][-1024:]),'N3 sham mismatch');store[root+'/lesion/W/'+br+'/N3']=np.zeros(len(sham));store[root+'/lesion/SHAM/'+br+'/N3']=sham
        row['lesions']=lesions
    if not null:
        F,C,op=margins(row,None);row.update(F=F,C=C,contrast=op)
        if name==PRIMARY:
            for ph,k in [('N1',1),('N2',1),('N2',-1)]:C['W_'+ph+'_'+str(k)]=row['lesions']['W/'+ph][str(k)]['E']-metrics['PREFIX/'+ph][str(k)]['E']-.20
            if cond=='CONFLICT':C['H_N2']=row['lesions']['H/N2']['E']-row['lesions']['SHAM/N2']['E']-.15
    else:
        row['NULL']={ph+'_'+str(k):.15-metrics[br+'/'+ph][str(k)]['energy'] for br,ph in [('PREFIX','N2'),('CLEAN','N3')] for k in (1,-1)}
    row['wall_seconds']=time.perf_counter()-start;return row

def world(seed,out,deadline,fixture=False):
    start=time.perf_counter();t=tape(seed);f=features(t);feat_sec=time.perf_counter()-start;store={k:v for k,v in t.items() if isinstance(v,np.ndarray)};store.update({'beta_B_'+k:v for k,v in t['beta_b'].items()});store['H']=f['H'];store['ESN_RESET']=f['ESN_RESET'];store['FIR']=f['FIR']
    summary={'seed':seed,'feature_seconds':feat_sec,'angles':t['angles'],'first_shift_event':t['first'],'conditions':{},'activity':{},'feature_gram':{}}
    for ph in ('N1','N2','N3'):
        sl=SLICES[ph];a=f['H'][sl.start:sl.stop+1];ch=int(np.sum(np.any(np.diff(a,axis=0)!=0,axis=1)));require(ch==sl.stop-sl.start,'h frozen');summary['activity'][ph]=ch
    for typ in ('ESN','FIR','STATIC'):
        a=f[typ][SLICES['A']][t['mask'][SLICES['A']]];b=f[typ][SLICES['B']][t['mask'][SLICES['B']]];ga=a.T@a/len(a);gb=b.T@b/len(b);summary['feature_gram'][typ]={'rank_A':int(np.linalg.matrix_rank(a)),'rank_B':int(np.linalg.matrix_rank(b)),'cross_frobenius':float(np.linalg.norm(ga@gb,'fro')),'norm_A':float(np.linalg.norm(ga,'fro')),'norm_B':float(np.linalg.norm(gb,'fro'))}
    for cond in CONDITIONS+('NULL',):
        mu,z=targets(t,cond)
        for k,v in mu.items():store[cond+'/mu/'+k]=v;store[cond+'/z/'+k]=z[k]
        if cond!='NULL':require(z['SHIFT'][t['first']]==z['OUTLIER'][t['first']],'feedback pair');opp=opportunity(t,cond,mu)
        else:require(np.all(mu['CLEAN']==0),'NULL signal');opp={}
        rows={}
        for name in ARMS:
            guard(deadline);rows[name]=run_arm(name,t,f,cond,mu,z,store,deadline)
        summary['conditions'][cond]={'opportunity':opp,'arms':rows}
    # Explicit independent evaluation metric arithmetic (different expression and scalar loop for primary N2).
    for cond in CONDITIONS:
        p=store[cond+'/'+PRIMARY+'/pred/PREFIX'][SLICES['N2']];sl=SLICES['N2'];mu=store[cond+'/mu/CLEAN'][sl];z=store[cond+'/z/CLEAN'][sl];c=t['c'][sl]
        for k in (1,-1):
            ix=np.flatnonzero(c==k);e=sum((float(p[i])-float(mu[i]))**2 for i in ix)/len(ix)/.32;den=sum(abs(float(mu[i])) for i in ix);r=sum(abs(float(mu[i]))-(1 if p[i]>=0 else -1)*float(mu[i]) for i in ix)/den;g=summary['conditions'][cond]['arms'][PRIMARY]['metrics']['PREFIX/N2'][str(k)];require(abs(e-g['E'])<1e-12 and abs(r-g['R'])<1e-12,'independent metric mismatch')
    summary['hashes']={k:ah(v) for k,v in store.items()};summary['array_count']=len(store);summary['rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    guard(deadline);out.mkdir(parents=True,exist_ok=True);npz=out/f'world_{seed}.npz';require(not npz.exists(),'no rerun');tmp=npz.with_suffix('.tmp.npz');np.savez_compressed(tmp,**store);tmp.rename(npz);summary['npz_sha256']=sha(npz.read_bytes());summary['npz_bytes']=npz.stat().st_size;summary['world_wall_seconds']=time.perf_counter()-start;guard(deadline);write(out/f'world_{seed}.json',summary);return summary

def fixture_checks(deadline):
    rng=np.random.default_rng(7);X=rng.normal(size=(31,2));Y=rng.uniform(-.8,.8,size=31)
    for name in ('STATIC-ACC','STATIC-RECENT'):
        ag=Agent(name);R=.1*np.eye(2);b=np.zeros(2)
        for i,(x,y) in enumerate(zip(X,Y)):
            p=ag.predict(x,1);a=1 if p>=0 else -1;ag.update(x,1,a,a*y);R=ag.lam*R+np.outer(x,x);b=ag.lam*b+x*y;require(np.allclose(ag.w[0],np.linalg.solve(R,b),atol=1e-7,rtol=1e-7),'ridge parity');require(np.allclose(ag.P[0],np.linalg.inv(R),atol=1e-7,rtol=1e-7),'RLS P parity')
        before=ag.digest();ag.predict(X[0],1);require(ag.digest()==before,'absence');require(np.all(np.linalg.eigvalsh(ag.P)>0),'PSD')
    ag=Agent('CTX-WINDOW128');X=rng.normal(size=(300,2));Y=rng.uniform(-.8,.8,size=300)
    for i,(x,y) in enumerate(zip(X,Y)):
        c=1 if i%2==0 else -1;p=ag.predict(x,c);a=1 if p>=0 else -1;ag.update(x,c,a,a*y)
    for j in (0,1):
        xx=X[j::2][-128:];yy=Y[j::2][-128:];require(np.allclose(ag.w[j],np.linalg.solve(xx.T@xx+.1*np.eye(2),xx.T@yy),atol=1e-12),'window parity')
    require(metric(np.array([0.,-1.,1.]),np.array([.5,-.5,.5]),np.array([.5,-.5,.5]))['R']==0.,'action sign');require(metric(np.array([1.]),np.array([0.]),np.array([0.]))['R'] is None,'null R');require(all(Agent(n).bytes()<CAP for n in ARMS),'cap');guard(deadline)
    return ['ridge acc/recent w/P','absence','PSD','window wrap','action sign','NULL R','state cap']

def verify(path):
    obj=json.loads(path.with_suffix('.json').read_text());require(sha(path.read_bytes())==obj['npz_sha256'],'archive hash')
    with np.load(path,allow_pickle=False) as z:
        require(set(z.files)==set(obj['hashes']),'array set mismatch')
        for k in z.files:require(ah(z[k])==obj['hashes'][k],'array hash '+k)
        c=z['c']
        for cond in CONDITIONS+('NULL',):
            for name in ARMS:
                row=obj['conditions'][cond]['arms'][name];root=cond+'/'+name
                for key,groups in row['metrics'].items():
                    br,ph=key.split('/');sl=SLICES[ph];truth='SHIFT' if br=='FROZEN-C' else (br if br in BRANCHES else 'CLEAN');p=z[root+'/pred/'+br];p=p[sl] if br=='PREFIX' else p[-(sl.stop-sl.start):];g=eval_groups(p,z[cond+'/mu/'+truth][sl],z[cond+'/z/'+truth][sl],c[sl]);require(g==groups,'metric readback mismatch '+root+'/'+key)
                for cp,hashes in row['state_hashes'].items():
                    for k,v in hashes.items():require(ah(z[root+'/state/'+cp+'/'+k])==v,'state hash')
    return obj

def aggregate(rows):
    result={'worlds':len(rows),'arms':{},'opportunity':{}}
    good=lambda d:all(v>=0 for v in d.values())
    meanm=lambda xs:{k:float(np.mean([v[k] for v in xs])) for k in xs[0]} if xs else {}
    for cond in CONDITIONS:
        ms=[r['conditions'][cond]['opportunity'] for r in rows];result['opportunity'][cond]={'n':sum(good(m) for m in ms),'mean_margins':meanm(ms)}
    op_pass=all(result['opportunity'][c]['n']>=12 and good(result['opportunity'][c]['mean_margins']) for c in CONDITIONS);result['opportunity_pass']=op_pass
    for name in ARMS:
        info={'conditions':{},'joint_F':0,'joint_C':0,'null_count':0};jointF=[];jointC=[];nulls=[r['conditions']['NULL']['arms'][name]['NULL'] for r in rows];info['null_count']=sum(good(v) for v in nulls);info['null_mean']=meanm(nulls)
        for cond in CONDITIONS:
            rs=[r['conditions'][cond]['arms'][name] for r in rows];ops=[good(r['conditions'][cond]['opportunity']) for r in rows];rev=[o and a['contrast']['rev_opportunity'] for o,a in zip(ops,rs)];nb=[o and a['contrast']['B_opportunity'] for o,a in zip(ops,rs)];both=[x and y for x,y in zip(rev,nb)];fs=[o and good(a['F']) for o,a in zip(ops,rs)];cs=[f and b and good(a['C']) for f,b,a in zip(fs,both,rs)]
            fr=[f and b and a['C']['rev']>=0 for f,b,a in zip(fs,rev,rs)];bb=[f and b and a['C']['acq_B']>=0 for f,b,a in zip(fs,nb,rs)]
            cf=meanm([a['F'] for a in rs]);cm=meanm([a['C'] for a,b in zip(rs,both) if b]);rev_mean=float(np.mean([a['C']['rev'] for a,b in zip(rs,rev) if b])) if any(rev) else None;nb_mean=float(np.mean([a['C']['acq_B'] for a,b in zip(rs,nb) if b])) if any(nb) else None
            info['conditions'][cond]={'F':sum(fs),'REV':sum(fr),'B':sum(bb),'C':sum(cs),'rev_opp':sum(rev),'B_opp':sum(nb),'both_opp':sum(both),'F_mean':cf,'C_mean':cm,'rev_mean_margin':rev_mean,'B_mean_margin':nb_mean,'E_A_N1':float(np.mean([a['metrics']['PREFIX/N1']['1']['E'] for a in rs])),'E_A_N2':float(np.mean([a['metrics']['PREFIX/N2']['1']['E'] for a in rs])),'E_B_N2':float(np.mean([a['metrics']['PREFIX/N2']['-1']['E'] for a in rs])),'E_A_SHIFT_N3':float(np.mean([a['metrics']['SHIFT/N3']['1']['E'] for a in rs])),'E_B_SHIFT_N3':float(np.mean([a['metrics']['SHIFT/N3']['-1']['E'] for a in rs])),'learn_bytes':max(a['logical_learn_bytes'] for a in rs)};jointF.append(fs);jointC.append(cs)
        info['joint_F']=sum(a and b and good(n) for a,b,n in zip(*jointF,nulls));info['joint_C']=sum(a and b and good(n) for a,b,n in zip(*jointC,nulls));info['F_pass']=op_pass and info['joint_F']>=12 and good(info['null_mean']) and all(good(info['conditions'][c]['F_mean']) for c in CONDITIONS);info['C_pass']=name==PRIMARY and info['F_pass'] and info['joint_C']>=12 and all(info['conditions'][c]['both_opp']>=12 and good(info['conditions'][c]['C_mean']) for c in CONDITIONS)
        result['arms'][name]=info
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('fixture','world','aggregate'));p.add_argument('out',type=Path);p.add_argument('--seed',type=int);p.add_argument('--remaining',type=float,required=True);a=p.parse_args();require(0<a.remaining<=600,'remaining');start=time.monotonic();deadline=start+a.remaining;rt=runtime();a.out.mkdir(parents=True,exist_ok=True)
    if a.mode=='fixture':
        checks=fixture_checks(deadline);f=world(FIXTURE,a.out,deadline,True);verify(a.out/f'world_{FIXTURE}.npz');guard(deadline);dt=time.monotonic()-start;projection=dt+16*(f['world_wall_seconds']*1.5+1)+20;write(a.out/'fixture.json',{'checks':checks,'world_seconds':f['world_wall_seconds'],'fixture_seconds':dt,'projection_seconds':projection,'pass':projection<=600,'npz_sha256':f['npz_sha256'],'array_count':f['array_count'],'runtime':rt});require(projection<=600,'projection exceeded');print(js({'fixture_pass':True,'seconds':dt,'projection':projection,'npz_bytes':f['npz_bytes'],'array_count':f['array_count']}))
    elif a.mode=='world':
        require(a.seed in SEEDS,'seed not authorized');require((a.out/'fixture.json').exists(),'fixture missing');fixture=json.loads((a.out/'fixture.json').read_text());require(fixture['pass'] and fixture['runtime']['source_sha256']==rt['source_sha256'],'fixture/source mismatch');require(fixture['runtime']['packages']==rt['packages'],'runtime lock mismatch');r=world(a.seed,a.out,deadline);guard(deadline);print(js({'seed':a.seed,'seconds':r['world_wall_seconds'],'bytes':r['npz_bytes'],'array_count':r['array_count'],'sha256':r['npz_sha256']}))
    else:
        rows=[]
        for seed in SEEDS:rows.append(verify(a.out/f'world_{seed}.npz'));guard(deadline)
        r=aggregate(rows);r['verified_arrays']=sum(x['array_count'] for x in rows);r['aggregate_seconds']=time.monotonic()-start;write(a.out/'aggregate.json',r);print(js({'worlds':len(rows),'verified_arrays':r['verified_arrays'],'opportunity':{c:r['opportunity'][c]['n'] for c in CONDITIONS},'arms':{k:{'F':v['joint_F'],'C':v['joint_C'],'F_pass':v['F_pass'],'C_pass':v['C_pass']} for k,v in r['arms'].items()},'seconds':r['aggregate_seconds']}))

if __name__=='__main__':main()
