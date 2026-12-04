# P-C.1; frozen protocol 41dd1711e4b4c433ea67b66891d6cb4dc3375936
import base64, hashlib, itertools, json, math, os, random, resource, sys, time, tracemalloc, zlib
from pathlib import Path
import numpy as np
from aalpy.learning_algs import run_RPNI
from aalpy.utils import convert_i_o_traces_for_RPNI

ARMS=('VERSION','LITERAL','SUFFIX','RPNI')
CAP=16384; TEMP=64*1024*1024
DEV=range(76000,76016); PRE=range(78000,80048)

def enc(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(b): return hashlib.sha256(b).hexdigest()
def b64(b): return base64.b64encode(b).decode()
def packed(a):
    a=np.ascontiguousarray(a)
    return {'shape':list(a.shape),'dtype':a.dtype.str,'zlib_b64':b64(zlib.compress(a.tobytes(),9)),'sha256':sha(a.tobytes())}
def unpack(o):
    b=zlib.decompress(base64.b64decode(o['zlib_b64'])); assert sha(b)==o['sha256']
    return np.frombuffer(b,dtype=o['dtype']).reshape(o['shape'])
def words(n): return list(itertools.product(range(3),repeat=n))
def query(w): return (sum(a*3**(len(w)-i-1) for i,a in enumerate(w))+len(w))%2
TRAIN=[(w,query(w)) for n in range(4) for w in words(n)]
TEST={n:words(n) for n in (5,6)}

def family():
    ps=np.array(list(itertools.permutations(range(4))),dtype=np.uint8)
    ids=np.array(list(itertools.product(range(24),repeat=3)),dtype=np.int32)
    x=ps[ids]; idx=np.arange(len(x)); seen=np.ones(len(x),dtype=np.uint8)
    reach=np.zeros((len(x),4),dtype=bool);reach[:,0]=True
    for _ in range(3):
        old=reach.copy()
        for i in range(3): reach[idx[:,None],x[:,i,:]] |= old
    nc=np.zeros(len(x),dtype=bool)
    for i,j in ((0,1),(0,2),(1,2)):
        nc |= (x[idx[:,None],i,x[:,j,:]]!=x[idx[:,None],j,x[:,i,:]]).any(axis=1)
    return x[reach.all(axis=1)&nc]

def rng(seed,domain): return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,domain])))
def generate(seed,f):
    assert seed in DEV
    k=int(rng(seed,0).integers(len(f))); s=int(rng(seed,1).integers(4))
    order=rng(seed,2).permutation(len(TRAIN)).tolist(); return f[k].tolist(),s,order

def state(m,s,w):
    for a in w: s=m[a][s]
    return s

def train_corpus(m,s,order):
    return [(TRAIN[i][0],TRAIN[i][1],(state(m,s,TRAIN[i][0])>>TRAIN[i][1])&1) for i in order]

def walk_vector(m,s,ws,fn):
    idx=np.arange(len(s)); d=len(ws[0])
    def go(st,p):
        if len(p)==d: fn(st,p);return
        for a in range(3): go(m[idx,a,st],p+(a,))
    go(s,())

def fit_version(f,corpus):
    m=np.repeat(f,4,axis=0); s=np.tile(np.arange(4,dtype=np.uint8),len(f)); ids=np.arange(len(s)); keep=np.ones(len(s),dtype=bool)
    for w,q,y in corpus:
        st=s
        for a in w: st=m[ids,a,st]
        keep &= ((st>>q)&1)==y
    assert keep.any()
    return b'PC1V'+len(s).to_bytes(4,'little')+np.packbits(keep,bitorder='little').tobytes()

def predict_version(f,blob):
    assert blob[:4]==b'PC1V'
    count=int.from_bytes(blob[4:8],'little'); assert count==len(f)*4
    mask=np.unpackbits(np.frombuffer(blob[8:],dtype=np.uint8),bitorder='little')[:count].astype(bool)
    m=f[np.flatnonzero(mask)//4];s=(np.flatnonzero(mask)%4).astype(np.uint8);den=len(s);assert den
    out={}
    for n,ws in TEST.items():
        a=np.empty((len(ws),2),dtype='<f8');i=0
        def add(st,w):
            nonlocal i
            a[i]=[np.count_nonzero(st&1)/den,np.count_nonzero(st&2)/den];i+=1
        walk_vector(m,s,ws,add);assert i==len(ws);out[n]=a
    return out,den

def fit_literal(corpus): return enc([[list(w),q,y] for w,q,y in sorted(corpus)])
def fit_suffix(corpus):
    d={}
    for w,q,y in corpus:
        for n in range(len(w)+1):
            key=(w[len(w)-n:],q); v=d.setdefault(key,[0,0]);v[0]+=y;v[1]+=1
    return enc([[list(w),q,*v] for (w,q),v in sorted(d.items())])
def predict_simple(blob,kind,ws):
    if kind=='LITERAL':
        d={(tuple(w),q):y for w,q,y in json.loads(blob)}
        return np.array([[d.get((w,q),.5) for q in range(2)] for w in ws],dtype='<f8')
    d={(tuple(w),q):a/b for w,q,a,b in json.loads(blob)}
    def get(w,q):
        for n in range(min(3,len(w)),-1,-1):
            k=(w[len(w)-n:],q)
            if k in d:return d[k]
        return .5
    return np.array([[get(w,q) for q in range(2)] for w in ws],dtype='<f8')

def fit_rpni(corpus):
    traces=[[(a,2) for a in w]+[(3+q,y)] for w,q,y in corpus]
    data=sorted(convert_i_o_traces_for_RPNI(traces),key=lambda p:(len(p[0]),p[0]))
    expected={(w[:i+1],2) for w,q,y in corpus for i in range(len(w))}|{(w+(3+q,),y) for w,q,y in corpus}
    assert set(data)==expected and len(data)==len(expected)
    model=run_RPNI(data,automaton_type='mealy',print_info=False);assert model is not None
    states=[model.initial_state]; rows=[]
    for s in states:
        row=[]
        for a in range(5):
            if a not in s.transitions: row.append(None);continue
            t=s.transitions[a]
            if t not in states: states.append(t)
            row.append([int(s.output_fun[a]),states.index(t)])
        rows.append(row)
    assert len(rows)==len(model.states)
    blob=enc(rows)
    for w,q,y in corpus: assert rp_query(rows,w,q)==y
    return blob

def rp_query(rows,w,q):
    s=0
    for a in w:
        e=rows[s][a]
        if e is None:return None
        s=e[1]
    e=rows[s][3+q]
    return None if e is None or e[0] not in (0,1) else e[0]
def predict_rpni(blob,ws):
    rows=json.loads(blob); out=[[rp_query(rows,w,q) for q in range(2)] for w in ws];missing=sum(x is None for row in out for x in row)
    return np.array([[.5 if x is None else x for x in row] for row in out],dtype='<f8'),missing

def choose2(a):return (a*(a-1)//2).sum()
def metrics(p,truth):
    target=np.column_stack((truth&1,(truth>>1)&1));pred=(p>.5).astype(np.uint8);ok=(pred==target)
    acc=float(ok.mean()); cls=[int((target==v).sum()) for v in (0,1)]
    bal=float(np.mean([ok[target==v].mean() for v in (0,1)])) if min(cls)>0 else None
    loss=float(-np.log(np.where(target,np.clip(p,.01,.99),1-np.clip(p,.01,.99))).mean())
    ps=pred[:,0]+2*pred[:,1]; same=diff=tp=fp=0; disc=[0,0]
    # lex words: suffix index 0..26, stride 27
    for j in range(27):
        x=truth[j::27]; z=ps[j::27]; total=len(x)*(len(x)-1)//2
        st=int(choose2(np.bincount(x,minlength=4))); sp=int(choose2(np.bincount(z,minlength=4)));t=int(choose2(np.bincount(4*x+z,minlength=16)))
        same+=st;diff+=total-st;tp+=t;fp+=sp-t
        for q in (0,1):
            k=int(((x>>q)&1).sum());disc[q]+=k*(len(x)-k)
    eq=.5*(tp/same+1-fp/diff) if same and diff else None
    opp=(same>=32 and diff>=32 and all(len(np.unique(target[:,q]))==2 for q in (0,1)))
    return dict(acc=acc,balanced=bal,logloss=loss,equivalence=eq,same=same,different=diff,tp=tp,fp=fp,disagree_pairs=disc,opportunity=bool(opp),ceiling=float(np.maximum(p,1-p).mean()))

def run_world(f,m,s,order,seed):
    c=train_corpus(m,s,order); assert len(c)==40 and sum(len(w)+1 for w,q,y in c)==142
    states={'VERSION':fit_version(f,c),'LITERAL':fit_literal(c),'SUFFIX':fit_suffix(c),'RPNI':fit_rpni(c)}
    assert all(len(b)+32<=CAP for b in states.values())
    pv,den=predict_version(f,states['VERSION']); assert den>0
    result={'seed':seed,'triple':m,'initial':s,'order':order,'train':[[list(w),q,y] for w,q,y in c], 'train_sha':sha(enc(c)),'support':den,'states':{k:{'b64':b64(v),'sha256':sha(v),'logical_bytes':len(v)+32} for k,v in states.items()},'lengths':{}}
    for n,ws in TEST.items():
        truth=np.array([state(m,s,w) for w in ws],dtype=np.uint8);p_r,missing=predict_rpni(states['RPNI'],ws)
        probs={'VERSION':pv[n],'LITERAL':predict_simple(states['LITERAL'],'LITERAL',ws),'SUFFIX':predict_simple(states['SUFFIX'],'SUFFIX',ws),'RPNI':p_r}
        assert len(ws)==3**n
        result['lengths'][str(n)]={'truth':packed(truth),'manifest_sha':sha(enc([(w,q,(int(t)>>q)&1) for w,t in zip(ws,truth) for q in (0,1)])),'missing_rpni':missing,'arms':{k:{'p':packed(v),'metrics':metrics(v,truth)} for k,v in probs.items()}}
    assert all(sha(states[k])==result['states'][k]['sha256'] for k in ARMS)
    # evaluator only: distinct observed source-state/action edges, observed state/query pairs
    edges=set();queries=set()
    for w,q,y in c:
        t=s
        for a in w:edges.add((t,a));t=m[a][t]
        queries.add((t,q))
    result['observed_edges']=len(edges);result['observed_state_queries']=len(queries);result['rpni_states']=len(json.loads(states['RPNI']))
    return result

def preflight(f):
    vector=[0x60d24054e17a0698,0xd5e79d89856e4f12,0xd254972fe64bd782,0xf1e3072a53c72571,0xd7c1d7393d4115c9,0x77b75928b763e1e2]
    assert np.random.PCG64(0xdeadbeaf).random_raw(6).tolist()==vector
    assert len(f)>0 and len(f)*4<=55296
    # independent scalar validation of full catalogue
    for t in f.tolist():
        reach={0}
        for _ in range(3):reach|={p[s] for p in t for s in reach}
        assert len(reach)==4 and any(p[q[s]]!=q[p[s]] for p,q in itertools.combinations(t,2) for s in range(4))
    a=[];b=[];c=[]
    for seed in PRE:
        a.append(int(rng(seed,0).integers(len(f)))*8//len(f));b.append(int(rng(seed,1).integers(4)));c.append(int(rng(seed,2).permutation(40)[0]))
    N=len(a);z={}
    for k,arr,bins in [('triple_bins',a,8),('initial',b,4),('order_first',c,40)]:
        counts=np.bincount(arr,minlength=bins);p=np.ones(bins)/bins
        if k=='triple_bins':p=np.bincount(np.arange(len(f))*8//len(f),minlength=8)/len(f)
        z[k]=float(np.max(np.abs(counts-N*p)/np.sqrt(N*p*(1-p))))
    a=np.asarray(a);b=np.asarray(b);c=np.asarray(c)
    for k,x,y in [('domains01',a%2,b%2),('domains12',b%2,c%2),('lag_initial',b[:-1]%2,b[1:]%2)]:
        u=x*2+y;z[k]=float(np.max(np.abs(np.bincount(u,minlength=4)-len(u)/4)/math.sqrt(len(u)*.25*.75)))
    assert max(z.values())<=5
    return {'vector6':True,'family_triples':len(f),'rng_n':N,'z':z}

def fixture(f):
    # fixed synthetic transitive noncommuting triple, no development RNG
    m=[[1,2,3,0],[1,0,2,3],[0,1,3,2]];s=0;order=list(range(40));c=train_corpus(m,s,order)
    assert any(t.tolist()==m for t in f)
    assert len({w for w,q,y in c})==40 and len(c)==40
    assert fit_rpni(c)==fit_rpni(c)
    assert rp_query([[None,None,None,[0,0],None]],(),1) is None
    # Two compatible hypotheses with distinct next bit: one bit from reset, states 0 and 2.
    fake=np.array([m],dtype=np.uint8);blob=fit_version(fake,[((),0,0)])
    assert np.unpackbits(np.frombuffer(blob[8:],dtype=np.uint8),bitorder='little')[:4].tolist()==[1,0,1,0]
    # full signature disambiguates reset state; direct check of posterior .5 vs 1
    assert ((0>>1)&1)+((2>>1)&1)==1 and fit_version(fake,[((),0,0),((),1,1)])[8]==4
    # exact oracle and constant test of equivalence aggregate
    truth=np.tile(np.array([0,1,2,3],dtype=np.uint8),61)[:243];p=np.column_stack((truth&1,truth>>1)).astype(float)
    met=metrics(p,truth);assert met['acc']==1 and met['equivalence']==1
    r=run_world(f,m,s,order,'FIXTURE'); assert all(len(base64.b64decode(x['b64']))+32<=CAP for x in r['states'].values())
    # worst posterior workload: full support, no observed bits, only synthetic timing.
    full=b'PC1V'+(4*len(f)).to_bytes(4,'little')+np.packbits(np.ones(4*len(f),dtype=np.uint8),bitorder='little').tobytes()
    t=time.perf_counter();p,den=predict_version(f,full);worst=time.perf_counter()-t
    assert den==len(f)*4 and all(np.allclose(v,.5) for v in p.values())
    return {'fixture_pass':True,'fixture_support':r['support'],'fixture_state_bytes':{k:v['logical_bytes'] for k,v in r['states'].items()},'worst_version_seconds':worst,'worst_support':den}

def aggregate(rows):
    assert [r['seed'] for r in rows]==list(DEV)
    report={'n':16,'means':{},'passes':{},'paired_vs_suffix':{},'opportunity_worlds':0,'info_worlds':0,'info_means':{},'seconds':sum(r['seconds'] for r in rows)}
    def entry(r,n,k): return r['lengths'][str(n)]['arms'][k]['metrics']
    for r in rows:
        for n in (5,6):
            truth=unpack(r['lengths'][str(n)]['truth']);assert len(truth)==3**n
            for k in ARMS:
                a=r['lengths'][str(n)]['arms'][k];assert metrics(unpack(a['p']),truth)==a['metrics']
        report['opportunity_worlds']+=int(all(entry(r,n,'VERSION')['opportunity'] for n in (5,6)))
        report['info_worlds']+=int(all(entry(r,n,'VERSION')['ceiling']>=.9 for n in (5,6)))
    limits={'acc':.9,'balanced':.85,'logloss':.35,'equivalence':.85}
    def good(m,k):return m is not None and (m<=limits[k] if k=='logloss' else m>=limits[k])
    for n in (5,6):report['info_means'][str(n)]=float(np.mean([entry(r,n,'VERSION')['ceiling'] for r in rows]))
    for k in ARMS:
        report['means'][k]={};report['paired_vs_suffix'][k]={}
        for n in (5,6):
            report['means'][k][str(n)]={};report['paired_vs_suffix'][k][str(n)]={}
            for v in limits:
                vals=[entry(r,n,k)[v] for r in rows];base=[entry(r,n,'SUFFIX')[v] for r in rows]
                report['means'][k][str(n)][v]=float(np.mean(vals)) if None not in vals else None
                if None not in vals and None not in base:
                    d=np.array(vals)-np.array(base);mu=float(d.mean());ci=1.96*float(d.std(ddof=1))/4
                    report['paired_vs_suffix'][k][str(n)][v]=[mu,mu-ci,mu+ci]
        nw=sum(all(good(entry(r,n,k)[v],v) for n in (5,6) for v in limits) for r in rows)
        mean_pass=all(good(report['means'][k][str(n)][v],v) for n in (5,6) for v in limits)
        report['passes'][k]={'worlds':nw,'mean_pass':mean_pass,'all_caps':all(r['states'][k]['logical_bytes']<=CAP and r['peak_traced_bytes']<=TEMP for r in rows)}
    info=report['info_worlds']>=12 and min(report['info_means'].values())>=.9
    passed=[k for k,v in report['passes'].items() if v['worlds']>=12 and v['mean_pass'] and v['all_caps']]
    report['decision']='STOP_OPPORTUNITY' if report['opportunity_worlds']<14 else 'STOP_INFO' if not info else 'STOP_REFERENCE_SUFFICIENT' if passed else 'STOP_DIAGNOSTIC_NEGATIVE'
    report['passing_arms']=passed if report['decision']=='STOP_REFERENCE_SUFFICIENT' else []
    return report

def emit(path,data,start):
    data['source_sha256']=sha(Path(__file__).read_bytes());body=enc(data)
    # Include public schedule objects allocated before tracing; count conservatively.
    schedule_bytes=sum(sys.getsizeof(w) for w,q in TRAIN)+sum(sys.getsizeof(w) for ws in TEST.values() for w in ws)+65536
    peak=tracemalloc.get_traced_memory()[1]+schedule_bytes
    assert peak<=TEMP
    elapsed=time.perf_counter()-start
    extra=enc({'peak_traced_bytes':peak,'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'seconds':elapsed})
    Path(path).write_bytes(body[:-1]+b','+extra[1:]+b'\n');print(path,elapsed,peak,flush=True)

if __name__=='__main__':
    assert os.environ.get('PYTHONHASHSEED')=='0' and os.environ.get('OPENBLAS_NUM_THREADS')=='1'
    random.seed(0);mode=sys.argv[1];out=sys.argv[2]
    if mode=='aggregate':
        rows=[json.loads(Path(x).read_bytes()) for x in sys.argv[3:]];Path(out).write_bytes(enc(aggregate(rows))+b'\n');sys.exit(0)
    tracemalloc.start();start=time.perf_counter();f=family()
    if mode=='preflight':data=preflight(f)
    elif mode=='fixture':data=fixture(f)
    elif mode=='world':
        seed=int(sys.argv[3]);assert seed in DEV
        m,s,order=generate(seed,f);data=run_world(f,m,s,order,seed)
    else:raise ValueError(mode)
    emit(out,data,start)
