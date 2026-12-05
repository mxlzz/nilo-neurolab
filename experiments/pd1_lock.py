import importlib.metadata as md, pathlib, sys, json, hashlib, base64, time
names=['torch','numpy','filelock','typing-extensions','setuptools','sympy','mpmath','networkx','jinja2','MarkupSafe','fsspec']
result={'python':sys.version,'packages':{},'note':'Installed content RECORD verification; not original wheel hashes. Files without RECORD hash excluded.'}
for name in names:
 d=md.distribution(name);h=hashlib.sha256();n=0;size=0;errors=[];missing=0
 for f in sorted(d.files or [],key=str):
  if not f.hash:missing+=1;continue
  p=d.locate_file(f)
  try:
   b=hashlib.file_digest(open(p,'rb'),f.hash.mode).digest(); v=base64.urlsafe_b64encode(b).rstrip(b'=').decode()
   if v!=f.hash.value or (f.size is not None and p.stat().st_size!=f.size):errors.append(str(f));continue
   h.update((str(f)+'\0'+f.hash.mode+'\0'+v+'\n').encode());n+=1;size+=p.stat().st_size
  except Exception as e:errors.append(str(f)+': '+str(e))
 result['packages'][name]={'version':d.version,'record_hash_digest':h.hexdigest(),'verified_files':n,'bytes':size,'unhashed':missing,'errors':errors,'requires':d.requires}
 print(name,d.version,n,len(errors),errors[:3],flush=True)
pathlib.Path('/mnt/data/pd1/lock.json').write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n')
assert all(not x['errors'] for x in result['packages'].values())
