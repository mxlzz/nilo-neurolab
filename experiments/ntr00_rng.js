"use strict";
function pcg(initstate,initseq){
let state=0n,inc=2n*BigInt(initseq)+1n,mask=(1n<<64n)-1n;
function next(){let old=state;state=(old*6364136223846793005n+inc)&mask;let x=Number(((old^(old>>18n))>>27n)&0xffffffffn),rot=Number(old>>59n);return ((x>>>rot)|(x<<((-rot)&31)))>>>0}
next();state=(state+BigInt(initstate))&mask;next();return next;
}

function ntrRng(pcg){
const U=4294967296;
function streams(seed){return Array.from({length:6},(_,d)=>pcg(0x853c49e6748fea9bn+BigInt(seed),8n*BigInt(seed)+BigInt(d)))}
function uniform(next,n){let x,lim=Math.floor(U/n)*n;do{x=next()}while(x>=lim);return x%n}
function perm(next,n){let a=Array.from({length:n},(_,i)=>i);for(let i=n-1;i>0;i--){let j=uniform(next,i+1);[a[i],a[j]]=[a[j],a[i]]}return a}
function preflight(){let t=Date.now(),N=2048,T=32,expected=["a15c02b7","7b47f409","ba1d3330","83d2f293","bfa4784b","cbed606e"],next=pcg(42n,54n),actual=expected.map(()=>next().toString(16).padStart(8,"0")),mat=[20,8,8].map(n=>Array.from({length:n},()=>Array(n).fill(0))),init=[Array(8).fill(0),Array(8).fill(0)],trans=[0,0],iid=Array(28).fill(0),half=Array(6).fill(0),lag=Array(6).fill(0),pairs=Array.from({length:6},()=>Array(6).fill(0));for(let seed=52000;seed<=54047;seed++){let a=streams(seed);for(let d=0;d<3;d++){let n=mat[d].length;perm(a[d],n).forEach((x,i)=>mat[d][i][x]++)}for(let d=0;d<2;d++){init[d][uniform(a[d+3],8)]++;for(let i=0;i<127;i++)trans[d]+=uniform(a[d+3],2)}for(let i=0;i<128;i++)iid[uniform(a[5],28)]++;let prev=null;for(let i=0;i<T;i++){let b=a.map(f=>+(f()<U/2));for(let d=0;d<6;d++){half[d]+=b[d];if(prev)lag[d]+=prev[d]*b[d];for(let j=d+1;j<6;j++)pairs[d][j]+=b[d]*b[j]}prev=b}}let checks=[];function test(name,n,k,p){let z=(k-n*p)/Math.sqrt(n*p*(1-p));checks.push({name,n,k,p,z,pass:Math.abs(z)<=5})}mat.forEach((m,d)=>m.forEach((a,i)=>a.forEach((k,j)=>test("perm"+d+"_"+i+"_"+j,N,k,1/m.length))));init.forEach((a,d)=>a.forEach((k,i)=>test("init"+d+"_"+i,N,k,1/8)));trans.forEach((k,i)=>test("transition"+i,N*127,k,.5));iid.forEach((k,i)=>test("iid"+i,N*128,k,1/28));for(let i=0;i<6;i++){test("half"+i,N*T,half[i],.5);test("lag"+i,N*(T-1),lag[i],.25);for(let j=i+1;j<6;j++)test("pair"+i+"_"+j,N*T,pairs[i][j],.25)}return {seed_range:[52000,54047],expected,actual,checks,pass:expected.every((x,i)=>x===actual[i])&&checks.every(c=>c.pass),max_abs_z:Math.max(...checks.map(c=>Math.abs(c.z))),elapsed_ms:Date.now()-t}}
return {streams,uniform,perm,preflight};
}
if(typeof module!=="undefined")module.exports=ntrRng(pcg);
