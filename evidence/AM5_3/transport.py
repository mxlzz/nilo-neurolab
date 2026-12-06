import pathlib,sys,hashlib,base64,json,textwrap
from subprocess import check_output
folder=pathlib.Path(sys.argv[1]);dest=pathlib.Path('/mnt/data/am53/transport');dest.mkdir(exist_ok=True)
files=[]
for p in sorted(folder.glob('world_*.npz')):
 raw=p.read_bytes(); parts=[]
 for i,off in enumerate(range(0,len(raw),599040)):
  b=raw[off:off+599040];name=f'{p.stem}_{i:02}.b64.txt';q=dest/name;q.write_text('\n'.join(textwrap.wrap(base64.b64encode(b).decode(),4096))+'\n')
  parts.append(dict(name=name,path=f'{p.stem}/part_{i:02}.bin',bytes=len(b),sha256=hashlib.sha256(b).hexdigest(),git=hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest(),lines=len(q.read_text().splitlines())))
 files.append(dict(file=p.name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),parts=parts))
manifest=dict(files=files);(folder/'transport_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest))
