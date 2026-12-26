"""Frozen integration fixture: parity with direct H, no scientific cohort."""
import json,sys,time,platform,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import numpy as np
from demos.ncu4i_local import load_seed,server,EXPECTED
from neurocore.consumer_port import LocalConsumer
from neurocore.dynamic_actions import dump,digest

def main():
    seed=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir();start=time.monotonic()
    h=load_seed(seed);assert digest(h.snapshot())==EXPECTED
    direct=load_seed(seed);file=out/'work.json';c=LocalConsumer(h,file,('t0','t1'))
    assert c.h.snapshot()==direct.snapshot()==h.snapshot()
    http=server(c,0);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{http.server_port}';secret=http.session_token
    log=[]
    def req(route,body=None,expected=200,auth=True,host=None):
        headers={'X-NeuroLab-Session':secret if auth else 'invalid'}
        if host:headers['Host']=host
        if body is not None:headers['Content-Type']='application/json'
        r=urllib.request.Request(url+route,headers=headers,data=None if body is None else dump(body).encode())
        try:
            with urllib.request.urlopen(r,timeout=5) as resp:code=resp.status;v=resp.read()
        except urllib.error.HTTPError as e:code=e.code;v=e.read()
        assert code==expected,(route,code,v)
        if route=='/':assert b'Laboratorio de aprendizaje' in v;return None
        a=json.loads(v);log.append(dict(route=route,body=body,status=code,response=a));return a
    def unchanged(f):
        pre=file.read_text();s=c.state();f();assert pre==file.read_text() and s==c.state()
    def reject(route,body):unchanged(lambda:req(route,body,400))
    def choose(tokens,available=['t0','t1']):return {'tokens':tokens,'available':available}
    def result(p,e,r):return {'token':p['id'],'revision':p['revision'],'effect':e,'reward':r}
    try:
        req('/');req('/state',auth=False,expected=403);req('/state',host='example.invalid',expected=403)
        t=[['alpha',False],['beta',True],['gamma',False]]
        for bad in (t[:2],[t[0],t[0],t[2]],[['alpha',0],t[1],t[2]]):reject('/choose',choose(bad))
        for mask in ([],['t0','t0'],['unknown']):reject('/choose',choose(t,mask))
        reject('/result',{'token':'none','revision':0,'effect':None,'reward':None})
        evidence=[];changed=0
        for i in range(8):
            tokens=[[s,bool((i>>j)&1)] for j,s in enumerate(direct.port.sources)]
            if i%2:tokens.reverse()
            dp=direct.port;dp.brain.set_learning(True);before=dp.digest()
            for s,b in tokens:dp.token(s,b)
            a=dp.choose(('t0','t1'));v=req('/choose',choose(tokens));p=v['pending'];assert p['action']==a and p['explored']==dp.explored and p['gate']==dp.selected
            reject('/choose',choose(tokens))
            reject('/result',result({**p,'id':'stale'},None,None))
            reject('/result',result(p,[9,9],1))
            reject('/result',result(p,[1,1],True))
            effect=None if i in (2,6) else list(dp.core.profiles[i%len(dp.core.profiles)])
            reward=None if effect is None else (-1,0,1)[i%3]
            if effect is None:dp.finish()
            else:dp.learn(tuple(effect),reward)
            z=req('/result',result(p,effect,reward));assert z['revision']==i+1 and z['pending'] is None
            assert c.h.snapshot()==direct.snapshot() and c.h.port.digest()==dp.digest() and c.h.port.core.tables()==dp.core.tables()
            assert file.read_text()==c.committed and digest(c.committed)==z['committed_sha256']
            if effect is None:assert before==dp.digest()
            else:changed+=int(before!=dp.digest())
            cp=out/f'commit{i+1}.json';cp.write_text(c.committed)
            evidence.append(dict(i=i+1,action=a,explored=p['explored'],effect=effect,reward=reward,before=before,after=dp.digest(),snapshot=digest(direct.snapshot()),committed=digest(c.committed)))
            reject('/result',result(p,effect,reward))
        assert changed>=1
        # Failure injection before replace; no commit and pending is explicitly discarded.
        stable=file.read_text();s=req('/choose',choose(t,['t0']));assert s['pending']['action']=='t0'
        with patch('neurocore.consumer_port.atomic_write',side_effect=OSError('injected before replace')):
            req('/result',result(s['pending'],[1,1],1),500)
        assert c.pending is None and file.read_text()==stable and c.h.snapshot()==direct.snapshot()
        # Simulated process restart with a pending action: committed state only.
        s=req('/choose',choose(t));pending=s['pending'];assert file.read_text()==stable
        c2=LocalConsumer(h,file,('t0','t1'));assert c2.pending is None and c2.h.snapshot()==direct.snapshot() and c2.revision==8
        try:c2.result(pending['id'],pending['revision'],None,None)
        except ValueError:pass
        else:raise AssertionError('stale after restart')
        dp=direct.port;dp.brain.set_learning(True)
        for n,b in t:dp.token(n,b)
        a=dp.choose(('t0','t1'));p2=c2.choose(t,['t0','t1'])['pending'];assert p2['action']==a and p2['explored']==dp.explored
        dp.finish();c2.result(p2['id'],p2['revision'],None,None);assert c2.h.snapshot()==direct.snapshot()
        # Corrupt copy rejected, original and committed copy unchanged.
        bad=out/'corrupt.json';bad.write_text(file.read_text().replace('"sha256":"','"sha256":"x',1))
        try:LocalConsumer(h,bad,('t0','t1'))
        except ValueError:pass
        else:raise AssertionError('corrupt accepted')
        assert digest(seed.read_text())==EXPECTED
        (out/'journal.json').write_text(dump(log)+'\n');(out/'steps.json').write_text(dump(evidence)+'\n')
        summary=dict(passed=True,transactions=8,feedback=6,noresult=2,changed=changed,http_requests=len(log),rejections=sum(r['status']>=400 for r in log),restart_continuation=True,fail_atomic=True,seed_unchanged=True,checksum_rejected=True,final_revision=c2.revision,final_digest=c2.h.port.digest(),python=platform.python_version(),numpy=np.__version__,seconds=time.monotonic()-start)
        (out/'summary.json').write_text(dump(summary)+'\n');print(dump(summary))
    finally:http.shutdown();http.server_close();thread.join()
if __name__=='__main__':main()
