import base64,hashlib,json,time,sys,importlib.metadata as md
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_info
start=time.monotonic()
def sha(b):return hashlib.sha256(b).hexdigest()
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
source=Path('archive/NeuroLab_P1_1_source.py.txt').read_bytes()
assert sha(source)== 'ba6fda15a9d3eb1546270b4264848fffb024bc7f91bbaad55b4d10e316ce8fb7',sha(source)
assert blob(source)=='1f18726e064f4b101c0fe233e77e6f23ea531a66'
rows=[]
for line in Path('manifest.tsv').read_text().splitlines():
    seed,size,h,s=line.split(); p=Path('archive')/('NeuroLab_P1_1_world_'+seed)
    raw=base64.b64decode(Path(str(p)+'.b64.txt').read_bytes().translate(None,b' \t\r\n'),validate=True)
    summary=Path(str(p)+'.json.txt').read_bytes()
    if blob(summary)!=s and blob(summary.rstrip(b'\n')+b'\n')==s:summary=summary.rstrip(b'\n')+b'\n'
    assert len(raw)==int(size) and sha(raw)==h,(seed,len(raw),sha(raw))
    assert blob(summary)==s,(seed,blob(summary),s)
    assert json.loads(summary)['npz_sha256']==h
    rows.append(dict(seed=int(seed),bytes=len(raw),sha256=h,summary_blob=s))
rt=dict(python=sys.version,numpy=np.__version__,threadpools=threadpool_info(),record={n:sha(md.distribution(n).read_text('RECORD').encode()) for n in ('numpy','threadpoolctl')})
assert np.__version__=='2.3.5' and all(x['num_threads']==1 for x in rt['threadpools'])
res=dict(rows=rows,source_sha256=sha(source),runtime=rt,seconds=time.monotonic()-start)
Path('results/preflight.json').write_text(json.dumps(res,indent=2)+'\n')
print(json.dumps({k:v for k,v in res.items() if k!='rows'}));print('verified',len(rows),sum(x['bytes'] for x in rows))
