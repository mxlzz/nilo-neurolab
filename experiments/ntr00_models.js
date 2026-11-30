"use strict";
function modelModule(){
const U=20,base=21,POW=Array.from({length:10},(_,i)=>base**i),assert=(b,m)=>{if(!b)throw Error(m)},names=[...([4096,16384].flatMap(cap=>[0,1,2,4,9,"V9","FIFO9"].map(kind=>({kind,cap,name:`${typeof kind==="number"?"N"+kind:kind}_${cap}`})))),{kind:"V9",cap:0,name:"V9_UNCAPPED"}];
function encode(h){let v=0;for(let s of h)v=v*base+s+1;return v}
function decode(v){let a=[];while(v){a.unshift(v%base-1);v=Math.floor(v/base)}return a}
function length(v){let n=0;while(v){v=Math.floor(v/base);n++}return n}
function encode64(a){const s="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";let z="";for(let i=0;i<a.length;i+=3){let v=(a[i]<<16)|((a[i+1]||0)<<8)|(a[i+2]||0);z+=s[(v>>>18)&63]+s[(v>>>12)&63]+(i+1<a.length?s[(v>>>6)&63]:"=")+(i+2<a.length?s[v&63]:"=")}return z}
function hash(a){let h=2166136261;for(let x of a)h=Math.imul(h^x,16777619)>>>0;return h.toString(16).padStart(8,"0")}
function make(kind,cap,old=null){let fifo=kind==="FIFO9",variable=kind==="V9",order=typeof kind==="number"?kind:9,h=old?old.h.slice():[],t=old?old.t:0,m=fifo?null:new Map(old?old.entries.map(([k,v])=>[k,v.slice()]):[]),f=fifo?(old?old.entries.map(v=>v.slice()):[]):null,bytes=old?old.bytes:32,evictions=old?old.evictions:0,peak=old?old.peak:32;
function get(){return {h:h.slice(),t,entries:fifo?f.map(v=>v.slice()):Array.from(m,([k,v])=>[k,v.slice()]),bytes,evictions,peak}}
function counts(code){let c=Array(U).fill(0);for(let x=0;x<U;x++)c[x]=m.get(code*U+x)?.[0]||0;return c}
function predict(){let c=Array(U).fill(0),hc=encode(h),n=Math.min(order,h.length),support=0;
if(fifo){let best=-1;for(let [code,len,x] of f){let k=Math.min(n,len);while(k>0&&hc%POW[k]!==code%POW[k])k--;if(k>best){best=k;c.fill(0)}if(k===best)c[x]++}}
else if(variable){for(let k=n;k>=0;k--){c=counts(hc%POW[k]);support=c.reduce((a,b)=>a+b,0);if(k===0||support>=2)break}}
else{c=counts(hc%POW[n]);if(n&&c.every(v=>v===0))c=counts(0)}
let sum=c.reduce((a,b)=>a+b,0);return c.map(v=>(v+.5)/(sum+10))}
function update(code,len,x){let key=code*U+x,v=m.get(key);if(v){m.delete(key);m.set(key,[v[0]+1,t])}else{let size=10+len;while(cap&&bytes+size>cap){let k=m.keys().next().value;assert(k!==undefined,"entry exceeds cap");bytes-=10+length(Math.floor(k/U));m.delete(k);evictions++}m.set(key,[1,t]);bytes+=size}}
function observe(x,learn=true){assert(Number.isInteger(x)&&x>=0&&x<U,"symbol");t++;if(learn){let hc=encode(h),n=Math.min(order,h.length);if(fifo){let size=2+n;while(cap&&bytes+size>cap){let v=f.shift();assert(v,"FIFO overflow");bytes-=2+v[1];evictions++}f.push([hc%POW[n],n,x]);bytes+=size}else if(variable){for(let k=0;k<=n;k++)update(hc%POW[k],k,x)}else{update(0,0,x);if(n)update(hc%POW[n],n,x)}}h.push(x);if(h.length>9)h.shift();peak=Math.max(peak,bytes);assert(!cap||bytes<=cap,"cap")}
function snapshot(){let a=new Uint8Array(bytes),d=new DataView(a.buffer);a[0]=1;a[1]=fifo?2:variable?1:0;a[2]=order;a[3]=h.length;d.setUint32(4,cap,true);d.setUint32(8,t,true);d.setUint32(12,bytes,true);d.setUint32(16,fifo?f.length:m.size,true);a.set(h,20);let j=32;if(fifo){for(let [code,len,x] of f){a[j++]=len;for(let s of decode(code))a[j++]=s;a[j++]=x}}else for(let [key,[n,last]] of m){let code=Math.floor(key/U),s=decode(code);a[j++]=s.length;for(let x of s)a[j++]=x;a[j++]=key%U;d.setUint32(j,n,true);j+=4;d.setUint32(j,last,true);j+=4}assert(j===bytes,"serialized size");return {bytes,entries:fifo?f.length:m.size,peak,evictions,hash:hash(a),data:encode64(a)}}
function diff(before){let prev=before.entries,now=get().entries,key=v=>fifo?`${v[0]}/${v[1]}/${v[2]}`:String(v[0]),map=a=>{let m=new Map;for(let v of a){let k=key(v);m.set(k,(m.get(k)||0)+(fifo?1:v[1][0]))}return m},p=map(prev),q=map(now);let added=0,removed=0,changed=0;for(let [k,v] of q){if(!p.has(k))added++;else if(p.get(k)!==v)changed++}for(let k of p.keys())if(!q.has(k))removed++;return {added,removed,changed,netBytes:bytes-before.bytes}}
return {predict,observe,snapshot,get,diff,clone:()=>make(kind,cap,get())}}
return {make,names,hash,encode,decode};
}
if(typeof module!=="undefined")module.exports=modelModule();
