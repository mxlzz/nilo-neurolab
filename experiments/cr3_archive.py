"""Lossless archive codec and independent arithmetic audit of CR3.0 records.
The decoder replays recorded actions for transport verification only; no new cases.
"""
import base64
import hashlib
import itertools
import json
import random
import sys
from pathlib import Path
from experiments.cr3_0 import PHASES, run_arm, summarize

MODES = ('ACT', 'COACT', 'FIX', 'PERM', 'TAB')
N = sum(PHASES)
CASES = list(itertools.product((0,1),(0,1),(0,4),(0,1)))


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':')).encode()


def sha(x):
    return hashlib.sha256(x).hexdigest()


def packbits(xs):
    assert len(xs) == N and all(x in (0,1) for x in xs)
    return base64.b64encode(bytes(sum(xs[i+j]<<j for j in range(8)) for i in range(0,N,8))).decode()


def unpackbits(s):
    b = base64.b64decode(s, validate=True)
    assert len(b) == N//8
    return [(x>>j)&1 for x in b for j in range(8)]


def audit_case(c):
    i,a,b,delay,rep = (c[x] for x in ('idx','a','b','delay','rep'))
    seed = c['seed']
    assert (a,b,delay,rep) == CASES[i] and seed == 2026120903100+i
    rng = random.Random(seed)
    tape = [(rng.random(),rng.random()) for _ in range(N)]
    primary = c['arms']['ACT']
    perm_rng = random.Random(seed+1000000)
    perm = []
    k = 0
    for n in PHASES:
        part = [r[1] for r in primary['raw'][k:k+n]]
        perm_rng.shuffle(part)
        perm.extend(part)
        k += n
    assert primary['raw'] == c['arms']['TAB']['raw']
    for mode in MODES:
        ar=c['arms'][mode]
        assert len(ar['raw']) == N and len(ar['snapshots']) == 5
        w=[128]*4
        k=off=updates=0
        tick=32
        probes=[]; curves=[]; ws=[]; ts=[]
        def probe(targets):
            return [8*int(int(w[2*j+1]>w[2*j])==targets[j]) for j in (0,1)]
        probes.append(probe((a,b))); ws.append(w[:]); ts.append(tick)
        for phase,(cue,target,n) in enumerate(zip((0,1,0),(a,b,1-a),PHASES)):
            correct=[]
            for _ in range(n):
                row=ar['raw'][k]
                action,reward,delivered,*tail=row
                u,v=tape[k]
                chosen=int(v>=.5) if u<.25 else int(w[2*cue+1]>w[2*cue])
                assert action==chosen and reward==(1 if action==target else -1)
                assert delivered==(perm[k] if mode=='PERM' else reward)
                mask=(sum(1<<j for j in range(4) if w[j]>0 and (j//2==cue or delay==4))
                      if mode=='COACT' else 1<<(2*cue+action))
                assert mask==tail[-1]
                new=w[:] if mode=='FIX' else [max(0,min(255,x+16*delivered*((mask>>j)&1))) for j,x in enumerate(w)]
                assert new==tail[:4]
                off+=sum(x!=y and j//2!=cue for j,(x,y) in enumerate(zip(w,new)))
                updates+=sum(x!=y for x,y in zip(w,new))
                w=new
                correct.append(int(reward==1)); k+=1; tick+=2+delay
            curves.append([sum(correct[j:j+n//4]) for j in range(0,n,n//4)])
            tick+=32; probes.append(probe((a if phase<2 else 1-a,b))); ws.append(w[:]); ts.append(tick)
            if phase==0:
                tick+=160; probes.append(probe((a,b))); ws.append(w[:]); ts.append(tick)
        assert ar['probes']==probes and ar['curves']==curves and ar['off']==off and ar['updates']==updates
        assert ar['F']==all(x>=7 for x in (probes[1][0],probes[2][0],*probes[3],*probes[4]))
        for snap,expected_w,t in zip(ar['snapshots'],ws,ts):
            d=json.loads(snap)
            assert d['weights']==expected_w and d['pending'] is None
            assert (d['t'] if mode=='TAB' else d['kernel']['tick'])==t
            if mode!='TAB': assert not any(d['e'])
        if mode=='ACT':
            assert ar['lesion']==(sum(probes[-1])-8*int(1-a==0)-8*int(b==0))/16
        else: assert ar['lesion'] is None
    return N*len(MODES)


def encode(directory):
    records=[]; cases=[]
    for i in range(len(CASES)):
        data=(directory/f'case_{i:02}.json').read_bytes(); c=json.loads(data)
        assert canon(c)==data and c['idx']==i
        audit_case(c); cases.append(c)
        actions=[packbits([r[0] for r in c['arms'][m]['raw']]) for m in MODES[:-1]]
        delivered=packbits([int(r[2]==1) for r in c['arms']['PERM']['raw']])
        records.append([i,sha(data),*actions,delivered])
    rawsum=(directory/'summary.json').read_bytes(); s=json.loads(rawsum)
    derived=summarize(cases); derived['internal_seconds']=s['internal_seconds']
    assert canon(derived)==rawsum
    return dict(format='CR3.0-recorded-action-bits-v1', order=list(MODES[:-1]), records=records,
                internal_seconds=s['internal_seconds'], summary_sha256=sha(rawsum))


def decode(archive, out):
    assert archive['format']=='CR3.0-recorded-action-bits-v1' and archive['order']==list(MODES[:-1])
    assert len(archive['records'])==len(CASES)
    out.mkdir(parents=True, exist_ok=False)
    cases=[]; checked=0
    for expected_i,(i,h,*streams) in enumerate(archive['records']):
        assert i==expected_i and len(streams)==5
        a,b,d,r=CASES[i]
        actions={m:unpackbits(s) for m,s in zip(MODES[:-1],streams[:4])}
        actions['TAB']=actions['ACT']
        rewards=[2*x-1 for x in unpackbits(streams[-1])]
        arms={m:run_arm(m,a,b,d,[(0.,float(x)) for x in actions[m]],rewards if m=='PERM' else None) for m in MODES}
        c=dict(idx=i,seed=2026120903100+i,a=a,b=b,delay=d,rep=r,arms=arms)
        checked+=audit_case(c)
        data=canon(c)
        assert sha(data)==h, (i,sha(data),h)
        (out/f'case_{i:02}.json').write_bytes(data); cases.append(c)
    s=summarize(cases); s['internal_seconds']=archive['internal_seconds']; data=canon(s)
    assert sha(data)==archive['summary_sha256']
    (out/'summary.json').write_bytes(data)
    print(json.dumps(dict(cases=len(cases), decisions_audited=checked, case_hashes='16/16 exact', summary_hash=sha(data), status='PASS')))


if __name__=='__main__':
    if sys.argv[1]=='pack':
        archive=encode(Path(sys.argv[2])); Path(sys.argv[3]).write_bytes(canon(archive))
    elif sys.argv[1]=='restore':
        decode(json.loads(Path(sys.argv[2]).read_bytes()),Path(sys.argv[3]))
    else: raise ValueError('pack or restore')
