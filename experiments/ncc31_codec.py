"""Lossless archive codec for the actual recorded NC-C3.1 traces.
Prediction is compression only, not new training or data imputation.
Decoder verifies exact original runner JSON SHA256. Uses Python Random
as in the frozen generator (Python 3.13.5). No neuronal replay.
"""
import json,hashlib,random,copy,gzip,base64,sys
from pathlib import Path
from ncc31_audit import PHASES,canonical,audit
IDS=tuple('a'+str(i) for i in range(6))

def tape(rng,k,n):
    out=[]
    for _ in range(n):
        b=list(range(k));rng.shuffle(b);out+=b
    return out

def specification(case,reg):
    rng=random.Random(case['seed']+1)
    a=list(IDS[:2] if reg else IDS[:4]);rng.shuffle(a)
    if not reg:
        b=list(IDS[4:]);rng.shuffle(b);a+=b
    assert a==case['target']
    if reg:return [('train',2,True,tape(rng,2,256)),('probe',2,False,tape(rng,2,32))]
    t1=tape(rng,4,256);t2=tape(rng,6,256)
    p=[tape(rng,4,32),tape(rng,4,32),tape(rng,6,32),tape(rng,6,32),tape(rng,6,32)]
    return [(phase,k,learn,t) for (phase,k,n,learn),t in zip(PHASES,[t1,p[0],t2,*p[1:]])]

def transform(c,arm,reg,actual=None,exceptions=None):
    assert (actual is None)!=(exceptions is None)
    rng=random.Random(c['seed']);q={};out=[];delta=[];over={} if exceptions is None else dict(exceptions);used=set()
    if exceptions is not None:assert len(over)==len(exceptions)
    target=c['target'];j=0
    for phase,k,learn,t in specification(c,reg):
        ids=list(IDS[:k]);
        if phase=='retired':ids.remove(target[0])
        for z in t:
            key=z if arm=='TAB' else 0
            if arm in ('TAB','REACT'):guess=max(ids,key=lambda a:q.get((key,a),0))
            else:guess=target[z] if target[z] in ids else ids[0]
            if learn and len(ids)>1:
                u,v=rng.random(),rng.random()
                if u<.5:guess=ids[int(v*len(ids))]
            if actual is not None:
                a=actual[j][1 if reg else 2]
                if a!=guess:delta.append([j,int(a[1:])])
            else:
                a=IDS[over[j]] if j in over else guess
                if j in over:used.add(j)
            assert a in ids
            reward=1 if a==target[z] else -1
            row=[z,a,reward if learn else None] if reg else [phase,z,a,reward if learn else None]
            if actual is not None:assert row==actual[j]
            out.append(row)
            if learn and arm in ('TAB','REACT'):
                old=q.get((key,a),0);q[(key,a)]=old+.5*(reward-old)
            j+=1
    if actual is not None:assert j==len(actual);return delta
    assert used==set(over);return out

def encode(raw):
    r=copy.deepcopy(raw)
    for group,reg in [('F',False),('R',True)]:
        for c in r[group]:
            for arm,x in c['arms'].items():
                delta=transform(c,arm,reg,actual=x.pop('trace'))
                x['exceptions']=delta
    return dict(codec='ncc31-exceptions-v1',raw_sha256=hashlib.sha256(canonical(raw)).hexdigest(),data=r)

def decode(archive):
    assert archive['codec']=='ncc31-exceptions-v1';r=copy.deepcopy(archive['data'])
    for group,reg in [('F',False),('R',True)]:
        for c in r[group]:
            for arm,x in c['arms'].items():x['trace']=transform(c,arm,reg,exceptions=x.pop('exceptions'))
    assert hashlib.sha256(canonical(r)).hexdigest()==archive['raw_sha256']
    return r

if __name__=='__main__':
    raw=json.loads(Path(sys.argv[1]).read_bytes())
    if 'codec' in raw:r=decode(raw);print(json.dumps(audit(r),sort_keys=True))
    else:
        enc=encode(raw);assert decode(enc)==raw
        Path(sys.argv[2]).write_bytes(canonical(enc));print('LOSSLESS',enc['raw_sha256'],sum(len(a['exceptions']) for g in ('F','R') for c in enc['data'][g] for a in c['arms'].values()))
