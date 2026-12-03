"""Offline read-only adapter for frozen NTR03.1 aggregator.
No training, no seed generation; use only verified archived results.
Constants and helper functions copied from canonical blobs 63d24e1... and b71612e...
The source identifier is the remote driver blob, checked against every raw, not this adapter.
"""
import base64, gzip, hashlib, importlib.util, json, math, sys, types
from pathlib import Path
import numpy as np
p=Path(__file__).parent
EXPECTED_SOURCE='63d24e1f0c0edfc58a61d0a9e309c3c5d0256b7f'
PARENT='b71612e33d4c0c77df77908fc1ff3a67b2df1b3b'
EXPECTED_AGG='d58c0c98f933bb42dfa96822c0fb79a33ba32b31'
def gitblob(data):return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
def sha(data):return hashlib.sha256(data).hexdigest()
def bytes_arr(a):return np.ascontiguousarray(a,dtype='<f8').tobytes()
def hash_arr(a):return sha(bytes_arr(a))
def unarr(a):return np.frombuffer(base64.b64decode(a['f64le_b64']),dtype='<f8').reshape(a['shape']).copy()
KINDS=('NLMS','RLS','GLOBAL','GLOBAL-MATCH','DIR','WINDOW64'); RHOS=(0.,1/math.sqrt(2)); ANOM=(0,64,128,192,256,320); MEM=256*1024
MANIFESTS='''71000 763747aa2bea14f6faf098eae6b41f347a1d484a e2bb52f0fdeccafce4c356f3cc574bc16fb3e1065cd14b89185b6931d02b9b8e 1.3281205190000946 1.612247970000226
71001 7b0b3fc2f035fd1419129c4ad3d69b46c2d0e8b5 53a84f95278fb81d200364e68034d0ee152f9b7367d2dd713192baf1584c5ba1 1.2647020740000698 1.5427067410000745
71002 b49732b4bddc784c6b0dce5ae563ac7fa2715d78 24c358a855e3627b2ac86ebcf5d9a1a2f8d2457e9c8809a866ba01cbb87c0d07 1.487835133000317 1.8092655780001223
71003 ee352175f9a11e72ea1342312968a168dad38ac2 002440560a7234fc53b8feb40c48889aed8562df771f7c52403b77e971944125 1.5090807910000876 1.8308762219999153
71004 0ca40c5717e7b408b5e0ba144652faa5053f6b09 8eff3bff11c6ed42ab8ad0f62fdfdc34440f4105f38c14ff4ed25861b5a4295e 1.4750940900003116 1.797452352000164
71005 f7481df4293feea77c94a41f13cd39a8b3d475cc eaf327fb98ac5b04e6a36d8c7f4bcd717e13ee6247d5126957025953451f5afe 1.2909004949997325 1.56788163300007
71006 89fe3880fe4c09583c9f308a6589fe9d85f9e95c 8da791b77dbcc7eb01afe1f7108d5b2ca88bd55d558b04b5d369bb69ce5885b5 1.4961962440002026 1.7969567570003164
71007 13fc3b4f51de627547231126d94ed588fc87684a 6bd8367ab2d385d2dc7a6cdac1f98e310bdb5ada7402d623d82e5a2da4fd0ed8 0.9587004280000144 1.1499920750000001
71008 d017bf37e2ed278846b90c3118bd5ade2a325b47 2e60858204e58848cedba804276ead0fa753e1f15b6651e071ce9c97bebcc457 1.0033223629999952 1.2093899770000007
71009 90444cc5154a7d671946a037ca1d25f67c267c76 b67a5a43ff1ad80181a92bc7e7a875cc254aed25501e2ac07f8cfc66ec11edde 1.034932217000005 1.2574566090000303
71010 c24b1a1945ca554ca4a5531d0ecc367b79e8fd1a 770db827cfed2a5c8873a898adf5e526f12db7b618f9ba69f6f341120961692d 1.083671272999993 1.2597880409999789
71011 4c54b3a6b4a031bef9614f5d929fb10b8b06050c 7f5c393c8234f897fb7f7f86a8e5fdcf1185b97870670fccd998785972ab04fe 0.9952046239999959 1.1767122190000237
71012 c7524c1bb3f5996a54719e174594e41ad8ddea49 4de605147e06cd49afc7faa0ead1ff96962b7fbd024b5198ef6cdfbfe193faeb 1.1663825440000437 1.3895184410000638
71013 36aa4c0f3877b62f09e73331675f121ae5988dc3 999ed7cb61557817426d330621921f40456656f0bea0269af5613ae95da087ba 1.1777918400000544 1.4138391940000474
71014 e1f34d218ad76719c389299cb1f4558357c96975 3c1af7be41fef27a99cd40d1b513489ff905b4829155bbd9f36992272d05f254 1.2403132900000173 1.5178886070000317
71015 d8bf56bce7bab49d968b44dc50278e97c7a96e60 c51ea9ca7befdb01a34fe597160067bd54a069e445a3859e6689862adb2f4cd4 1.2265196260000266 null'''
def main():
    f=p/'ntr03_aggregate_frozen.py'; assert gitblob(f.read_bytes())==EXPECTED_AGG
    records=[]; paths=[]
    for line in MANIFESTS.splitlines():
        seed,blob,h,t,accounted=line.split(); seed=int(seed); t=float(t)
        if seed==71000: original=(p/'NTR03_world_71000.txt').read_bytes()
        else:
            files=sorted(p.glob(f'NTR03_world_{seed}.chunk*.b64.txt'))
            assert len(files)==(6 if seed==71001 else 5)
            s=b''.join(b''.join(f.read_bytes().split()) for f in files)
            original=b'\n'.join(s[i:i+256] for i in range(0,len(s),256))+b'\n'
        assert gitblob(original)==blob,seed
        raw=gzip.decompress(base64.b64decode(original)); assert sha(raw)==h,seed
        j=json.loads(raw); assert j['seed']==seed and j['seconds']==t and j['source_blob']==EXPECTED_SOURCE and j['parent_blob']==PARENT and j['status']=='COMPLETE' and j['error'] is None
        path=p/f'world_{seed}.b64';path.write_bytes(original);paths.append(path)
        records.append(dict(seed=seed,original_git_blob=blob,json_sha256=h,seconds=t,accounted_seconds=None if accounted=='null' else float(accounted)))
    # The frozen aggregator accesses only the listed dependency functions and constants.
    adapter=types.ModuleType('ntr03'); adapter.p=types.SimpleNamespace(sha=sha,unarr=unarr,hash_arr=hash_arr); adapter.source=lambda:EXPECTED_SOURCE; adapter.KINDS=KINDS;adapter.RHOS=RHOS;adapter.ANOM=ANOM;adapter.MEM=MEM
    sys.modules['ntr03']=adapter
    spec=importlib.util.spec_from_file_location('frozen_aggregate',f); agg=importlib.util.module_from_spec(spec); spec.loader.exec_module(agg)
    out=agg.main(paths); out['recovery']={'method':'frozen aggregator exact blob with explicit dependency adapter; no training','aggregate_blob':EXPECTED_AGG,'verified_originals':records,'known_accounted_seconds':sum(r['accounted_seconds'] for r in records if r['accounted_seconds'] is not None),'missing_accounted_seconds':[r['seed'] for r in records if r['accounted_seconds'] is None]}
    (p/'NTR03_summary.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print({k:v for k,v in out.items() if k not in ('results','recovery')}); print('known accounted seconds',out['recovery']['known_accounted_seconds'])
    for rho,x in out['results'].items():
        print('rho',rho,'opp',x['opportunity_count'],x['opportunity_gate'],'causal',x['causal_gate'],x['causal'])
        for k,v in x['functional'].items():print(k,v['gate'],v['joint_count'],v['failed_means'],{m:round(v['stats'][m][0],6) for m in ('Apre','BA','BB','BM2','SS','SR','SM2','OR','Oim','O8')})
if __name__=='__main__':main()
