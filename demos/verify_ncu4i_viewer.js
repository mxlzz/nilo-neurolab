/* DOM-modelled verification, not a browser renderer. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(process.argv[2],'utf8');const js=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const fields={};function element(){return {children:[],value:'',textContent:'',disabled:false,append(...xs){this.children.push(...xs);if(this.value===''&&xs[0]?.value!==undefined)this.value=xs[0].value}}}
function q(id){return fields[id]??=element()}
let state={sources:['alpha','beta','gamma'],allowed:['t0','t1'],profiles:[[-1,-1],[1,1]],revision:0,gate:2,exploratory_updates:1,mean_errors:[.4,.5,.1],parameter_digest:'abc',pending:null};
let requests=[];const fetch=async(path,opts)=>{const v=opts.body?JSON.parse(opts.body):null;requests.push([path,v]);if(path==='/choose')state={...state,pending:{id:'fixture',revision:state.revision,action:'t1',explored:true}};if(path==='/result')state={...state,revision:state.revision+1,pending:null};return {ok:true,json:async()=>JSON.parse(JSON.stringify(state))}};
q('reward').value='1';const document={getElementById(id){if(id.startsWith('bit')){for(const a of q('inputs').children)for(const b of a.children)if(b.id===id)return b}return q(id)},createElement:element};
vm.runInNewContext(js,{document,fetch});
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{await tick();assert.equal(q('rev').textContent,0);assert.equal(q('order').children.length,6);assert.equal(q('inputs').children.length,3);assert(q('skip').disabled);q('choose').onclick();await tick();assert.equal(q('action').textContent,'t1');assert(q('choose').disabled);q('result').onclick();await tick();assert.equal(q('rev').textContent,1);assert.equal(requests[2][1].reward,1);q('choose').onclick();await tick();q('skip').onclick();await tick();assert.equal(q('rev').textContent,2);assert.equal(requests[4][1].reward,null);assert.equal(requests[4][1].effect,null);console.log('PASS modeled DOM: source/order controls, choose, result, skip, states; mocked HTTP separate from real HTTP test')})().catch(e=>{console.error(e);process.exitCode=1});
