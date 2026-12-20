"""Technical demo acceptance: offline/live rendering, all finite probes, no candidate training."""
import json,sys,threading,urllib.request,urllib.error
from pathlib import Path
from demos.ncu4d_demo import server
from playwright.sync_api import sync_playwright
from neurocore.dynamic_actions import digest
def main(d,out):
    d=Path(d);out=Path(out);assert not out.exists();out.mkdir()
    data=json.loads((d/'demo_data.json').read_text());sn=(d/'checkpoint.json').read_text();checks=[]
    def check(name,condition):assert condition,name;checks.append(name)
    check('checkpoint verified',digest(sn)==data['checkpoint_sha256'])
    with server(data,sn,0) as s:
        thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{s.server_port}'
        try:
            for item in data['observations']:
                with urllib.request.urlopen(base+'/api/probe?case='+item['id'],timeout=5) as r:
                    row=json.load(r);check('live '+item['id'],row['source']=='live' and row['parameter_unchanged'] and row['case_id']==item['id'])
            for url,status in [('/api/probe?case=invalid',404),('/api/probe?bogus=x',400),('/outside',404)]:
                try:urllib.request.urlopen(base+url,timeout=5)
                except urllib.error.HTTPError as e:check('reject '+url,e.code==status)
                else:raise AssertionError('accepted invalid request')
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                errors=[]
                page=browser.new_page(viewport={'width':1280,'height':850});page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto((d/'NeuroCore_NC-U4-D.html').resolve().as_uri());page.locator('.winner').wait_for()
                check('offline label','Replay' in page.locator('#mode').inner_text())
                check('offline contextual','Combinación no entrenada' in page.locator('#caseTag').inner_text())
                page.screenshot(path=str(out/'offline_desktop.png'),full_page=True)
                page.click('[data-domain="temporal"]');check('offline previous frame','Frame anterior' in page.locator('#detail').inner_text())
                page.click('[data-domain="move"]');check('offline route',page.locator('.cell').count()==6 and page.locator('.step').count()>=2)
                page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(out/'offline_mobile.png'),full_page=True)
                check('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                page.set_viewport_size({'width':1280,'height':850});page.goto(base);page.locator('.winner').wait_for()
                check('live label','Inferencia local real' in page.locator('#mode').inner_text())
                page.click('[data-domain="temporal"]');page.wait_for_function("document.querySelector('#detail').textContent.includes('Frame anterior')")
                check('live temporal','Frame anterior' in page.locator('#detail').inner_text());page.screenshot(path=str(out/'live_temporal.png'),full_page=True)
                page.click('[data-domain="move"]');page.locator('.route').wait_for();check('live navigation',page.locator('.cell').count()==6)
                check('browser no JS errors',not errors);browser.close()
        finally:s.shutdown();thread.join(5)
    check('disk checkpoint unchanged',digest((d/'checkpoint.json').read_text())==data['checkpoint_sha256'])
    (out/'checks.json').write_text(json.dumps({'passed':True,'checks':checks},indent=2)+'\n');print(json.dumps({'passed':True,'count':len(checks)}))
if __name__=='__main__':main(sys.argv[1],sys.argv[2])
