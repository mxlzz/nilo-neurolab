"""Private NC-U4-D demonstrator: real recorded probes or loopback inference on restored clones."""
import argparse, json, shutil, sys
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs
from experiments.ncu4d import Actor, environment, choice_record, route_record, HOLD, THOLD, SEEDS
from neurocore.dynamic_actions import dump, digest

TEMPLATE=Path(__file__).with_name('ncu4d_viewer.html')
def build(root,destination):
    root=Path(root);destination=Path(destination);destination.mkdir(exist_ok=False)
    seed=next(iter(SEEDS));case=root/f'{seed}_U';r=json.loads((case/'result.json').read_text())
    rows=json.loads((case/'retain.json').read_text())['rows']
    summary=json.loads((root/'summary.json').read_text());audit=json.loads((root/'audit.json').read_text())
    entries=[];counter={}
    for z in rows:
        c=z['kind'];i=counter.get(c,0);counter[c]=i+1
        held=(tuple(z['obs']) in (HOLD if c=='sense' else THOLD)) if c!='move' else None
        entries.append(dict(id=f'{c}-{i}',holdout=held,record=z))
    data=dict(version='NC-U4-D',seed=seed,passed=bool(summary['passed'] and audit['passed']),audit_events=audit['events'],train_decisions=audit['train_decisions'],cases=summary['cases'],checkpoint_sha256=r['snapshot_sha256'],checkpoint_bytes=r['snapshot_bytes'],observations=entries)
    (destination/'demo_data.json').write_text(dump(data)+'\n');shutil.copyfile(case/'checkpoint.json',destination/'checkpoint.json')
    assert digest((destination/'checkpoint.json').read_text())==data['checkpoint_sha256']
    (destination/'NeuroCore_NC-U4-D.html').write_text(render(data,False),encoding='utf-8')
    return data

def render(data,live):
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    return TEMPLATE.read_text(encoding='utf-8').replace('__NC_DATA__',payload).replace('__NC_LIVE__','true' if live else 'false')

def live_probe(data,snapshot,case_id):
    item=next((v for v in data['observations'] if v['id']==case_id),None)
    if item is None:raise KeyError(case_id)
    actor=Actor(0);actor.restore(snapshot);assert actor.snapshot()==snapshot
    actor.b.set_learning(False);before=actor.digest();e=environment(data['seed']);z=item['record'];c=z['kind']
    if c=='move':row=route_record(actor,e,tuple(z['start']),tuple(z['goal']))
    else:row=choice_record(actor,e,c,tuple(z['obs']))
    assert actor.digest()==before
    # Ignore clock only; records were collected after different prior query sequences.
    expected={k:v for k,v in z.items() if k!='tick'}
    actual={k:v for k,v in row.items() if k!='tick'}
    assert json.loads(dump(actual))==expected
    return dict(record=row,parameter_unchanged=True,source='live',case_id=case_id)

def server(data,snapshot,port):
    assert digest(snapshot)==data['checkpoint_sha256']
    html=render(data,True).encode('utf-8')
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                u=urlsplit(self.path)
                if u.path=='/' and not u.query:return self.send(200,'text/html; charset=utf-8',html)
                if u.path=='/api/probe':
                    q=parse_qs(u.query,strict_parsing=True)
                    if set(q)!={'case'} or len(q['case'])!=1:return self.send(400,'application/json',b'{"error":"invalid query"}')
                    try:out=live_probe(data,snapshot,q['case'][0])
                    except KeyError:return self.send(404,'application/json',b'{"error":"unknown case"}')
                    return self.send(200,'application/json',dump(out).encode())
                return self.send(404,'application/json',b'{"error":"not found"}')
            except ValueError:return self.send(400,'application/json',b'{"error":"invalid query"}')
        def send(self,status,ctype,content):
            self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
    return HTTPServer(('127.0.0.1',port),Handler)

if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='mode',required=True)
    x=sub.add_parser('build');x.add_argument('results');x.add_argument('destination')
    x=sub.add_parser('serve');x.add_argument('delivery');x.add_argument('--port',type=int,default=8765)
    args=p.parse_args()
    if args.mode=='build':build(args.results,args.destination)
    else:
        d=Path(args.delivery);data=json.loads((d/'demo_data.json').read_text());snapshot=(d/'checkpoint.json').read_text()
        with server(data,snapshot,args.port) as httpd:
            print(f'NeuroCore local: http://127.0.0.1:{httpd.server_port}/  (Ctrl+C para salir)',flush=True)
            try:httpd.serve_forever()
            except KeyboardInterrupt:pass
