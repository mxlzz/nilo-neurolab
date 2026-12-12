"""Post-campaign arithmetic/tape audit, not independent learner replication."""
import json,math,hashlib,random,sys
from pathlib import Path
from collections import defaultdict
from nc24 import SEED,MODES,truth,cue_map,train_tape,probe_tape,tokens,consequence_p,dump,summarize,Core,CONF,digest

def require(b,msg):
    if not b:raise AssertionError(msg)

def audit(out):
    out=Path(out);cases=[];decisions=probes_n=pred_n=causal_n=0;diagnosis=[]
    for i in range(8):
        c=json.loads((out/f'case{i}.json').read_text());cases.append(c);require(c['case']==i and c['seed']==SEED+i,'case/seed')
        g=random.Random(c['seed']+1000000);mapping=cue_map(g);require(c['mapping']==mapping,'map')
        th=hashlib.sha256();idx=0;reward_idx=0;weighted=defaultdict(list);p_counts={k:defaultdict(int) for k in MODES};p_idx=0
        for ph in range(3):
            for l,seq,y,delay,u in train_tape(g,i,ph):
                th.update(dump([l,seq,y,delay,u]).encode())
                if y is not None:
                    reward_idx+=1
                    if l in ('B0','B1','Q-','Q+'):weighted[l].append((ph,reward_idx))
                for k in MODES:
                    a=c['arms'][k];action=a['actions'][idx];require(action in (0,1),'action domain')
                    noisy=l.startswith('B') or l=='A' or l.startswith('Q')
                    r=None if y is None else (2*int(u<(.875 if action==y else .125))-1 if noisy else 2*int(action==y)-1)
                    z=consequence_p(l,i,action) if l.startswith('P') else (r+1)//2 if l=='A' or l.startswith('Q') else None
                    require(a['rewards'][idx]==r and a['outcomes'][idx]==z,'reward/consequence');decisions+=1
                    if y is None:
                        h=a['p_h'][p_idx];require(h in (-1,0,1),'recorded h');p_counts[k][f'{l}:{h}:{action}']+=1
                if y is None:p_idx+=1
                idx+=1
            wash=tokens(g,64);tape=probe_tape(g,i,ph);th.update(dump([wash,tape]).encode())
            expected=[[l,L,int(long),y] for l,seq,y,L,long in tape if not l.startswith('P')]
            for k in MODES:
                cp=c['arms'][k]['checkpoints'][ph];rec=cp['records'];ps=cp['pred_records'];require(len(rec)==len(expected),'probe count')
                counts=defaultdict(lambda:[0,0])
                for r,e in zip(rec,expected):
                    l,L,long,a,y=r;require([l,L,long,y]==e and a in (0,1),'probe event');probes_n+=1
                    if l.startswith('T'):keys=['T'+l[1:].split('_')[0]]
                    elif l.startswith('B'):keys=[l]
                    else:
                        n='Q' if l.startswith('Q') else l;keys=[] if n=='M' else [n+'_all',n+'_'+str(L)]
                        if long:keys.extend([n+'_long',n+'_long_'+str(L)])
                    for key in keys:counts[key][0]+=int(a==y);counts[key][1]+=1
                require(dict(counts)==cp['counts'],'probe metrics')
                pred_expected=[(l,0 if k=='REACT' else 2*seq[-1][1]-1,a,consequence_p(l,i,a)) for l,seq,y,L,long in tape if l.startswith('P') for a in (0,1)]
                require(len(ps)==len(pred_expected),'prediction count')
                errors=[];correct=[]
                for (l,h,a,y,v),e in zip(ps,pred_expected):
                    require((l,h,a,y)==e and len(v)==3 and all(math.isfinite(x) and 0<=x<=1 for x in v) and abs(sum(v)-1)<1e-12,'prediction domain');pred_n+=1
                    errors.append(sum((v[j]-int(j==y))**2 for j in range(3)));correct.append(max(range(3),key=lambda j:v[j])==y)
                require(abs(sum(errors)/len(errors)-cp['prediction']['brier'])<1e-12 and all(correct)==cp['prediction']['argmax'] and len(ps)==cp['prediction']['n'],'prediction metric')
                require(cp['inspect']['physical_ticks']==2*cp['inspect']['tick'] and not cp['inspect']['learning'] and not cp['inspect']['pending'],'checkpoint clock')
        require(c['tape_sha']==th.hexdigest(),'tape hash')
        for k in MODES:
            a=c['arms'][k];require(all(len(a[x])==idx for x in ('actions','rewards','outcomes')),'decision count');require(len(a['p_h'])==p_idx==1024 and dict(p_counts[k])==a['p_opportunity'],'prediction opportunity reconstruction from recorded h')
        expected=[[l,L,int(long),y] for l,seq,y,L,long in tape if l=='M' and long]
        for k,r in c['causal'].items():
            require(len(r['records'])==len(expected),'causal count');n=0
            for row,e in zip(r['records'],expected):
                l,L,long,a,y=row;require([l,L,long,y]==e and a in (0,1),'causal event');n+=a==y;causal_n+=1
            require(n/len(expected)==r['accuracy'],'causal metric')
        require(c['causal']['base']==c['causal']['sham'],'sham')
        snap=c['final_full_snapshot'];require(digest(snap)==c['final_full_snapshot_sha'],'final snapshot hash');peer=Core(CONF,0);peer.restore(snap);require(peer.snapshot()==snap and peer.parameters()==c['arms']['FULL']['checkpoints'][-1]['parameters'],'snapshot restoration/parameter invariance')
        # Analytic intercept-only, exogenous schedule weights: not a fit or an estimate of FULL's actual coefficient.
        lam=.995**(1/24);wdiag={}
        for l,events in weighted.items():
            old=sum(lam**(reward_idx-t) for ph,t in events if ph<2);new=sum(lam**(reward_idx-t) for ph,t in events if ph==2)
            wdiag[l]={'old_weight':old,'new_weight':new,'new_fraction':new/(new+old),'ideal_signed_current_margin':.75*(new-old)/(new+old)}
        diagnosis.append({'case':i,'reward_updates':reward_idx,'weighted_schedule':wdiag})
    summary=summarize(cases);require(summary==json.loads((out/'summary.json').read_text()),'summary reconstruction')
    return {'status':'PASS','cases':8,'tape_hashes':8,'decisions_checked':decisions,'probe_records_checked':probes_n,'prediction_records_checked':pred_n,'causal_records_checked':causal_n,'summary_reconstructed':True,'scope':'offline recorded arithmetic and tape; no policy reexecution, no independent auditor; per-event h recorded and counts reconstructed, not learner replay; 8 FULL final snapshots restored exactly','diagnosis':diagnosis}

if __name__=='__main__':
    p=Path(sys.argv[1]);r=audit(p);(p/'audit.json').write_text(dump(r)+'\n');print({k:v for k,v in r.items() if k!='diagnosis'})
