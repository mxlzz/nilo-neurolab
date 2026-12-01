"""Synthetic generator checks; no campaign RNG or training."""
import time,json
import numpy as np
import ntr02 as p

def main():
    start=time.perf_counter();results=[]
    for d in p.DS:
        r=d//2;i=np.arange(d)[:,None];j=np.arange(d)[None,:]
        Q=np.sqrt(2/d)*np.cos(np.pi*(i+.5)*j/d);Q[:,0]=1/np.sqrt(d)
        z=np.where(np.arange(d)%2==0,1.,-1.);z[r:]*=2
        coeff=[]
        for k,n,m in [(0,8*r,r),(1,8*r,r),(2,128,r),(3,128,r),(4,128,d)]:
            i=np.arange(k*1000,k*1000+n)[:,None];j=np.arange(m)[None,:]
            a=np.cos((i+1)*(j+1)*.173)+np.sin((i+2)*(j+1)*.317);coeff.append(a/np.linalg.norm(a,axis=1)[:,None])
        for rho in p.RHOS:
            X,Y,P,T,norm,e=p.make_case(Q,z,coeff,rho)
            X2,Y2,P2,T2,norm2,e2=p.make_case(Q,z,coeff,rho)
            assert e==e2 and norm==norm2
            assert all(np.array_equal(a,b) for a,b in zip(X+Y+P+T,X2+Y2+P2+T2))
            assert e['unique_rows']==16*r+384
            overlap=float(np.max(np.abs(Q[:,:r].T@(rho*Q[:,:r]+np.sqrt(1-rho*rho)*Q[:,r:])-rho*np.eye(r))))
            assert overlap<1e-10
            assert max(np.max(np.abs(x@ (Q@z)-y)) for x,y in zip(X+P,Y+T))<1e-10
            results.append({'d':d,'rho':rho,'checks':5,'overlap_error':overlap,'generator':e})
    return {'pass':True,'cases':results,'checks':sum(x['checks'] for x in results),'seconds':time.perf_counter()-start}
if __name__=='__main__':
    t=time.perf_counter()
    try:a=main()
    except Exception as e:a={'pass':False,'error':repr(e),'seconds':time.perf_counter()-t}
    p.save('NTR02_generator_fixture',a)
    print(json.dumps(a))
