import * as T from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {TransformControls} from 'three/addons/controls/TransformControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {currentTarget,vec} from './character-fit.js?v=cw-2';

const euler=a=>new T.Euler(...a.map(T.MathUtils.degToRad),'XYZ');
const cutKeys=['neck','donor','left','right'];
const sides=['left','right'];
const palmRoot=h=>new T.Vector3(0,-h.gap,0).applyEuler(euler(h.cut.rotation)).add(new T.Vector3(...h.cut.center));
const v3=a=>new T.Vector3(...a);
const rot3=a=>new T.Matrix3().setFromMatrix4(new T.Matrix4().makeRotationFromEuler(euler(a)));
const names={neck:'Body cut',donor:'Head cut',left:'Left wrist',right:'Right wrist'};

// Use the very same saved cut planes for editing and side-by-side inspection.
export function characterFrame(project,key,direction){
 const target=currentTarget(project,key);
 const focus=new T.Vector3(0,.5,0);
 let span=1.27;
 if(target?.center){
  focus.fromArray(target.center);
  span=key==='head'?target.size*1.6:Math.max(target.radius*2.6,.15);
 }else if(target?.cut){
  focus.copy(palmRoot(target)).add(v3(target.offset));
  focus.add(new T.Vector3(0,-target.size*.46,0).applyEuler(euler(target.rotation)).applyEuler(euler(target.cut.rotation)));
  span=target.size*1.58;
 }
 const sign=key.startsWith('right')?-1:1;
 const angle={front:[0,.018,1],back:[0,.018,-1],side:[sign,.04,0],quarter:[.65*sign,.08,1],
  digits:[sign,.04,.48]}[direction||(target?.cut?'digits':'front')];
 return {focus,span,axis:v3(angle).normalize()};
}

// Marks are serialized in body space. Keep them on the same patch of skin
// when moving a donor, including a return to the automatic placement.
export function followHead(project,previous){
 const head=project.head;
 if(!previous||!head||previous.id!==head.id)return;
 const ratio=head.size/previous.size;
 const matrix=rot3(head.rotation).multiply(rot3(previous.rotation).transpose());
 const map=point=>vec(v3(point).sub(v3(previous.center)).multiplyScalar(ratio)
  .applyMatrix3(matrix).add(v3(head.center)).toArray());
 if(project.skin.head_sample)project.skin.head_sample=map(project.skin.head_sample);
 for(const mark of project.protected)if(mark.part==='head'){
  mark.center=map(mark.center);mark.radius=T.MathUtils.clamp(mark.radius*ratio,.001,.25);
 }
}

export function slidePlane(cut,point){
 const normal=new T.Vector3(0,1,0).applyEuler(euler(cut.rotation));
 const center=v3(cut.center);
 cut.center=vec(center.addScaledVector(normal,v3(point).sub(center).dot(normal)).toArray());
}

export function neckGap(head){
 const normal=new T.Vector3(0,1,0).applyEuler(euler(head.neck.rotation));
 return v3(head.donor.center).sub(v3(head.neck.center)).dot(normal);
}

// Raycaster sees the untrimmed triangles. Mirror the fragment shader so
// a brush cannot land on a hidden piece of the original face or hand.
export function visibleSurface(point,part,project){
 const p=v3(point);
 if(project.protected.some(m=>m.part===part&&v3(m.center).distanceTo(p)<=m.radius+.00013))return true;
 const cuts=part==='head'?['donor']:['neck','left','right'];
 for(const key of cuts){
  const cut=currentTarget(project,key);
  if(!cut)continue;
  const local=p.clone().sub(v3(cut.center)).applyMatrix3(rot3(cut.rotation).transpose());
  const h=local.y*(key==='neck'?1:-1);
  if(h>.00013&&h<cut.depth-.00013&&Math.hypot(local.x,local.z/cut.aspect)<cut.radius+.32*h-.00013)return false;
 }
 return true;
}

function release(root){
 if(!root)return;
 const assets=new Set();
 root.traverse(o=>{
  if(o.geometry)assets.add(o.geometry);
  for(const m of [].concat(o.material||[])){
   assets.add(m);
   for(const v of Object.values(m))if(v?.isTexture)assets.add(v);
  }
 });
 for(const a of assets){a.dispose();if(a.isTexture)a.source?.data?.close?.();}
 root.removeFromParent();
}

function cutUniforms(){
 return {
  cwCuts:{value:Array.from({length:3},()=>new T.Vector4())},
  cwOrientation:{value:Array.from({length:3},()=>new T.Matrix3())},
  cwDims:{value:Array.from({length:3},()=>new T.Vector3())},
  cwMask:{value:Array.from({length:96},()=>new T.Vector4())},
  cwCount:{value:0},cwView:{value:0},cwClay:{value:false},cwColor:{value:new T.Color()},
  cwBase:{value:new T.Vector3()},cwGoal:{value:new T.Vector3()},cwMatch:{value:new T.Vector2()},
  cwWarm:{value:0},cwLimitBody:{value:false},cwEven:{value:0},
 };
}

function prepare(root,uniforms){
 root.traverse(o=>{
  if(!o.isMesh)return;
  o.frustumCulled=false;
  for(const m of [].concat(o.material)){
   m.customProgramCacheKey=()=> 'character-cut-1';
   m.onBeforeCompile=shader=>{
    Object.assign(shader.uniforms,uniforms);
    shader.vertexShader='varying vec3 cwPoint;\n'+shader.vertexShader.replace('#include <project_vertex>',
      '#include <project_vertex>\n cwPoint=(modelMatrix*vec4(transformed,1.)).xyz;');
    shader.fragmentShader=`
     varying vec3 cwPoint;
     uniform vec4 cwCuts[3], cwMask[96];
     uniform mat3 cwOrientation[3];
     uniform vec3 cwDims[3],cwColor,cwBase,cwGoal;
     uniform vec2 cwMatch;
     uniform float cwEven,cwWarm;
     uniform int cwView, cwCount;
     uniform bool cwClay,cwLimitBody;
    `+shader.fragmentShader.replace('#include <color_fragment>',`
     #include <color_fragment>
     if(cwMatch.x>0. && cwView>0 && !cwClay){
      vec3 rgb=sRGBTransferOETF(vec4(diffuseColor.rgb,1.)).rgb;
      vec3 delta=rgb-cwBase;
      float light=(delta.x+delta.y+delta.z)/3.;
      vec2 deviation=vec2(length(delta-vec3(light))/(.048+.155*cwMatch.y),light/(.12+.32*cwMatch.y));
      float weight=1.-smoothstep(.5,1.,length(deviation));
      if(cwWarm>0.){
       vec3 neutral=cwBase-vec3(dot(cwBase,vec3(1./3.)));
       vec3 chromatic=delta-vec3(light)+neutral;
       float gain=clamp(dot(chromatic,neutral)/max(.000001,dot(neutral,neutral)),0.,1.18);
       float mismatch=length(chromatic-gain*neutral)/(.105+.185*cwMatch.y);
       weight=mix(weight,max(weight,(1.-smoothstep(1.-1./1.65,1.,mismatch))*min(1.,gain)),cwWarm);
      }
      float strength=cwMatch.x*weight;
      if(cwLimitBody){
       bool inside=false;
       for(int k=0;k<3;k++){
        if(cwCuts[k].w<=0.)continue;
        vec3 q=cwOrientation[k]*(cwPoint-cwCuts[k].xyz);
        float r=length(q.xz);
        if(k==0){
         inside=inside||(abs(q.x)<.061 && q.z>-.053 && q.z<.116 && q.y>-.145 && q.y<.04 &&
           (r<.06 || (q.z>.01 && abs(q.x)<.045)));
        }else{
         inside=inside||(cwCuts[k].w<.051 && r<.024+.20*clamp(q.y,0.,.16) && q.y>-.019 && q.y<.26);
        }
       }
       if(!inside)strength=0.;
      }
      vec3 drift=delta-vec3(dot(delta,vec3(.2126,.7152,.0722)));
      vec3 shift=clamp(cwGoal-cwBase,-.26,.26)-cwEven*clamp(drift,-.16,.16);
      vec3 adjusted=clamp(rgb+strength*shift,0.,1.);
      diffuseColor.rgb=sRGBTransferEOTF(vec4(adjusted,1.)).rgb;
     }
    `).replace('#include <opaque_fragment>',`
     if(cwClay){
      vec3 n=normalize(normal);
      outgoingLight=vec3(.62,.67,.68)*(.28+.7*max(0.,dot(n,normalize(vec3(.4,.55,.75)))));
     }
     if(cwView>0){
      float field=-10.;
      for(int k=0;k<3;k++){
       if(cwCuts[k].w<=0.)continue;
       vec3 local=cwOrientation[k]*(cwPoint-cwCuts[k].xyz);
       float d=local.y*cwDims[k].z;
       float radial=length(vec2(local.x,local.z/cwDims[k].x));
       field=max(field,min(min(d,cwDims[k].y-d),cwCuts[k].w+.32*d-radial));
      }
      bool protect=false;
      for(int i=0;i<96;i++){
       if(i>=cwCount)break;
       float a=distance(cwPoint,cwMask[i].xyz)-cwMask[i].w;
       field=min(field,a);
       protect=protect||a<0.;
      }
      if(protect)outgoingLight=mix(outgoingLight,vec3(.31,.09,.65),.74);
      else if(field>.00013){
       if(cwView==1)discard;
       outgoingLight=mix(outgoingLight,vec3(.87,.037,.023),.8);
      }else if(field>-.0007)outgoingLight=cwColor;
     }
     #include <opaque_fragment>`);
   };
  }
 });
}

function samples(root){
 const data=[],point=new T.Vector3(),cache=new Map(),sample=new T.Color(),pixel=new T.Color();
 root.updateWorldMatrix(true,true);
 let count=0;
 root.traverse(obj=>{if(obj.isMesh)count+=obj.geometry.attributes.position.count;});
 const step=Math.max(1,Math.floor(count/125000));
 root.traverse(obj=>{
  if(!obj.isMesh)return;
  const {position:p,uv,color}=obj.geometry.attributes,mat=[].concat(obj.material)[0];
  const texture=mat.map?.image;
  if(uv&&texture&&!cache.has(texture)){
   const canvas=document.createElement('canvas'),s=Math.min(1,1024/Math.max(texture.width,texture.height));
   canvas.width=Math.max(1,Math.round(texture.width*s));canvas.height=Math.max(1,Math.round(texture.height*s));
   const ctx=canvas.getContext('2d',{willReadFrequently:true});
   ctx.drawImage(texture,0,0,canvas.width,canvas.height);
   cache.set(texture,ctx.getImageData(0,0,canvas.width,canvas.height));
  }
  const atlas=cache.get(texture);
  for(let i=0;i<p.count;i+=step){
   const pos=point.fromBufferAttribute(p,i).applyMatrix4(obj.matrixWorld).toArray();
   sample.copy(mat.color||pixel.set(0xffffff));
   if(color)sample.multiply(pixel.fromBufferAttribute(color,i));
   if(atlas){
    const x=Math.floor(T.MathUtils.euclideanModulo(uv.getX(i),1)*atlas.width);
    const y=Math.floor(T.MathUtils.euclideanModulo(uv.getY(i),1)*atlas.height);
    const j=4*(y*atlas.width+x),a=atlas.data;
    sample.multiply(pixel.setRGB(a[j]/255,a[j+1]/255,a[j+2]/255,T.SRGBColorSpace));
   }
   sample.convertLinearToSRGB();
   data.push([...pos,sample.r,sample.g,sample.b]);
  }
 });
 return data;
}

function throatTone(points,ring,base){
 const rot=rot3(ring.rotation).transpose(),center=v3(ring.center),v=new T.Vector3(),matches=[];
 let count=0;
 for(const p of points){
  if(Math.abs(p[0]-center.x)>.06||Math.abs(p[1]-center.y)>.06)continue;
  v.fromArray(p).sub(center).applyMatrix3(rot);
  if(Math.abs(v.x)>=.015||v.y<=-.018||v.y>=-.003||v.z<=.01||v.z>=.053)continue;
  count++;
  const [r,g,b]=base.map((value,i)=>p[i+3]-value),l=(r+g+b)/3;
  if(Math.hypot(Math.hypot(r-l,g-l,b-l)/.1255,l/.28)<.82)matches.push(p);
 }
 if(count<12||matches.length<.65*count)return base;
 return [3,4,5].map(k=>matches.map(p=>p[k]).sort((a,b)=>a-b)[Math.floor(matches.length/2)]);
}

function estimateTone(points,head,manual){
 const visible=new Map(),candidates=[];
 let nearest=Infinity;
 if(manual){
  for(const [x,y,z] of points)nearest=Math.min(nearest,(x-manual.x)**2+(y-manual.y)**2+(z-manual.z)**2);
 }
 for(const p of points){
  const [x,y,z]=p;
  if(manual){
   if((x-manual.x)**2+(y-manual.y)**2+(z-manual.z)**2<=nearest+(head?.019:.003)**2)candidates.push(p);
   continue;
  }
  const match=head?Math.abs(x)<.213&&Math.abs(x)>.086&&y>-.123&&y<-.012&&z>0:
   Math.abs(x)<.038&&Math.abs(x)>.012&&y>.904&&y<.928&&z>-.025;
  if(!match)continue;
  const scale=head?195:710,key=Math.floor(x*scale)*4096+Math.floor(y*scale);
  if(!visible.has(key)||visible.get(key)[2]<z)visible.set(key,p);
 }
 for(const p of visible.values()){
  const [,,,r,g,b]=p;
  if(r>g+.026&&r>b+.044&&g>b-.02&&r>.16&&g>.07&&r-g<.55&&g-b<.42&&r<.999)candidates.push(p);
 }
 if(!candidates.length)return null;
 return [3,4,5].map(k=>candidates.map(p=>p[k]).sort((a,b)=>a-b)[Math.floor(candidates.length/2)]);
}

export function createCharacterViewer(host,{getState,change,select,pick,notice}){
 const renderer=new T.WebGLRenderer({antialias:true,alpha:true,powerPreference:'high-performance'});
 const canvas=renderer.domElement;
 canvas.setAttribute('aria-label','Orbit, zoom or drag the selected character handle');
 canvas.tabIndex=0;
 host.append(canvas);
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(33,1,.0004,20);
 const orbit=new OrbitControls(camera,canvas);
 orbit.minDistance=.015;orbit.maxDistance=8;orbit.enableDamping=false;
 const transform=new TransformControls(camera,canvas),helper=transform.getHelper();
 const handle=new T.Object3D();
 scene.add(helper,handle,new T.HemisphereLight(0xfff8ea,0xc0daff,1.58));
 transform.setSize(.62);
 for(const [color,power,x,y,z] of [[0xfff5e9,1.85,3,5,4],[0xd1e8ff,1.65,-4,2,-2]]){
  const light=new T.DirectionalLight(color,power);
  light.position.set(x,y,z);scene.add(light);
 }
 const grid=new T.GridHelper(1.7,34,0x52766d,0x364845);
 grid.material.opacity=.35;grid.material.transparent=true;grid.position.y=-.002;
 scene.add(grid);
 const models={},uniforms={body:cutUniforms(),head:cutUniforms()},rings={},tones={};
 let previewColor,handMap;
 const handVersions={},handTimers={},requests={},controller=new AbortController();
 let disposed=false,renderId=0,mode='assembly',style='textured',showRings=true,tool='move',active='body',dragging=false,paint='';
 let clickStart;
 const ringColors={neck:0x9fe0ff,donor:0xf9bd72,left:0x9fe0ff,right:0x9fe0ff};
 for(const key of cutKeys){
  const ring=new T.Group();
  const mat=new T.MeshBasicMaterial({color:ringColors[key],depthWrite:false,transparent:true,opacity:.84});
  const wire=new T.Mesh(new T.TorusGeometry(1,.008,7,96),mat);
  wire.rotation.x=-Math.PI/2;wire.renderOrder=5;
  ring.add(wire);
  const marker=new T.Mesh(new T.SphereGeometry(.045,16,10),mat);
  marker.position.set(1,0,0);marker.renderOrder=6;ring.add(marker);
  ring.name=names[key];ring.visible=false;
  rings[key]=ring;scene.add(ring);
 }
 function draw(){
  if(disposed||renderId)return;
  renderId=requestAnimationFrame(()=>{
   renderId=0;
   if(!disposed)renderer.render(scene,camera);
  });
 }
 orbit.addEventListener('change',draw);
 transform.addEventListener('change',draw);
 transform.addEventListener('dragging-changed',ev=>{
  orbit.enabled=!ev.value&&!paint;
  dragging=ev.value;
  if(ev.value)change('before');
  else change('after');
 });
 transform.addEventListener('objectChange',()=>{
  const project=getState(),target=currentTarget(project,active);
  if(!target||disposed)return;
  const previous=active==='head'?structuredClone(target):null;
  let q=handle.quaternion.clone();
  if(active.endsWith('Palm')){
   target.offset=vec(handle.position.clone().sub(palmRoot(target)).toArray());
   q.premultiply(new T.Quaternion().setFromEuler(euler(target.cut.rotation)).invert());
  }else{
   const next=vec(handle.position.toArray());
   if(active==='head'){
    const shift=v3(next).sub(v3(target.center));
    project.head.donor.center=vec(v3(project.head.donor.center).add(shift).toArray());
   }
   target.center=next;
  }
  target.rotation=vec(new T.Euler().setFromQuaternion(q,'XYZ').toArray().slice(0,3).map(T.MathUtils.radToDeg));
  if(previous)followHead(project,previous);
  sync();change('drag');
 });
 const resize=new ResizeObserver(()=>{
  const w=Math.max(host.clientWidth,1),h=Math.max(host.clientHeight,1);
  renderer.setPixelRatio(Math.min(1.6,window.devicePixelRatio||1));renderer.setSize(w,h,false);
  camera.aspect=w/h;camera.updateProjectionMatrix();draw();
 });
 resize.observe(host);
 function frame(key=active,direction){
  const {focus,span,axis}=characterFrame(getState(),key,direction);
  const ratio=host.clientWidth/Math.max(1,host.clientHeight);
  const distance=span/(2*Math.tan(camera.fov*Math.PI/360)*Math.max(.35,Math.min(1,ratio*(key==='body'?1.5:1))));
  camera.position.copy(focus).addScaledVector(axis,distance);
  orbit.target.copy(focus);orbit.update();draw();
 }
 async function load(part,url){
  const generation=requests[part]=(requests[part]||0)+1;
  if(!url){release(models[part]);delete models[part];delete tones[part];draw();return;}
  const response=await fetch(url,{signal:controller.signal});
  if(!response.ok)throw Error('The model is no longer available.');
  const raw=await response.arrayBuffer();
  if(disposed||generation!==requests[part])return;
  const gltf=await new GLTFLoader().parseAsync(raw,'');
  const obj=gltf.scene;
  if(disposed||generation!==requests[part]){release(obj);return;}
  const bounds=new T.Box3().setFromObject(obj,true);
  const height=bounds.max.y-bounds.min.y;
  if(!isFinite(height)||height<=1e-7){release(obj);throw Error('Place the source upright before assembly.');}
  const centered=new T.Group(),root=new T.Group();
  centered.add(obj);centered.position.copy(bounds.getCenter(new T.Vector3())).negate().divideScalar(height);
  centered.scale.setScalar(1/height);
  root.add(centered);root.position.y=part==='body'?.5:0;
  const points=samples(root);
  tones[part]={points,auto:estimateTone(points,part==='head'),key:''};
  prepare(root,uniforms[part]);
  release(models[part]);models[part]=root;scene.add(root);sync();
  return {points,height};
 }
 function removeHand(side){
  if(!models[side])return;
  models[side].material.map=null;
  release(models[side]);delete models[side];
 }
 function handMaterial(mesh,roughness){
  const clay=style==='clay',mat=mesh.material;
  const map=!clay&&handMap?.image?handMap:null;
  if(mat.map!==map||mat.vertexColors===clay){
   mat.map=map;mat.vertexColors=!clay;mat.needsUpdate=true;
  }
  mat.color.set(clay?'#bcc6c6':0xffffff);
  mat.roughness=clay?.82:roughness;
  if(clay||mesh.lastTint?.equals(previewColor))return;
  // Match the base tone and the translucent nail plate in hand_mesh().
  const tint=previewColor.toArray(),plate=[.78,.50,.43];
  const attr=mesh.geometry.attributes.color,base=mesh.baseColors;
  for(let i=0;i<base.length;i+=3){
   const mix=.28*T.MathUtils.clamp((base[i]-1.12)/.2,0,1);
   for(let j=0;j<3;j++)attr.array[i+j]=(1-mix)*Math.min(1,base[i+j]*tint[j])+mix*plate[j];
  }
  attr.needsUpdate=true;mesh.lastTint=previewColor.clone();
 }
 function shapePreview(side,hand){
  const version=JSON.stringify(hand?.shape);
  if(handVersions[side]===version)return;
  handVersions[side]=version;
  clearTimeout(handTimers[side]);
  if(!hand){removeHand(side);return;}
  handTimers[side]=setTimeout(async()=>{
   try{
    const reply=await fetch('/api/v1/character/hand?charts=true&shape='+encodeURIComponent(version),{signal:controller.signal});
    if(!reply.ok)throw Error('Check the hand proportions.');
    const data=await reply.arrayBuffer();
    if(disposed||handVersions[side]!==version)return;
    const count=new DataView(data).getUint32(0,true);
    const attr=new T.InterleavedBuffer(new Float32Array(data,4,count*6),6);
    const geometry=new T.BufferGeometry();
    geometry.setAttribute('position',new T.InterleavedBufferAttribute(attr,3,0));
    geometry.setAttribute('color',new T.InterleavedBufferAttribute(attr,3,3));
    const charts=reply.headers.get('X-Character-UV')==='1';
    const start=4+count*24,n=(data.byteLength-start)/(charts?12:4);
    geometry.setIndex(new T.BufferAttribute(new Uint32Array(data,start,n),1));
    geometry.computeVertexNormals();
    const surface=geometry.toNonIndexed();geometry.dispose();
    if(charts){
     surface.setAttribute('uv',new T.BufferAttribute(new Float32Array(data,start+n*4),2));
     if(!handMap){
      handMap=new T.TextureLoader().load('/api/v1/character/hand/detail.png',sync,undefined,()=>{
       if(!disposed)notice('Hand detail could not load. The preview shows base colors only.');
      });
      handMap.colorSpace=T.SRGBColorSpace;handMap.flipY=false;
     }
    }
    const mesh=new T.Mesh(surface,new T.MeshStandardMaterial({vertexColors:true}));
    mesh.baseColors=surface.attributes.color.array.slice();
    removeHand(side);models[side]=mesh;scene.add(mesh);sync();
   }catch(error){if(!disposed)notice(error.message);}
  },125);
 }
 function matchSkin(project){
  const colors={},skin=project.skin;
  for(const [name,source] of Object.entries(tones)){
   const mark=skin[name+'_sample'],head=name==='head';
   if(head&&!project.head)continue;
   if(!mark){
    colors[name]=source.auto;
    if(!head&&project.head&&source.auto){
     const ring=project.head.neck,key=[...ring.center,...ring.rotation].join(',');
     if(source.throatKey!==key){source.throat=throatTone(source.points,ring,source.auto);source.throatKey=key;}
     colors[name]=source.throat;
    }
    continue;
   }
   const local=v3(mark);
   if(head)local.sub(v3(project.head.center)).applyMatrix3(rot3(project.head.rotation).transpose()).divideScalar(project.head.size);
   const key=vec(local.toArray()).join(',');
   if(source.key!==key){source.pick=estimateTone(source.points,head,local);source.key=key;}
   colors[name]=source.pick;
  }
  const fallback=new T.Color(skin.color).convertLinearToSRGB().toArray();
  const source=skin.reference==='auto'?(colors.head||colors.body):colors[skin.reference];
  const tint=[...(source||fallback)];
  if(source&&skin.warmth_reduction){
   const [r,g,b]=source,clip=x=>T.MathUtils.clamp(x,0,1);
   const level=clip((r-b-.27)/.26)*clip((g-b-.08)/.12)*clip((r-g)/.15);
   const amount=Math.min(.26,Math.max(0,.86*(g-b)))*skin.warmth_reduction*level;
   tint[0]=clip(r-.37*amount);tint[1]=clip(g+.007*amount);tint[2]=clip(b+amount);
  }
  previewColor=new T.Color(...tint).convertSRGBToLinear();
  for(const [name,u] of Object.entries(uniforms)){
   u.cwMatch.value.set(colors[name]&&skin.reference!=='off'?skin.strength:0,skin.tolerance);
   u.cwEven.value=name==='body'?skin.body_uniformity||0:0;
   u.cwWarm.value=source&&skin.warmth_reduction&&source===colors[name]?1:u.cwEven.value;
   u.cwLimitBody.value=name==='body'&&skin.local_only!==false;
   u.cwGoal.value.fromArray(tint);
   u.cwBase.value.fromArray(colors[name]||tint);
  }
 }
 function sync(){
  if(disposed)return;
  const project=getState(),head=project.head;
  const sampling=paint==='head'||paint==='body';
  const isolated=sampling?paint:paint==='plane'?(active==='donor'?'head':'body'):'';
  matchSkin(project);
  if(models.body)models.body.visible=isolated!=='head';
  if(models.head){
   models.head.visible=!!head&&mode!=='original'&&isolated!=='body';
   if(head){models.head.position.fromArray(head.center);models.head.rotation.copy(euler(head.rotation));models.head.scale.setScalar(head.size);}
  }
  for(const side of sides){
   const h=project[side];shapePreview(side,h);
   const mesh=models[side];
   if(!h||!mesh)continue;
   mesh.visible=mode!=='original'&&mode!=='remove';
   mesh.position.copy(palmRoot(h)).add(v3(h.offset));
   mesh.quaternion.setFromEuler(euler(h.cut.rotation)).multiply(new T.Quaternion().setFromEuler(euler(h.rotation)));
   const sign=side==='left'?1:-1;
   mesh.quaternion.multiply(new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(
    new T.Vector3(0,0,1),new T.Vector3(0,-1,0),new T.Vector3(1,0,0))));
   mesh.scale.set(h.size,h.size,h.size*sign);
   handMaterial(mesh,project.skin.roughness);
  }
  for(const [part,u] of Object.entries(uniforms)){
   u.cwView.value=mode==='original'||sampling?0:mode==='remove'?2:1;
   u.cwClay.value=style==='clay'&&!sampling;
   u.cwColor.value.set(part==='head'?ringColors.donor:ringColors.neck);
   const slots=part==='body'?['neck','left','right']:['donor'];
   slots.forEach((key,i)=>{
    const data=currentTarget(project,key),ring=rings[key];
    ring.visible=!!data&&showRings&&mode!=='original'&&!paint;
    u.cwCuts.value[i].w=0;
    if(!data)return;
    ring.position.fromArray(data.center);ring.rotation.copy(euler(data.rotation));
    ring.scale.set(data.radius,data.radius,data.radius*data.aspect);
    ring.children[0].material.color.set(active===key?0xc4f17d:ringColors[key]);
    ring.children[0].material.opacity=active===key?.96:.7;
    u.cwCuts.value[i].set(...data.center,data.radius);
    u.cwOrientation.value[i].copy(rot3(data.rotation)).transpose();
    u.cwDims.value[i].set(data.aspect,data.depth,key==='neck'?1:-1);
   });
   const marks=project.protected.filter(p=>p.part===part);
   u.cwCount.value=marks.length;
   marks.forEach((p,i)=>u.cwMask.value[i].set(...p.center,p.radius));
  }
  for(const m of Object.values(models))m.traverse(o=>{
   if(o.isMesh)for(const mat of [].concat(o.material))mat.wireframe=style==='wire'&&!sampling;
  });
  const target=currentTarget(project,active);
  if(!dragging){
   if(!target||paint||mode==='original'||!showRings||tool==='orbit')transform.detach();
   else{
    if(target.cut){
     handle.position.copy(palmRoot(target)).add(v3(target.offset));
     handle.quaternion.setFromEuler(euler(target.cut.rotation)).multiply(new T.Quaternion().setFromEuler(euler(target.rotation)));
    }else{
     handle.position.fromArray(target.center);handle.rotation.copy(euler(target.rotation));
    }
    transform.setMode(tool==='rotate'?'rotate':'translate');
    transform.attach(handle);
   }
  }
  draw();
 }
 function hit(event,objects,accept=()=>true){
  const rect=canvas.getBoundingClientRect();
  const ray=new T.Raycaster();
  ray.setFromCamera(new T.Vector2((event.clientX-rect.left)/rect.width*2-1,1-(event.clientY-rect.top)/rect.height*2),camera);
  return ray.intersectObjects(objects,true).find(accept);
 }
 function mark(event){
  const chosen=paint==='plane'?(active==='donor'?'head':'body'):paint==='head'?'head':paint==='body'?'body':null;
  const items=Object.entries(models).filter(([name,obj])=>obj.visible&&['body','head'].includes(name)&&(!chosen||name===chosen));
  if(!items.length)return;
  let part;
  const point=hit(event,items.map(([,o])=>o),result=>{
   let obj=result.object;
   while(obj&&obj.parent!==scene)obj=obj.parent;
   part=items.find(([,root])=>root===obj)?.[0];
   return part&&(chosen||visibleSurface(result.point.toArray(),part,getState()));
  });
  if(point)pick(part,vec(point.point.toArray()),paint);
 }
 canvas.addEventListener('pointerdown',event=>{
  if(event.button!==0||transform.axis)return;
  clickStart=paint?null:[event.clientX,event.clientY];
  if(paint)mark(event);
 });
 canvas.addEventListener('pointerup',event=>{
  if(!clickStart)return;
  const [x,y]=clickStart;clickStart=null;
  if(paint||dragging||Math.hypot(x-event.clientX,y-event.clientY)>4)return;
  const r=hit(event,Object.values(rings).filter(r=>r.visible));
  if(r)select(cutKeys.find(key=>rings[key]===r.object.parent));
 });
 return {load,frame,sync,skinColor:()=>previewColor?'#'+previewColor.getHexString():null,
  configure(settings){
   ({active=active,mode=mode,style=style,tool=tool,showRings=showRings,paint=paint}=settings);
   orbit.enabled=!paint;canvas.style.cursor=paint?'crosshair':'grab';sync();
  },
  dispose(){
   disposed=true;controller.abort();resize.disconnect();cancelAnimationFrame(renderId);
   Object.values(handTimers).forEach(clearTimeout);
   orbit.dispose();transform.detach();transform.dispose();helper.removeFromParent();
   for(const side of sides)removeHand(side);
   handMap?.dispose();release(scene);renderer.dispose();renderer.forceContextLoss();canvas.remove();
  }
 };
}
