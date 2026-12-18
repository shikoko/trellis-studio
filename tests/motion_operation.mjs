import assert from 'node:assert/strict';
import {test} from 'node:test';
import {waitForMotionOperation} from '../web/motion-operation.js';
import {isUnmappedAutoRig} from '../web/animation-studio.js';

test('only unmatched automatic UniRig jobs block standard motions for a missing mapping',()=>{
 const legacy={settings:{source_kind:'unirig'},result:{rigged:true}};
 assert.equal(isUnmappedAutoRig(legacy),false);
 const automatic={...legacy,settings:{...legacy.settings,rig_options:{automatic:true}}};
 assert.equal(isUnmappedAutoRig(automatic),true);
 assert.equal(isUnmappedAutoRig({...automatic,result:{rigged:true,humanoid_mapping:{}}}),true);
 assert.equal(isUnmappedAutoRig({...automatic,result:{rigged:true,humanoid_mapping:{root:'hips'}}}),false);
});

test('Desktop keeps its model-status workflow without a private operation',async()=>{
 let calls=0;
 await waitForMotionOperation(()=>{calls++;},{id:'model'});
 assert.equal(calls,0);
});

test('Server waits for publication and reports intermediate progress',async()=>{
 const states=[{state:'queued',stage:'Queued'},{state:'running',stage:'Editing'},
  {state:'running',stage:'Saving animations to model'},{state:'done'}];
 const progress=[],urls=[];let delays=0;
 await waitForMotionOperation(async(url,options)=>{urls.push(url);assert.equal(options.cache,'no-store');return states.shift();},
  {operation_id:'operation',status_url:'/api/v1/animation-operations/operation'},
  message=>progress.push(message),async()=>{delays++;});
 assert.equal(urls.length,4);
 assert.ok(urls.every(url=>url==='/api/v1/animation-operations/operation'));
 assert.deepEqual(progress,['Queued','Editing','Saving animations to model']);
 assert.equal(delays,3);
});

for(const status of [{state:'error',error:'Quota reached'},{state:'cancelled',stage:'Cancelled'},
 {state:'done',operation_error:'Previous model preserved'}]){
 test(`A ${status.state} operation with an error is never presented as saved`,async()=>{
  await assert.rejects(waitForMotionOperation(async()=>status,{operation_id:'operation'},()=>{},async()=>{}),
   new RegExp(status.operation_error||status.error||status.stage));
 });
}
