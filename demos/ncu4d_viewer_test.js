/* Fallback UI behavior test, not a real browser/layout verification.
   Uses the exact generated JS, model of required DOM methods, real HTTP in live mode. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class El {
  constructor(){this.children=[];this.value='';this.disabled=false;this.innerHTML='';this.textContent='';this.dataset={};this.events={};this.classList={toggle:()=>{}}}
  replaceChildren(){this.children=[];this.value=''}
  append(o){this.children.push(o);if(!this.value)this.value=o.value}
  addEventListener(n,f){this.events[n]=f}
  fire(n){return this.events[n]()}
}
async function test(html,base,expectedLive) {
  const match=html.match(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/);
  const scripts=[...html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)];
  assert(match&&scripts.length===2);const data=JSON.parse(match[1]);
  const ids=['data','cases','decisions','bytes','seed','mode','run','modeNote','scenario','domainTitle','caseTag','detail'];
  const els=Object.fromEntries(ids.map(id=>[id,new El()]));
  els.data.textContent=match[1];
  const buttons=['sense','temporal','move'].map(domain=>{const el=new El();el.dataset.domain=domain;return el});
  const document={getElementById:id=>els[id],querySelectorAll:()=>buttons,createElement:()=>new El()};
  const ctx=vm.createContext({document,console,fetch:u=>fetch(new URL(u,base)),Intl,encodeURIComponent});
  vm.runInContext(scripts[1][1],ctx,{filename:'exact-viewer.js'});
  async function ready(){for(let i=0;i<100;i++){if(!els.run.disabled)return;await new Promise(r=>setTimeout(r,10))}throw Error('view timed out')}
  await ready();assert.match(els.mode.innerHTML,expectedLive?/Inferencia local real/:/Replay/);
  let count=0;
  for(const b of buttons) {
    b.fire('click');await ready();
    const entries=data.observations.filter(v=>v.record.kind===b.dataset.domain);
    assert.equal(els.scenario.children.length,entries.length);
    for(const x of entries) {
      els.scenario.value=x.id;els.scenario.fire('change');await ready();
      assert.match(els.detail.innerHTML,/class="winner"/);
      if(b.dataset.domain==='move') {
        assert.equal((els.detail.innerHTML.match(/class="cell /g)||[]).length,6);
        assert.match(els.detail.innerHTML,x.record.success?/Llegó a la meta/:/No llegó/);
      } else {
        assert.match(els.detail.innerHTML,new RegExp('>'+x.record.action+' '));
        if(b.dataset.domain==='temporal')assert.match(els.detail.innerHTML,/Frame anterior/);
        if(x.holdout)assert.match(els.caseTag.textContent,/no entrenada/);
      }
      count++;
    }
  }
  return {count,source:expectedLive?'live HTTP':'offline exact records'};
}
(async()=>{const [offline,base]=process.argv.slice(2);let a=await test(fs.readFileSync(offline,'utf8'),base,false);let r=await fetch(base);assert(r.ok);let b=await test(await r.text(),base,true);console.log(JSON.stringify({passed:true,offline:a,live:b,visual_layout_verified:false}))})().catch(e=>{console.error(e);process.exitCode=1});
