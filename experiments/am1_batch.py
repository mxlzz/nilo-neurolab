import pathlib,sys,json,hashlib,base64,subprocess,time,os
r=pathlib.Path('/mnt/data/am1');g=json.loads((r/'guard.json').read_text());assert g['pass'];start=int(sys.argv[1]);assert start in (86000,86004,86008,86012)
assert all((r/f'world_{s}.npz').exists() and (r/f'world_{s}.json').exists() for s in range(86000,start))
assert not any((r/f'world_{s}.npz').exists() or (r/f'world_{s}.json').exists() for s in range(start,start+4))
spent=g['preflight_seconds']+g['fixture_seconds']+sum(json.loads((r/f'world_{s}.json').read_text())['calc_seconds'] for s in range(86000,start));entries=[];batch_start=time.monotonic()
for s in range(start,start+4):
 remain=600-spent-20;assert remain>0
 cp=subprocess.run([sys.executable,str(r/'am1.py'),'world','--seed',str(s),'--remaining',str(remain)],env={**os.environ,'PYTHONHASHSEED':'0'},timeout=remain+10,check=True)
 meta=json.loads((r/f'world_{s}.json').read_text());spent+=meta['calc_seconds'];b=(r/f'world_{s}.npz').read_bytes();parts=[]
 for i in range(0,len(b),600000):
  q=b[i:i+600000];name=f'world_{s}_part{i//600000:02d}.txt';(r/name).write_text(base64.b64encode(q).decode()+'\n');parts.append({'name':name,'bytes':len(q),'sha256':hashlib.sha256(q).hexdigest(),'blob':hashlib.sha1(b'blob '+str(len(q)).encode()+b'\0'+q).hexdigest()})
 q=(r/f'world_{s}.json').read_bytes();entries.append({'seed':s,'npz_bytes':len(b),'sha256':meta['sha256'],'calc_seconds':meta['calc_seconds'],'meta_blob':hashlib.sha1(b'blob '+str(len(q)).encode()+b'\0'+q).hexdigest(),'meta_bytes':len(q),'parts':parts})
manifest={'start':start,'entries':entries,'accounted_seconds':spent,'batch_wall_seconds':time.monotonic()-batch_start};(r/f'batch_{start}_manifest.json').write_text(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n');print(json.dumps(manifest),flush=True)
