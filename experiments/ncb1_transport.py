"""Lossless post-run NC-B1 transport: retain actual exploitation decisions and checkpoint hashes.
Exploration decisions reconstructed from known RNG only after verified against originals.
No neural execution or training in decoding; audit equations recompute derived records.
"""
import base64, collections, gzip, json, random, sys
from pathlib import Path
from experiments.ncb1 import BASE, ARMS, U, CFG, PRIOR, bank, outcome, sha, dump, ema, audit_case

def encode(root,indices):
    out=[]
    for i in indices:
        raw=(root/f'case_{i}.json').read_text();case=json.loads(raw);ids,cues,tape=bank(i);arms=[]
        for arm in ARMS:
            x=case['arms'][arm];rng=random.Random(BASE+i);exploit=[]
            for phase,events in enumerate(tape):
                elig=sorted(ids if phase in (3,4,6) else ids[:4]);assert len(x['actions'][phase])==len(events)
                for digit in x['actions'][phase]:
                    u,b=rng.random(),rng.random()
                    if u<.5:assert ids[int(digit)]==elig[int(b*len(elig))]
                    else:exploit.append(digit)
            arms.append([''.join(exploit),[[z['parameter_digest'],z['snapshot_hash']] for z in x['checkpoints']]])
        out.append([i,sha(raw),arms])
    return out

def decode(record):
    i,expected,arms=record;ids,cues,tape=bank(i);case=dict(i=i,tape_hash=sha(dump([ids,cues,tape])),arms={})
    for arm,(exploit,hashes) in zip(ARMS,arms):
        it=iter(exploit);rng=random.Random(BASE+i);p={};u=[0.,0.,0.];by={a:[0.,0.,0.] for a in ids[:4]} if arm=='I' else {};q={};cov=collections.Counter();cal=collections.Counter();counts={};tick=0;actions=[];probes=[];checkpoints=[];pred_error=0.
        for phase,events in enumerate(tape):
            if phase==3 and arm=='I':by.update({a:[0.,0.,0.] for a in ids[4:]})
            elig=sorted(ids if phase in (3,4,6) else ids[:4]);probe=phase in (2,4,5,6);tick+=64 if probe else 0;seq=[];metrics={};ex=0;hits=0;alt_hits=0;null=0;c=CFG.cues.index(cues[0 if phase==0 else 1]);crole=int(phase!=0)
            for h,order,gap in events:
                scores={}
                for a in elig:
                    w=p.get((c,h,a),PRIOR);v=by[a] if arm=='I' else u;scores[a]=q.get((c,h,a),0.) if arm=='D' else sum(b*z for b,z in zip(w,v))/sum(w)
                rank=max(scores,key=scores.get);a0,b=rng.random(),rng.random();a=elig[int(b*len(elig))] if a0<.5 else ids[int(next(it))];assert a==(elig[int(b*len(elig))] if a0<.5 else rank);role=ids.index(a);seq.append(str(role));tick+=2+gap+1
                if probe:
                    target=ids[(4 if h==1 else 5) if phase in (4,6) else (2 if h==1 else 3)];alternate=ids[5 if h==1 else 4];row=[scores,rank,target,rank==target];assert str(h) not in metrics or metrics[str(h)]==row;metrics[str(h)]=row;hits+=a==target;ex+=a0<.5;alt_hits+=a==alternate;null+=int(rank==target)+int(rank==alternate)
                else:
                    k=(c,h,a);y=outcome(role,crole,h);p[k]=ema(p.get(k,PRIOR),y);cov[phase,h,role]+=1;tick+=10
                    if phase<3:
                        if phase==0:cal[y]+=1
                        if arm=='D':v=q.get(k,0.);q[k]=v+(U[y]-v)/8
                        else:
                            v=by[a] if arm=='I' else u;v[y]+=(U[y]-v[y])/8
            actions.append(''.join(seq));vh=sha(dump([sorted((list(k),list(v)) for k,v in p.items()),dict(u=u,by_id=by,q=[[list(k),v] for k,v in sorted(q.items())])]))
            pd,sd=hashes[phase]
            if probe:probes.append(dict(phase=phase,metrics=metrics,hits=hits,explored=ex,alternate_hits=alt_hits,null_rank_sum=null,parameter_digest=pd,value_digest=vh))
            else:
                for h in ([1] if phase==0 else [-1,1]):
                    for j in range(6 if phase==3 else 4):
                        counts[phase,h,j]=cov[phase,h,j];w=p.get((c,h,ids[j]),PRIOR);y=outcome(j,crole,h);pred_error=max(pred_error,sum(abs(w[k]/sum(w)-(k==y)) for k in range(3)))
            checkpoints.append(dict(phase=phase,value_digest=vh,parameter_digest=pd,snapshot_hash=sd,tick=tick))
        assert next(it,None) is None
        utility_error=max(abs(x-y) for x,y in zip(u,U)) if arm in ('F','T') else None;coverage=min(counts.values());cal_min=min(cal.get(y,0) for y in range(3));rank_ok=all(row[3] for pr in probes for row in pr['metrics'].values());gap=min(sorted(row[0].values(),reverse=True)[0]-sorted(row[0].values(),reverse=True)[1] for row in probes[1]['metrics'].values());passed=rank_ok and coverage>=16 and cal_min>=16 and pred_error<=.223 and utility_error is not None and utility_error<=.119 and gap>=.25
        case['arms'][arm]=dict(arm=arm,actions=actions,coverage=[[list(k),v] for k,v in sorted(counts.items())],calibration=dict(cal),min_coverage=coverage,min_calibration=cal_min,max_predictor_l1=pred_error,utility=u,max_utility_error=utility_error,expansion_gap=gap,rank_ok=rank_ok,passed=passed,probes=probes,checkpoints=checkpoints)
    a=case['arms'];case['parity']=a['F']['actions']==a['T']['actions'] and all(x['value_digest']==y['value_digest'] for x,y in zip(a['F']['checkpoints'],a['T']['checkpoints'])) and all(x['metrics']==y['metrics'] for x,y in zip(a['F']['probes'],a['T']['probes']))
    def acc(arm):return sum(row[3] for row in a[arm]['probes'][1]['metrics'].values())/2
    case['specific']=[acc('F')-acc('I'),acc('F')-acc('D')];raw=dump(case);assert sha(raw)==expected and audit_case(i,case);return i,raw

def pack(records):return base64.b64encode(gzip.compress(dump(records).encode(),mtime=0)).decode()+'\n'
def unpack(path):return json.loads(gzip.decompress(base64.b64decode(path.read_text())))
if __name__=='__main__':
    if sys.argv[1]=='pack':
        root=Path(sys.argv[2]);dest=Path(sys.argv[3]);dest.mkdir(exist_ok=False)
        for i in range(0,8,2):
            path=dest/f'cases_{i}_{i+1}.b64';path.write_text(pack(encode(root,range(i,i+2))))
            for rec in unpack(path):
                j,raw=decode(rec);assert raw==(root/f'case_{j}.json').read_text()
    else:
        dest=Path(sys.argv[2]);dest.mkdir(exist_ok=False)
        for p in sys.argv[3:]:
            for rec in unpack(Path(p)):
                i,raw=decode(rec);(dest/f'case_{i}.json').write_text(raw)
