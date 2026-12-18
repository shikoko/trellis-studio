import {button,dialog,el,field,input,select,download} from './workbench-ui.js?v=3.4.0';
import {canOrientModel} from './model-workbench.js?v=quad-1';
import {adjustNeckLength,clamp,currentTarget,fitHead,fitWrist,initialProject,mirrorHand,optimization,round} from './character-fit.js?v=cw-3';
import {createCharacterViewer,followHead,slidePlane,neckGap} from './character-viewer.js?v=cw-2';

const apiPath=id=>'/api/v1/models/'+encodeURIComponent(id)+'/character';
const title=job=>job?.metadata?.display_name||job?.settings?.name||'Untitled';
const format=n=>Number(n).toLocaleString('en-US');
const copy=x=>structuredClone(x);
const sides=['left','right'];
const tabs=[['sources','01','Sources','cube'],['neck','02','Head & neck','fit'],['hands','03','Hands','grab'],
 ['skin','04','Skin & seams','palette'],['optimize','05','Retopology','layers']];
const presets=[[15000,'Background · 15k'],[40000,'Game · 40k'],[80000,'Main · 80k'],[150000,'Hero · 150k'],[300000,'Cinematic · 300k']];
const handles={body:'Full figure',head:'Head',neck:'Body cut',donor:'Head cut',left:'Left wrist',right:'Right wrist',
 leftPalm:'Left hand',rightPalm:'Right hand'};
const short=(label,action,active=false)=>{
 const b=el('button','cw-chip',label);b.type='button';b.onclick=action;b.setAttribute('aria-pressed',String(active));return b;
};
const row=(...children)=>{const div=el('div','cw-row');div.append(...children);return div;};
const hint=text=>el('p','cw-hint',text);
const group=label=>el('h3','cw-label',label);
const icon=(label,glyph,action)=>{
 const b=button('',glyph,'cw-icon',action);b.title=label;b.setAttribute('aria-label',label);return b;
};
const toggle=(label,checked,action)=>{
 const wrap=el('label','cw-toggle'),box=input('checkbox','');box.checked=checked;
 box.onchange=()=>action(box.checked);wrap.append(box,el('span','',label));return wrap;
};
function menu(label,items,value,fn){
 const s=select(items.map(([key,text])=>[String(key),text]),String(value));s.setAttribute('aria-label',label);
 s.onchange=()=>fn(s.value);return field(label,s);
}

export function createCharacterWorkshop({api,getRecords,startJob,tools}){
 const ui=dialog('characterWorkshop','Character Workshop','PREPARE',null,'cw-dialog');
 let current;
 ui.element.addEventListener('cancel',e=>{if(current?.building)e.preventDefault();});
 ui.element.addEventListener('close',()=>{if(!ui.element.open){current?.dispose();current=null;}});
 const close=ui.element.querySelector('.dialog-x');
 const expand=icon('Expand workshop','expand',()=>ui.element.classList.toggle('cw-expanded'));
 close.before(expand);
 function open(job,prior,resume=false){
  if(!canOrientModel(job))return;
  current?.dispose();
  ui.body.replaceChildren();ui.foot.replaceChildren();ui.show();
  const session=mount(job,prior,resume);
  current=session;
  session.init().catch(error=>session.warn(error.message));
 }
 function mount(job,prior,resume){
  let viewer,info,bodySamples,headSamples,headInfo,busy=false,closed=false,ready=false,storageKey='';
  let project=initialProject({sha256:''},1.7),opts=optimization(),side='left',linked=false,linkShape=true;
  let step='sources',active='body',paint='',brush=.019,mode='assembly',style='textured',tool='move',showRings=true;
  let undo=[],redo=[],lastValue='',timer,dirty=false,keptDraft=false,storageFull=false,hasDraft=false;
  const left=el('aside','cw-library'),right=el('aside','cw-settings'),stage=el('section','cw-stage');
  const view=el('div','cw-canvas'),toolbar=el('div','cw-toolbar'),hud=el('div','cw-hud'),nav=el('nav','cw-nav');
  const loading=el('div','cw-loading','Opening mesh…'),cameraBar=el('div','cw-cameras');
  const pane=el('div','cw-scroll'),top=el('div','cw-pane-title'),summary=el('div','cw-summary');
  const note=el('div','cw-status'),error=el('div','cw-alert');
  error.setAttribute('role','alert');error.hidden=true;
  const submit=button('Build master HD','blender','primary',build);submit.id='characterBuild';submit.disabled=true;
  const saveButton=button('Save project','save','secondary',save);
  const loadButton=icon('Open saved project','version',()=>file.click()),file=input('file','',{accept:'.json'});
  file.hidden=true;file.onchange=importProject;
  const undoButton=icon('Undo','undo',()=>history(false)),redoButton=icon('Redo','redo',()=>history(true));
  const titleBar=el('div','cw-context');
  titleBar.append(el('span','cw-dot'),el('span','',title(job)));
  const headerActions=row(undoButton,redoButton,loadButton,saveButton);
  headerActions.classList.add('cw-actions');
  left.append(group('Character'),titleBar,nav,summary);
  right.append(top,pane);stage.append(view,toolbar,hud,loading,cameraBar,error);
  ui.body.append(left,stage,right);
  ui.foot.append(headerActions,note,file,submit);
  cameraBar.append(...[['Front','front'],['¾','quarter'],['Side','side'],['Back','back']].map(([label,angle])=>
   short(label,()=>viewer?.frame(active,angle))),icon('Frame complete character','fit',()=>viewer?.frame('body')));
  function warn(text=''){
   if(closed)return;
   error.textContent=text;error.hidden=!text;
  }
  function status(text){note.textContent=text;}
  function setBusy(text=''){
   if(closed)return;
   busy=!!text;loading.hidden=!busy;loading.textContent=text;
   left.inert=right.inert=toolbar.inert=busy;close.disabled=session.building;
   if(viewer)view.inert=busy;
   update();
  }
  const eligible=()=>getRecords().filter(canOrientModel);
  const find=id=>eligible().find(r=>r.id===id);
  function options(except){
   const records=eligible().filter(j=>j.id!==except);
   return records.map(j=>[j.id,title(j)+' · '+j.id.slice(0,5)]);
  }
  function snapshot(){return JSON.stringify({body:job.id,project,opts,side,linked,linkShape});}
  function autosave(){
   if(closed||!ready||!storageKey||!dirty)return;
   try{
    localStorage.setItem(storageKey,snapshot());
    dirty=keptDraft=storageFull=false;
    hasDraft=true;
    if(current===session)update();
   }catch{storageFull=true;status('Browser storage is full. Save a project file to resume.');}
  }
  function save(){
   autosave();
   download(new Blob([snapshot()],{type:'application/json'}),'character-'+job.id.slice(0,8)+'.json');
   status('Project saved. The original models stay in this library.');
  }
  async function importProject(){
   const selected=file.files[0];file.value='';
   if(!selected)return;
   try{
    if(selected.size>65536)throw Error('Choose a Character Workshop project under 64 KiB.');
    const data=JSON.parse(await selected.text());
    if(data.body!==job.id)throw Error('Select the original body in your library first.');
    before();await restore(data);changed();
   }catch(e){warn(e.message);}
  }
  function before(){
   const value=snapshot();
   if(value!==undo.at(-1)){undo.push(value);if(undo.length>48)undo.shift();}
   redo=[];
  }
  async function history(forward){
   const from=forward?redo:undo,to=forward?undo:redo;
   if(busy||!from.length)return;
   const value=from.pop(),old=snapshot();
   try{await restore(JSON.parse(value),true);to.push(old);changed();}
   catch(e){from.push(value);warn(e.message);}
  }
  function change(fn,rebuild=true){
   before();fn();changed();if(rebuild)drawPane(true);
  }
  function changed(){
   if(!ready||closed)return;
   dirty=true;warn();syncTarget();viewer.sync();update();clearTimeout(timer);timer=setTimeout(autosave,350);
  }
  function syncTarget(){
   if(!currentTarget(project,active))active='body';
  }
  function link(){
   const other=side==='left'?'right':'left';
   if(!project[side]||!project[other])return;
   if(linked)project[other]=mirrorHand(project[side]);
   else if(linkShape)project[other].shape=copy(project[side].shape);
  }
  function setActive(key,focus=false){
   active=key;paint='';showRings=true;
   if(mode==='original')mode='assembly';
   if(key==='neck'||key==='donor'||key==='head')step='neck';
   if(key.startsWith('left')||key.startsWith('right')){side=key.startsWith('left')?'left':'right';step='hands';}
   viewer.configure({active,mode,tool,showRings,paint});
   if(focus)viewer.frame(key);
   drawPane();update();
  }
  function chooseStep(key){
   step=key;paint='';
   active=step==='neck'&&project.head?'neck':step==='hands'&&project[side]?side:'body';
   mode=step==='optimize'?'original':'assembly';
   viewer.configure({active,mode,paint});viewer.frame(active);
   drawPane();update();
  }
  function paintMode(kind){
   paint=paint===kind?'':kind;
   mode=paint==='plane'||paint==='body'||paint==='head'?'remove':'assembly';
   viewer.configure({paint,mode});drawPane(true);update();
  }
  function pick(part,center,kind){
   if(kind==='plane'){
    const cut=currentTarget(project,active);
    if(!cut?.radius)return;
    change(()=>{slidePlane(cut,center);if(sides.includes(active))link();});
    paintMode('');
   }else if(kind==='protect'){
    if(project.protected.length>=96){warn('96 protected points reached. Undo a mark or clear the mask.');return;}
    change(()=>project.protected.push({part,center,radius:brush}));
   }else if(kind==='erase'){
    change(()=>{project.protected=project.protected.filter(p=>p.part!==part||
     Math.hypot(...p.center.map((v,i)=>v-center[i]))>p.radius+brush);});
   }else{
    change(()=>{project.skin[part+'_sample']=center;});paintMode('');
   }
  }
  function navBar(){
   nav.replaceChildren();
   for(const [key,n,label,glyph] of tabs){
    const b=button(label,glyph,'cw-step',()=>chooseStep(key));b.dataset.step=key;
    b.setAttribute('aria-pressed',String(key===step));
    const badge=el('span','cw-step-no',n);b.prepend(badge);nav.append(b);
   }
  }
  function update(){
   const buildCopy=step==='optimize';
   submit.lastChild.textContent=buildCopy?'Create game copy':'Build master HD';
   submit.disabled=busy||!ready||!info?.blender||(!buildCopy&&!project.head&&!project.left&&!project.right);
   undoButton.disabled=busy||!undo.length;redoButton.disabled=busy||!redo.length;
   saveButton.disabled=loadButton.disabled=busy||!ready;
   hud.replaceChildren(el('span','',paint?(paint==='plane'?'Pick a point on the desired cut':paint==='protect'?'Mark protected surfaces':paint==='erase'?'Erase protected points':'Pick exposed skin'):handles[active]),
    el('span','',paint==='body'?'Original body':paint==='head'?'Original head':mode==='remove'?'Red · removal volume':mode==='original'?'Source':'Fit preview'));
   const estimate=pane.querySelector('.cw-estimate');
   if(estimate&&viewer){
    estimate.textContent='Estimated hand color · '+viewer.skinColor();
    estimate.style.setProperty('--tone',viewer.skinColor());
   }
   if(!info)return;
   summary.replaceChildren(group(buildCopy?'Saved source':'Working set'));
   const labels=[['Body',format(info.triangles)+' tris']];
   if(buildCopy){
    if(info.recipe&&!info.recipe.optimize){
     const fitted=sides.filter(side=>info.recipe[side]).length;
     labels.push(['Head',info.recipe.head?'HD replacement':'Original'],['Hands',fitted+' fitted']);
    }
    labels.push(['Target',format(opts.triangles)+' tris'],['Textures',opts.bake?opts.resolution+' px':'Source UVs']);
   }else{
    labels.push(['Head',project.head?title(find(project.head.id)):'Original'],
     ['Hands',[project.left,project.right].filter(Boolean).length+' replaced'],['Protected',project.protected.length+' marks']);
   }
   for(const [name,value] of labels){
    const item=el('div','cw-meta'),v=el('b','',value);v.title=value;item.append(el('span','',name),v);summary.append(item);
   }
   if(project.head&&!buildCopy){
    const height=project.head.size*project.height_m*100;
    const scale=el('div','cw-meta');
    scale.append(el('span','','Head before cut'),el('b','',height.toFixed(1)+' cm'));
    summary.append(scale);
    const gap=neckGap(project.head)*project.height_m*1000;
    const metric=el('div','cw-meta');
    metric.append(el('span','','Neck gap'),el('b','',gap.toFixed(1)+' mm'));
    summary.append(metric);
    if(gap<=0)summary.append(hint('Raise the head cut above the body cut before building.'));
   }
   summary.append(hint(buildCopy?'Optimizes the saved source. Assembly edits stay in your draft.':'Blender saves a new model. Your sources are preserved.'));
   if(!info.blender)status('Blender is unavailable on this Studio host.');
   else if(storageFull)status('Browser storage is full. Save a project file to resume.');
   else if(keptDraft&&!dirty)status('Saved settings open. Editing will replace the previous browser draft.');
   else if(!busy)status(buildCopy?'Static copy · '+format(opts.triangles)+' target triangles':
    'Master HD · '+project.height_m.toFixed(2)+' m source'+(dirty?' · saving draft…':hasDraft?' · draft saved in this browser':''));
  }
  function toolsBar(){
   const viewModes=[['assembly','Fit'],['remove','Cuts'],['original','Source']];
   const modeBar=row(...viewModes.map(([key,label])=>short(label,()=>{
    mode=key;paint='';viewer.configure({mode,paint});drawPane(true);update();
   },mode===key)));
   const styleBar=row(...[['textured','palette','Textured'],['clay','sphere','Clay'],['wire','wire','Wireframe']].map(([key,glyph,label])=>{
    const b=icon(label,glyph,()=>{style=key;viewer.configure({style});toolsBar();});
    b.setAttribute('aria-pressed',String(style===key));return b;
   }));
   const moveBar=row(...[['move','grab','Move handle'],['rotate','rotate','Rotate handle'],['orbit','cube','Orbit only']].map(([key,glyph,label])=>{
    const b=icon(label,glyph,()=>{tool=key;showRings=true;paint='';viewer.configure({tool,showRings,paint});drawPane(true);update();});
    b.setAttribute('aria-pressed',String(tool===key&&!paint));return b;
   }));
   const ring=short('Rings',()=>{showRings=!showRings;viewer.configure({showRings});toolsBar();},showRings);
   moveBar.append(ring);
   toolbar.replaceChildren(modeBar,styleBar);
   if(step!=='optimize')toolbar.append(moveBar);
  }
  async function loadHead(id,existing){
   if(!id){await viewer.load('head',null);headInfo=headSamples=null;return null;}
   if(id===job.id||!find(id))throw Error('The saved head is not available in this library.');
   if(existing&&project.head?.id===id&&headInfo&&existing.sha256!==headInfo.sha256)
    throw Error('The saved project references another revision of this head.');
   if(project.head?.id!==id||!headInfo){
    const header=await api(apiPath(id));
    if(existing&&existing.sha256!==header.sha256)throw Error('The head changed since this project was saved.');
    if(closed)return null;
    const data=await viewer.load('head',header.model_url+'?v='+header.sha256);
    if(!data||closed)return null;
    headSamples=data.points;headInfo=header;
   }
   return existing||fitHead(bodySamples,headSamples,id,headInfo.sha256);
  }
  async function chooseHead(id){
   setBusy('Aligning the head…');
   try{
    const h=await loadHead(id);
    if(closed)return;
    change(()=>{project.head=h;project.skin.head_sample=null;project.protected=project.protected.filter(b=>b.part!=='head');
     if(!h&&project.skin.reference==='head')project.skin.reference='auto';});
    if(h)setActive('head',true);
    else chooseStep('sources');
   }catch(e){warn(e.message);drawPane();}finally{setBusy();}
  }
  async function restore(data,trusted=false){
   if(data.body!==job.id||data.project?.body_sha256!==info.sha256)throw Error('This draft belongs to another body or revision.');
   setBusy('Restoring project…');
   try{
    if(!trusted){
     const verified=await api('/api/v1/character/validate',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...data.project,optimize:data.opts})});
     data.opts=verified.optimize||optimization();verified.optimize=null;data.project=verified;
    }
    await loadHead(data.project.head?.id,data.project.head);
    if(closed)return;
    project=copy(data.project);opts=copy(data.opts||optimization());linked=data.linked===true;
    linkShape=data.linkShape!==false;
    side=data.side==='right'?'right':'left';
    if(opts.method==='requad'&&!info.requad)opts.method='adaptive';
    syncTarget();viewer.configure({active});drawPane(true);
   }finally{setBusy();}
  }
  function adjust(label,obj,key,min,max,inc,units='',factor=1,after=()=>{}){
   const item=el('label','cw-adjust'),val=()=>+((obj[key]*factor).toFixed(units==='mm'?1:2));
   const range=input('range',val(),{min,max,step:inc}),number=input('number',val(),{min,max,step:'any'});
   range.setAttribute('aria-label',label);number.setAttribute('aria-label',label+' value');
   const write=(value,done)=>{
    if(!Number.isFinite(value))return;
    if(lastValue!==item){before();lastValue=item;}
    const head=project.head;
    const previous=head&&(obj===head||obj===head.center||obj===head.rotation)?copy(head):null;
    const old=obj[key];obj[key]=round(clamp(value,min,max)/factor);
    after(obj[key]-old);
    if(previous)followHead(project,previous);
    range.value=val();
    if(done||document.activeElement!==number)number.value=val();
    changed();
   };
   range.oninput=()=>write(range.valueAsNumber,false);number.oninput=()=>{if(number.validity.valid)write(number.valueAsNumber,false);};
   for(const ctrl of [range,number])ctrl.onchange=()=>{
    write(ctrl.valueAsNumber,true);number.value=val();lastValue='';
    if(obj===project.head&&key==='size')drawPane(true);
   };
   item.append(el('span','',label),range,number,el('small','',units));pane.append(item);
  }
  function percent(label,obj,key,fn,min=0,max=100){adjust(label,obj,key,min,max,1,'%',100,fn);}
  function position(obj,fieldName,fn){
   for(const [k,n] of ['X','Y','Z'].entries()){
    const limit=project.height_m*1000;
    adjust(n+' position',obj[fieldName],k,fieldName==='offset'?-150:-Math.round(limit*.7),
     fieldName==='offset'?150:Math.round(limit*(k===1?1.2:.7)),.1,'mm',limit,d=>fn?.(k,d));
   }
  }
  function rotation(obj,fn){
   for(const [k,n] of ['Pitch','Yaw','Roll'].entries())adjust(n,obj.rotation,k,-180,180,.5,'°',1,fn);
  }
  function cutSettings(cut,fn){
   pane.append(group('Cut volume'));
   pane.append(short('Pick cut on model',()=>paintMode('plane'),paint==='plane'));
   pane.append(hint('Pick a point on the neck or forearm to slide this plane along its normal.'));
   adjust('Radius',cut,'radius',Math.ceil(project.height_m*5),Math.floor(project.height_m*450),1,'mm',project.height_m*1000,fn);
   percent('Oval depth',cut,'aspect',fn,40,200);
   adjust('Reach',cut,'depth',Math.ceil(project.height_m*10),Math.floor(project.height_m*800),1,'mm',project.height_m*1000,fn);
   pane.append(toggle('Isolate connected surface',cut.isolate,v=>change(()=>{cut.isolate=v;fn?.();})));
   pane.append(hint('Cuts shows the selection volume. Blender checks the connected contour and protects adjacent parts.'));
  }
  function sourceSettings(){
   pane.append(menu('Body from library',options(),job.id,id=>{autosave();open(find(id));}));
   const parent=find(job.settings.parent_id);
   if(parent&&info.recipe){
    pane.append(short('Reopen saved settings',()=>open(parent,info.recipe)),
     short('Compare with source',()=>{ui.close();tools.compare.open(parent,job);}));
   }
   if(job.settings.source_kind==='character_master'){
    pane.append(button('Optimize this master','layers','secondary',()=>chooseStep('optimize')));
   }
   adjust('Source height',project,'height_m',.1,20,.01,'m');
   pane.append(group('HD head'),menu('Replacement', [['','Keep original head'],...options(job.id)],project.head?.id||'',chooseHead));
   pane.append(hint('Use the full body height. Studio rescales the separate head, including any neck below the chin.'));
   if(project.head)pane.append(short('Fit head & neck',()=>setActive('head',true)));
   pane.append(group('Anatomical hands'));
   const handPick=(key)=>toggle(key==='left'?'Replace left hand':'Replace right hand',!!project[key],v=>change(()=>{
    project[key]=v?fitWrist(bodySamples,key):null;side=key;linked=false;
   }));
   pane.append(handPick('left'),handPick('right'),short('Set up both hands',()=>{
    change(()=>{for(const k of sides)project[k]??=fitWrist(bodySamples,k);linked=false;side='left';});
    setActive('left',true);
   }));
   pane.append(group('How to fit'),hint('Start with an upright character facing forward. Check each cut from the front and side. Leave a small gap for the new surface.'));
   if(job.result?.seams||job.result?.topology_engine){
    pane.append(group('Saved result'));
    for(const seam of job.result.seams||[])pane.append(hint(seam.region+' · '+format(seam.checked_edges)+' edges checked · '+seam.gap_mm+' mm'));
    for(const [region,count] of Object.entries(job.result.patch_contacts||{})){
     if(count)pane.append(hint(region+' · check '+format(count)+' triangle contacts.'));
    }
    const quality=job.result.topology;
    for(const edit of job.result.adjusted_cuts||[])pane.append(hint(edit.region+' · plane shifted '+edit.shift_mm+' mm'));
    if(job.result.removed_fragments)pane.append(hint(job.result.removed_fragments+' small cut fragments removed'));
    if(job.result.skin?.repaired_uv_faces||job.result.skin?.repaired_texels){
     const {repaired_uv_faces=0,repaired_texels=0}=job.result.skin;
     pane.append(hint('Source cleanup · '+format(repaired_uv_faces)+' faces with missing UVs · '+format(repaired_texels)+' dark pixels repaired'));
    }
    if(job.result.target_triangles){
     const r=job.result;
     pane.append(hint(r.topology_engine+' · '+format(r.triangles)+' / '+format(r.target_triangles)+' target triangles'));
     if(r.quads&&r.faces)pane.append(hint(format(r.quads)+' native quads · '+(100*r.quads/r.faces).toFixed(2)+'% of faces'));
     if(r.density?.protection_softened)pane.append(hint('Protection was reduced for this triangle budget.'));
     if(r.restored_hands&&Object.keys(r.restored_hands).length)pane.append(hint('Original finger loops restored on '+Object.keys(r.restored_hands).join(' and ')+' hand(s).'));
     if(r.bake?.atlases?.length)pane.append(hint(r.bake.atlases.map(a=>a.region+' '+a.resolution+' px').join(' · ')));
     if(r.omitted_shells)pane.append(hint(format(r.omitted_shells)+' small or interior shells omitted. Inspect accessories.'));
     if(r.surface_check)pane.append(hint('Triangle contacts · '+format(r.surface_check.contacts_after)+' after local smoothing'));
     if(r.strands)pane.append(hint('Recovered head strands · '+r.strands.components+' separate surfaces'));
     if(r.bake?.atlases?.some(a=>a.overlaps_after!=null)){
      const count=r.bake.atlases.reduce((n,a)=>n+(a.overlaps_after||0),0);
      pane.append(hint('UV overlaps · '+format(count)+' extra texel hits after unwrapping'));
     }
     if(r.distance){
      const {master_to_copy:a,copy_to_master:b}=r.distance;
      pane.append(hint('Surface distance · 95% of master samples within '+a.p95_mm.toFixed(2)+' mm of this copy. Reverse · '+b.p95_mm.toFixed(2)+' mm.'));
      if(a.portrait)pane.append(hint('Whole head including internal surfaces · 95% within '+a.portrait.p95_mm.toFixed(2)+' mm'));
      if(a.hands)pane.append(hint('Hands · 95% within '+a.hands.p95_mm.toFixed(2)+' mm'));
     }
     const outline=r.silhouettes;
     if(outline){
      pane.append(hint('Silhouette overlap · '+outline.min_percent.toFixed(2)+'–'+outline.max_percent.toFixed(2)+'% across eight views'));
      const front=outline.portrait_front;
      if(front)pane.append(hint('Visible portrait depth · 95% within '+front.p95_mm.toFixed(2)+' mm on '+front.overlap_percent.toFixed(2)+'% shared front pixels'));
     }
     if(r.bake?.coverage)pane.append(hint(r.bake.resolution+' px · '+r.bake.coverage.bake_hit_percent.toFixed(2)+'% transfer coverage. Check for color bleeding.'));
    }
    if(quality)pane.append(hint('Whole mesh · '+format(quality.boundary_edges)+' boundary edges · '+format(quality.non_manifold_edges)+' non-manifold edges'));
    if(job.result.blender_sampled_peak_mib)pane.append(hint(Math.round(job.result.elapsed_s)+' s · Blender peak sample '+(job.result.blender_sampled_peak_mib/1024).toFixed(2)+' GiB'));
    if(parent&&!info.recipe){
     pane.append(short('Compare with source',()=>{ui.close();tools.compare.open(parent,job);}));
    }
   }
  }
  function neckSettings(){
   const head=project.head;
   if(!head){
    pane.append(hint('Choose a separate head with a short section of neck.'),menu('HD head', [['','Select a model…'],...options(job.id)],'',chooseHead));return;
   }
   pane.append(row(...['head','neck','donor'].map(key=>short(handles[key],()=>setActive(key,true),key===active))));
   const trim=mm=>change(()=>{
    const previous=copy(head);
    adjustNeckLength(head,mm/(project.height_m*1000));
    followHead(project,previous);
   });
   pane.append(group('Neck length'),row(short('Shorter −5 mm',()=>trim(-5)),short('Longer +5 mm',()=>trim(5))),
    hint('Moves the head and both cuts together. Check the chin and collar in side view.'));
   const key=['neck','donor'].includes(active)?active:'head';
   const obj=currentTarget(project,key);
   if(key==='head')adjust('Head height',head,'size',4,60,.1,'%',100,delta=>{
    // Scale around the base of the new neck, keeping the visible gap stable.
    for(let i=0;i<3;i++)head.center[i]=round(head.center[i]+(head.center[i]-head.donor.center[i])*delta/(head.size-delta));
   });
   else cutSettings(obj);
   pane.append(group('Placement'));
   position(obj,'center',(i,d)=>{if(key==='head')head.donor.center[i]=round(head.donor.center[i]+d);});
   rotation(obj);
   pane.append(row(short('Auto fit',()=>change(()=>{
    project.head=fitHead(bodySamples,headSamples,head.id,head.sha256);followHead(project,head);
   })),
    short('View neck',()=>viewer.frame('neck'))));
   pane.append(hint('Blue keeps the body below its cut. Amber keeps the head above its cut. Overlapping cuts cannot be welded.'));
  }
  function handsSettings(){
   pane.append(row(...sides.map(key=>short(key==='left'?'Left':'Right',()=>setActive(key,true),key===side))));
   const h=project[side],palm=side+'Palm';
   if(!h){
    pane.append(hint('This hand is preserved on the original body.'),short('Generate hand',()=>{
     change(()=>{project[side]=fitWrist(bodySamples,side);linked=false;});setActive(side,true);
    }));return;
   }
   if(project.left&&project.right){
    pane.append(toggle('Mirror shape and placement',linked,v=>change(()=>{linked=v;link();})));
    if(!linked)pane.append(toggle('Match finger and palm settings',linkShape,v=>change(()=>{linkShape=v;link();})));
   }
   pane.append(row(short('Wrist cut',()=>setActive(side,true),active===side),short('Hand shape',()=>setActive(palm,true),active===palm)));
   if(active===side){
    cutSettings(h.cut,link);pane.append(group('Wrist position'));position(h.cut,'center',link);rotation(h.cut,link);
   }else{
    adjust('Length',h,'size',2,35,.1,'%',100,link);
    adjust('Gap',h,'gap',Math.ceil(project.height_m*5)/10,Math.floor(project.height_m*50),.1,'mm',project.height_m*1000,link);
    for(const [key,label] of [['width','Palm width'],['thickness','Thickness'],['wrist','Wrist size'],['fingers','Fingers'],['girth','Girth'],['thumb','Thumb']])
     percent(label,h.shape,key,link,60,150);
    percent('Curl',h.shape,'curl',link);percent('Spread',h.shape,'spread',link);
    pane.append(group('Digit length'));
    ['Thumb','Index','Middle','Ring','Little'].forEach((label,i)=>percent(label,h.shape.lengths,i,link,60,150));
    pane.append(group('Alignment'));position(h,'offset',link);rotation(h,link);
   }
   pane.append(row(short('Auto fit',()=>change(()=>{project[side]=fitWrist(bodySamples,side);link();})),
    short('Keep original',()=>{change(()=>{project[side]=null;linked=false;});setActive(side);})));
  }
  function skinSettings(){
   const skin=project.skin;
   pane.append(menu('Skin reference',[['auto','Auto · prefer the face'],...(project.head?[['head','HD head']]:[]),
    ['body','Original body'],['custom','Custom color'],['off','No correction']],skin.reference,value=>change(()=>{skin.reference=value;})));
   const color=input('color',skin.color);
   color.onchange=()=>change(()=>{skin.color=color.value;if(skin.reference!=='off')skin.reference='custom';});
   const estimate=hint('Estimated hand color · '+viewer.skinColor());
   estimate.classList.add('cw-estimate');estimate.style.setProperty('--tone',viewer.skinColor());
   pane.append(field('Custom color',color),estimate);
   const picks=['body',...(project.head?['head']:[])].map(id=>short('Pick '+id+(skin[id+'_sample']?' ✓':''),()=>paintMode(id),paint===id));
   pane.append(row(...picks),hint('Pick bare skin on each part. Auto checks cheeks and the retained neck. Final color and roughness are calculated at build time.'));
   if(skin.body_sample||skin.head_sample)pane.append(short('Reset samples',()=>change(()=>{skin.body_sample=skin.head_sample=null;})));
   if(skin.reference!=='off'){
    pane.append(toggle('Limit body tint to neck and arms',skin.local_only!==false,v=>change(()=>{skin.local_only=v;})));
    pane.append(hint('Disable to match similar colors on the whole body. Protect fabric and hair before building.'));
    pane.append(toggle('Repair isolated specks',skin.clean_spots,v=>change(()=>{skin.clean_spots=v;})));
    if(skin.clean_spots)pane.append(hint('Fills tiny missing UVs across the model and removes dark pixels surrounded by skin. Protect intentional marks first.'));
    percent('Match',skin,'strength');percent('Tolerance',skin,'tolerance');
    percent('Even out body',skin,'body_uniformity');
   }
   percent('Seam blend',skin,'blend');
   if(!['custom','off'].includes(skin.reference)){
    percent('Reduce warmth',skin,'warmth_reduction');
    pane.append(hint('Optional correction for a strong orange or yellow cast. Applies to the reference skin too.'));
   }
   if(skin.reference!=='off')pane.append(toggle('Match skin roughness',skin.match_roughness,v=>change(()=>{skin.match_roughness=v;})));
   percent('Roughness',skin,'roughness');percent('Smoothing',project,'smooth');
   pane.append(toggle('Find an intact cut within 6 mm',project.snap_cuts!==false,
    v=>change(()=>{project.snap_cuts=v;})));
   pane.append(toggle('Remove small cut fragments',project.clean_fragments!==false,
    v=>change(()=>{project.clean_fragments=v;})));
   pane.append(group('Surface protection'),row(short('Protect',()=>paintMode('protect'),paint==='protect'),
    short('Erase',()=>paintMode('erase'),paint==='erase'),short('Clear',()=>change(()=>{project.protected=[];}))));
   const b={radius:brush};adjust('Radius',b,'radius',2,Math.round(project.height_m*240),1,'mm',project.height_m*1000,()=>{brush=b.radius;});
   pane.append(hint('Click a surface to protect a small volume from cuts and tint. Select the active tool again to orbit.'));
  }
  function optimizeSettings(){
   const engines=[['adaptive','Adaptive · preserve UVs'],['quadriflow','QuadriFlow · rebuild']];
   if(info.requad)engines.push(['requad','ReQuad · Organic']);
   pane.append(hint('This creates a lighter version of the saved model. Build your master first to include new parts.'));
   pane.append(menu('Topology engine',engines,opts.method,m=>change(()=>{
    opts.method=m;if(m==='requad')opts.triangles=Math.min(opts.triangles,200000);
    if(m!=='adaptive')opts.bake=true;
   })));
   if(!info.requad)pane.append(hint('ReQuad needs the optional extension. On Server, check Administration → Extensions.'));
   const choices=presets.filter(([n])=>opts.method!=='requad'||n<=200000);
   pane.append(menu('Profile',[...choices,[0,'Custom']],choices.some(([n])=>n===opts.triangles)?opts.triangles:0,v=>{
    if(+v)change(()=>{opts.triangles=+v;});else pane.querySelector('input[type="number"]')?.select();
   }));
   adjust('Triangles',opts,'triangles',3000,opts.method==='requad'?200000:500000,1000);
   pane.append(group('Detail preservation'));
   percent('Face',opts,'face');
   if(opts.method!=='quadriflow'){
    percent('Hands',opts,'hands');percent('Joints',opts,'joints');
   }
   pane.append(toggle('Protect generated fingers',opts.preserve_hands,v=>change(()=>{opts.preserve_hands=v;})));
   if(opts.method==='adaptive'){
    pane.append(toggle('Protect separate accessories',opts.preserve_accessories,v=>change(()=>{opts.preserve_accessories=v;})));
   }else{
    pane.append(hint('A working volume can merge nearby parts and omit small shells. Inspect facial detail and fingers before rigging.'));
    if(opts.triangles>=80000){
     pane.append(toggle('Recover fine head strands',opts.preserve_strands===true,v=>change(()=>{opts.preserve_strands=v;})));
     if(opts.preserve_strands)pane.append(hint('Experimental · Rebuilds narrow details as separate closed surfaces from a Workshop head. Adds up to 5% of the target. Check roots and color before rigging.'));
    }
   }
   if(opts.preserve_hands&&opts.triangles<61000)pane.append(hint('With two Workshop hands, choose at least 61,000 triangles to keep both finger cages.'));
   percent('Reproject',opts,'reproject');
   pane.append(group('PBR transfer'));
   if(opts.method==='adaptive')pane.append(toggle('New UV atlas and normal map',opts.bake,v=>change(()=>{opts.bake=v;})));
   if(opts.bake)pane.append(menu('Atlas size',[[1024,'1K · preview'],[2048,'2K'],[4096,'4K'],[8192,'8K · high memory']],opts.resolution,v=>change(()=>{opts.resolution=+v;})),
    toggle('Separate portrait and hand atlases',opts.regional_atlases!==false,v=>change(()=>{opts.regional_atlases=v;})),
    hint(opts.regional_atlases!==false?'Up to three PBR sets. Portrait up to 4K, Workshop hands up to 2K. Uses more memory and disk space.':'Bakes color, roughness, metallic and tangent normals to one shared UV layout on CPU.'));
   else pane.append(hint('Retains UVs and existing material maps for a quick working copy.'));
  }
  function drawPane(keepScroll=false){
   if(!ready||closed)return;
   const scroll=keepScroll?pane.scrollTop:0;
   navBar();toolsBar();
   top.replaceChildren(el('strong','',tabs.find(t=>t[0]===step)[2]),icon('Frame selection','fit',()=>viewer.frame(active)));
   pane.replaceChildren();
   ({sources:sourceSettings,neck:neckSettings,hands:handsSettings,skin:skinSettings,optimize:optimizeSettings})[step]();
   pane.scrollTop=scroll;
  }
  async function build(){
   if(submit.disabled||busy)return;
   const recipe=copy(project);
   if(step==='optimize'){
    if((recipe.head||recipe.left||recipe.right)&&!confirm('This optimizes the saved source without the unsaved assembly. Continue?'))return;
    recipe.head=recipe.left=recipe.right=null;
    recipe.optimize=copy(opts);
   }
   session.building=true;setBusy('Staging an independent copy…');autosave();
   try{
    const created=await api(apiPath(job.id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(recipe)});
    ui.close();await startJob(created.id);
   }catch(e){warn(e.message);}
   finally{session.building=false;setBusy();}
  }
  const session={building:false,warn,dispose(){
   if(closed)return;
   clearTimeout(timer);autosave();closed=true;
   viewer?.dispose();ui.element.onkeydown=null;close.disabled=false;
  },async init(){
   setBusy('Reading the source…');
   try{
    const input=await api(apiPath(job.id));
    if(closed)return;
    if(resume){
     const parent=find(job.settings.parent_id);
     if(parent&&input.recipe){open(parent,input.recipe);return;}
     warn('The original project is unavailable. Showing the saved model instead.');
    }
    info=input;storageKey='trellis.character.v1.'+job.id+'.'+input.sha256;
    viewer=createCharacterViewer(view,{getState:()=>project,notice:warn,pick,select:key=>setActive(key),change:event=>{
     if(event==='before')before();
     else{if(active.startsWith('left')||active.startsWith('right'))link();changed();if(event==='after')drawPane(true);}
    }});
    const result=await viewer.load('body',info.model_url+'?v='+info.sha256);
    if(closed||!result)return;
    bodySamples=result.points;project=initialProject(info,result.height);
    ready=true;
    try{
     if(prior){
      try{keptDraft=!!localStorage.getItem(storageKey);}catch{storageFull=true;}
      await restore({body:job.id,project:prior,opts:prior.optimize||opts});
      if(prior.optimize){step='optimize';mode='original';}
     }else{
      const cached=localStorage.getItem(storageKey);
      if(cached){await restore(JSON.parse(cached));hasDraft=true;}
     }
    }catch(e){warn('Draft unavailable. '+e.message+' The previous draft is unchanged until you edit.');}
    if(closed)return;
    viewer.configure({active,mode});viewer.frame('body');drawPane();update();
    ui.element.onkeydown=e=>{
     if(busy||e.target.matches('input,select,textarea'))return;
     if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();history(e.shiftKey);}
     if(e.key.toLowerCase()==='f'&&!e.ctrlKey&&!e.metaKey)viewer.frame(active);
    };
   }finally{if(!closed)setBusy();}
  }};
  return session;
 }
 return {open};
}
