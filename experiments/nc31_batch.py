"""Execution-only split of frozen NC3.1 run_case, no learning or tape changes.
Each arm owns all state/RNG; original loop interleaving does not communicate state.
Only model selection, RESET existence and result merge differ; no cohort replay.
"""
import sys,time,resource,json,hashlib
from pathlib import Path
from experiments.nc31 import *
FROZEN='7f92d54dd14dcefd2ba39dbe2730d3fab7ec67d0'
def run_group(i,arms):
    mapping,inds,ev=build(i);models={k:RelativeCore(CONF,SEED+i,k) for k in arms};raw={k:dict(actions=[],rewards=[],outcomes=[],p_h=[],p_opportunity={},old=[],new={},gate_trace=[],loss_edges={},source_equal=[0,0,0]) for k in arms};ca={};cm={};cg={}
    for e in ev:
        if e[0]=='t':
            _,stage,l,seq,y,delay,u,noise,zm,z=e
            for k,m in models.items():
                a,h=old.play(m,seq,mapping[l]);r,v=reward_out(e,i,a)
                for f,b in delay:old.obs(m,f,b)
                if v is not None:
                    before=m.losses[:];delta=errors(m,v);m.consequence(v)
                    if stage in ('S0','S1') and delta is not None:
                        zc=raw[k]['source_equal'];zc[0]+=1;zc[1]+=int(delta==0);zc[2]+=int(delta==0 and m.losses==before)
                raw[k]['gate_trace'].append(str(m.gate()))
                if zm=='p':
                    raw[k]['p_h'].append(str(h+1));key=f'{l}:{h}:{a}';d=raw[k]['p_opportunity'];d[key]=d.get(key,0)+1
                if r is None:m.finish_without_feedback()
                else:m.feedback(r)
                raw[k]['actions'].append(str(a));raw[k]['rewards'].append('n' if r is None else str(r+1));raw[k]['outcomes'].append('n' if v is None else str(v))
        elif e[0]=='reset':
            if 'RESET' in models:models['RESET'].reset_encoder_control()
        elif e[0]=='g':
            for k,m in models.items():raw[k]['loss_edges'][e[1]]=m.losses[:]
        elif e[0]=='o':
            _,phase,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec,ps=old.probes(m,tape,mapping,i);guard(m,g);cnt,pm=old.metrics(rec,ps)
                raw[k]['old'].append(dict(gate=m.gate(),losses=m.losses[:],counts=cnt,prediction=pm,records=rec,pred_records=ps,parameters=m.parameters(),snapshot_sha=digest(m.snapshot())))
                if len(raw[k]['old'])==4 and k=='FULL':
                    s=m.snapshot();p=m.parameters()
                    for name,les in [('base',None),('sham',None),('latch','latch'),('delay','delay')]:
                        peer=clone(m);rs,_=old.probes(peer,tape,mapping,i,lesion=les,only_m=True);assert peer.parameters()==p
                        cm[name]=dict(records=rs,accuracy=sum(x[3]==x[4] for x in rs)/len(rs))
                    assert cm['base']==cm['sham'] and m.snapshot()==s
                    for name,swap in [('base',False),('sham',False),('swap',True)]:
                        peer=clone(m)
                        if swap:peer.losses=peer.losses[::-1]
                        after=peer.parameters();rs,_=old.probes(peer,tape,mapping,i,only_m=True);assert peer.parameters()==after
                        cg[name]=dict(records=rs,accuracy=sum(x[3]==x[4] for x in rs)/len(rs))
                    assert cg['base']==cg['sham'] and m.snapshot()==s
                if len(raw[k]['old'])<4:m.set_learning(True)
        elif e[0]=='p':
            _,tag,wash,tape=e
            for k,m in models.items():
                g=freeze(m,wash);rec=newprobes(m,tape,mapping);guard(m,g)
                raw[k]['new'][tag]=dict(records=rec,metrics=newmetric(rec),gate=m.gate(),losses=m.losses[:],parameters=m.parameters(),snapshot_sha=digest(m.snapshot()))
                if tag=='V128' and k=='FULL':
                    s=m.snapshot();p=m.parameters()
                    for name,off in [('base',False),('sham',False),('zero_z',True)]:
                        peer=clone(m);peer.ablate=off;rs=newprobes(peer,tape,mapping,only='V');assert peer.parameters()==p
                        ca[name]=dict(records=rs,accuracy=newmetric(rs)['V'])
                    assert ca['base']==ca['sham'] and m.snapshot()==s
                m.set_learning(True)
    for r in raw.values():
        for key in ('actions','rewards','outcomes','p_h','gate_trace'):r[key]=''.join(r[key])
    s=models['FULL'].snapshot() if 'FULL' in models else None;return dict(case=i,seed=SEED+i,family='XOR' if i<4 else 'MUX',indices=inds,mapping=mapping,tape_sha=digest(dump(ev)),arms=raw,causal=ca,causal_memory=cm,causal_gate=cg,final_snapshot=s,final_snapshot_sha=digest(s) if s is not None else None,inspect={k:m.inspect() for k,m in models.items()})


def main():
    out=Path(sys.argv[1]);i=int(sys.argv[2]);group=sys.argv[3];assert 0<=i<8 and group in ('full','controls','merge')
    source=Path(__file__).with_name('nc31.py').read_bytes();assert hashlib.sha1(b'blob '+str(len(source)).encode()+b'\0'+source).hexdigest()==FROZEN
    assert json.loads((out/'fixture.json').read_text())['status']=='PASS'
    final=out/f'case{i}.json';assert not final.exists();start=time.monotonic()
    if group=='merge':
        a=json.loads((out/f'part{i}_full.json').read_text());b=json.loads((out/f'part{i}_controls.json').read_text())
        assert all(a[k]==b[k] for k in ('case','seed','family','indices','mapping','tape_sha'))
        assert set(a['arms'])=={'FULL'} and set(b['arms'])==set(KINDS)-{'FULL'} and not b['causal'] and not b['causal_memory'] and not b['causal_gate'] and b['final_snapshot'] is None
        a['arms'].update(b['arms']);a['inspect'].update(b['inspect']);path=final;v=a
    else:
        arms=('FULL',) if group=='full' else tuple(k for k in KINDS if k!='FULL');path=out/f'part{i}_{group}.json';assert not path.exists();v=run_group(i,arms)
    with path.open('x') as f:f.write(dump(v)+'\n')
    elapsed=time.monotonic()-start;ledger=out.parent/'ledger31'/f'{i}_{group}.json'
    with ledger.open('x') as f:json.dump({'case':i,'group':group,'wall_internal':elapsed,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},f)
    print(i,group,round(elapsed,3),'complete',flush=True)
if __name__=='__main__':main()
