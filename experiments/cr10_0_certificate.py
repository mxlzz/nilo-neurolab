"""CR10.0 exact preflight, not a learner or a neural-network replay."""
from fractions import Fraction as F
from itertools import product
from math import ceil, exp, log, log2
import json

def moment(relevant, orientation, null=False):
    total=F(0)
    # b is retained, h is an independent alternative, a is exploratory.
    for b,h,a in product(range(2),repeat=3):
        target=h if null or not relevant else b
        p=F(15,16) if (a^orientation)==target else F(1,16)
        for y,prob in ((1,p),(0,1-p)):
            total+=F(1,8)*prob*(2*b-1)*(2*a-1)*(2*y-1)
    return total

def main():
    moments=[]
    for f in range(2):
        r=moment(True,f);i=moment(False,f);n=moment(True,f,True)
        assert r==(-1 if f else 1)*F(7,8) and i==n==0
        moments.append(dict(orientation=f,relevant=str(r),irrelevant=str(i),null=str(n)))
    rows=[]
    for k in (3,8):
        n=ceil(log(2*k/.05)*2/(7/16)**2)
        bound=lambda m:2*k*exp(-m*(7/16)**2/2)
        assert bound(n)<=.05<bound(n-1)
        rows.append(dict(families=k,full_query_states=2**k,selected_query_states=2*k,
            full_query_bits=ceil(log2(2**k)),selected_query_bits=ceil(log2(2*k)),
            full_with_absence_states=3**k,selected_with_absence_states=3*k,
            full_with_absence_bits=ceil(log2(3**k)),selected_with_absence_bits=ceil(log2(3*k)),
            sufficient_samples_per_family=n,sufficient_exploration_events=k*n,
            hoeffding_union_bound=bound(n),
            count_bits_per_family=2*ceil(log2(n+1))))
    print(json.dumps(dict(kind="analytic_preflight_not_training",moments=moments,capacity=rows,
        training_executed=False,global_memory_compression_demonstrated=False),sort_keys=True,separators=(",",":")))

if __name__=="__main__":main()
