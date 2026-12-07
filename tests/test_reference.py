"""R0.3 technical parity only; no generator, RNG, new worlds or scientific gates."""
import base64
import hashlib
import io
import json
import resource
import sys
import time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info
from neurocore.reference import Reference, MODELS, LIMIT, LAMBDA, DELTA, action_for_score


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def blob(b):
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()


def ah(a):
    a = np.ascontiguousarray(a)
    return sha(str(a.dtype).encode()+str(a.shape).encode()+a.tobytes())


def state(m):
    return tuple(a.tobytes() for a in (m._w,m._P,m._n))


def digest(m):
    return (m._t,m._prev,m._phase,m._a,m._c,state(m),None if m._phi is None else m._phi.tobytes())


def reject(m, fn):
    old = digest(m)
    try:
        fn()
    except (ValueError,TypeError,OverflowError,FloatingPointError,IndexError):
        require(old==digest(m),'rejected call mutated state')
        return
    raise RuntimeError('invalid call accepted')


def step(m,x,r):
    m.observe(x)
    tick,p,a=m.decide()
    m.finish(tick,r)
    return p,a


def rehash(doc):
    enc=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    doc['sha256']=sha(enc(doc['payload']))
    return enc(doc)


def fixtures():
    checks=[]
    for v in [-1.,1.,0.,-0.,DELTA,-DELTA,np.nextafter(0.,1.),np.nextafter(0.,-1.),np.nextafter(DELTA,1.),np.nextafter(DELTA,0.),np.nextafter(-DELTA,-1.),np.nextafter(-DELTA,0.)]:
        require(action_for_score(v)==(-1 if v < -1e-10 else 1),'boundary policy')
    for name in MODELS:
        m=Reference(name); peer=Reference(name)
        empty=m.snapshot(); peer.restore(empty); require(peer.snapshot()==empty,'empty restore')
        reject(m,m.decide); reject(m,lambda:m.observe((1,1,0,1)))
        reject(m,lambda:m.warmup((True,1,0,1)))
        m.warmup((1,1,0,1)); reject(m,lambda:m.warmup((1,1,0,1)))
        m.observe((-1,1,0,1)); require(m.observed_context==1,'lag')
        reject(m,m.snapshot); reject(m,lambda:m.finish(1,.5)); reject(m,lambda:m.observe((1,1,0,1)))
        tick,p,a=m.decide(); require((tick,p,a)==(1,0.,1),'initial decision')
        reject(m,m.decide); reject(m,lambda:m.finish(2,.5)); reject(m,lambda:m.finish(1,float('nan')))
        reject(m,lambda:m.finish(1,.86)); reject(m,lambda:m.finish(1,True))
        phi=m._phi.copy(); m.finish(tick,-.5)
        require(np.allclose(m._w[0],-5*phi/(LAMBDA+10),atol=1e-14,rtol=0),'first analytic update')
        require(m._n[0]==1,'first count'); reject(m,lambda:m.finish(1,-.5))
        # Independent equation and orthogonal/unused context preservation.
        m.observe((1,0,1,1)); require(m.observed_context==-1,'lag 2')
        j=1 if name==MODELS[1] else 0
        w=m._w.copy(); P=m._P.copy(); n=m._n.copy(); f=m._phi.copy()
        t,p,a=m.decide(); v=P[j]@f; k=v/(LAMBDA+f@v)
        expected_w=w[j]+k*(a*.5-w[j]@f); expected_P=(P[j]-np.outer(k,v))/LAMBDA
        m.finish(t,.5)
        require(np.array_equal(m._w[j],expected_w) and np.array_equal(m._P[j],(expected_P+expected_P.T)*.5),'original equation')
        if j: require(np.array_equal(m._w[0],w[0]) and np.array_equal(m._P[0],P[0]),'unused CTX')
        else: require(abs((m._w[0]-w[0])@phi)<1e-14,'FIR other projection')
        before=state(m); p,a=step(m,(-1,1,0,1),None)
        require(a==-1 and p<0 and state(m)==before,'learned negative action/no reward')
        require(m._prev==-1 and m._t==3,'active clock')
        old=m.snapshot(); peer.restore(old); require(peer.snapshot()==old,'ready restore')
        require(not np.shares_memory(m._w,peer._w),'restore alias')
        require(step(m,(1,0,1,1),0.)==step(peer,(1,0,1,1),0.) and m.snapshot()==peer.snapshot(),'restore continuation')
        require(sum(m._n)==3,'zero reward is event')
        for x in [(2,1,0,1),(1,1,0,0),(1,2,0,1),(1,float('inf'),0,1),(1,1,0)]:reject(m,lambda x=x:m.observe(x))
        reject(m,lambda:m.restore(b'{}')); reject(m,lambda:m.restore(Reference(MODELS[1] if j==0 else MODELS[0]).snapshot()))
        for key,value in [('n',[-1]*len(m._n)),('w',[1.]),('P',[[[-1.]]]),('t',True)]:
            doc=json.loads(m.snapshot()); doc['payload'][key]=value; reject(m,lambda doc=doc:m.restore(rehash(doc)))
        doc=json.loads(m.snapshot()); doc['payload']['t']=LIMIT; m.restore(rehash(doc)); reject(m,lambda:m.observe((1,1,0,1)))
        bad=Reference(name); bad.warmup((1,1,0,1)); bad.observe((-1,1,0,1)); t,_,_=bad.decide(); bad._P[0]=-np.eye(bad._P.shape[-1])*10
        reject(bad,lambda:bad.finish(t,.5))
        require(np.min(np.linalg.eigvalsh(peer._P))>0,'fixture SPD')
        # Controlled cancellation and unrounded score; independent update for both action signs.
        for value in (-.5, .5, -1e-12, 1e-12):
            sample=Reference(name); sample.warmup((1,1,0,1)); sample.observe((-1,1,0,1))
            sample._w[0,0]=value/sample._phi[0]
            expected=float(sample._w[0]@sample._phi); t,p,a=sample.decide()
            require(p==expected and a==(-1 if p < -1e-10 else 1),'unrounded policy')
            z=.25; r=a*z; require(a*r==z,'target invariance')
            w=sample._w[0].copy(); P=sample._P[0].copy(); f=sample._phi.copy(); v=P@f; k=v/(.995+f@v)
            sample.finish(t,r); require(np.array_equal(sample._w[0],w+k*(z-w@f)),'action update')
        if name==MODELS[0]:
            sample=Reference(name); sample.warmup((1,1,0,1)); sample.observe((-1,1,0,1)); sample._w[0]=[.25,0,-.25,0]
            t,p,a=sample.decide(); require(abs(p)<=DELTA and a==1,'cancellation tie'); sample.finish(t,None)
        for version in (1,2):
            doc=json.loads(peer.snapshot())
            if version==1: doc['payload']['version']=1; doc['payload']['config']={'lambda':.995,'initial_precision':10.}
            else: doc['payload']['config']['delta']=2e-10
            reject(peer,lambda doc=doc:peer.restore(rehash(doc)))
        bad=Reference(name); bad.warmup((1,1,0,1)); bad.observe((-1,1,0,1)); t,_,_=bad.decide(); bad._n[0]=LIMIT
        reject(bad,lambda:bad.finish(t,.5))
        checks.append(dict(model=name,logical_ready=peer.logical_bytes(),snapshot_bytes=len(peer.snapshot()),T01='PASS',T02='PASS'))
    return checks


def guard(deadline):
    require(time.monotonic()<deadline,'STOP_BUDGET')
    require(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024<1024**3,'STOP_RSS')


def load(row,root):
    seed,size,h,s=row.split(); p=root/('NeuroLab_P1_1_world_'+seed)
    raw=base64.b64decode(Path(str(p)+'.b64.txt').read_bytes().translate(None,b' \t\r\n'),validate=True)
    summary=Path(str(p)+'.json.txt').read_bytes()
    if blob(summary)!=s and blob(summary.rstrip(b'\n')+b'\n')==s:summary=summary.rstrip(b'\n')+b'\n'
    require(len(raw)==int(size) and sha(raw)==h and blob(summary)==s,'STOP_ARCHIVE_UNAVAILABLE')
    sm=json.loads(summary); require(sm['npz_sha256']==h,'archive summary')
    parts=[blob(raw[i:i+2250000]) for i in range(0,len(raw),2250000)]
    return int(seed),np.load(io.BytesIO(raw),allow_pickle=False),sm,parts


class ParityError(RuntimeError):
    pass


def world(z,sm,deadline,report):
    require(set(z.files)==set(sm['hashes']),'array set')
    for k,h in sm['hashes'].items():require(ah(z[k])==h,'array hash '+k)
    report['verified_arrays']=len(z.files)
    x=z['x']; c=z['c']; mask=z['mask']; require(x.shape==(8193,4),'x shape')
    for name in MODELS:
        for cond in ('COMPAT','CONFLICT','NULL'):
            root=cond+'/'+name; stat=dict(model=name,condition=cond,ticks=0,max_pred_abs=0.,max_w_abs=0.,max_P_abs=0.,checkpoints=0,action_mismatch=0,branches={})
            report['arms'].append(stat)
            def fail(msg,**kw):
                stat['first_failure']={'message':msg,**kw}
                raise ParityError(msg)
            def checkpoint(m,key):
                for field in ('w','P','n'):
                    arr=getattr(m,'_'+field); expected=z[root+'/state/'+key+'/'+field]
                    if field!='n':
                        stat['max_'+field+'_abs']=max(stat['max_'+field+'_abs'],float(np.max(np.abs(arr-expected))))
                    ok=np.array_equal(arr,expected) if field=='n' else np.allclose(arr,expected,atol=1e-10,rtol=1e-9)
                    if not ok:fail('checkpoint mismatch',key=key,field=field)
                require(np.isfinite(m._P).all() and np.max(np.abs(m._P-m._P.transpose(0,2,1)))<1e-10 and np.min(np.linalg.eigvalsh(m._P))>0,'STOP_NUMERIC')
                stat['checkpoints']+=1
            def trace(m,lo,hi,br,offset,truth,events):
                ref=z[root+'/pred/'+br]; target=z[cond+'/z/'+truth]; before=state(m)
                bs=stat['branches'].setdefault(br,dict(ticks=0,max_error=0.,tie=0,negative=0,positive=0,historical=0,historical_reward=0,historical_no_reward=0,v2_q_mismatch=0,max_abs_p_mismatch=0.,max_abs_q_mismatch=0.,first=[]))
                for i in range(lo,hi):
                    if i%256==0:guard(deadline)
                    m.observe(x[i+1]); t,p,a=m.decide(); q=float(ref[i-offset]); e=abs(p-q)
                    stat['ticks']+=1; stat['max_pred_abs']=max(stat['max_pred_abs'],e)
                    if m.observed_context!=int(c[i]):fail('context mismatch',branch=br,tick=i)
                    if e>1e-10+1e-9*abs(q):fail('prediction mismatch',branch=br,tick=i,p=p,expected=q)
                    if not np.isfinite(p) or not np.isfinite(q):fail('nonfinite prediction',branch=br,tick=i)
                    bs['ticks']+=1; bs['max_error']=max(bs['max_error'],e)
                    bs['negative' if p < -1e-10 else ('positive' if p > 1e-10 else 'tie')]+=1
                    b=1 if q>=0 else -1; cq=-1 if q < -1e-10 else 1; ev=bool(events and mask[i])
                    if a!=(-1 if p < -1e-10 else 1):fail('v2 rule mismatch',branch=br,tick=i,p=p,a=a)
                    if a!=b:
                        stat['action_mismatch']+=1; bs['historical']+=1; bs['historical_reward' if ev else 'historical_no_reward']+=1
                        bs['max_abs_p_mismatch']=max(bs['max_abs_p_mismatch'],abs(p)); bs['max_abs_q_mismatch']=max(bs['max_abs_q_mismatch'],abs(q))
                        if max(abs(p),abs(q))>(2e-10)/(1-1e-9):fail('historical action outside margin',branch=br,tick=i,p=p,q=q,a=a,b=b)
                    if a!=cq:
                        bs['v2_q_mismatch']+=1
                        if not ((p < -1e-10) != (q < -1e-10)) or max(abs(p+1e-10),abs(q+1e-10))>e:fail('v2 boundary mismatch',branch=br,tick=i,p=p,q=q)
                    if (a!=b or a!=cq) and len(bs['first'])<3:bs['first'].append(dict(i=i,p=p,q=q,a=a,b=b,canonical_q=cq,reward=ev))
                    if ev:
                        r=float(a*target[i]); require(a*r==target[i],'target invariance'); m.finish(t,r)
                    else:m.finish(t,None)
                if not events or not mask[lo:hi].any():require(state(m)==before,'no feedback mutation')
            m=Reference(name); m.warmup(x[0]); snap={}
            for ph,lo,hi in [('A',0,2048),('N1',2048,2560),('B',2560,4608),('N2',4608,5120)]:
                trace(m,lo,hi,'PREFIX',0,'CLEAN',True); checkpoint(m,ph)
                if ph in ('N1','N2'):snap[ph]=m.snapshot()
            nb=Reference(name); nb.restore(snap['N1']); trace(nb,2560,5120,'NO-B',2560,'CLEAN',False)
            for br in (('CLEAN',) if cond=='NULL' else ('CLEAN','SHIFT','OUTLIER','FROZEN-C')):
                fork=Reference(name); fork.restore(snap['N2']); truth='SHIFT' if br=='FROZEN-C' else br
                trace(fork,5120,7168,br,5120,truth,br!='FROZEN-C'); checkpoint(fork,br+'/C')
                trace(fork,7168,8192,br,5120,truth,False); checkpoint(fork,br+'/N3')
            require(stat['ticks']==(10752 if cond=='NULL' else 19968),'tick count')
    require(sum(s['ticks'] for s in report['arms'])==101376,'world count')


def main():
    start=time.monotonic(); deadline=start+290.; out=Path('results/R0_3_result.json')
    require(not out.exists(),'no repeat'); require(np.__version__=='2.3.5' and all(t['num_threads']==1 for t in threadpool_info()),'runtime')
    report=dict(status='RUNNING',fixture=None,worlds=[],module_sha256=sha(Path('neurocore/reference.py').read_bytes()),harness_sha256=sha(Path(__file__).read_bytes()),budget_seconds=290,preflight_allowance_seconds=10)
    try:
        report['fixture']=fixtures(); controls=time.monotonic()-start; guard(deadline)
        expected_parts=json.loads(Path('parts.json').read_text()); require(len(expected_parts)==16,'manifest parts')
        for row in Path('manifest.tsv').read_text().splitlines():
            wstart=time.monotonic(); seed,z,sm,parts=load(row,Path('archive'))
            item=dict(seed=seed,arms=[],parts=parts,status='RUNNING');report['worlds'].append(item)
            try:
                require(parts==expected_parts[str(seed)],'archive parts'); world(z,sm,deadline,item);item['status']='PASS'
            except Exception:
                item['status']='STOP'; raise
            finally:z.close();item['seconds']=time.monotonic()-wstart
            if len(report['worlds'])==1:
                report['projection_seconds']=controls+item['seconds']*24+20
                require(report['projection_seconds']<=290,'STOP_BUDGET_PROJECTION')
            guard(deadline)
        require(len(report['worlds'])==16,'worlds'); report['status']='PASS'
    except Exception as e:
        report['status']='STOP'; report['error']=type(e).__name__+': '+str(e)
    finally:
        report['elapsed_seconds']=time.monotonic()-start;report['rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
        report['decisions']=sum(a['ticks'] for w in report['worlds'] for a in w['arms']);report['worlds_passed']=sum(w['status']=='PASS' for w in report['worlds'])
        out.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n');print(json.dumps(report,allow_nan=False),flush=True)
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__':sys.exit(main())
