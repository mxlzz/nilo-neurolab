"use strict";
// Exact event forward extracted unchanged from validated NSR04.1 fixture blob c2dd0830bfdf9ea4b7f6eac06f2eb9ff54a19bc0.
const e=.01,tol=1e-10,bit=(s,i)=>(s>>i)&1,sum=a=>a.reduce((s,v)=>s+v,0),assert=(b,m)=>{if(!b)throw Error(m)},zero=()=>[0,0,0,0],norm=a=>a.map(v=>v/sum(a));
function kernels(g,x){let k=Object.fromEntries(["D","Tpre","Tpost","Fpre","Fpost"].map(n=>[n,zero()]));for(let c=0;c<2;c++)for(let l=0;l<2;l++)for(let m=0;m<2;m++){let p=(c?g:1-g)*(l?e:1-e)*(m?e:1-e),d=(c?3:0)^(l?1<<x:0)^(m?1<<(1-x):0);k.D[d]+=p;if(!l){k.Tpre[d]+=p;if(!c){k.Tpost[d]+=p;k.Fpre[d]+=p;if(!m)k.Fpost[d]+=p}}}return k}
function advance(a,k,obs,q){let b=zero();for(let s=0;s<4;s++){b[s]=a[0]*k[s]+a[1]*k[s^1]+a[2]*k[s^2]+a[3]*k[s^3];if(obs&&obs.x>=0)b[s]*=bit(s,obs.x)===obs.z?1-q:q}return b}
function eventForward(prior,obs,x,g,q,probe,J,k=kernels(g,x)){
let n=obs.length,D=zero(),T=zero(),F=zero(),V=zero();for(let i=0;i<2;i++){let a=prior.map((v,s)=>bit(s,x)===i?v:0),d=a.slice(),u=a.slice(),f=a.slice(),f0=a.slice();
for(let s=1;s<=n;s++){let o=s===n?null:obs[s-1];d=advance(d,k.D,o,q);if(J>0){u=advance(u,s<J?k.Tpre:k.Tpost,o,q);f=advance(f,s<=J?k.Fpre:k.Fpost,o,q);f0=advance(f0,k.Fpost,o,q)}}
for(let s=0;s<4;s++){D[s]+=d[s];if(J>0){if(bit(s,x)!==i)T[s]+=u[s];F[s]+=f[s]-f0[s]}if(probe&&bit(s,x)===i)V[s]+=d[s]}}
let Z=sum(D);assert(Z>0,"zero evidence");let collapse=a=>[0,1].map(b=>a.reduce((v,p,s)=>v+(bit(s,x)===b?p:0),0)/Z);return {D:collapse(D),T:collapse(T),F:collapse(F),V:collapse(V),Z}}

if(typeof module!=="undefined")module.exports={kernels,advance,eventForward};
