"""NC0 exact opportunity certificate; no training, seeds, or model imports."""
from itertools import product
from fractions import Fraction as F
from math import comb
import json

def certify():
    a=[]
    for n in (2,4,8):
        seq=list(product((0,1),repeat=n))
        pairs=[(s,q) for s in seq for q in range(n)]
        den=len(pairs)
        scores={'reactive':F(sum(s[q]==0 for s,q in pairs),den),
                'history':F(sum(s[q]==s[q] for s,q in pairs),den)}
        for k in (1,2,4):
            scores[f'fifo{k}']=F(sum((s[q] if q>=n-k else 0)==s[q] for s,q in pairs),den)
            assert scores[f'fifo{k}']==F(1,2)+F(min(k,n),2*n)
        for name in tuple(scores):
            def policy(s,q):
                if name=='history':return s[q]
                if name=='reactive':return 0
                k=int(name[4:]);return s[q] if q>=n-k else 0
            null=F(sum(policy(s,q)==target for s,q in pairs for target in (0,1)),2*den)
            assert null==F(1,2)
        assert scores['reactive']==F(1,2) and scores['history']==1
        a.append({'n':n,'sequence_query_pairs':den,'scores':{k:str(v) for k,v in scores.items()},'null_all':'1/2','perfect_history_states_min':2**n})
    b=[]
    for action in (0,1):
        for target in (0,1):
            p=F(7,8) if action==target else F(1,8)
            correct=p if action==target else 1-p
            assert correct==F(7,8)
            b.append({'action':action,'target':target,'vote_correct':str(correct)})
    majority=sum(F(comb(9,j))*F(7,8)**j*F(1,8)**(9-j) for j in range(5,10))
    null=sum(F(comb(9,j),2**9) for j in range(5,10))
    assert majority>=F(99,100) and null==F(1,2)
    return {'A':a,'B':{'votes':b,'majority9':str(majority),'majority9_float':float(majority),'null':str(null)},'status':'PASS_analytic_opportunity_only','training':False,'new_cases':0}
if __name__=='__main__':print(json.dumps(certify(),sort_keys=True,indent=2))
