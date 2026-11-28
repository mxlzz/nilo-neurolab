"use strict";
function policyModule(){
const grid=[0,.001,.003,.01,.03,.1,.3,1,3],names=["LOCAL","FULL","MIX-FIX","MIX-01","CONF"],eps=1e-12,tol=1e-10;
function control(i,q,conf){return [0,1,q===.1?.1:1,.1,conf>=.75?1:0][i]}
function gridR(mu,c){let v=c[0]+mu[0]*c[1]+mu[1]*c[2]+mu[2]*c[3];return v>eps?1:v< -eps?0:.5}
function select(p,raw,conf,q){if(p===null)return 0;if(p.mu===null)return control(p.control,q,conf);let c=raw.map((v,i)=>i===0?v:v/p.den[i-1]);return p.alpha*gridR(p.mu,c)+(1-p.alpha)*control(p.control,q,conf)}
function interval(a,b,lower){let lo=0,hi=1;for(let i=0;i<4;i++){let d=a[i]-b[i];if(Math.abs(d)<1e-15){if(b[i]<lower[i]-tol)return null;continue}let v=(lower[i]-b[i])/d;if(d>0)lo=Math.max(lo,v);else hi=Math.min(hi,v)}if(lo>hi+tol||lo>1+tol||hi< -tol)return null;return [Math.max(0,Math.min(1,lo)),Math.max(0,Math.min(1,hi))]}
function fit(rows,mass,N,q){let start=Date.now();if(!(N>0&&mass.every(v=>v>0)))return {status:"INCONCLUSIVE_NO_OPPORTUNITY"};const den=mass.map(v=>v/N),cs=rows.map(r=>[r[0],r[1]/den[0],r[2]/den[1],r[3]/den[2],r[4]]),controls=names.map(()=>[0,0,0,0]);let maxT=0;
for(let c of cs){maxT+=Math.max(0,c[1]);for(let j=0;j<names.length;j++){let r=control(j,q,c[4]);for(let i=0;i<4;i++)controls[j][i]+=r*c[i]}}
for(let a of controls)for(let i=0;i<4;i++)a[i]/=N;maxT/=N;let lower=[controls[1][0]-.01,.02,-.03,-.03],best=null,upper=Infinity,upperMu=null,candidates=[],triples=[];
function key(p){return [p.mu===null||p.alpha>=1-eps?1:2,p.mu?p.mu.reduce((s,v)=>s+v,0):0,...(p.mu||[0,0,0]),p.control,p.alpha]}
function less(a,b){for(let i=0;i<a.length;i++)if(a[i]!==b[i])return a[i]<b[i];return false}
function consider(p,v){let feasible=v.every((x,i)=>x>=lower[i]-tol);candidates.push({mu:p.mu,control:p.control,alpha:p.alpha,v,feasible});if(feasible&&(!best||v[0]>best.v[0]+eps||(Math.abs(v[0]-best.v[0])<=eps&&less(key(p),key(best.policy)))))best={policy:p,v}}
for(let j=0;j<names.length;j++)consider({mu:null,control:j,alpha:0,den},controls[j]);
for(let a of grid)for(let b of grid)for(let c of grid){let mu=[a,b,c],v=[0,0,0,0],dual=0;for(let row of cs){let score=row[0]+a*row[1]+b*row[2]+c*row[3],r=score>eps?1:score< -eps?0:.5;dual+=Math.max(0,score);if(r)for(let i=0;i<4;i++)v[i]+=r*row[i]}v=v.map(x=>x/N);dual=dual/N-a*.02+b*.03+c*.03;if(dual<upper){upper=dual;upperMu=mu}triples.push({mu,v,dual});consider({mu,control:0,alpha:1,den},v);for(let j=0;j<names.length;j++){let w=controls[j],range=interval(v,w,lower);if(!range)continue;let alpha=v[0]>w[0]+eps?range[1]:range[0];if(alpha<=eps||alpha>=1-eps)continue;consider({mu,control:j,alpha,den},v.map((x,i)=>alpha*x+(1-alpha)*w[i]))}if(Date.now()-start>30000)throw Error("fit budget")}
let gap=best?upper-best.v[0]:null,status=!best?(maxT<.02-tol?"INFEASIBLE_MAX_T":"INCONCLUSIVE_OPTIMIZATION"):gap< -tol?"INSTRUMENTAL_DUAL":gap<=.002?"CERTIFIED":"INCONCLUSIVE_OPTIMIZATION";return {status,best,upper,upperMu,gap,maxT,den,lower,controls,triples,candidates,rows:rows.length,N,elapsed_ms:Date.now()-start}}
return {control,gridR,select,interval,fit,names};
}
if(typeof module!=="undefined")module.exports=policyModule();
