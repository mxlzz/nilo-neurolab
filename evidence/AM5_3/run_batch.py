import pathlib, subprocess, sys, os, math
root=pathlib.Path(__file__).resolve().parent;os.chdir(root);env=os.environ.copy()
for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):env[k]='1'
ledger=root/'ledger.txt';folder=root/'development';folder.mkdir(exist_ok=True)
def entries():return [r.split() for r in ledger.read_text().splitlines() if len(r.split())==4 and r.split()[0] in ('preflight','fixture','aggregate') or len(r.split())==4 and r.split()[0].startswith('world_')]
for seed in map(int,sys.argv[1:]):
 if (folder/f'world_{seed}.npz').exists():raise SystemExit('duplicate')
 es=entries();used=sum(float(r[1])+.01 for r in es);remain=16-len([r for r in es if r[0].startswith('world_') and r[3]=='0']);mx=max([float(r[1])+.01 for r in es if r[0].startswith('world_')]+[0]);assert all(r[3]=='0' for r in es)
 projection=used+2*mx*remain+5 if mx else used+32*(float([r for r in es if r[0]=='fixture'][0][1])+.01)+5
 if projection>=600:raise SystemExit(f'STOP budget projection {projection}')
 cmd=['/usr/bin/time','-f',f'world_{seed} %e %M %x','-a','-o',str(ledger),'timeout',str(math.floor(600-used-1))+'s',sys.executable,'am5_3.py','world',str(folder),str(seed)]
 print('before',seed,used,projection,flush=True);subprocess.run(cmd,check=True,env=env)
 print('ledger',entries()[-1],flush=True)
