"""NTR02.1 frozen diagnostic: no phase input, no replay, no tuning."""
import os
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS'):
    os.environ[k]='1'
import sys, time, math, json, gzip, base64, hashlib, platform
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits, threadpool_info
threadpool_limits(1)
OUT=Path(__file__).parent
KINDS=('NLMS','DIAG','RLS','FD8'); DS=(16,64); RHOS=(0.,1/math.sqrt(2)); LAM=.01
CAP=360.; UNIT=25.; CONTROL=20.; MEM=256*1024
MASK=(1<<64)-1; U=1<<32
# PCG32 XSH-RR, same published vector and algorithm as NTR01.
def pcg(seed,seq):
    state=0; inc=2*seq+1
    def step():
        nonlocal state
        old=state;state=(old*6364136223846793005+inc)&MASK
        x=(((old^(old>>18))>>27)&0xffffffff);rot=old>>59
        return ((x>>rot)|(x<<((-rot)&31)))&0xffffffff
    step();state=(state+seed)&MASK;step();return step

def streams(seed,d):
    return [pcg(0x853c49e6748fea9b+seed,16*seed+(0 if d==16 else 8)+j) for j in range(7)]
def values(rng,shape):
    return np.fromiter(((rng()+.5)/U*2-1 for _ in range(math.prod(shape))),dtype=np.float64).reshape(shape)
def unit_rows(rng,n,r):
    a=values(rng,(n,r));norm=np.linalg.norm(a,axis=1)
    for i in np.flatnonzero(norm==0):
        while norm[i]==0:
            a[i]=values(rng,(r,));norm[i]=np.linalg.norm(a[i])
    return a/norm[:,None]
def gitblob(data):return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
def sha(data):return hashlib.sha256(data).hexdigest()
def bytes_arr(a):return np.ascontiguousarray(a,dtype='<f8').tobytes()
def arr(a):return {'shape':list(a.shape),'f64le_b64':base64.b64encode(bytes_arr(a)).decode(),'sha256':sha(bytes_arr(a))}
def hash_arr(a):return sha(bytes_arr(a))
def unarr(a):return np.frombuffer(base64.b64decode(a['f64le_b64']),dtype='<f8').reshape(a['shape']).copy()
def source():return gitblob(Path(__file__).read_bytes())
def runtime():return {'python':sys.version,'numpy':np.__version__,'platform':platform.machine(),'threadpools':threadpool_info()}

def footprint(kind,d):
    # conservative explicit arrays allowances; no physical allocator/BLAS workspace claim.
    p={'NLMS':8*d,'DIAG':16*d,'RLS':8*(d+d*d),'FD8':8*(d+8*(d+1))+8}[kind]+128
    work={'NLMS':8*(8*d+16),'DIAG':8*(12*d+16),'RLS':8*(5*d*d+10*d+16),'FD8':8*(8*8*(d+1)+12*8*8+12*d+32)}[kind]
    return {'persistent':p,'temporary_allowance':work,'total':p+work}
class Agent:
    def __init__(self,kind,d):
        self.kind=kind;self.w=np.zeros(d);self.d=d
        if kind=='DIAG':self.p=np.full(d,1/LAM)
        elif kind=='RLS':self.p=np.eye(d)/LAM
        elif kind=='FD8':self.S=np.zeros((8,d+1));self.n=0
        assert footprint(kind,d)['total']<=MEM
    def predict(self,x):return x@self.w
    def update(self,x,y,pred):
        e=y-pred
        if self.kind=='NLMS':self.w+=x*e/(x@x)
        elif self.kind=='DIAG':
            g=self.p*x;s=1+x@g;self.w+=g*e/s;self.p-=g*g/s
            assert np.all(self.p>0)
        elif self.kind=='RLS':
            g=self.p@x;s=1+x@g;self.w+=g*e/s;self.p-=np.outer(g,g)/s;self.p=(self.p+self.p.T)*.5
        else:
            self.S[self.n,:-1]=x;self.S[self.n,-1]=y;self.n+=1
            if self.n==8:
                _,s,V=np.linalg.svd(self.S,full_matrices=False)
                self.S=np.sqrt(np.maximum(s*s-s[-1]*s[-1],0))[:,None]*V;self.S[-1]=0;self.n=7
            sx=self.S[:,:-1];sy=self.S[:,-1];self.w=sx.T@np.linalg.solve(sx@sx.T+LAM*np.eye(8),sy)
        assert np.isfinite(self.w).all()
    def snap(self):
        d={'w':arr(self.w)}
        if self.kind in ('DIAG','RLS'):d['p_sha256']=hash_arr(self.p);d['p_diag_min']=float((self.p if self.kind=='DIAG' else np.diag(self.p)).min());d['p_diag_max']=float((self.p if self.kind=='DIAG' else np.diag(self.p)).max())
        if self.kind=='FD8':d['S_sha256']=hash_arr(self.S);d['n']=self.n
        return d

def make_common(seed,d):
    s=streams(seed,d);r=d//2;G=values(s[0],(d,d));q,R=np.linalg.qr(G);q*=np.where(np.diag(R)>=0,1.,-1.)
    z=np.where(values(s[1],(d,))>=0,1.,-1.);z[r:]*=2
    coeff=[unit_rows(s[j],8*r if j in (2,3) else 128,r if j!=6 else d) for j in range(2,7)]
    return q,z,coeff

def make_case(q,z,coeff,rho):
    d=len(z);r=d//2;A=q[:,:r];C=q[:,r:];B=rho*A+math.sqrt(1-rho*rho)*C;teacher=q@z
    X=[coeff[0]@A.T,coeff[1]@B.T];P=[coeff[2]@A.T,coeff[3]@B.T,coeff[4]@q.T]
    Y=[x@teacher for x in X];T=[x@teacher for x in P];norm=[float(np.linalg.norm(V.T@teacher)**2/V.shape[1]) for V in (A,B,q)]
    ortho=max(float(np.max(np.abs(V.T@V-np.eye(V.shape[1])))) for V in (q,A,B));bc=float(np.linalg.cond(np.concatenate([A,B],axis=1)));assert ortho<=1e-10 and bc<=10
    ranks=[int(np.linalg.matrix_rank(x)) for x in (*X,np.concatenate(X))];assert ranks==[r,r,d]
    allrows=[bytes_arr(row) for x in X+P for row in x];assert len(set(allrows))==len(allrows)
    residual=max(float(np.max(np.abs(y-c@(V.T@teacher)))) for y,c,V in zip(Y+T,coeff,(A,B,A,B,q)));assert residual<=1e-10 and min(norm)>0
    evidence={'ortho_error':ortho,'basis_condition':bc,'observed_condition':float(np.linalg.cond(np.concatenate(X))),'ranks':ranks,'teacher_residual':residual,'normalizers':norm,'x_sha256':[hash_arr(x) for x in X+P],'y_sha256':[hash_arr(y) for y in Y+T],'unique_rows':len(allrows)}
    return X,Y,P,T,norm,evidence

def metric(w,P,T,norm):
    mse=[float(np.mean((x@w-y)**2)) for x,y in zip(P,T)]
    return {'mse':mse,'nmse':[m/n for m,n in zip(mse,norm)]}

def run_arm(kind,X,Y,P,T,norm,deadline,benchmark=False):
    start=time.perf_counter();d=X[0].shape[1];a=Agent(kind,d);ph=[];deltas=[];max_pred=0.;max_formula=0.;ridge_errors=[];phase_times=[]
    for k,(xs,ys) in enumerate(zip(X,Y)):
        t0=time.perf_counter();trace=[]
        for x,y in zip(xs,ys):
            assert time.perf_counter()<deadline,'budget'
            pred=float(a.predict(x));trace.append(pred)
            if k==1:
                old=P[0]@a.w;old_e=old-T[0];old_mse=float(old_e@old_e/len(old_e)/norm[0]);old_grad=(2/len(old_e)/norm[0])*(P[0].T@old_e);w0=a.w.copy()
            a.update(x,float(y),pred)
            if k==1:
                new=P[0]@a.w;new_e=new-T[0];new_mse=float(new_e@new_e/len(new_e)/norm[0]);delta=new_mse-old_mse
                grad_new=(pred-y)*x;dot=float(old_grad@grad_new);actual=new-old
                max_pred=max(max_pred,float(np.max(np.abs(actual))))
                if kind=='NLMS':max_formula=max(max_formula,float(np.max(np.abs(actual-(y-pred)*(P[0]@x)/(x@x)))))
                deltas.append((old_mse,new_mse,delta,dot,float(old_grad@(a.w-w0))))
        ph.append({'metric':metric(a.w,P,T,norm),'snap':a.snap(),'train_predictions':arr(np.array(trace))})
        if kind=='RLS':
            xx=np.concatenate(X[:k+1]);yy=np.concatenate(Y[:k+1]);exact=np.linalg.solve(xx.T@xx+LAM*np.eye(d),xx.T@yy)
            e=float(np.linalg.norm(a.w-exact)/max(np.linalg.norm(exact),1e-15));ridge_errors.append(e);assert e<=1e-7,'RLS mismatch'
        phase_times.append(time.perf_counter()-t0)
    assert max_formula<=1e-9
    return {'kind':kind,'phases':ph,'B_diagnostics':arr(np.array(deltas)),'max_old_prediction_change':max_pred,'max_NLMS_formula_error':max_formula,'ridge_errors':ridge_errors,'seconds':time.perf_counter()-start,'phase_seconds':phase_times,'footprint':footprint(kind,d),'updates':sum(len(x) for x in X)}

def preflight():
    t=time.perf_counter();r=pcg(42,54);known=['a15c02b7','7b47f409','ba1d3330','83d2f293','bfa4784b','cbed606e'];actual=[f'{r():08x}' for _ in known];assert actual==known
    # Binary/quarter balance and cross-stream and lag checks, no generated family data.
    bins=np.zeros((14,4),dtype=int);pairs=np.zeros((14,14),dtype=int);lags=np.zeros(14,dtype=int)
    for seed in range(68000,70048):
        ss=streams(seed,16)+streams(seed,64);prev=None
        for _ in range(16):
            v=np.array([f() for f in ss],dtype=np.uint64);b=(v<U//2).astype(int)
            bins[np.arange(14),v//(U//4)]+=1;pairs+=np.outer(b,b)
            if prev is not None:lags+=prev*b
            prev=b
    checks=[]
    def ck(name,n,c,p):
        z=(int(c)-n*p)/math.sqrt(n*p*(1-p));checks.append([name,n,int(c),p,z,abs(z)<=5])
    for i in range(14):
        for j in range(4):ck(f'bin{i}_{j}',32768,bins[i,j],.25)
        ck(f'lag{i}',30720,lags[i],.25)
        for j in range(i+1,14):ck(f'cross{i}_{j}',32768,pairs[i,j],.25)
    return {'pass':all(c[-1] for c in checks),'checks':checks,'known':known,'actual':actual,'max_z':max(abs(c[-2]) for c in checks),'seconds':time.perf_counter()-t}

def fixture():
    start=time.perf_counter();checks=[]
    def ck(name,v):
        checks.append([name,bool(v)]);assert v,name
    # Known compatible 2-D problem; exact formula and protected old coordinate.
    a=np.array([1.,0.]);b=np.array([1.,1.])/math.sqrt(2);m=Agent('NLMS',2);m.update(a,1.,0.);old=m.w.copy();pred=m.predict(b);m.update(b,-1.,pred)
    ck('NLMS formula',abs(m.predict(a)-(1+(-1-pred)*(a@b)))<1e-12)
    ck('interference opportunity',abs(m.predict(a)-1)>.05);ck('compatible',np.allclose(np.array([a,b])@np.array([1,-1-math.sqrt(2)]),[1,-1]))
    m=Agent('NLMS',2);m.update(a,1.,0.);b=np.array([0.,1.]);m.update(b,-1.,m.predict(b));ck('orthogonal unchanged',m.predict(a)==1.)
    # Explicit non-campaign coefficient matrices and teacher; same x arrays for all.
    timings={}
    for d in DS:
        for kind in KINDS:ck(f'memory-{d}-{kind}',footprint(kind,d)['total']<=MEM)
        # fixed arbitrary synthetic vectors, not drawn from family or reserved RNG.
        i=np.arange(100)[:,None];j=np.arange(d)[None,:];x=np.cos((i+1)*(j+1)*.173)+np.sin((i+2)*(j+1)*.317);x/=np.linalg.norm(x,axis=1)[:,None]
        teacher=np.linspace(-1.,1.,d);y=x@teacher;P=[]
        for off in (100,228,356):
            pi=np.arange(off,off+128)[:,None];v=np.cos((pi+1)*(j+1)*.173)+np.sin((pi+2)*(j+1)*.317);P.append(v/np.linalg.norm(v,axis=1)[:,None])
        T=[p@teacher for p in P];norm=[1.,1.,1.]
        for kind in KINDS:
            t=time.perf_counter();v=run_arm(kind,[x[:50],x[50:]],[y[:50],y[50:]],P,T,norm,start+CONTROL,True)
            timings[f'{d}:{kind}']=time.perf_counter()-t
            ck(f'updates-{d}-{kind}',v['updates']==100);ck(f'finite-{d}-{kind}',np.isfinite(v['phases'][1]['metric']['nmse']).all())
        # FD identity and deterministic repeated updates on fixed explicit vectors (no timing rerun).
        m=Agent('FD8',d)
        for t in range(8):m.update(x[t],y[t],m.predict(x[t]))
        ck(f'FD shrink-{d}',m.n==7 and np.all(m.S[-1]==0))
        sx=m.S[:,:-1];sy=m.S[:,-1];ck(f'FD solve-{d}',np.linalg.norm(m.w-np.linalg.solve(sx.T@sx+LAM*np.eye(d),sx.T@sy))<1e-9)
        m2=Agent('FD8',d)
        for t in range(8):m2.update(x[t],y[t],m2.predict(x[t]))
        ck(f'FD deterministic-{d}',hash_arr(m.S)==hash_arr(m2.S) and hash_arr(m.w)==hash_arr(m2.w))
    # 100-update benchmark includes 50 old-probe evaluations; multiply by 2 for conservative margin.
    est_world=2*2*sum((16*(d//2))/100*timings[f'{d}:{k}'] for d in DS for k in KINDS)
    est_total=32*est_world+CONTROL
    # No data are generated by these guard tests.
    ck('seed guard dev only',allowed(66000,360.) and allowed(66015,360.) and not allowed(66016,360.) and not allowed(67000,360.) and not allowed(66000,360.1) and not allowed(66000,0.))
    elapsed=time.perf_counter()-start
    return {'pass':est_world<=UNIT and est_total<=CAP and elapsed<=CONTROL,'checks':checks,'timings100':timings,'projected_world_seconds':est_world,'projected_total_seconds':est_total,'seconds':elapsed,'runtime':runtime()}

def allowed(seed,remaining):return 66000<=seed<=66015 and 0<remaining<=CAP

def run(seed,remaining):
    assert allowed(seed,remaining),'seed/budget guard (confirmation requires separate authorization)'
    start=time.perf_counter();deadline=start+min(UNIT,remaining);blocks=[];error=None
    try:
        for d in DS:
            q,z,coeff=make_common(seed,d);common={'d':d,'Q':arr(q),'z':z.tolist(),'coefficient_sha256':[hash_arr(x) for x in coeff]};cases=[]
            for rho in RHOS:
                X,Y,P,T,norm,e=make_case(q,z,coeff,rho);arms=[]
                for k in KINDS:
                    a=run_arm(k,X,Y,P,T,norm,deadline);arms.append(a)
                    assert [hash_arr(x) for x in X+P]==e['x_sha256'] and [hash_arr(y) for y in Y+T]==e['y_sha256'],'tape mutation'
                    if rho==0 and k=='NLMS':
                        ck=a['phases'][1]['metric']['nmse'][0]-a['phases'][0]['metric']['nmse'][0];assert a['max_old_prediction_change']<=1e-9 and ck<=1e-9,'orthogonal control'
                cases.append({'rho':rho,'generator':e,'arms':arms})
            blocks.append({'common':common,'cases':cases});assert time.perf_counter()<deadline,'budget'
    except Exception as e:error=repr(e)
    result={'seed':seed,'status':'COMPLETE' if error is None else 'INSTRUMENTAL_STOP','error':error,'source_blob':source(),'blocks':blocks,'runtime':runtime(),'seconds':time.perf_counter()-start}
    return result,start,deadline

def save(name,obj,start=None,deadline=None):
    # Include preparation, evaluation, and a serialization pass in reported computation.
    raw=json.dumps(obj,separators=(',',':'),allow_nan=False).encode();compressed=gzip.compress(raw,mtime=0)
    if start is not None:
        obj['seconds']=time.perf_counter()-start
        if time.perf_counter()>=deadline:obj['status']='INSTRUMENTAL_STOP';obj['error']='serialization budget'
        raw=json.dumps(obj,separators=(',',':'),allow_nan=False).encode();compressed=gzip.compress(raw,mtime=0)
    b64=base64.b64encode(compressed).decode();data=('\n'.join(b64[i:i+256] for i in range(0,len(b64),256))+'\n').encode();path=OUT/(name+'.txt');total=time.perf_counter()-start if start is not None else obj['seconds'];path.write_bytes(data)
    print(json.dumps({'path':str(path),'blob':gitblob(data),'json_sha256':sha(raw),'bytes':len(data),'status':obj.get('status'),'pass':obj.get('pass'),'seconds':obj['seconds'],'accounted_seconds':total,'budget_pass':deadline is None or total<=deadline-start}),flush=True)
if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='preflight':
        t0=time.perf_counter()
        try:p=preflight()
        except Exception as e:p={'pass':False,'error':repr(e),'seconds':time.perf_counter()-t0}
        save('NTR02_preflight',p)
        if p['pass']:
            t0=time.perf_counter()
            try:f=fixture()
            except Exception as e:f={'pass':False,'error':repr(e),'seconds':time.perf_counter()-t0}
            save('NTR02_fixture',f)
            print(json.dumps(f),flush=True)
    else:
        seed=int(mode);a,t,dl=run(seed,float(sys.argv[2]));save('NTR02_world_'+mode,a,t,dl)
