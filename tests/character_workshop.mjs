import assert from 'node:assert/strict';
import {followHead,neckGap,slidePlane,visibleSurface} from '../web/character-viewer.js';
import {adjustNeckLength,fitHead,fitWrist,mirrorHand,initialProject,optimization,shape,ring,currentTarget} from '../web/character-fit.js';

function body({horizontal=false,spread=.25,neck=.836}={}){
 const points=[];
 const band=(y,r,x=0,z=.004)=>{
  for(let i=0;i<48;i++){
   const angle=i*Math.PI/24;
   points.push([x+r*Math.cos(angle),y,z+r*.91*Math.sin(angle)]);
  }
 };
 for(let i=0;i<=200;i++){
  const y=i/200;
  if(y<neck-.045)band(y,.071);
  else if(y<neck+.012)band(y,.028+Math.abs(y-neck)*.5);
  else band(y,.057);
 }
 for(const s of [-1,1]){
  for(let i=0;i<=148;i++){
   const t=i*.0025,r=.015+Math.min(.01,.22*Math.abs(t-.106));
   if(horizontal){
    for(let j=0;j<36;j++)points.push([s*(.47-t),.782+r*Math.sin(j/18*Math.PI),.016+r*Math.cos(j/18*Math.PI)]);
   }else band(.418+t,r,s*(.184+(.106-t)*spread),.008);
  }
 }
 return points;
}

const points=body(),tPose=body({horizontal:true}),wide=body({spread:.57});
const closeTo=(a,b,tol)=>assert(Math.abs(a-b)<tol,`${a} compared with ${b}`);
const left=fitWrist(points,'left'),right=fitWrist(points,'right');
closeTo(left.cut.center[0],.184,.011);
closeTo(left.cut.center[1],.524,.022);
closeTo(right.cut.center[0],-left.cut.center[0],.003);
assert(left.cut.rotation[2]>8&&left.cut.rotation[2]<21);
assert(fitWrist(wide,'left').cut.rotation[2]>left.cut.rotation[2]+9);
const t=fitWrist(tPose,'right');
closeTo(t.cut.center[0],-.364,.021);
closeTo(t.cut.center[1],.782,.01);
closeTo(t.cut.rotation[2],-90,2);
assert.deepEqual(mirrorHand(mirrorHand(left)),left);
assert.notEqual(mirrorHand(left).shape.lengths,left.shape.lengths);
const donor=body().filter(p=>p[1]>.8).map(([x,y,z])=>[x/.2,(y-.9)/.2,z/.2]);
const head=fitHead(points,donor,'a'.repeat(32),'b'.repeat(64));
assert(head.neck.center[1]<head.donor.center[1]);
assert(head.neck.center[1]>.81&&head.neck.center[1]<.863);
assert(head.size>.11&&head.size<.225);
assert(fitHead(body({neck:.812}),donor,'a','b').neck.center[1]<head.neck.center[1]);
// Vary the source jaw independently of the neck length in the portrait.
function portrait(lo,hi,n,jaw,scale){
 return Array.from({length:n+1},(_,i)=>{
  const y=lo+i*(hi-lo)/n,r=(y>=jaw?.055:.029)/scale;
  return Array.from({length:64},(_,k)=>[r*Math.cos(k*Math.PI/32),y,r*Math.sin(k*Math.PI/32)]);
 }).flat();
}
const longNeck=portrait(-.5,.5,200,-.23,.20);
for(const jaw of [.848,.855,.863]){
 const source=portrait(.70,1,160,jaw,1);
 const fit=fitHead(source,longNeck,'a','b');
 closeTo(fit.center[1]+fit.size*.5,1,.00001);
 closeTo(fit.center[1]-.23*fit.size,jaw,.007);
 assert(fit.neck.center[1]<fit.donor.center[1]&&fit.donor.center[1]<jaw);
 const prior=structuredClone(fit);
 adjustNeckLength(fit,-.005/1.7);
 closeTo((prior.center[1]-fit.center[1])*1700,5,.002);
 closeTo(neckGap(fit),neckGap(prior),1e-8);
 adjustNeckLength(fit,.005/1.7);
 assert.deepEqual(fit,prior);
}
assert(Number.isFinite(fitHead(points,[],'a','b').size));
const project=initialProject({sha256:'c'.repeat(64)},1.81);
Object.assign(project,{head,left,right});
assert.equal(currentTarget(project,'leftPalm'),left);
assert.equal(currentTarget(project,'right'),right.cut);
assert.equal(currentTarget(project,'donor'),head.donor);
assert.equal(currentTarget(project,'body'),null);
assert.equal(optimization().triangles,150000);
assert.deepEqual(shape().lengths,[1,1,1,1,1]);
assert(ring([0,.71,0],.1).isolate);
assert.equal(initialProject({sha256:''},100).height_m,20);
assert.equal(initialProject({sha256:''},0).height_m,.1);
assert(JSON.stringify(project).length<65536);
const original=structuredClone(project.head);
original.center=[0,1,0];original.size=.2;original.rotation=[0,0,0];
project.head.center=[.2,.9,0];project.head.size=.1;project.head.rotation=[0,0,90];
project.skin.head_sample=[.1,1,0];
project.protected=[{part:'head',center:[0,1,.05],radius:.02},{part:'body',center:[.21,.8,0],radius:.022}];
followHead(project,original);
assert.deepEqual(project.skin.head_sample,[.2,.95,0]);
assert.deepEqual(project.protected[0],{part:'head',center:[.2,.9,.025],radius:.01});
assert.deepEqual(project.protected[1],{part:'body',center:[.21,.8,0],radius:.022});
const sliced=ring([.14,.42,.03],.05,[0,0,90]);
slidePlane(sliced,[.11,.48,-.055]);
assert.deepEqual(sliced.center,[.11,.42,.03]);
assert(Math.abs(neckGap({neck:ring([0,.81,.05],.1),donor:ring([0,.824,.02],.1)})-.014)<.000001);
const trim={head:{neck:ring([0,.81,0],.075),donor:ring([0,.84,0],.075)},protected:[]};
assert(!visibleSurface([0,.9,0],'body',trim));
assert(visibleSurface([0,.9,0],'head',trim));
assert(!visibleSurface([0,.74,0],'head',trim));
assert(visibleSurface([.125,.9,0],'body',trim));
trim.protected=[{part:'body',center:[0,.9,0],radius:.011}];
assert(visibleSurface([0,.9,0],'body',trim));
console.log('Character Workshop fitting, pose detection, mirroring and project defaults passed.');
