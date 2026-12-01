import json,subprocess,sys,hashlib,pathlib
p=pathlib.Path('.')
b=(p/'ntr02.py').read_bytes();assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()=='b71612e33d4c0c77df77908fc1ff3a67b2df1b3b'
ledger=p/'ledger.jsonl';rows=[json.loads(l) for l in ledger.read_text().splitlines()];used=.747925053+sum(x['accounted_seconds'] for x in rows);assert all(x['status']=='COMPLETE' and x['budget_pass'] for x in rows)
for seed in range(int(sys.argv[1]),int(sys.argv[2])+1):
 assert seed==66000+len(rows) and 66000<=seed<=66015
 assert not (p/f'NTR02_world_{seed}.txt').exists()
 run=subprocess.run([sys.executable,'ntr02.py',str(seed),str(360-used)],capture_output=True,text=True,timeout=30)
 assert run.returncode==0,run.stderr
 r=json.loads(run.stdout.splitlines()[-1]);print(json.dumps(r),flush=True)
 with ledger.open('a') as f:f.write(json.dumps(r)+'\n');f.flush()
 rows.append(r);used+=r['accounted_seconds']
 assert r['status']=='COMPLETE' and r['budget_pass'] and used<=360
print('Cumulative',used)
