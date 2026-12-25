"""Build offline inspection replay from archived NC-U4-G journals, not inference."""
import json,sys,hashlib
from pathlib import Path
root,out=map(Path,sys.argv[1:3]);data={}
for p in sorted(root.glob('*_*/summary.json')):
 folder=p.parent;rows=[json.loads(s) for s in (folder/'train.jsonl').read_text().splitlines()];summary=json.loads(p.read_text());probes=json.loads((folder/'probes.json').read_text())
 assert len(rows)==2048 and len(probes['hold'])==32
 timeline=[]
 for i in range(0,len(rows),16):
  batch=rows[i:i+16];timeline.append(dict(block=i//16+1,gate=batch[-1]['gate'],correct=sum(r['reward']==1 for r in batch),explored=sum(r['explored'] for r in batch)))
 data[folder.name]=dict(hits=summary['hits'],retained=summary['retained'],gate=summary['gate'],regression=summary['regression'],losses=summary['gate_state']['errors'],count=summary['gate_state']['n'],timeline=timeline,probes=probes['hold'],last=rows[-1],first=rows[0])
assert set(data)=={f'{i}_{m}' for i in (0,2) for m in ('SELECT','FIX','FULL')}
template=Path(__file__).with_name('ncu4g_template.html').read_text()
assert template.count('__DATA__')==1
out.write_text(template.replace('__DATA__',json.dumps(data,separators=(',',':')).replace('<','\\u003c')))
print(out.stat().st_size,hashlib.sha256(out.read_bytes()).hexdigest())
