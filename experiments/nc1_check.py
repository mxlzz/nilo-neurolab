"""Post-hoc arithmetic audit of recorded NC1 cases; no policy rollout."""
import json, random, sys
from itertools import product
from pathlib import Path
from statistics import mean

def bits(s):return [int(b>>(7-i)&1) for b in bytes.fromhex(s) for i in range(8)]
def check(root):
    root=Path(root);bs=[];ps=[];total=0
    for i,mapping in enumerate(product((0,1),repeat=4)):
        d=json.loads((root/f'B{i:02}.json').read_text());assert tuple(d['map'])==mapping and d['seed']==20261211010100+i
        noise=random.Random(d['seed']+1000000);us=[noise.random() for _ in range(384)]
        for k,a in d['arms'].items():
            act=bits(a['a']);rew=bits(a['r']);assert len(act)==len(rew)==384
            w=[[128,128] for _ in range(4)];votes=[[] for _ in range(4)];target=list(mapping);probes=[];curves=[];t=0
            for phase,cues in enumerate(((0,1),(2,3),(0,1))):
                if phase==2:
                    for c in cues:target[c]^=1
                for _ in range(4):
                    hits=0
                    for j in range(32):
                        c=cues[j%2];action=act[t];r=rew[t];hits+=action==target[c]
                        assert r==int(us[t]<(.5 if k=='NULL' else .875 if action==target[c] else .125))
                        if k=='VOTE9':votes[c]=(votes[c]+[action if r else 1-action])[-9:]
                        elif k!='FIX':w[c][action]=min(255,max(0,w[c][action]+16*(2*r-1)))
                        t+=1;total+=1
                    curves.append(hits)
                app=(0,1) if phase==0 else range(4)
                probes.append([8*int((int(2*sum(votes[c])>len(votes[c])) if k=='VOTE9' else int(w[c][1]>w[c][0]))==target[c]) for c in app])
            assert curves==a['curve'] and probes==a['probe'] and all(x>=7 for p in probes for x in p)==a['F']
            assert [v for row in w for v in row]==a['weights']
            if k=='VOTE9':assert votes==a['votes']
        assert all(d['arms']['CORE'][key]==d['arms']['TAB'][key] for key in ('a','r','weights','curve','probe','F'))
        bs.append(d)
    for i in range(8):
        d=json.loads((root/f'P{i:02}.json').read_text());assert d['seed']==20261211010200+i
        acts=bits(d['actions']);assert len(acts)==256
        off=(i%3,(i//3)%3);assert tuple(d['offset'])==off
        rows={};marg={};counts=[[0,0],[0,0]]
        def update(w,y):
            ds=[255*(j==y)-x for j,x in enumerate(w)]
            return [x+(1 if delta>=0 else -1)*((abs(delta)+4)//8) for x,delta in zip(w,ds)]
        for t,a in enumerate(acts):
            c=t%2;y=(c+a+off[c])%3;counts[c][a]+=1
            rows[c,a]=update(rows.get((c,a),[128]*3),y);marg[c]=update(marg.get(c,[128]*3),y)
        assert counts==d['counts'] and [[c,a,w] for (c,a),w in sorted(rows.items())]==d['rows'] and [[c,w] for c,w in sorted(marg.items())]==d['marginal']
        def brier(w,y):return sum((x/sum(w)-int(j==y))**2 for j,x in enumerate(w))
        err=mean(brier(rows[c,a],(c+a+off[c])%3) for c,a in product(range(2),repeat=2))
        me=mean(brier(marg[c],(c+a+off[c])%3) for c,a in product(range(2),repeat=2))
        assert abs(err-d['brier'])<1e-12 and abs(me-d['marginal_brier'])<1e-12
        assert d['hits']==sum(max(range(3),key=lambda j:rows[c,a][j])==(c+a+off[c])%3 for c,a in product(range(2),repeat=2))
        opp=min(v for row in counts for v in row)>=32
        assert d['status']==('PASS' if opp and d['hits']==4 and err<=.05 else 'FAIL' if opp else 'NO_OPPORTUNITY')
        ps.append(d)
    s=json.loads((root/'summary.json').read_text());assert total==s['B_decisions']==30720
    assert s['B']=={k:sum(d['arms'][k]['F'] for d in bs) for k in bs[0]['arms']}
    assert s['P_pass']==sum(d['status']=='PASS' for d in ps) and s['P_decisions']==2048
    return {'B_cases':len(bs),'B_records':total,'B':s['B'],'P_cases':len(ps),'P_records':2048,'P_pass':s['P_pass'],'P_min_pair_count':min(v for d in ps for row in d['counts'] for v in row),'P_brier':mean(d['brier'] for d in ps),'P_marginal_brier':mean(d['marginal_brier'] for d in ps),'status':'PASS_arithmetic_check_not_independent_audit'}
if __name__=='__main__':print(json.dumps(check(sys.argv[1]),sort_keys=True,separators=(',',':')))
