"""Offline export: retain exact raw data, plus compact decision/metric evidence.
No training, new observations, or inference from missing records.
"""
import base64, gzip, hashlib, json, sys, time, zipfile
from pathlib import Path
import numpy as np
from neurocore.core_v024 import dump

def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return (dump(x)+'\n').encode()
def pack(xs):
    a=np.asarray(xs,dtype=np.uint8);assert a.ndim==1 and np.all(a<=1)
    b=np.packbits(a,bitorder='big').tobytes();assert np.array_equal(np.unpackbits(np.frombuffer(b,dtype=np.uint8),bitorder='big')[:len(a)],a)
    return dict(n=len(a),b64=base64.b64encode(b).decode())
def archive(path,dest):
    start=time.perf_counter();p=Path(path);dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    fs=sorted(p.glob('*.json'));summary=json.loads((p/'summary.json').read_bytes()) if (p/'summary.json').exists() else None
    compact=dict(format='NC-C4.0-compact-v1',summary=summary,preflight=json.loads((p/'preflight.json').read_bytes()),cases=[],raw_manifest={})
    for f in fs:
        b=f.read_bytes();compact['raw_manifest'][f.name]=dict(bytes=len(b),sha256=sha(b))
        if not f.name.startswith('case'):continue
        d=json.loads(b);r=d.pop('result');d['raw_sha256']=sha(b);d['audit_decisions']=r['audit_decisions'];d['score']=r['score'];d['train']={k:pack(r[k]) for k in ('actions','gate_trace')};d['p_h']=r['p_h'];d['p_opportunity']=r['p_opportunity'];d['noise_gate']=r['noise_gate'];d['source_evidence']=dict(n=len(r['source_evidence']),invariant=all(a==b for a,b in r['source_evidence']),sha256=sha(canonical(r['source_evidence'])));d['snapshot_sha']=r['final_snapshot_sha'];d['snapshot_bytes']=len(r['final_snapshot'].encode());d['replay16']=r['replay16']
        d['old']=[{**{k:q[k] for k in ('counts','prediction','pred_records','gate','parameters','snapshot_sha')},'actions':pack(q['actions'])} for q in r['old']]
        d['new']={tag:{**{k:q[k] for k in ('metrics','gate','parameters','snapshot_sha')},'actions':pack([x[2] for x in q['records']]),'representation_argmax':list(map(int,[np.argmax(x[3]) for x in q['records'] if x[0]=='S'])),'representation_sha256':sha(canonical([x[3] for x in q['records'] if x[0]=='S']))} for tag,q in r['new'].items()}
        compact['cases'].append(d)
    c=canonical(compact);(dest/'ncc40_compact.json').write_bytes(c);gz=gzip.compress(c,mtime=0);b64=base64.b64encode(gz).decode();(dest/'ncc40_compact.b64').write_text(b64)
    assert gzip.decompress(base64.b64decode(b64))==c
    z=dest/'ncc40_evidence.zip'
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as f:
        for x in fs:f.write(x,'result/'+x.name)
        for name in ('run.log','time.log'):
            x=p.parent/name
            if x.exists():f.write(x,name)
        for x in sorted((p.parent/'experiments').glob('ncc40*.py')):f.write(x,'experiments/'+x.name)
        f.writestr('compact.json',c)
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        for name,v in compact['raw_manifest'].items():assert sha(f.read('result/'+name))==v['sha256']
        assert f.read('compact.json')==c
    raw=z.read_bytes();rb64=base64.b64encode(raw).decode();parts=[]
    for tag,b in [('C',b64),('R',rb64)]:
        for j in range(0,len(b),800):parts.append(f'NC4{tag}{j//800:05d}:{b[j:j+800]}')
    text='\n'.join(parts)+'\n';(dest/'ncc40_evidence_20261212.txt').write_text(text)
    print(json.dumps(dict(cases=len(compact['cases']),compact_bytes=len(c),compact_b64_chars=len(b64),compact_b64_sha256=sha(b64.encode()),compact_raw_sha256=sha(c),zip_bytes=len(raw),zip_sha256=sha(raw),text_bytes=len(text),text_sha256=sha(text.encode()),compact_lines=(len(b64)+799)//800,archive_seconds=time.perf_counter()-start),sort_keys=True))
if __name__=='__main__':archive(sys.argv[1],sys.argv[2])
