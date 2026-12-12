"""NC-C4.2-D: archived final-state margin diagnosis, no training."""
import collections,hashlib,itertools,json,sys,time,zipfile
from pathlib import Path
import numpy as np
from experiments import ncc42 as trial
from neurocore.core_v024 import dump,digest
from neurocore.conservative_actions import EPS
from neurocore.predictive_core import shrink

def best(s,ids):
    top=max(s[a] for a in ids)
    return next(a for a in ids if top-s[a]<=EPS)
def metrics(rows):
    n=len(rows)
    return dict(n=n,full=sum(x['full']==x['target'] for x in rows),pair=sum(x['pair_choice']==x['target'] for x in rows),outside=sum(x['full'] not in x['pair'] for x in rows),wrong_inside=sum(x['full'] in x['pair'] and x['full']!=x['target'] for x in rows),rescued=sum(x['full']!=x['target'] and x['pair_choice']==x['target'] for x in rows),full_correct_pair_wrong=sum(x['full']==x['target'] and x['pair_choice']!=x['target'] for x in rows),pair_ties=sum(abs(x['direct_margin'])<=EPS for x in rows),raw_full=sum(x['raw_full']==x['target'] for x in rows),raw_pair=sum(x['raw_pair']==x['target'] for x in rows))
def group(l):
    return 'Tpos' if l.startswith('T') else 'B' if l.startswith('B') else 'Q' if l.startswith('Q') else l
def main():
    start=time.perf_counter();zpath=Path(sys.argv[1]);out=Path(sys.argv[2])
    assert hashlib.sha256(zpath.read_bytes()).hexdigest()=='259c19970bf17cca0abe3c005145157390e57e042d0096259cdd1594ca5d7d1f'
    with zipfile.ZipFile(zpath) as z:
        assert z.testzip() is None
        man=json.loads(z.read('manifest.json'))
        for name,v in man.items():
            b=z.read(name);assert len(b)==v['bytes'] and hashlib.sha256(b).hexdigest()==v['sha256']
    trial.check_sources()
    result=dict(archive_verified=True,cases={},scope='final checkpoint only, returned probe replay, retrospective')
    for i in trial.CASES:
        q=json.loads((trial.ROOT/f'result/case{i}_FULL.json').read_text());r=q['result'];mp,inds,targets,ev=trial.build(i)
        assert mp==q['mapping'] and dump(inds)==dump(q['indices']) and dump(targets)==dump(q['target']) and digest(dump(ev))==q['tape_sha']
        assert digest(r['final_snapshot'])==r['final_snapshot_sha']
        m=trial.new(0,());m.restore(r['final_snapshot']);assert m.snapshot()==r['final_snapshot'] and not m.learning
        g=trial.guard(m);rows=[];checks=collections.Counter();aids=m.active()
        def one(l,seq,y,expected,preds=None):
            trial.feed(m,seq);v=np.asarray(m.shared._v());z=np.asarray(m.shared._z(v));c=m.config.cues.index(mp[l]);scores=m._scores(aids,c,v,z);raw=dict.fromkeys(aids,0.);direct={}
            for a,b in itertools.combinations(aids,2):
                p=m.pairs.get((a,b));d=m._margin(p,c,v,z) if p is not None else 0.
                d0=0. if p is None else float((p[c+1,:m.shared.d]+p[0,:m.shared.d]/16)@v)+float((p[c+1,m.shared.d:]+p[0,m.shared.d:]/16)@z)/3
                direct[(a,b)]=(d,d0);raw[a]-=d0/2;raw[b]+=d0/2
            if preds is not None:
                for pr in preds:
                    checks['P_n']+=1;checks['P_match']+=int(list(m.predict(mp[l],pr[2]))==pr[4])
            if l=='S':
                checks['S_n']+=1;checks['S_match']+=int(list(m.representation())==expected[1]);expected=expected[0]
            actual=trial.query(m,mp[l]);assert actual==best(scores,aids)
            checks['actions_n']+=1;checks['actions_match']+=int(actual==expected)
            if y is None or l=='S':return
            target=targets[l][y];pair=tuple(sorted(targets[l]));d,d0=direct[pair]
            rows.append(dict(label=l,target=target,pair=pair,full=actual,expected=expected,scores=scores,raw_scores=raw,direct_margin=d,raw_margin=d0,target_gap=scores[target]-max(s for a,s in scores.items() if a!=target),pair_choice=best({pair[0]:-d/2,pair[1]:d/2},pair),raw_pair=best({pair[0]:-d0/2,pair[1]:d0/2},pair),raw_full=best(raw,aids)))
        o=next(e for e in reversed(ev) if e[0]=='o');n=next(e for e in reversed(ev) if e[0]=='p' and e[1]=='S1')
        ro=r['returned']['old'];rn=r['returned']['new'];trial.feed(m,o[2]);j=0
        for (l,seq,y,L,long),a in zip(o[3],ro['actions']):
            if l.startswith('P'):ps=ro['pred_records'][j:j+len(aids)];j+=len(aids);one(l,seq,None,a,ps)
            else:one(l,seq,y,a)
        assert j==len(ro['pred_records']);trial.feed(m,n[2])
        for (l,seq,y),(l2,y2,a,p) in zip(n[3],rn['records']):
            assert l==l2;one(l,seq,y,(a,p) if l=='S' else a)
        h=trial.guard(m);assert h[:3]==g[:3] and h[3]>g[3]
        groups={k:metrics([x for x in rows if group(x['label'])==k]) for k in sorted(set(group(x['label']) for x in rows))}
        result['cases'][str(i)]=dict(checks=dict(checks),exact=all(checks[k+'_n']==checks[k+'_match'] for k in ('actions','P','S')),all=metrics(rows),groups=groups,rows=rows,parameters_unchanged=True)
    result['wall_seconds']=time.perf_counter()-start
    out.write_text(dump(result)+'\n')
    print(dump({k:{x:y for x,y in v.items() if x!='rows'} for k,v in result['cases'].items()}));print('wall_seconds',result['wall_seconds'])
if __name__=='__main__':main()
