"""NTR03.1: approved selective revision diagnostic, no tuning."""
import ntr02 as p
import numpy as np
import math, time, json, sys, copy, hashlib, gzip, base64
from pathlib import Path
PARENT='b71612e33d4c0c77df77908fc1ff3a67b2df1b3b'
assert p.gitblob(Path(p.__file__).read_bytes())==PARENT
D=8; R=4; LAM=.01; BETA=.95; CAP=360.; UNIT=25.; CONTROL=20.; MEM=256*1024
KINDS=('NLMS','RLS','GLOBAL','GLOBAL-MATCH','DIR','WINDOW64'); RHOS=(0.,1/math.sqrt(2)); BRANCHES=('CLEAN','SHIFT','OUTLIER'); GROUPS=('A','B','S','R','MIX'); OUT=Path(__file__).parent
ANOM=(0,64,128,192,256,320); CPS=(1,8,32,128,384); OCP=tuple(sorted(set(CPS+tuple(x+1 for x in ANOM)+tuple(x+9 for x in ANOM))))
I=np.eye(D)
def source():return p.gitblob(Path(__file__).read_bytes())
def streams(seed):return [p.pcg(0x853c49e6748fea9b+seed,16*seed+j) for j in range(11)]
def orth(a):
    q,r=np.linalg.qr(a);return q*np.where(np.diag(r)>=0,1.,-1.)
def common(seed):
    ss=streams(seed);q=orth(p.values(ss[0],(8,8)));u=orth(p.values(ss[1],(4,4)));v=orth(p.values(ss[2],(4,4)))
    cs=[p.unit_rows(ss[j],n,d) for j,(n,d) in enumerate([(128,4),(128,4),(384,4),(128,4),(128,4),(128,6),(128,2),(128,8)],3)]
    return q,u,v,cs
def make_case(q,u,v,cs,rho):
    a=q[:,:4];c=q[:,4:];b=rho*a+math.sqrt(1-rho*rho)*c;s=q[:,[0,1,2,3,6,7]];r=q[:,4:6]
    t0=.8*q@np.block([[np.zeros((4,4)),u],[v,np.zeros((4,4))]])@q.T
    t1=.8*q@np.block([[np.zeros((4,4)),u@np.diag([-1.,-1.,1.,1.])],[v,np.zeros((4,4))]])@q.T
    x0=cs[0]@a.T;x1=cs[1]@b.T;xc=np.empty((384,8));xc[:]=cs[2]@b.T;xc[3::4]=cs[2][3::4]@a.T
    P=[co@basis.T for co,basis in zip(cs[3:],(a,b,s,r,q))]
    X=[x0,x1,xc];Y=[x0@t0.T,x1@t0.T];yc=xc@t0.T;ys=xc@t1.T;yo=yc.copy();yo[list(ANOM)]=ys[list(ANOM)]
    truths={k:[(g@t.T,(g@t.T)@t.T) for g in P] for k,t in [('T0',t0),('T1',t1)]}
    ortho=max(np.max(np.abs(z.T@z-np.eye(z.shape[1]))) for z in (q,u,v,a,b,s,r));assert ortho<=1e-10
    power=max(np.max(np.abs(np.sum(y*y,axis=1)-.8**(2*(j+1)))) for tt in truths.values() for pair in tt for j,y in enumerate(pair));assert power<=1e-10
    ranks=[int(np.linalg.matrix_rank(z)) for z in (x0,x1,np.concatenate(X[:2]),xc)];assert ranks==[4,4,8,8]
    cond=float(np.linalg.cond(np.column_stack((a,b))));assert cond<=10
    assert np.linalg.matrix_rank(t1-t0,tol=1e-10)==2 and np.max(np.abs((t1-t0)@s))<=1e-10
    assert np.max(np.abs(t0.T@t0-.64*I))<=1e-10 and np.max(np.abs(t1.T@t1-.64*I))<=1e-10
    rows=[p.bytes_arr(row) for z in X+P for row in z];assert len(set(rows))==len(rows)
    assert np.array_equal(ys[0],yo[0]) and np.array_equal(yc[1:],yo[1:])==False
    for z in P:
        for t in (t0,t1):assert np.max(np.abs((z@t.T)@t.T-z@(t@t).T))<=1e-10
    change={g:[float(np.mean(np.sum((a-b)**2,axis=1))/.8**(2*(j+1))) for j,(a,b) in enumerate(zip(truths['T0'][i],truths['T1'][i]))] for i,g in enumerate(GROUPS)}
    evidence={'ortho':float(ortho),'power_error':float(power),'ranks':ranks,'condition':cond,'unique_rows':len(rows),'change':change,'A_two_changed_fraction':float(np.mean(np.linalg.norm(truths['T0'][0][1]-truths['T1'][0][1],axis=1)>1e-10)), 'X_hashes':[p.hash_arr(z) for z in X+P],'Y_hashes':[p.hash_arr(z) for z in Y+[yc,ys,yo]],'T0':p.arr(t0),'T1':p.arr(t1)}
    return X,Y,dict(zip(BRANCHES,(yc,ys,yo))),P,truths,evidence

def footprint(k):
    persistent=640 if k=='NLMS' else 8840 if k=='WINDOW64' else 1152
    temp=8*(12*64+12*8+64) if k!='WINDOW64' else 8*(8*64*8+12*64+64)
    assert persistent+temp<=MEM
    return {'persistent':persistent,'explicit_temporary_allowance':temp,'total':persistent+temp}
class Agent:
    def __init__(self,k):
        self.kind=k;self.M=np.zeros((8,8));self.n=0;self.solves=0
        if k=='WINDOW64':self.X=np.zeros((64,8));self.Y=self.X.copy()
        elif k!='NLMS':self.R=LAM*I.copy()
    def snap(self):
        s={'M':p.arr(self.M),'n':self.n,'solves':self.solves}
        if hasattr(self,'R'):s['R']=p.arr(self.R)
        if hasattr(self,'X'):s.update(X=p.arr(self.X),Y=p.arr(self.Y))
        return s
    def update(self,x,y,rule=None,beta=BETA):
        k=self.kind if rule is None else rule;e=y-self.M@x;diag=None
        if k=='NLMS':self.M+=np.outer(e,x)/(x@x)
        elif k=='WINDOW64':
            i=self.n%64;self.X[i]=x;self.Y[i]=y;m=min(self.n+1,64);xx=self.X[:m];yy=self.Y[:m];self.M=np.linalg.solve(xx.T@xx+LAM*I,xx.T@yy).T;self.solves+=1
        else:
            R=self.R;prev=np.linalg.slogdet(R);assert prev[0]>0
            if k=='DIR':
                v=R@x;assert x@v>0 and np.linalg.norm(x)>1e-8;F=R-(1-beta)*np.outer(v,v)/(x@v)
            elif k=='GLOBAL':F=beta*R
            elif k=='GLOBAL-MATCH':F=beta**(1/8)*R
            else:assert k=='RLS';F=R.copy()
            fdet=np.linalg.slogdet(F);assert fdet[0]>0
            if k in ('DIR','GLOBAL-MATCH'):assert abs(fdet[1]-prev[1]-math.log(beta))<=1e-8
            self.R=F+np.outer(x,x);self.R=(self.R+self.R.T)*.5
            ev=np.linalg.eigvalsh(self.R);assert ev[0]>0
            gain=np.linalg.solve(self.R,x);self.M+=np.outer(e,gain);self.solves+=1
            diag=[float(prev[1]),float(fdet[1]),float(np.linalg.slogdet(self.R)[1]),float(ev[-1]/ev[0]),*gain.tolist()]
        self.n+=1;assert np.isfinite(self.M).all()
        return diag

def metrics(m,P,T):
    out={}
    for name,x,(y1,y2) in zip(GROUPS,P,T):
        a=x@m.T;b=a@m.T
        out[name]=[float(np.mean(np.sum((a-y1)**2,axis=1))/.64),float(np.mean(np.sum((b-y2)**2,axis=1))/.4096)]
    return out

def part(agent,X,Y,P,T,checkpoints,deadline,rule=None,ridge_history=None):
    start=time.perf_counter();tr=[];diag=[];points={};ridge=[];states={};n0=agent.n;solves0=agent.solves
    for i,(x,y) in enumerate(zip(X,Y),1):
        assert time.perf_counter()<deadline,'budget'
        pred=agent.M@x;d=agent.update(x,y,rule);tr.append([*pred.tolist(),float(np.sum((pred-y)**2)),float(np.sum((agent.M@x-y)**2))]);
        if d is not None:diag.append(d)
        if i in checkpoints:
            points[str(i)]=metrics(agent.M,P,T)
            states[str(i)]=agent.snap()
            if ridge_history is not None:
                xx=np.concatenate((ridge_history[0],X[:i]));yy=np.concatenate((ridge_history[1],Y[:i]));m=np.linalg.solve(xx.T@xx+LAM*I,xx.T@yy).T;e=float(np.linalg.norm(agent.M-m)/max(np.linalg.norm(m),1e-15));assert e<=1e-7;ridge.append(e)
    return {'updates':agent.n-n0,'solves':agent.solves-solves0,'trace':p.arr(np.array(tr)),'diagnostics':p.arr(np.array(diag).reshape(-1,12)) if diag else None,'points':points,'states':states,'ridge_errors':ridge,'seconds':time.perf_counter()-start}

def run_kind(k,X,Y,cy,P,T,deadline):
    start=time.perf_counter();agent=Agent(k);empty=(np.empty((0,8)),np.empty((0,8)));pre=metrics(agent.M,P,T['T0']);pa=part(agent,X[0],Y[0],P,T['T0'],(128,),deadline,ridge_history=empty if k=='RLS' else None)
    pb=part(agent,X[1],Y[1],P,T['T0'],(128,),deadline,ridge_history=(X[0],Y[0]) if k=='RLS' else None);base=agent.snap();branches={}
    for branch in BRANCHES:
        a=copy.deepcopy(agent);assert a.snap()==base
        branches[branch]=part(a,X[2],cy[branch],P,T['T1' if branch=='SHIFT' else 'T0'],OCP if branch=='OUTLIER' else CPS,deadline,ridge_history=(np.concatenate(X[:2]),np.concatenate(Y)) if k=='RLS' else None)
    clones={}
    if k=='DIR':
        for name,rule in [('DIR-OFF','RLS'),('DIR-MATCH','GLOBAL-MATCH')]:
            a=copy.deepcopy(agent);assert a.snap()==base;clones[name]=part(a,X[2],cy['SHIFT'],P,T['T1'],CPS,deadline,rule=rule)
    assert agent.snap()==base
    return {'kind':k,'pre':pre,'A':pa,'B':pb,'branches':branches,'clones':clones,'footprint':footprint(k),'seconds':time.perf_counter()-start}

def allowed(seed,remaining):return 71000<=seed<=71015 and 0<remaining<=CAP

def preflight():
    t=time.perf_counter();r=p.pcg(42,54);known=['a15c02b7','7b47f409','ba1d3330','83d2f293','bfa4784b','cbed606e'];actual=[f'{r():08x}' for _ in known];assert actual==known
    bins=np.zeros((11,4),int);pairs=np.zeros((11,11),int);lags=np.zeros(11,int)
    for seed in range(73000,75048):
        ss=streams(seed);prev=None
        for _ in range(16):
            v=np.array([f() for f in ss],dtype=np.uint64);b=(v<p.U//2).astype(int);bins[np.arange(11),v//(p.U//4)]+=1;pairs+=np.outer(b,b)
            if prev is not None:lags+=prev*b
            prev=b
    checks=[]
    def ck(name,n,c,prob):
        z=(int(c)-n*prob)/math.sqrt(n*prob*(1-prob));checks.append([name,n,int(c),prob,z,abs(z)<=5])
    for i in range(11):
        for j in range(4):ck(f'bin{i}_{j}',32768,bins[i,j],.25)
        ck(f'lag{i}',30720,lags[i],.25)
        for j in range(i+1,11):ck(f'cross{i}_{j}',32768,pairs[i,j],.25)
    return {'pass':all(c[-1] for c in checks),'checks':checks,'known':known,'actual':actual,'max_z':max(abs(c[-2]) for c in checks),'seconds':time.perf_counter()-t}

def synthetic(n,d,off):
    i=np.arange(off,off+n)[:,None];j=np.arange(d)[None,:];a=np.cos((i+1)*(j+1)*.173)+np.sin((i+2)*(j+1)*.317);return a/np.linalg.norm(a,axis=1)[:,None]
def fixture():
    start=time.perf_counter();checks=[]
    def ck(n,v):checks.append([n,bool(v)]);assert v,n
    q=orth(synthetic(8,8,0));u=orth(synthetic(4,4,100));v=orth(synthetic(4,4,200));cs=[synthetic(n,d,1000*(j+1)) for j,(n,d) in enumerate([(128,4),(128,4),(384,4),(128,4),(128,4),(128,6),(128,2),(128,8)])]
    for rho in RHOS:
        X,Y,cy,P,T,ev=make_case(q,u,v,cs,rho);ck('generator '+str(rho),ev['ranks']==[4,4,8,8] and abs(ev['change']['R'][0]-4)<1e-10 and ev['change']['MIX'][1]>=.05);ck('initial observation identical',np.array_equal(cy['SHIFT'][0],cy['OUTLIER'][0]));ck('first two B distinct branches',not np.array_equal(cy['SHIFT'][1],cy['OUTLIER'][1]))
    a=Agent('DIR');b=Agent('RLS');x=synthetic(3,8,300);y=x@q.T
    for xx,yy in zip(x,y):a.update(xx,yy,beta=1.);b.update(xx,yy)
    ck('beta1 RLS',a.snap()==b.snap());a=Agent('DIR');a.R=q@np.diag(np.arange(1.,9.))@q.T;old=a.R.copy();xx=x[0];z=old@xx;F=old-(1-BETA)*np.outer(z,z)/(xx@z);ck('PSD decrement',np.min(np.linalg.eigvalsh(old-F))>=-1e-10);ck('lower bound',np.min(np.linalg.eigvalsh(F-BETA*old))>=-1e-10);ck('logdet',abs(np.linalg.slogdet(F)[1]-np.linalg.slogdet(old)[1]-math.log(BETA))<1e-10)
    c=copy.deepcopy(a);ck('clone exact',c.snap()==a.snap());c.update(xx,y[0]);ck('clone isolated',p.hash_arr(a.R)==p.hash_arr(old))
    # Arbitrary fixed synthetic benchmark, not family RNG; 100 updates per arm, checkpoints and six anomaly-like checkpoints included.
    x=synthetic(100,8,9999);y=x@q.T;P=[synthetic(128,8,10000+200*j) for j in range(5)];T=[(z@q.T,z@q.T@q.T) for z in P];timings={}
    for k in KINDS:
        ck('memory '+k,footprint(k)['total']<=MEM);m=Agent(k);t=time.perf_counter();res=part(m,x,y,P,T,(1,8,16,24,32,40,48,56,64,72,80,88,96,100),start+CONTROL,ridge_history=(np.empty((0,8)),np.empty((0,8))) if k=='RLS' else None);timings[k]=time.perf_counter()-t;ck('updates '+k,res['updates']==100)
        if k=='WINDOW64':ck('window64 ridge',np.linalg.norm(m.M-np.linalg.solve(x[-64:].T@x[-64:]+LAM*I,x[-64:].T@y[-64:]).T)<1e-9)
        if k=='GLOBAL-MATCH':ck('matched logdet',np.max(np.abs(p.unarr(res['diagnostics'])[:,1]-p.unarr(res['diagnostics'])[:,0]-math.log(BETA)))<1e-8)
    ck('guard',allowed(71000,360) and allowed(71015,360) and not allowed(71016,360) and not allowed(72000,360) and not allowed(71000,360.1) and not allowed(71000,0))
    est=2*2*(3*640/100*sum(timings.values())+384/100*(timings['RLS']+timings['GLOBAL-MATCH']));total=32*est+20;elapsed=time.perf_counter()-start
    return {'pass':est<=25 and total<=360 and elapsed<=20,'checks':checks,'timings100':timings,'projected_world_seconds':est,'projected_total_seconds':total,'seconds':elapsed,'runtime':p.runtime()}

def run(seed,remaining):
    assert allowed(seed,remaining);start=time.perf_counter();deadline=start+min(UNIT,remaining);blocks=[];error=None;com=None
    try:
        q,u,v,cs=common(seed);com={'Q':p.arr(q),'U':p.arr(u),'V':p.arr(v),'coeff_hashes':[p.hash_arr(a) for a in cs]}
        for rho in RHOS:
            X,Y,cy,P,T,ev=make_case(q,u,v,cs,rho);arms=[];block={'rho':rho,'generator':ev,'arms':arms};blocks.append(block)
            for k in KINDS:
                arms.append(run_kind(k,X,Y,cy,P,T,deadline));assert [p.hash_arr(z) for z in X+P]==ev['X_hashes'] and [p.hash_arr(z) for z in Y+list(cy.values())]==ev['Y_hashes']
            assert time.perf_counter()<deadline
    except Exception as e:error=repr(e)
    a={'seed':seed,'status':'COMPLETE' if error is None else 'INSTRUMENTAL_STOP','error':error,'source_blob':source(),'parent_blob':PARENT,'common':com,'blocks':blocks,'runtime':p.runtime(),'seconds':time.perf_counter()-start}
    return a,start,deadline

def save(name,a,start=None,deadline=None):
    raw=json.dumps(a,separators=(',',':'),allow_nan=False).encode();z=gzip.compress(raw,mtime=0,compresslevel=6)
    if start is not None:
        a['seconds']=time.perf_counter()-start
        if time.perf_counter()>=deadline:a['status']='INSTRUMENTAL_STOP';a['error']='serialization budget'
        raw=json.dumps(a,separators=(',',':'),allow_nan=False).encode();z=gzip.compress(raw,mtime=0,compresslevel=6)
    b64=base64.b64encode(z).decode();data=('\n'.join(b64[i:i+256] for i in range(0,len(b64),256))+'\n').encode();path=OUT/(name+'.txt');elapsed=time.perf_counter()-start if start is not None else a['seconds'];path.write_bytes(data)
    print(json.dumps({'path':str(path),'blob':p.gitblob(data),'json_sha256':p.sha(raw),'bytes':len(data),'status':a.get('status'),'pass':a.get('pass'),'seconds':a['seconds'],'accounted_seconds':elapsed,'budget_pass':deadline is None or elapsed<=deadline-start}),flush=True)
if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='preflight':
        t=time.perf_counter()
        try:a=preflight()
        except Exception as e:a={'pass':False,'error':repr(e),'seconds':time.perf_counter()-t}
        save('NTR03_preflight',a)
        if a['pass']:
            t=time.perf_counter()
            try:b=fixture()
            except Exception as e:b={'pass':False,'error':repr(e),'seconds':time.perf_counter()-t}
            save('NTR03_fixture',b);print(json.dumps(b),flush=True)
    else:
        a,t,dl=run(int(mode),float(sys.argv[2]));save('NTR03_world_'+mode,a,t,dl)
