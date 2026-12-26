"""Private loopback demo; one local writer; never expose to a network."""
import argparse,json,secrets,sys,types
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
try:import resource
except ModuleNotFoundError:
    module=types.ModuleType('resource')
    def unavailable(*a,**k):raise RuntimeError('resource measurement unavailable')
    module.getrusage=unavailable;sys.modules['resource']=module
from experiments import ncu4d as d
from neurocore.selective_port import SelectivePort
from neurocore.partitioned_port import PartitionedPort
from neurocore.consumer_port import LocalConsumer
from neurocore.dynamic_actions import digest,dump

EXPECTED='837b0e3bb2d84371da4124a603b84f6c304f94bab8a6ea69839f2bc0705457eb'
def load_seed(path):
    s=Path(path).read_text(encoding='utf-8')
    if digest(s)!=EXPECTED:raise ValueError('seed mismatch')
    p=SelectivePort(d.TemporalBrain(d.CONFIG,0),'temporal',('alpha','beta','gamma'),'SELECT')
    h=PartitionedPort(p);h.restore(s);return h

def server(consumer,port=0):
    secret=secrets.token_hex(24);html=Path(__file__).with_name('ncu4i_viewer.html').read_text(encoding='utf-8').replace('__SESSION__',secret).encode()
    class Handler(BaseHTTPRequestHandler):
        def send(self,code,data,kind='application/json'):
            body=dump(data).encode() if kind=='application/json' else data
            self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");self.end_headers();self.wfile.write(body)
        def host_ok(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
        def allowed(self):return self.host_ok() and self.headers.get('X-NeuroLab-Session')==secret
        def do_GET(self):
            if not self.host_ok():return self.send(403,{'error':'host'})
            if self.path=='/':return self.send(200,html,'text/html; charset=utf-8')
            if self.path=='/state' and self.allowed():return self.send(200,consumer.state())
            return self.send(403,{'error':'not allowed'})
        def do_POST(self):
            if not self.allowed():return self.send(403,{'error':'session or host'})
            try:
                if self.headers.get('Content-Type')!='application/json':raise ValueError('content type')
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8192:raise ValueError('size')
                v=json.loads(self.rfile.read(n))
                if type(v) is not dict:raise ValueError('object')
                if self.path=='/choose' and set(v)=={'tokens','available'}:out=consumer.choose(**v)
                elif self.path=='/result' and set(v)=={'token','revision','effect','reward'}:out=consumer.result(**v)
                else:raise ValueError('route or fields')
                self.send(200,out)
            except (ValueError,TypeError,KeyError,IndexError,OverflowError):self.send(400,{'error':'invalid request or state'})
            except OSError:self.send(500,{'error':'persistence failed; pending discarded'})
    httpd=HTTPServer(('127.0.0.1',port),Handler)
    httpd.session_token=secret # only for local technical verifier
    return httpd

def main():
    p=argparse.ArgumentParser();p.add_argument('--seed',default='delivery/checkpoint.json');p.add_argument('--state',default='consumer_state.json');p.add_argument('--port',type=int,default=8765);a=p.parse_args()
    if Path(a.seed).resolve()==Path(a.state).resolve():raise SystemExit('state must differ from seed')
    c=LocalConsumer(load_seed(a.seed),a.state,('t0','t1'))
    with server(c,a.port) as httpd:
        print(f'NeuroCore local: http://127.0.0.1:{httpd.server_port}/ (Ctrl+C para salir)',flush=True)
        try:httpd.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
