import {createLightingRig} from './viewer-lighting.js?v=3.4.0';
import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {icon} from './card-menu.js?v=3.4.0';
import {addInspectionMaterials} from './material-preview.js?v=studio-timing';
import {characterFrame} from './character-viewer.js?v=cw-2';

const nameOf=j=>j?.metadata?.display_name||j?.settings.name||'Choose a model';
export function createComparison({api,getRecords,labelAnimation,getMaterialAdjustment}){
 const variant=(j,level)=>({...j,id:j.id+':LOD'+level.level,materialSourceId:j.id,metadata:{...j.metadata,display_name:nameOf(j)+' · LOD '+level.level},settings:{...j.settings,parent_id:j.id},result:{...j.result,triangles:level.triangles},preview_url:`/api/jobs/${j.id}/variants/${level.file}?v=${j.result?.revision||0}`});
 const records=()=>getRecords().flatMap(j=>[j,...(j.lods?.levels||[]).filter(l=>l.level>0).map(l=>variant(j,l))]);
 const dialog=document.createElement('dialog');dialog.id='compareDialog';dialog.className='studio-dialog compare-dialog';dialog.setAttribute('aria-labelledby','compareTitle');
 dialog.innerHTML=`<header class="studio-dialog-head"><div><span class="eyebrow">SIDE BY SIDE</span><h2 id="compareTitle">Compare models</h2><p>Orbit, pan and zoom either view. Both cameras stay in sync.</p></div><button type="button" class="dialog-x" aria-label="Close comparison" data-close></button></header><div class="compare-options"><label class="check"><input id="compareMatch" type="checkbox" checked><span>Match framing</span></label><label class="check"><input id="compareSkeleton" type="checkbox"><span>Show skeletons</span></label><label class="check"><input id="compareWire" type="checkbox"><span>Wireframe</span></label><button id="compareFrame" class="secondary" type="button">Frame both</button><span id="compareDelta" class="compare-delta"></span></div><div class="compare-panes"></div><footer class="compare-footer"><button id="comparePlay" class="secondary" type="button" aria-pressed="false">Play clips</button><label>Shared timeline<input id="compareTime" type="range" min="0" max="1" step=".001" value="0" aria-label="Comparison timeline"></label><span id="compareTimeValue">0%</span><small>Match framing normalises display height; source files stay unchanged.</small></footer>`;
 document.body.append(dialog);const $=id=>dialog.querySelector('#'+id);let panes=[],syncing=false,playing=false,frame=0,last=0,phase=0,token=0;
 const back=document.createElement('button');back.type='button';back.className='secondary';back.textContent='Back to finishing board';back.hidden=true;
 dialog.querySelector('.compare-options').prepend(back);
 const inspect=document.createElement('select');
 inspect.id='compareCharacter';inspect.hidden=true;inspect.setAttribute('aria-label','Inspect character region');
 $('compareFrame').after(inspect);
 function updateRegions(){
  const master=panes.find(p=>p.root&&p.recipe);
  inspect.hidden=!master||!panes.every(p=>p.root);
  inspect.onchange=null;
  if(inspect.hidden)return;
  const recipe=master.recipe;
  inspect.replaceChildren(new Option('Inspect region…',''));
  if(recipe.head)inspect.append(new Option('Face','head'),new Option('Neck','neck'));
  for(const [side,label] of [['left','Left'],['right','Right']]){
   if(recipe[side])inspect.append(new Option(label+' wrist',side),new Option(label+' hand',side+'Palm'));
  }
  inspect.onchange=()=>{
   const key=inspect.value;
   if(!key)return;
   const wrist=key==='left'||key==='right';
   const {focus,axis,span}=characterFrame(recipe,key,wrist?'digits':undefined);
   // The GLB is in metres. Only the two display groups are rescaled for comparison.
   const center=master.root.localToWorld(focus.multiplyScalar(recipe.height_m));
   const height=master.root.scale.y*recipe.height_m;
   const {camera,controls}=master;
   const aspect=Math.max(.35,Math.min(1,...panes.map(p=>p.camera.aspect)));
   const distance=height*span/(2*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*aspect);
   camera.position.copy(center).addScaledVector(axis,distance);
   controls.target.copy(center);controls.update();cameraSync(master);
   inspect.value='';
  };
 }
 let boardMode=false,boardFramed=false,standardMatch=true;
 function dispose(root){const mats=new Set(),tex=new Set();root?.traverse(x=>{x.geometry?.dispose();for(const m of Array.isArray(x.material)?x.material:[x.material])if(m){mats.add(m);for(const v of Object.values(m))if(v?.isTexture)tex.add(v);}});mats.forEach(m=>m.dispose());tex.forEach(t=>t.dispose());}
 function clear(p){p.recipe=null;inspect.hidden=true;inspect.onchange=null;p.materialToggle?.remove();p.materialToggle=null;p.mixer?.stopAllAction();p.mixer=null;p.action=null;p.clips=[];p.clip.replaceChildren();if(p.helper){p.scene.remove(p.helper);p.helper.geometry.dispose();p.helper.material.dispose();p.helper=null;}if(p.root){p.scene.remove(p.root);dispose(p.root);p.root=null;}p.group=null;p.rig?.fit(null);}
 function cameraSync(from){if(syncing)return;syncing=true;for(const p of panes)if(p!==from){p.camera.position.copy(from.camera.position);p.camera.quaternion.copy(from.camera.quaternion);p.camera.up.copy(from.camera.up);p.camera.near=from.camera.near;p.camera.far=from.camera.far;p.camera.updateProjectionMatrix();p.controls.target.copy(from.controls.target);p.controls.update();}for(const p of panes)p.view.dataset.camera=JSON.stringify([...p.camera.position.toArray(),...p.camera.quaternion.toArray(),...p.controls.target.toArray()].map(x=>Number(x.toFixed(7))));syncing=false;}
 function frameBoth(){const box=new THREE.Box3();for(const p of panes)if(p.root)box.union(new THREE.Box3().setFromObject(p.root,true));if(box.isEmpty())return;const size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3()),d=Math.max(size.x,size.y,size.z,.01)*1.9;
  for(const p of panes){p.camera.position.copy(center).add(new THREE.Vector3(.8,.45,1).multiplyScalar(d));p.camera.near=Math.max(.00001,d/1000);p.camera.far=Math.max(100,d*100);p.camera.updateProjectionMatrix();p.controls.target.copy(center);p.controls.minDistance=d*.03;p.controls.maxDistance=d*20;p.controls.update();}}
 function normalise(reframe=true){for(const p of panes){if(!p.root)continue;p.root.position.set(0,0,0);p.root.scale.setScalar(1);p.root.updateMatrixWorld(true);const box=new THREE.Box3().setFromObject(p.root,true),size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3()),factor=$('compareMatch').checked?1/Math.max(size.y,.00001):1;p.root.scale.setScalar(factor);p.root.position.set(-center.x*factor,-box.min.y*factor,-center.z*factor);p.root.updateMatrixWorld(true);p.rig.fit(p.root);}if(reframe)frameBoth();}
 function updateDelta(){const a=panes[0]?.job?.result?.triangles,b=panes[1]?.job?.result?.triangles;$('compareDelta').textContent=a&&b?`${b>a?'+':''}${((b/a-1)*100).toFixed(1)}% triangles · B vs A`:'';}
 function updatePlayback(){const active=panes.some(p=>p.action);$('comparePlay').disabled=!active;$('compareTime').disabled=!active;if(!active){playing=false;$('comparePlay').setAttribute('aria-pressed','false');$('comparePlay').replaceChildren(icon('play'),document.createTextNode('Play clips'));}}
 function updatePose(){for(const p of panes)if(p.action){p.action.time=phase*Math.max(p.action.getClip().duration-.00001,0);p.mixer.update(0);}}
 async function load(p,id){const version=++p.version;clear(p);$('compareDelta').textContent='';p.job=records().find(j=>j.id===id);p.select.value=id||'';p.note.textContent=id?'Loading model…':'Choose a model to compare';p.metrics.textContent='';if(!p.job){updateDelta();return;}
  if(api&&!boardMode&&p.job.settings.source_kind==='character_master'&&/^[a-f0-9]{32}$/.test(id)){
   api('/api/v1/models/'+id+'/character').then(info=>{
    if(version!==p.version||!dialog.open)return;
    p.recipe=info.recipe;updateRegions();
   }).catch(()=>{}); // A missing recipe must not prevent a normal comparison.
  }
  try{const gltf=await new GLTFLoader().loadAsync(p.job.preview_url||`/api/jobs/${id}/files/model.glb?v=${p.job.result?.revision||0}`);if(version!==p.version||!dialog.open){dispose(gltf.scene);return;}
   p.root=gltf.scene;p.scene.add(p.root);p.clips=gltf.animations;p.mixer=new THREE.AnimationMixer(p.root);p.root.traverse(x=>{if(x.isMesh)x.material&&(Array.isArray(x.material)?x.material:[x.material]).forEach(m=>m.wireframe=$('compareWire').checked);});
   p.materialToggle=addInspectionMaterials(p.view,p.root,getMaterialAdjustment?.(p.job.materialSourceId||id));
   p.helper=new THREE.SkeletonHelper(p.root);p.helper.material.depthTest=false;p.helper.material.vertexColors=false;p.helper.material.color.set(0xc4f58a);p.helper.renderOrder=10;p.helper.visible=$('compareSkeleton').checked;p.scene.add(p.helper);
   const rest=document.createElement('option');rest.value='';rest.textContent='Rest pose';p.clip.append(rest);p.clips.forEach((c,i)=>{const o=document.createElement('option');o.value=String(i);o.textContent=labelAnimation?.(c.name)||c.name.replace(/^TS_/,'').replace(/_/g,' ');p.clip.append(o);});p.clip.disabled=!p.clips.length;
   const r=p.job.result||{},actual=new THREE.Box3().setFromObject(p.root,true).getSize(new THREE.Vector3());const metrics=[`${Number(r.triangles||0).toLocaleString('en-US')} triangles`,`${Number((r.height_m||actual.y)*100).toFixed(1)} cm`];
   const size=r.texture_size||p.job.settings.texture_size;
   if(size)metrics.push(`${size/1024}K textures`);
   if(p.clips.length)metrics.push(`${p.clips.length} clip${p.clips.length===1?'':'s'}`);
   if(p.job.settings.source_kind==='refinish'&&r.neural_inferences===0)metrics.push(`${p.job.generation_options?.mesh_mode||'cached'} · ${r.seconds}s · ${r.peak_vram_gib} GiB · 0 inference`);
   p.metrics.textContent=metrics.join(' · ');
   p.note.textContent='';normalise(!boardMode||!boardFramed);updatePose();updateDelta();updatePlayback();updateRegions();
  }catch(error){if(version===p.version)p.note.textContent='Unable to load this model: '+error.message;}}
 function makePane(letter){const el=document.createElement('section');el.className='compare-pane';const head=document.createElement('div');head.className='compare-pane-head';const badge=document.createElement('b');badge.textContent=letter;const select=document.createElement('select');select.setAttribute('aria-label',letter==='A'?'Reference model':'Compared model');head.append(badge,select);const metrics=document.createElement('p');metrics.className='compare-metrics';const view=document.createElement('div');view.className='compare-canvas';const note=document.createElement('p');note.className='compare-loading';view.append(note);const clip=document.createElement('select');clip.className='compare-clip';clip.setAttribute('aria-label',`Animation ${letter}`);el.append(head,metrics,view,clip);dialog.querySelector('.compare-panes').append(el);
  const renderer=new THREE.WebGLRenderer({alpha:true,antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.1;view.prepend(renderer.domElement);const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(40,1,.001,1000);camera.position.set(2,1.5,2);const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=false;
  const pmrem=new THREE.PMREMGenerator(renderer),room=new RoomEnvironment(),env=pmrem.fromScene(room,.04);scene.environment=env.texture;room.dispose();pmrem.dispose();scene.add(new THREE.HemisphereLight(0xffffff,0x394a3a,1));const grid=new THREE.GridHelper(10,40,0x65785b,0x394334);grid.material.transparent=true;grid.material.opacity=.15;scene.add(grid);
  const p={el,select,metrics,view,note,clip,renderer,scene,camera,controls,env,grid,version:0,root:null,job:null};controls.addEventListener('change',()=>cameraSync(p));
  p.rig=createLightingRig(scene,renderer);
  p.observer=new ResizeObserver(()=>{const w=Math.max(1,view.clientWidth),h=Math.max(1,view.clientHeight);renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();});p.observer.observe(view);
  select.onchange=()=>load(p,select.value);clip.onchange=()=>{p.mixer?.stopAllAction();p.action=null;if(clip.value!==''){p.action=p.mixer.clipAction(p.clips[Number(clip.value)]).play();updatePose();}else{p.root?.traverse(x=>{if(x.isSkinnedMesh)x.skeleton.pose();});p.root?.updateMatrixWorld(true);}updatePlayback();};return p;}
 function loop(now){if(!dialog.open)return;const delta=last?Math.min((now-last)/1000,.1):0;last=now;if(playing){phase=(phase+delta/Math.max(...panes.map(p=>p.action?.getClip().duration||0),1))%1;updatePose();$('compareTime').value=phase;$('compareTimeValue').textContent=Math.round(phase*100)+'%';}for(const p of panes)p.renderer.render(p.scene,p.camera);frame=requestAnimationFrame(loop);}
 function close(){cancelAnimationFrame(frame);++token;for(const p of panes){++p.version;p.observer.disconnect();p.controls.dispose();clear(p);p.rig.dispose();p.grid.geometry.dispose();p.grid.material.dispose();p.env.dispose();p.renderer.dispose();}panes=[];dialog.querySelector('.compare-panes').replaceChildren();playing=false;}
 dialog.addEventListener('close',()=>{if(!dialog.open)close();});dialog.querySelector('[data-close]').onclick=()=>dialog.close();$('compareFrame').onclick=frameBoth;$('compareMatch').onchange=()=>normalise();
 $('compareSkeleton').onchange=()=>{for(const p of panes)if(p.helper)p.helper.visible=$('compareSkeleton').checked;};$('compareWire').onchange=()=>{for(const p of panes)p.root?.traverse(x=>{if(x.isMesh)(Array.isArray(x.material)?x.material:[x.material]).forEach(m=>m.wireframe=$('compareWire').checked);});};
 $('comparePlay').onclick=()=>{playing=!playing;$('comparePlay').setAttribute('aria-pressed',playing);$('comparePlay').replaceChildren(icon(playing?'pause':'play'),document.createTextNode(playing?'Pause':'Play clips'));};$('compareTime').oninput=()=>{phase=Number($('compareTime').value);$('compareTimeValue').textContent=Math.round(phase*100)+'%';updatePose();};
 return {openLOD(job,level){this.open(job,variant(job,job.lods.levels.find(l=>l.level===level)));},open(first,second,{candidates,backToBoard}={}){if(dialog.open){dialog.close();close();}const all=(candidates||records()).filter(j=>j.state==='done'&&j.media?.available!==false);if(!first)return;
   if(!second){const parent=all.find(j=>j.id===first.settings.parent_id);if(parent){second=first;first=parent;}else second=all.find(j=>j.settings.parent_id===first.id);}
   if(candidates&&!boardMode)standardMatch=$('compareMatch').checked;
   if(candidates)$('compareMatch').checked=false;
   else if(boardMode)$('compareMatch').checked=standardMatch;
   boardMode=Boolean(candidates);boardFramed=false;
   back.hidden=!backToBoard;back.onclick=backToBoard?()=>{dialog.close();backToBoard();}:null;
   dialog.showModal();phase=0;last=0;playing=false;$('compareTime').value=0;$('compareTimeValue').textContent='0%';$('comparePlay').setAttribute('aria-pressed','false');$('comparePlay').replaceChildren(icon('play'),document.createTextNode('Play clips'));
   try{panes=[makePane('A'),makePane('B')];for(const p of panes){const empty=document.createElement('option');empty.value='';empty.textContent='Choose a model…';p.select.append(empty);for(const j of all){const o=document.createElement('option');o.value=j.id;o.textContent=nameOf(j);p.select.append(o);}}const openToken=++token;Promise.all([load(panes[0],first.id),load(panes[1],second?.id||'')]).then(()=>{if(openToken===token&&dialog.open&&boardMode)boardFramed=true;});updatePlayback();frame=requestAnimationFrame(loop);}catch(error){dialog.querySelector('.compare-panes').textContent='3D comparison unavailable: '+error.message;}
  }};
}
