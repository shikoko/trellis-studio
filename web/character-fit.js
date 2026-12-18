// Editor and worker use the same normalized frame. The floor is Y=0, head top Y=1.
export const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
export const round=n=>+n.toFixed(6);
export const vec=a=>a.map(round);
export const ring=(center,radius,rotation=[0,0,0],depth=.25)=>({center:vec(center),radius,rotation:vec(rotation),depth,aspect:1,isolate:true});
export const shape=()=>({width:1,thickness:1,fingers:1,girth:1,wrist:1,thumb:1,curl:.25,spread:.4,lengths:[1,1,1,1,1]});
export const initialProject=(info,height)=>({
 version:1,body_sha256:info.sha256,height_m:round(clamp(height,.1,20)),head:null,left:null,right:null,
 protected:[],skin:{reference:'auto',color:'#c78f71',strength:.8,warmth_reduction:0,body_uniformity:0,blend:.85,match_roughness:true,
 roughness:.57,tolerance:.4,body_sample:null,head_sample:null,local_only:true,clean_spots:false},smooth:.65,clean_fragments:true,snap_cuts:true,optimize:null,
});
export const optimization=()=>({method:'adaptive',triangles:150000,face:.8,hands:.9,joints:.45,
 reproject:.65,preserve_hands:true,preserve_strands:false,preserve_accessories:true,bake:false,regional_atlases:true,resolution:2048});

function quantile(values,fraction){
 values.sort((a,b)=>a-b);
 return values[Math.round(fraction*(values.length-1))];
}
function middle(points){
 return [0,1,2].map(k=>{
  const axis=points.map(p=>p[k]);
  return (quantile(axis,.03)+quantile(axis,.97))/2;
 });
}

function section(points,axes=[0,2]){
 if(points.length<10)return null;
 const widths=axes.map(k=>{
  const v=points.map(p=>p[k]).sort((a,b)=>a-b);
  return v[Math.round(v.length*.96)]-v[Math.floor(v.length*.04)];
 });
 return {center:middle(points),widths,diameter:Math.max(...widths)};
}

// Search oblique sections between collar and jaw. The first surface in each
// angular sector limits the influence of outer clothing and stray locks.
// Incomplete coverage falls back to the horizontal section on sparse bodies.
function neckSection(upper,start,radius,x0,z0){
 const span=clamp(radius*.76,.055,.11),n=32;
 const points=upper.filter(p=>Math.abs(p[0]-x0)<span&&Math.abs(p[1]-start)<.078&&Math.abs(p[2]-z0)<span);
 let best;
 for(let pitch=0;pitch<=18;pitch+=3){
  const c=Math.cos(pitch*Math.PI/180),s=Math.sin(pitch*Math.PI/180);
  for(let j=-5;j<=10;j++){
   const height=start+j*.002;
   const band=points.filter(p=>Math.abs((p[1]-height)*c+(p[2]-z0)*s)<.0026);
   if(band.length<n*1.25)continue;
   const bins=Array.from({length:n},()=>[]);
   for(const [x,y,z] of band){
    const u=x-x0,v=(z-z0)*c-(y-height)*s;
    const k=(n+Math.round(Math.atan2(v,u)*n/(2*Math.PI)))%n;
    bins[k].push(Math.hypot(u,v));
   }
   const first=bins.map(v=>v.length?quantile(v,.18):0);
   const covered=first.filter(Boolean);
   if(covered.length<n*.84)continue;
   const median=quantile(covered,.5);
   if(median<.014||median>span*.76)continue;
   const outer=quantile(covered,.91);
   const meanRadius=covered.reduce((a,b)=>a+b)/covered.length;
   let rough=0,dx=0,dz=0;
   for(let i=0;i<n;++i){
    const r=first[i]||median,d=first[(i+1)%n]||median;
    rough+=Math.min(median,Math.abs(r-d))/n;
    dx+=2*r*Math.cos(i*2*Math.PI/n)/n;
    dz+=2*r*Math.sin(i*2*Math.PI/n)/n;
   }
   const score=.68*meanRadius+.32*outer+.53*rough+Math.abs(height-start)*.128+.000033*pitch+.52*Math.max(0,height-start-.012)+.016*(1.-covered.length/n);
   if(!best||score<best.score)best={score,pitch,x:x0+dx,y:height-dz*s+clamp(start+.012-height,0,.0014),z:z0+dz*c};
  }
 }
 return best;
}

// In the centre of a forward-facing portrait, the underside of the chin
// makes a sustained step in depth above the throat. Require samples on both
// sides of the step so a cropped base cannot stand in for the chin.
function chinHeight(points,cx,cz,scale,top,neck,width){
 const front=[];
 for(const [x,y,z] of points){
  if(z<=cz||Math.abs(x-cx)*scale>width*.18)continue;
  const h=top+y*scale;
  if(h>neck-.04&&h<neck+.068&&h<.94)front.push([h,z*scale]);
 }
 const depth=(a,b)=>{
  const values=[];
  for(const [y,z] of front)if(y>=a&&y<b)values.push(z);
  return values.length>=6?quantile(values,.9):null;
 };
 let best;
 for(let i=-12;i<=24;i++){
  const y=neck+i*.002;
  const below=depth(y-.009,y),above=depth(y,y+.007),face=depth(y+.007,y+.016);
  if(below===null||above===null||face===null)continue;
  const step=Math.min(above,face)-below;
  if(step<width*.15||step>width*.5)continue;
  const score=step-.25*Math.abs(y-neck);
  if(!best||score>best.score){
   const edge=front.filter(([h,z])=>h>=y&&h<y+.009&&z>below+.6*step).map(p=>p[0]);
   if(edge.length>=4)best={score,y:quantile(edge,.04)};
  }
 }
 return best?.y;
}

// A lower cut can run into a collar or the shoulders. Stop at the first
// compatible cross-section, keeping the sloped front below the jaw.
function matchThroat(body,donor,neck,base,pivot,size,limit,width){
 const strip=(points,ring,center,scale)=>{
  const slope=Math.tan(ring.rotation[0]*Math.PI/180);
  const band=[];
  for(const [x,y,z] of points){
   const u=x*scale+center[0]-ring.center[0],v=z*scale+center[2]-ring.center[2];
   if(Math.hypot(u,v)>width*.64)continue;
   const h=y*scale+center[1]-ring.center[1]+v*slope;
   if(h>=-.003&&h<=limit+.003)band.push([u,h,v]);
  }
  return delta=>section(band.filter(p=>Math.abs(p[1]-delta)<.0025));
 };
 const lower=strip(body,neck,[0,0,0],1),upper=strip(donor,base,pivot,size);
 for(let delta=0;delta<=limit;delta+=.002){
  const a=lower(delta),b=upper(delta);
  if(!a||!b)return;
  if(a.widths[0]>b.widths[0]*1.18&&delta+.002<=limit)continue;
  if(delta){
   neck.center[1]=round(neck.center[1]+delta);
   base.center[1]=round(base.center[1]+delta);
   pivot[2]+=clamp(a.center[2]-b.center[2],-width*.1,width*.1);
  }
  return;
 }
}

export function fitHead(samples,headSamples,id,sha256){
 // Measure the crown and seek a narrow section between shoulders and jaw.
 // A broad collar should not pull the neck towards the back of a hood.
 const upper=samples.filter(p=>Math.abs(p[0])<.135&&p[1]>.71);
 const face=section(upper.filter(p=>p[1]>.91&&p[1]<.957));
 const donorFace=section(headSamples.filter(p=>p[1]>-.03&&p[1]<.21));
 const radius=face?.widths[0]||.108;
 const expected=clamp(1-radius*1.3,.786,.866);
 const cx=face?.center[0]||0,cz=face?.center[2]||0;
 let best;
 for(let j=-15;j<=16;j++){
  const y=expected+j*.003;
  const band=upper.filter(p=>Math.abs(p[1]-y)<.0035&&Math.abs(p[0]-cx)<radius*.73);
  if(band.length<14)continue;
  const distances=band.map(p=>Math.hypot(p[0]-cx,p[2]-cz));
  const width=quantile(distances,.54);
  const penalty=Math.abs(y-expected)*.52+Math.abs(y-.85)*.24;
  const score=width+penalty;
  if(!best||score<best.score)best={score,y,width,band};
 }
 const broad=best&&best.width>radius*.42;
 const start=best?(broad?clamp(expected+.055*radius,.798,.863):best.y):.85;
 const center=section(upper.filter(p=>Math.abs(p[1]-start)<.004&&Math.hypot(p[0]-cx,p[2]-cz)<radius*.46))?.center;
 const x0=center?cx*.45+.55*center[0]:cx;
 const z0=center?cz*.32+.68*center[2]:cz;
 const {x,y:cutY,z,pitch}=neckSection(upper,start,radius,x0*.45,z0-.001)||{x:x0,y:start,z:z0,pitch:0};
 let y=cutY;
 // Anchor the incoming neck independently of the haircut and camera crop.
 let base;
 for(let i=0;i<7;i++){
  const cut=-.44+i*.013;
  const b=section(headSamples.filter(p=>Math.abs(p[1]-cut)<.016));
  if(!b)continue;
  const score=b.diameter+Math.abs(cut+.408)*1.1;
  if(!base||score<base.score)base={...b,score,cut};
 }
 const axis=base?.center||[0,0,0],baseFraction=base?.cut??-.405;
 const fraction=Math.min(-.37,baseFraction+clamp((y-start)/.17,0,.052));
 const donorPitch=Math.min(pitch,14);
 const gap=clamp(radius*.062,.005,.012);
 let donorY=y+gap;
 const fromHeight=(1-donorY)/(.5-fraction);
 const ratio=donorFace?.widths[0]?radius/donorFace.widths[0]:fromHeight;
 let size=round(clamp(.74*fromHeight+.26*clamp(ratio,.86*fromHeight,1.14*fromHeight),.085,.34));
 let centerY=donorY-fraction*size;
 // A long section of neck on the donor can put a small face on top of
 // two necks. Match crown-to-chin height when both profiles support it.
 const original=chinHeight(upper,cx,z,1,0,y,radius);
 const incoming=chinHeight(headSamples,donorFace?.center[0]||0,axis[2],size,1-size*.5,donorY,radius);
 if(original!=null&&incoming!=null&&incoming-original>.02){
  const target=round(Math.min(size*(1-original)/(1-incoming),size*1.2,ratio*1.15,.34));
  const lower=Math.min(y,original-.12*radius),upperCut=lower+clamp(radius*.05,.004,.009);
  // Keep the cut inside the donor even when the neck was cropped short.
  if(target>size&&upperCut>1-.94*target){
   size=target;
   centerY=1-size*.5;
   y=lower;
   donorY=upperCut;
  }
 }
 const pivot=[x-axis[0]*size,centerY,z-axis[2]*size];
 const neck=ring([x,y,z],round(clamp(radius*1.08,.085,.235)),[pitch,0,0],round(clamp(1.38*(1-y),.2,.5)));
 const donor=ring([x,donorY,z],round(clamp(size*.73,.065,.285)),[donorPitch,0,0],round(clamp(size*1.2,.14,.48)));
 if(y<cutY){
  const limit=Math.min(cutY,original+radius*(.29*Math.tan(donorPitch*Math.PI/180)-.055))-y;
  matchThroat(upper,headSamples,neck,donor,pivot,size,limit,radius);
 }
 return {id,sha256,size,rotation:[0,0,0],center:vec(pivot),neck,donor};
}

// Split the trim between both meshes. Translating the two planes together
// preserves their separation, including when the cut is tilted.
export function adjustNeckLength(head,delta){
 const shift=round(delta*.5);
 head.center[1]=round(head.center[1]+2*shift);
 for(const cut of [head.neck,head.donor])cut.center[1]=round(cut.center[1]+shift);
}

export function fitWrist(samples,side){
 const direction=side==='left'?1:-1;
 const arm=samples.filter(p=>direction*p[0]>.065&&p[1]>.27&&p[1]<.94);
 const extent=arm.length?quantile(arm.map(p=>direction*p[0]),.994):.19;
 const horizontal=extent>.405;
 const strip=u=>{
  if(horizontal)return arm.filter(p=>Math.abs(direction*p[0]-u)<.0065);
  const row=arm.filter(p=>Math.abs(p[1]-u)<.005);
  if(!row.length)return [];
  // Grow inwards until the first gap between arm and trunk.
  const sorted=row.map(p=>direction*p[0]).sort((a,b)=>b-a);
  const edge=sorted[Math.floor(sorted.length*.012)];
  let floor=edge-.068;
  for(let i=1;i<sorted.length;i++){
   if(sorted[i]>edge-.016)continue;
   if(sorted[i-1]-sorted[i]>.008){floor=Math.max(floor,sorted[i-1]-.001);break;}
  }
  return row.filter(p=>direction*p[0]>=floor);
 };
 const distal=arm.filter(p=>direction*p[0]>extent-.038);
 const tip=distal.length>18?clamp(quantile(distal.map(p=>p[1]),.02),.32,.56):.424;
 const expected=horizontal?extent-.104:tip+clamp(.103-(extent-.17)*.12,.071,.104);
 let best;
 for(let j=-11;j<=11;j++){
  const u=expected+j*.0035;
  const cross=section(strip(u),horizontal?[1,2]:[0,2]);
  if(!cross||cross.widths.some(w=>w<.012||w>.11))continue;
  const score=Math.sqrt(cross.widths[0]*cross.widths[1])+.38*Math.abs(u-expected);
  if(!best||score<best.score)best={...cross,score,u};
 }
 // On a broad, folded cuff the narrowest section often belongs to an old glove.
 // Move back inside the sleeve, where a continuous ring is more likely.
 if(best?.diameter>.05){
  const inside=expected+(horizontal?-.012:.012),sectionIn=section(strip(inside),horizontal?[1,2]:[0,2]);
  if(sectionIn&&sectionIn.diameter<.087)best={...sectionIn,u:inside};
 }
 const u=best?.u??expected;
 const center=best?.center||(horizontal?[direction*u,.79,0]:[direction*.17,.52,.014]);
 const lower=strip(u+(horizontal?.026:-.023)),upper=strip(u+(horizontal?-.04:.04));
 let rotation=horizontal?[0,0,90*direction]:[-7,0,12*direction];
 if(lower.length>8&&upper.length>8){
  const [a,b]=[middle(upper),middle(lower)],dx=b[0]-a[0],dy=b[1]-a[1],dz=b[2]-a[2];
  const roll=Math.atan2(direction*dx,Math.hypot(dy,dz))*180/Math.PI;
  if(horizontal)rotation[2]=direction*clamp(Math.atan2(dx*direction,-dy)*180/Math.PI,63,117);
  else if(-dy>.025){
   rotation[0]=clamp(Math.atan2(-dz,-dy)*180/Math.PI,-34,34);
   rotation[2]=direction*clamp(roll,-8,58);
  }
 }
 const measured=horizontal?extent-u:(u-tip)/Math.max(.7,Math.cos(rotation[2]*Math.PI/180));
 let size=clamp(.047+.54*measured,.076,.143);
 // Check the section perpendicular to the actual forearm, so that a flared
 // palm on a slanted arm is not mistaken for the narrow wrist above it.
 if(best&&best.diameter<.051){
  const [a,,b]=rotation.map(angle=>angle*Math.PI/180);
  const n=[-Math.sin(b),Math.cos(b)*Math.cos(a),Math.cos(b)*Math.sin(a)];
  const rows=[];
  for(const p of arm){
   const dx=p[0]-center[0],dy=p[1]-center[1],dz=p[2]-center[2];
   if(dx*dx+dy*dy+dz*dz>.039**2)continue;
   const t=dx*n[0]+dy*n[1]+dz*n[2];
   rows.push([t,dx*Math.cos(b)+(dy*Math.cos(a)+dz*Math.sin(a))*Math.sin(b),dz*Math.cos(a)-dy*Math.sin(a)]);
  }
  let score=Infinity,shift=0;
  for(let i=0;i<6;i++){
   const t=i*.0025;
   const slice=section(rows.filter(p=>Math.abs(p[0]-t)<.003),[1,2]);
   if(!slice||Math.min(...slice.widths)<.014)continue;
   const width=Math.sqrt(slice.widths[0]*slice.widths[1])+.13*t;
   if(width<score){score=width;shift=t;}
  }
  for(let i=0;i<3;i++)center[i]+=shift*n[i];
  size=clamp(size+.6*shift,.076,.143);
 }
 const radius=round(clamp((best?.diameter??.042)*.97,.036,.087));
 return {cut:ring(center,radius,rotation,round(size*1.72)),size:round(size),offset:[0,0,0],rotation:[0,0,0],gap:.0055,shape:shape()};
}

export function mirrorHand(hand){
 const copy=structuredClone(hand);
 copy.cut.center[0]*=-1;
 copy.offset[0]*=-1;
 for(const v of [copy.cut.rotation,copy.rotation]){
  v[1]*=-1;v[2]*=-1;
 }
 return copy;
}

export function currentTarget(project,key){
 const h=project.head;
 if(key==='neck'||key==='donor')return h?.[key];
 if(key==='left'||key==='right')return project[key]?.cut;
 if(key==='leftPalm'||key==='rightPalm')return project[key.slice(0,-4)];
 if(key==='head')return h;
 return null;
}
