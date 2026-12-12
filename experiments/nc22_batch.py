"""Instrumental batch invocation; same frozen NC2.2 functions, no case changes."""
import json,sys,time
from pathlib import Path
from nc22 import fixture,run_case,summarize,dump

out=Path(sys.argv[1])
mode=sys.argv[2]
start=time.monotonic()
if mode=='fixture':
    out.mkdir(parents=True,exist_ok=False)
    p=out/'fixture.json';obj=fixture()
elif mode=='summary':
    assert (out/'fixture.json').is_file()
    p=out/'summary.json';obj=summarize([json.loads((out/f'case{i}.json').read_text()) for i in range(8)])
else:
    i=int(mode);assert 0<=i<8 and json.loads((out/'fixture.json').read_text())['status']=='PASS'
    p=out/f'case{i}.json';assert not p.exists()
    obj=run_case(i)
with p.open('x') as f:f.write(dump(obj)+'\n')
print(mode,'wall',round(time.monotonic()-start,4),flush=True)
