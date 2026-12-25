const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(process.argv[2],'utf8');
const parts=[...html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)].map(x=>x[1]);
assert.equal(parts.length,2);
const data=JSON.parse(parts[0]);assert.equal(Object.keys(data).length,6);
const fields={};const q=id=>fields[id]??=( {value:id==='case'?'2':id==='mode'?'SELECT':id==='block'?'128':'0',textContent:id==='data'?parts[0]:'',innerHTML:'',addEventListener(event,f){this[event]=f}} );
const ctx=vm.createContext({document:{getElementById:q}});vm.runInContext(parts[1],ctx);
for(const rel of ['0','2'])for(const mode of ['SELECT','FIX','FULL']){
 q('case').value=rel;q('mode').value=mode;q('mode').change();const d=data[rel+'_'+mode];assert(q('numbers').innerHTML.includes(d.hits+'/32'));
 assert.equal((q('chart').innerHTML.match(/class="bar"/g)||[]).length,128);
 assert.equal((q('probe').innerHTML.match(/<option/g)||[]).length,32);
 for(let i=0;i<32;i++){q('probe').value=''+i;q('probe').change();assert(q('decision').textContent.includes('Acción: '+d.probes[i].action));}
 q('probe').value='0';q('block').value='1';q('block').input();assert.equal(q('blocknum').textContent,1);q('block').value='128';q('block').input();assert.equal(q('blocknum').textContent,128);
}
console.log('PASS 6 arms, 192 probe interactions, 12 range interactions, 768 bars, 192 options; model DOM only, not real browser');
