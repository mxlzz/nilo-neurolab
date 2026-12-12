"""Offline reconstruct archived decisions and package evidence, no neural training."""
import base64,hashlib,json,sys,time,zipfile
from pathlib import Path
from experiments import ncc43 as trial,ncc42 as multi,ncc40 as binary,ncc40_bank as bank
from neurocore.core_v024 import dump,digest

def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    start=time.perf_counter();root=Path(__file__).resolve().parents[1];p=root/'result';dest=Path(sys.argv[1]);dest.mkdir(parents=True,exist_ok=True)
    multi.check_sources();multi.SEED=trial.SEED;checks=[];cases=[];bcases=[]
    for i in trial.CASES:
        mp,inds,target,ev=multi.build(i);c=dict(case=i,family='XOR' if i<4 else 'MUX',seed=trial.SEED+i,tape_sha=digest(dump(ev)),arms={})
        for arm in trial.ARMS:
            path=p/f'M{i}_{arm}.json'
            if not path.exists():continue
            q=json.loads(path.read_bytes());assert q['case']==i and q['arm']==arm and q['seed']==c['seed'] and q['tape_sha']==c['tape_sha'] and q['mapping']==mp and dump(q['indices'])==dump(inds) and dump(q['target'])==dump(target)
            n=multi.audit(i,'TAB' if arm=='TAB' else 'FULL',mp,target,ev,q['result']);assert n==q['result']['audit_decisions'];c['arms'][arm]=dict(score=q['result']['score'],decisions=n);checks.append(dict(file=path.name,decisions=n,sha256=sha(path.read_bytes())))
        if c['arms']:cases.append(c)
    bank.SEED=trial.SEED+20
    for i in trial.CASES:
        mp,inds,ev=bank.build(i);c=dict(case=i,family='XOR' if i<4 else 'MUX',seed=bank.SEED+i,tape_sha=digest(dump(ev)),arms={})
        for arm in ('V1','PROJ'):
            path=p/f'B{i}_{arm}.json'
            if not path.exists():continue
            q=json.loads(path.read_bytes());assert q['case']==i and q['arm']==arm and q['seed']==c['seed'] and q['tape_sha']==c['tape_sha'] and q['mapping']==mp and dump(q['indices'])==dump(inds)
            n=binary.audit(i,mp,ev,q['result']);assert n==q['result']['audit_decisions'];c['arms'][arm]=dict(score=q['result']['score'],decisions=n);checks.append(dict(file=path.name,decisions=n,sha256=sha(path.read_bytes())))
        if c['arms']:bcases.append(c)
    n=sum(q['decisions'] for q in checks);complete=(p/'summary.json').exists();report=dict(complete=complete,audited_decisions=n,audited_arms=len(checks),checks=checks,process_exit=int((root/'exit.status').read_text()),method='offline reconstruction from archived actions and exact tapes; same-author verification; no retraining')
    if complete:
        s=json.loads((p/'summary.json').read_bytes());assert s['multi_cases']==cases and s['binary_cases']==bcases and s['decisions']==n and s['multi']==trial.aggregate(cases,trial.ARMS,('J','R','F','K','D'));report.update(multi=s['multi'],binary_status=s['binary_status'])
        if bcases:assert s['binary']==trial.aggregate(bcases,('V1','PROJ'),('J','R','F','K'))
    rp=dest/'offline_audit.json';rp.write_text(dump(report)+'\n');files={str(q.relative_to(root)):q for q in sorted(p.glob('*.json'))};files.update({q:root/q for q in (*multi.SOURCE_HASHES,'experiments/ncc42.py','experiments/ncc43.py','neurocore/projected_actions.py','experiments/ncc43_archive.py','run.log','time.log','exit.status')});files['offline_audit.json']=rp
    manifest={q:dict(bytes=f.stat().st_size,sha256=sha(f.read_bytes())) for q,f in files.items()};archive=dest/'ncc43_evidence.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name,f in sorted(files.items()):z.write(f,name)
        z.writestr('manifest.json',dump(manifest)+'\n')
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and json.loads(z.read('manifest.json'))==manifest
        for name,m in manifest.items():assert len(z.read(name))==m['bytes'] and sha(z.read(name))==m['sha256']
    b=archive.read_bytes();e=base64.b64encode(b).decode();(dest/'ncc43_evidence_20261212.txt').write_text(''.join(f'NC43R{i:05d}:{e[j:j+800]}\n' for i,j in enumerate(range(0,len(e),800))));print(dump(dict(report=report,zip_bytes=len(b),zip_sha256=sha(b),zip_git_blob=multi.git(b),lines=(len(e)+799)//800,base64_chars=len(e),manifest_entries=len(manifest),archive_script_git=multi.git((root/'experiments/ncc43_archive.py').read_bytes()),wall_seconds=time.perf_counter()-start)))
if __name__=='__main__':main()
