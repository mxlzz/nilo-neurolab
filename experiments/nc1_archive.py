"""Compact archive/replay of recorded NC1 actions, not a new policy evaluation."""
import base64, hashlib, json, sys, zlib
from pathlib import Path
from unittest.mock import patch
from itertools import product
from experiments import nc1
from neurocore.core_v01 import Core

def sha(b):return hashlib.sha256(b).hexdigest()
def bits(s):return iter(int(b>>(7-i)&1) for b in bytes.fromhex(s) for i in range(8))
def compact(root):
    root=Path(root);raw={p.name:p.read_bytes() for p in sorted((root/'out').glob('*.json'))}
    raw.update({p:(root/p).read_bytes() for p in ('execution.log','timing.txt')})
    cases={}
    for k,b in raw.items():
        if k.startswith('B'):
            d=json.loads(b);assert d['arms']['CORE']['a']==d['arms']['TAB']['a']
            cases[k]=[d['arms'][a]['a'] for a in ('CORE','FIX','VOTE9','NULL')]
        elif k.startswith('P'):cases[k]=json.loads(b)['actions']
    return {'cases':cases,'sha256':{k:sha(b) for k,b in raw.items()},'other':{k:b.decode() for k,b in raw.items() if k not in cases}}

def restore(d,out):
    out=Path(out);out.mkdir(exist_ok=False)
    orig=Core.decide
    def save(k,b):
        assert sha(b)==d['sha256'][k],k
        (out/k).write_bytes(b)
    for k,v in d['other'].items():save(k,v.encode())
    for k,tape in sorted(d['cases'].items()):
        if k.startswith('B'):
            i=int(k[1:3]);core,fix,vote,null=tape
            c=bits(core);n=bits(null);tab={'TAB':bits(core),'FIX':bits(fix),'VOTE9':bits(vote)}
            core_turn=[0]
            def replay_core(m):
                if not m._learning:return orig(m)
                a=next(c if core_turn[0]%2==0 else n);core_turn[0]+=1
                assert m._ready and m._core.pending is None
                m._rng.random();m._rng.random();act=m._core.emit(0.,float(a))
                m._key=(m._obs,act);m._consequence=False;m._ready=False
                return act
            def replay_table(m,cue):
                m.rng.random();m.rng.random();return next(tab[m.mode])
            with patch.object(Core,'decide',replay_core),patch.object(nc1.Table,'train',replay_table):
                result=nc1.bcase(i,list(product((0,1),repeat=4))[i])
            assert core_turn[0]==768
        else:
            i=int(k[1:3]);c=bits(tape)
            def replay_core(m):
                if not m._learning:return orig(m)
                a=next(c);assert m._ready and m._core.pending is None
                m._rng.random();m._rng.random();act=m._core.emit(0.,float(a))
                m._key=(m._obs,act);m._consequence=False;m._ready=False
                return act
            with patch.object(Core,'decide',replay_core):result=nc1.pcase(i)
        save(k,(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n').encode())
    assert set(p.name for p in out.iterdir())==set(d['sha256'])
    print('exact recovery',len(d['sha256']),'files')

if __name__=='__main__':
    if sys.argv[1]=='pack':
        d=compact(sys.argv[2]);b=json.dumps(d,sort_keys=True,separators=(',',':')).encode()
        Path(sys.argv[3]).write_text(base64.b64encode(zlib.compress(b,9)).decode()+'\n')
    elif sys.argv[1]=='restore':
        d=json.loads(zlib.decompress(base64.b64decode(Path(sys.argv[2]).read_text())))
        restore(d,sys.argv[3])
    else:raise ValueError('command')
