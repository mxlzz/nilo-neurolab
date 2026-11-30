import json, gzip, base64, hashlib, math, statistics as S
from pathlib import Path
D=Path(__file__).parent
BLOBS=['2806cb4b5610b156a54300c13c88e7d66194e801','4f2019cbe8e8a43a1a04152f0d822b00fb4693bc','fed3d37c77a2ef9b10fd394b886a58f846555061','7b3bb3196e3da17147cbc2d8bcbc1f0987cd9c82','b8d3440127db2709d79af51058651ab70c7e9aa0','25e72e15109145b2565b42f073faef5abb8f8b82','de2e780994c506c1e8d10134762293f04736910a','11f4e6ac3dd2fef4175fe6c2b50ca4505767da05']

def read(s,blob):
    b=(D/(s+'.txt')).read_bytes();assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\x00'+b).hexdigest()==blob
    raw=gzip.decompress(base64.b64decode(b));return json.loads(raw),hashlib.sha256(raw).hexdigest()
def interval(a):
    m=S.mean(a);hw=1.96*S.stdev(a)/math.sqrt(len(a));return {'mean':m,'ic95':[m-hw,m+hw],'values':a}
def acc(g):return g['correct']/g['n']
def pool(g,keys):return sum(g[k]['correct'] for k in keys)/sum(g[k]['n'] for k in keys)
KEY=['An','Bn','AB','BA'];CROSS=['AB','BA'];worlds=[];refs=[];checks=0
for i,b in enumerate(BLOBS):
    w,sha=read('NTR01_world_'+str(39000+i),b);assert w['seed']==39000+i and w['status']=='COMPLETE' and len(w['arms'])==8 and w['seconds']<=25;worlds.append(w);refs.append({'seed':w['seed'],'blob':b,'json_sha256':sha,'seconds':w['seconds']})
    for a in w['arms']:
        for phase in a['phases']:
            assert phase['sham']==phase['purged'];checks+=1
            for g in phase['sham'].values():
                assert len(g['records'])==g['n'] and sum(v[0] for v in g['records'])==g['correct'] and abs(sum(-math.log(max(1e-12,v[1])) for v in g['records'])-g['loss'])<1e-10;checks+=1
        if a['kind']=='FACT':assert all(g['correct']==g['n'] for p in a['phases'] for g in p['sham'].values())
        if a['kind']=='FIXED':assert all(a['snapshots'][0][k]==a['snapshots'][2][k] for k in a['snapshots'][0] if k.startswith('cell.'))
        if a['kind'] in ['RNN','FIXED','MLP']:
            for s in a['snapshots']:
                assert sum(len(base64.b64decode(v['bytes'])) for v in s.values())==a['params']*4;checks+=1
arms=[]
for index in range(8):
    data=[w['arms'][index] for w in worlds];a=data[0];pre=[v['phases'][0]['sham'] for v in data];post=[v['phases'][1]['sham'] for v in data];m={}
    for phase,g in [('pre',pre),('post',post)]:
        for k in g[0]:
            m[phase+'_'+k]=interval([acc(v[k]) for v in g]);m[phase+'_'+k+'_loss']=interval([v[k]['loss']/v[k]['n'] for v in g]);n=sum(v[k]['noncommuting_n'] for v in g);m[phase+'_'+k+'_nc']={'n':n,'correct':sum(v[k]['noncommuting_correct'] for v in g),'accuracy':sum(v[k]['noncommuting_correct'] for v in g)/n if n else None}
    m['cross']=interval([pool(g,CROSS) for g in post]);m['transfer']=interval([pool(g,KEY) for g in post]);m['retention']=interval([acc(b['An'])-acc(a['An']) for a,b in zip(pre,post)]);m['purge_loss_max']=0.;m['seconds']=interval([a['seconds'] for a in data]);
    if 'cell' in a.get('lesions',{}):m['cell_lesion_loss']=interval([pool(g,KEY)-pool(a['lesions']['cell'],KEY) for g,a in zip(post,data)]);m['readout_lesion_loss']=interval([pool(g,KEY)-pool(a['lesions']['readout'],KEY) for g,a in zip(post,data)])
    v=lambda k:m[k]['mean'];functional=v('pre_As')>=.95 and v('pre_An')>=.90 and v('post_An')>=.90 and v('retention')>=-.05 and v('post_Bn')>=.90 and v('cross')>=.85
    arms.append({'kind':a['kind'],'lr':a['lr'],'metrics':m,'logical_bytes':a['logical_bytes'],'functional':functional,'selection_score':min(v('pre_As'),v('pre_An'),v('post_An'),v('post_Bn'),v('cross'))})
for a in arms:
    if a['kind']=='RNN':
        f=next(b for b in arms if b['kind']=='FIXED' and b['lr']==a['lr']);a['metrics']['fixed_gain']=interval([x-y for x,y in zip(a['metrics']['transfer']['values'],f['metrics']['transfer']['values'])]);a['causal']=a['metrics']['cell_lesion_loss']['mean']>=.10 and a['metrics']['fixed_gain']['mean']>=.05
selected=max((a for a in arms if a['kind']=='RNN'),key=lambda a:(a['selection_score'],-a['lr']))
p,_=read('NTR01_preflight','4946c8f96e54830651cb4dc2adebab45329ac32d');f,_=read('NTR01_fixture','fe689071e30205a365debe37f0cdf07d98a9c27c');total=sum(w['seconds'] for w in worlds)+p['seconds']+f['seconds'];assert p['pass'] and f['pass'] and total<240
out={'stage':'NTR01.1','refs':refs,'checks':checks,'worlds':8,'train_queries_per_arm_world':3456,'neural_runs':48,'total_calculation_seconds':total,'arms':arms,'selected_lr':selected['lr'],'functional':selected['functional'],'causal':selected['causal'],'decision':'GO_FREEZE' if selected['functional'] and selected['causal'] else 'STOP','evaluation_opened':False}
(D/'NTR01_summary.json').write_text(json.dumps(out,indent=2)+'\n');b=(D/'NTR01_summary.json').read_bytes();s=base64.b64encode(b).decode();(D/'NTR01_summary_transport.txt').write_text('\n'.join(s[i:i+256] for i in range(0,len(s),256))+'\n');print('summary blob',hashlib.sha1(b'blob '+str(len(b)).encode()+b'\x00'+b).hexdigest(), 'bytes',len(b),'transport lines',math.ceil(len(s)/256));print('gate',out['decision'],out['selected_lr'],out['functional'],out['causal'],total,checks)
for a in arms:
    m=a['metrics']; print(a['kind'],a['lr'], ' '.join(f'{k}={m[k]["mean"]:.6f}' for k in ['pre_As','pre_An','post_An','post_Bn','post_AB','post_BA','cross','retention','transfer','cell_lesion_loss','fixed_gain'] if k in m), 'score',a['selection_score'],'bytes',a['logical_bytes'])
