"""Offline NC-C4.1 audit and lossless evidence packaging; no training."""
import base64,hashlib,json,sys,time,zipfile
from pathlib import Path
from experiments import ncc41 as trial,ncc40 as cumulative,ncc40_bank as bank
from neurocore.core_v024 import dump,digest

ROOT=Path(__file__).resolve().parents[1]
SOURCES=('neurocore/api_v1.py','neurocore/relative_core.py','neurocore/predictive_core.py','neurocore/core_v024.py','neurocore/history_reference.py','inherited/experiments/neurolab/kernel.py','neurocore/dynamic_actions.py','experiments/ncc31.py','experiments/ncc40.py','experiments/ncc40_bank.py','experiments/ncc40_old.py','neurocore/conservative_actions.py','experiments/ncc41.py','experiments/ncc41_archive.py')
def sha(b):return hashlib.sha256(b).hexdigest()
def git(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def meta(b):return dict(bytes=len(b),sha256=sha(b),git_blob=git(b))
def load(p):return json.loads(p.read_bytes())
def write(p,x):p.write_text(dump(x)+'\n')
def audit(p):
    start=time.perf_counter();s=load(p/'summary.json');par=load(p/'parity.json') if (p/'parity.json').exists() else []
    assert len(par)==len(s.get('P',[]))
    for a,b in zip(par,s.get('P',[])):
        assert {k:v for k,v in a.items() if k!='tape'}==b and a['exact'] and len(a['tape'])==512 and a['restores']==10
        for t in a['tape']:
            assert t['action'] in ('a','b') and t['gate'] in (0,1) and len(t['delay'])<=8
            if not t['learning']:assert t['outcome'] is None and t['reward'] is None
    nF=0;nR=0;passed=0
    for j,row in enumerate(s.get('F',[])):
        c=load(p/f'F{j}.json');n=trial.audit_f(c);assert c['seed']==row['seed'] and n==row['decisions'] and c['target']==row['target']
        assert {a:{k:v for k,v in x.items() if k!='trace'} for a,x in c['arms'].items()}==row['arms'];nF+=n;passed+=c['arms']['FULL']['gate']
    if 'F_pass' in s:assert passed==s['F_pass']
    bank.SEED=trial.SEED+20
    for row in s.get('R',[]):
        i=row['case'];c=load(p/f'R{i}.json');mp,inds,ev=bank.build(i);assert c['exact'] and c['tape_sha']==row['tape_sha']==digest(dump(ev)) and mp==c['mapping'] and dump(inds)==dump(c['indices'])
        for arm,r in c['arms'].items():
            n=cumulative.audit(i,mp,ev,r);assert n==r['audit_decisions']==row['arms'][arm]['decisions'] and r['score']==row['arms'][arm]['score'];nR+=n
        a,b=(c['arms'][k] for k in ('V1','DYN'))
        for k in ('actions','rewards','outcomes','p_h','p_opportunity','gate_trace','source_evidence','noise_gate','score'):assert a[k]==b[k]
        for x,y in zip(a['old'],b['old']):
            for k in ('counts','prediction','records','pred_records','actions','gate'):assert x[k]==y[k]
        for tag,x in a['new'].items():
            for k in ('records','metrics','gate'):assert x[k]==b['new'][tag][k]
    return dict(status='PASS_offline_self',parity_pairs=sum(x['decisions'] for x in par),F_decisions=nF,R_decisions=nR,F_pass=passed,F_cases=len(s.get('F',[])),R_cases=len(s.get('R',[])),wall_seconds=time.perf_counter()-start)

def main():
    start=time.perf_counter();p=Path(sys.argv[1]);dest=Path(sys.argv[2]);dest.mkdir(parents=True,exist_ok=True)
    report=audit(p);write(dest/'audit.json',report)
    files={f'result/{x.name}':x for x in sorted(p.glob('*.json'))}
    for n in ('run.log','time.log'):files[n]=p.parent/n
    for n in SOURCES:files[n]=ROOT/n
    files['audit.json']=dest/'audit.json'
    manifest={n:meta(x.read_bytes()) for n,x in files.items()};write(dest/'raw_manifest.json',manifest)
    z=dest/'ncc41_evidence.zip'
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as f:
        for n,x in sorted(files.items()):f.write(x,n)
        f.write(dest/'raw_manifest.json','raw_manifest.json')
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        for n,v in manifest.items():assert meta(f.read(n))==v
    raw=z.read_bytes();b64=base64.b64encode(raw).decode();bpath=dest/'ncc41_evidence_20261212.txt'
    bpath.write_text(''.join(f'NC41R{j//800:05d}:{b64[j:j+800]}\n' for j in range(0,len(b64),800)))
    stats=dict(zip=meta(raw),transport=meta(bpath.read_bytes()),base64_chars=len(b64),lines=(len(b64)+799)//800,audit=report,export_wall_seconds=time.perf_counter()-start)
    write(dest/'export.json',stats);print(dump(stats))
if __name__=='__main__':main()
