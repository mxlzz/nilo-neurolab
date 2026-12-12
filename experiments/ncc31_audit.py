"""Audit/reconstruct raw decision traces without executing neurons or training.
Input raw runner JSON or compact archive JSON (see compact() / expand()).
"""
import json,hashlib,gzip,base64,sys,collections,random,copy
from pathlib import Path
PHASES=(('train1',4,1024,True),('initial',4,128,False),('train2',6,1536,True),('common',4,128,False),('joint',6,192,False),('retired',6,192,False),('returned',6,192,False))

def sha(data):return hashlib.sha256(data).hexdigest()
def canonical(data):return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def packed(data):return base64.b64encode(gzip.compress(bytes(data),mtime=0)).decode()
def unpack(data):return gzip.decompress(base64.b64decode(data,validate=True))
def compact(raw):
    d=copy.deepcopy(raw)
    for c in d['F']:
        tape=None
        for a,x in c['arms'].items():
            t=x.pop('trace');ctx=[z[1] for z in t]
            if tape is None:tape=ctx
            else:assert tape==ctx
            x['choices']=packed(int(z[2][1:]) for z in t)
        c['contexts']=packed(tape)
    for c in d['R']:
        tape=None
        for a,x in c['arms'].items():
            t=x.pop('trace');ctx=[z[0] for z in t]
            if tape is None:tape=ctx
            else:assert tape==ctx
            x['choices']=packed(int(z[1][1:]) for z in t)
        c['contexts']=packed(tape)
    return d

def expand(d):
    d=copy.deepcopy(d)
    for c in d['F']:
        ctx=unpack(c.pop('contexts'))
        for x in c['arms'].values():
            choices=unpack(x.pop('choices'));assert len(ctx)==len(choices)==3392
            rows=[];j=0
            for phase,k,n,learn in PHASES:
                for z,a in zip(ctx[j:j+n],choices[j:j+n]):
                    action='a'+str(a);rows.append([phase,z,action,(1 if action==c['target'][z] else -1) if learn else None])
                j+=n
            x['trace']=rows
    for c in d['R']:
        ctx=unpack(c.pop('contexts'))
        for x in c['arms'].values():
            choices=unpack(x.pop('choices'));assert len(ctx)==len(choices)==576
            x['trace']=[[z,'a'+str(a),(1 if 'a'+str(a)==c['target'][z] else -1) if j<512 else None] for j,(z,a) in enumerate(zip(ctx,choices))]
    return d

def audit(r):
    assert r['O']['rank']==6 and len({tuple(x) for x in r['O']['vectors']})==6
    assert r['T']['checks']==33 and len(r['T']['P'])==5 and r['T']['isolation']
    totals=collections.Counter();gates=collections.Counter();scores=[]
    for c in r['F']:
        assert set(c['target'][:4])=={'a0','a1','a2','a3'} and set(c['target'][4:])=={'a4','a5'}
        reference=None
        for arm,x in c['arms'].items():
            t=x['trace'];ctx=[z[1] for z in t]
            if reference is None:reference=ctx
            else:assert reference==ctx
            j=0;computed={}
            for phase,k,n,learn in PHASES:
                counts=collections.Counter();hits=collections.Counter();allowed={'a'+str(i) for i in range(k)}
                if phase=='retired':allowed.remove(c['target'][0])
                for z in t[j:j+n]:
                    p,v,a,reward=z;assert p==phase and 0<=v<k and a in allowed
                    correct=a==c['target'][v];assert reward==((1 if correct else -1) if learn else None)
                    counts[v]+=1;hits[v]+=correct;totals[arm]+=1
                assert counts==dict.fromkeys(range(k),n//k)
                for block in range(j,j+n,k):assert set(ctx[block:block+k])==set(range(k))
                if not learn:
                    computed[phase]=[hits[i]/counts[i] if i in counts else None for i in range(6)];assert computed[phase]==x[phase]
                j+=n
            assert j==len(t)
            ini=computed['initial'][:4];co=computed['common'][:4];jo=computed['joint'];ret=computed['returned'];avg=lambda z:sum(z)/len(z)
            gate=avg(ini)>=.85 and avg(co)>=.85 and avg(ini)-avg(co)<=.10 and avg(jo)>=.85 and avg(jo[4:])>=.85 and ret[0]>=.85 and min(ini+co+jo+ret)>=.75
            assert gate==x['gate'];gates[arm]+=gate
            scores.append(dict(seed=c['seed'],arm=arm,initial=avg(ini),common=avg(co),joint=avg(jo),new=avg(jo[4:]),returned=avg(ret),retired_available=avg(computed['retired'][1:]),gate=gate))
    assert gates['FULL']==r['gate_F']
    reg=[]
    for c in r['R']:
        ref=None;out={}
        for arm,x in c['arms'].items():
            t=x['trace'];ctx=[z[0] for z in t];assert len(t)==576
            if ref is None:ref=ctx
            else:assert ref==ctx
            for j in range(0,576,2):assert set(ctx[j:j+2])=={0,1}
            hits=[0,0]
            for j,(v,a,reward) in enumerate(t):
                assert a in ('a0','a1') and reward==((1 if a==c['target'][v] else -1) if j<512 else None)
                if j>=512:hits[v]+=a==c['target'][v]
                totals['reg_'+arm]+=1
            out[arm]=[v/32 for v in hits];assert out[arm]==x['acc']
        f=out['FULL'];v=out['V1'];gate=min(f+v)>=.75 and sum(f)/2>=.85 and sum(v)/2>=.85 and (sum(v)-sum(f))/2<=.10
        assert gate==c['gate'];reg.append(dict(seed=c['seed'],gate=gate,acc=out))
    assert sum(x['gate'] for x in reg)==r['gate_R']
    return dict(status='PASS',decision_counts=dict(totals),total=sum(totals.values()),gates=dict(gates),regression=reg,scores=scores)

if __name__=='__main__':
    raw=Path(sys.argv[1]).read_bytes();r=json.loads(raw)
    if 'contexts' in r['F'][0]:r=expand(r)
    a=audit(r)
    if len(sys.argv)>2:
        cp=compact(r);assert expand(cp)==r and canonical(expand(cp))==canonical(r)
        Path(sys.argv[2]).write_bytes(canonical(cp))
    a['raw_canonical_sha256']=sha(canonical(r));print(json.dumps(a,sort_keys=True))
