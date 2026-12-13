"""NC-B4 execution-only driver under explicit 650s resource amendment."""
import json,sys,time,subprocess,os,gzip
from pathlib import Path
from experiments import ncb4 as b
OUT=b.OUT
def write(p,x):
    q=p.with_suffix(p.suffix+'.tmp');q.write_text(b.dump(x));q.replace(p)
def arm(i,mode):
    t=time.monotonic();name=f'case{i}_{mode}';path=OUT/(name+'.json.gz');partial=OUT/(name+'.partial.jsonl')
    assert not path.exists() and not partial.exists()
    with partial.open('x') as f:
        def checkpoint(phase,seq,cp,probe):
            f.write(b.dump(dict(phase=phase,records=seq,checkpoint=cp,probe=probe))+'\n');f.flush()
        res=b.run(i,mode,checkpoint);assert b.audit(i,mode,res)
    raw=b.dump(res);path.write_bytes(gzip.compress(raw.encode(),mtime=0));assert gzip.decompress(path.read_bytes()).decode()==raw
    write(OUT/(name+'.summary.json'),dict(i=i,mode=mode,checks=res['checks'],passed=res['passed'],sha256=b.digest(raw),bytes=len(raw),wall=time.monotonic()-t))
    partial.unlink()
def main():
    pre=b.load(OUT/'preflight.json');assert not pre['pass_cost'] and 516.1130686326334<=550
    ledger=OUT/'execution_ledger.json';assert not ledger.exists() and not list(OUT.glob('case*'))
    entries=[];start=time.monotonic();write(ledger,dict(prior=21.47,entries=entries,elapsed=0,status='running'))
    try:
        for i in range(8):
            for mode in b.MODES:
                left=550-21.47-(time.monotonic()-start)
                if left<=0:raise TimeoutError('budget')
                e=dict(i=i,mode=mode,status='started');entries.append(e);write(ledger,dict(prior=21.47,entries=entries,elapsed=time.monotonic()-start,status='running'))
                t=time.monotonic()
                try:
                    with (OUT/f'case{i}_{mode}.log').open('x') as log:
                        p=subprocess.run([sys.executable,'-m','experiments.ncb4_execute',str(i),mode],stdout=log,stderr=subprocess.STDOUT,timeout=left,check=False)
                    e.update(exit=p.returncode,wall=time.monotonic()-t,status='complete' if p.returncode==0 else 'failed')
                except subprocess.TimeoutExpired:
                    e.update(wall=time.monotonic()-t,status='timeout');raise
                if p.returncode:raise RuntimeError(f'arm {i} {mode} exit {p.returncode}')
                write(ledger,dict(prior=21.47,entries=entries,elapsed=time.monotonic()-start,status='running'))
                print(i,mode,b.load(OUT/f'case{i}_{mode}.summary.json')['passed'],round(time.monotonic()-start,3),flush=True)
    except BaseException:
        write(ledger,dict(prior=21.47,entries=entries,elapsed=time.monotonic()-start,status='stopped'));raise
    write(ledger,dict(prior=21.47,entries=entries,elapsed=time.monotonic()-start,status='complete'))
if __name__=='__main__':
    if len(sys.argv)==3:arm(int(sys.argv[1]),sys.argv[2])
    else:main()
