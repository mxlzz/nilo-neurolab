"""AM2.1: frozen retrospective diagnostic, no network or neural training."""
import os
for var in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[var]='1'
import argparse, hashlib, io, json, pathlib, resource, time, sys
import numpy as np
RCOND=1e-6
SEEDS=range(86000,86016)
MANIFESTS={86000:'29049a636cc84d65926daec2a5c75ff7df6882ff',86004:'e3e1f5a4cb413c729dc2bb8fe10b74256baee0db',86008:'b32d6296501a7013cf40075b613248a3fe5b7d7e',86012:'a3628dcde55211d9cfe9ffc8d60546b2044e778d'}

def sha(b): return hashlib.sha256(b).hexdigest()
def gitsha(b): return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def digest(a): return sha(np.ascontiguousarray(a).tobytes())
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def guard(deadline):
    if time.monotonic()>=deadline or rss()>=1024**3: raise RuntimeError('resource guard')
def design(x): return np.column_stack((np.ones(len(x)),x))
def score(x,w): return design(x)@w
def prob(s): return np.clip((1+s)/2,0,1)
def close(a,b,atol=1e-10,rtol=0): np.testing.assert_allclose(a,b,atol=atol,rtol=rtol)

def fit(x,y,w):
    assert x.shape==y.shape==(512,16) and w.shape==(17,)
    mx,my=x.mean(0),y.mean(0)
    u,sv,vh=np.linalg.svd((x-mx).T@(y-my),full_matrices=False)
    d=design(x)
    m,_,rank,s=np.linalg.lstsq(d,y,rcond=RCOND)
    direct=np.linalg.lstsq(d,y@w[1:],rcond=RCOND)[0]
    sham=np.linalg.lstsq(d,np.roll(y,256,axis=0),rcond=RCOND)[0]
    close(m@w[1:],direct,1e-8,1e-8)
    return dict(shift=my-mx,mx=mx,my=my,Q=u@vh,ortho_s=sv,M=m,direct=direct,sham=sham,rank=int(rank),s=s,condition=float(s[0]/s[rank-1]),linear_s=np.linalg.svd(m[1:],compute_uv=False))

def predict(x,y,w,f):
    d=design(x)
    maps={'ID':x,'SHIFT':x+f['shift'],'ORTHO':(x-f['mx'])@f['Q']+f['my'],'AFFINE':d@f['M'],'SHAM':d@f['sham'],'FORK':y}
    scores={k:score(v,w) for k,v in maps.items()}
    close(scores['AFFINE'],w[0]+d@f['direct'],1e-8,1e-8)
    return scores,{k:float(np.mean((v-y)**2)) for k,v in maps.items()}

def evaluate(scores,labels,recal):
    assert labels.shape==(512,) and np.isin(labels,[0,1]).all()
    b={k:float(np.mean((prob(v)-labels)**2)) for k,v in scores.items()}
    b.update({k:float(np.mean((v-labels)**2)) for k,v in recal.items()})
    e={k:float(np.mean((v-scores['FORK'])**2)) for k,v in scores.items()}
    g=b['ID']-b['FORK']; gain=b['ID']-b['AFFINE']; shift=b['SHIFT']-b['AFFINE']; sham=b['SHAM']-b['AFFINE']
    op=g>=.002 and e['ID']>=1e-6
    hit=op and gain>=.001 and gain>=.5*g and shift>=.0005 and sham>=.0005 and e['AFFINE']<=.75*e['ID'] and e['AFFINE']<e['SHAM']
    return dict(B=b,E=e,g=g,gain=gain,shift_gain=shift,sham_gain=sham,opportunity=bool(op),hit=bool(hit))

def fixtures():
    # deterministic full-rank orthogonal-ish basis, no random draws
    i=np.arange(512)[:,None]; j=np.arange(1,17)[None,:]
    x=np.cos(2*np.pi*i*j/512); w=np.linspace(-.3,.3,17)
    for y in (x,x[:,::-1]+.1,x*np.linspace(.5,2,16)+.2):
        f=fit(x,y,w); sc,_=predict(x,y,w,f);close(sc['AFFINE'],sc['FORK'],1e-8)
        if np.array_equal(y,x): close(sc['ORTHO'],sc['FORK'],1e-8)
    z=x.copy();z[:,1]=z[:,0];f=fit(z,x,w);assert f['rank']<17
    sc,_=predict(z,x,w,f);assert np.mean((sc['AFFINE']-sc['FORK'])**2)>0
    close(prob(np.array([-3.,0.,3.])),[0.,.5,1.]);assert digest(np.array([1],dtype=np.uint8))==sha(b'\x01')
    f=fit(x,x,w);sc,_=predict(x,x,w,f);res=evaluate(sc,np.zeros(512),{'RECAL_PLASTIC':np.full(512,.5),'RECAL_FORK':np.zeros(512)})
    assert res['B']['RECAL_PLASTIC']==.25 and res['B']['RECAL_FORK']==0 and not res['opportunity']
    xx=np.concatenate((x,x)); yy=np.concatenate((x,x));a=fit(xx[:512],yy[:512],w);xx[512:]=10;yy[512:]=20;b=fit(xx[:512],yy[:512],w);assert np.array_equal(a['M'],b['M'])
    assert not np.allclose(a['sham'],a['M'])
    return {'passed':True,'cases':['identity','permutation_translation','affine','rank_deficiency_collision','intercept_clipping','hash','Brier','sham','split']}

def load_manifest(root):
    rows=[]
    for seed,expected in MANIFESTS.items():
        raw=(root/f'AM1_batch_{seed}_manifest.json').read_bytes();assert gitsha(raw)==expected
        rows.extend(json.loads(raw)['entries'])
    assert [r['seed'] for r in rows]==list(SEEDS) and sum(r['npz_bytes'] for r in rows)==25730222
    return rows

def read_world(root,e):
    seed=e['seed']; p=root/f'AM1_world_{seed}'; mb=(p/'meta.json').read_bytes();assert len(mb)==e['meta_bytes'] and gitsha(mb)==e['meta_blob'];meta=json.loads(mb);assert meta['seed']==seed
    chunks=[]
    for j,q in enumerate(e['parts']):
        b=(p/f'part{j:02}.bin').read_bytes();assert len(b)==q['bytes'] and sha(b)==q['sha256'] and gitsha(b)==q['blob'];chunks.append(b)
    raw=b''.join(chunks);assert len(raw)==e['npz_bytes']==meta['npz_bytes'] and sha(raw)==e['sha256']==meta['sha256']
    with np.load(io.BytesIO(raw),allow_pickle=False) as npz:
        assert set(npz.files)==set(meta['array_hashes'])
        for key,expected in meta['array_hashes'].items(): assert digest(npz[key])==expected,key
        names=('PLASTIC','FORK-FROZEN'); feats=[]; weights=[]; rec=[]
        for n in names:
            x=npz[n+'_diag_features'];w=npz[n+'_at12288_w'];p0=npz[n+'_at12288_P'];wr=npz[n+'_diag_recalibrated_w'];original=npz[n+'_diag_original'];recal=npz[n+'_diag_recalibrated']
            assert x.shape==(1024,16) and x.dtype==np.float64 and w.shape==wr.shape==(2,17) and p0.shape==(2,17,17)
            assert all(np.isfinite(v).all() for v in (x,w,p0,wr,original,recal))
            close(prob(design(x)@w.T),original);close(prob(score(x,wr[0])),recal[:,0]);feats.append(x);weights.append((w[0],p0[0]));rec.append(recal[:,0])
        for w,p0 in weights:
            assert np.array_equal(w,npz['PLASTIC_at5120_w'][0]) and np.array_equal(p0,npz['PLASTIC_at5120_P'][0])
        assert npz['test_y'].shape==(1024,2) and np.isin(npz['test_y'],[0,1]).all()
        assert npz['test_x'].shape==npz['test_a'].shape==(1024,)
        return dict(seed=seed,x=feats[0],y=feats[1],w=weights[1][0],labels=npz['test_y'][:,0],rec=rec,hash_count=len(meta['array_hashes']),npz_sha=sha(raw))

def serial(x):
    if isinstance(x,np.ndarray):return x.tolist()
    if isinstance(x,np.generic):return x.item()
    raise TypeError(type(x))
def write(path,obj):
    path.write_text(json.dumps(obj,default=serial,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n')
def summary(rows):
    means={k:float(np.mean([r[k] for r in rows])) for k in ('g','gain','shift_gain','sham_gain')}
    b={k:float(np.mean([r['B'][k] for r in rows])) for k in rows[0]['B']};e={k:float(np.mean([r['E'][k] for r in rows])) for k in rows[0]['E']}
    op=sum(r['opportunity'] for r in rows);hits=sum(r['hit'] for r in rows)
    gate=hits>=12 and means['gain']>=.001 and means['shift_gain']>=.0005 and means['sham_gain']>=.0005 and means['gain']>=.5*means['g'] and e['AFFINE']<=.75*e['ID'] and e['AFFINE']<e['SHAM']
    cis={}
    for k,m in means.items():
        v=np.array([r[k] for r in rows]);h=2.131449545559323*np.std(v,ddof=1)/4;cis[k]=[m-h,m+h]
    return dict(opportunity_worlds=op,hit_worlds=hits,mean_B=b,mean_E=e,contrasts=means,CI95_t_descriptive=cis,decision='STOP_NO_OPPORTUNITY' if op<12 else 'RETROSPECTIVE_ACCESS_WITNESS' if gate else 'STOP_DIAGNOSTIC_NO_INCREMENT',rows=rows)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=pathlib.Path);parser.add_argument('--out',type=pathlib.Path,required=True);parser.add_argument('--fixture-only',action='store_true');parser.add_argument('--prior-seconds',type=float,default=0);a=parser.parse_args()
    begin=time.monotonic();deadline=begin+60-a.prior_seconds;a.out.mkdir(parents=True,exist_ok=False);ledger=[]
    try:
        f=fixtures();f.update(seconds=time.monotonic()-begin,numpy=np.__version__,python=sys.version,source_sha256=sha(pathlib.Path(__file__).read_bytes()));write(a.out/'fixtures.json',f);guard(deadline)
        if a.fixture_only:return
        assert a.root is not None
        entries=load_manifest(a.root);worlds=[];fits=[]
        for i,e in enumerate(entries):
            t=time.monotonic();guard(deadline);v=read_world(a.root,e);f=fit(v['x'][:512],v['y'][:512],v['w']);worlds.append(v);fits.append(f);write(a.out/f"fit_{e['seed']}.json",f);guard(deadline);ledger.append({'seed':e['seed'],'read_fit_seconds':time.monotonic()-t})
            if i==0:
                projection=a.prior_seconds+(time.monotonic()-begin)+2*15*ledger[0]['read_fit_seconds']+5;write(a.out/'projection.json',{'seconds':projection});assert projection<60,'projection guard'
        # All fits are persisted before any evaluation metrics are computed.
        rows=[]
        for v,f in zip(worlds,fits):
            t=time.monotonic();guard(deadline);s,res=predict(v['x'][512:],v['y'][512:],v['w'],f);r=evaluate(s,v['labels'][512:],{'RECAL_PLASTIC':v['rec'][0][512:],'RECAL_FORK':v['rec'][1][512:]});r.update(seed=v['seed'],hash_count=v['hash_count'],npz_sha=v['npz_sha'],feature_residual=res);rows.append(r);write(a.out/f"eval_{v['seed']}.json",{'metrics':r,'scores':s,'probabilities':{k:prob(z) for k,z in s.items()},'labels':v['labels'][512:]});ledger.append({'seed':v['seed'],'eval_seconds':time.monotonic()-t});guard(deadline)
        out=summary(rows);write(a.out/'summary.json',out);guard(deadline)
    except Exception as exc:
        write(a.out/'STOP_INSTRUMENTAL.json',{'error':repr(exc),'ledger':ledger,'seconds':time.monotonic()-begin+a.prior_seconds});raise
    finally:
        write(a.out/'ledger.json',{'prior_seconds':a.prior_seconds,'session_seconds':time.monotonic()-begin,'rss_bytes':rss(),'steps':ledger})
if __name__=='__main__':main()
