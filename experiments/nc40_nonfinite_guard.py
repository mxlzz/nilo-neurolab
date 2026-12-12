"""Supplementary technical coverage check, identified after campaign. No learning rollouts."""
import base64,json,struct
from neurocore.relative_core import RelativeCore,Config,dump,digest
from experiments.nc40 import mutate,reject

def raw_nan(b):
    x=bytearray(base64.b64decode(b));assert len(x)>=8
    x[:8]=struct.pack('<d',float('nan'));return base64.b64encode(x).decode()

def main():
    cfg=Config(('l','r'),('q',),('a','b'),2);m=RelativeCore(cfg,17);p=RelativeCore(cfg,17);s=m.snapshot();rep=json.loads(json.loads(s)['payload']['base'])['payload'];base=json.loads(rep['base'])['payload'];cases=[]
    for k in ('W','b','V','c','extra'):
        arr=dict(rep['arrays']);arr[k]=raw_nan(arr[k]);bad=mutate(s,1,'arrays',arr);reject(m,p,lambda:m.restore(bad));cases.append(k)
    bad=mutate(s,2,'w',raw_nan(base['w']));reject(m,p,lambda:m.restore(bad));cases.append('w')
    print(dump(dict(status='PASS',rejected=cases,count=len(cases),state_unchanged=m.snapshot()==p.snapshot()==s,scope='supplementary post-campaign technical fixture; no change to bank or learning')))
if __name__=='__main__':main()
