import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import {readFileSync} from 'node:fs';
const window={};vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});const derive=window.VxBeniState.derive;
test('neutral front does not imply resolved work or urgency',()=>{const x=derive({});assert.equal(x.pose,'front');assert.equal(x.working,false);assert.equal(x.urgent,false);});
test('working is explicit active work, never waiting/failure/unknown, and keeps the front',()=>{for(const state of ['WAITING_INPUT','FAILED','STALE','UNKNOWN'])assert.equal(derive({state}).working,false);const x=derive({working:true});assert.equal(x.working,true);assert.equal(x.pose,'front');});
test('speaking must be actual playback input, not a Play click',()=>{assert.equal(derive({playRequested:true}).speaking,false);assert.equal(derive({speaking:true}).speaking,true);});
test('work, speech, ready and confirmed urgency coexist on the front without priority loss',()=>{const x=derive({working:true,speaking:true,ready:true,confirmedUrgent:true});assert.equal(x.pose,'front');assert.equal(x.listening,false);assert.ok(x.working&&x.speaking&&x.ready&&x.urgent);});
test('ready is not urgent; untrusted status/urgency strings do not confirm it',()=>{assert.equal(derive({ready:true,urgent:true,state:'URGENT'}).urgent,false);});
test('waiting for a decision never implies listening or a permanent attentive tilt',()=>{for(const input of [{attention:true},{attention:true,ready:true},{state:'WAITING_INPUT',attention:true}]){const x=derive(input);assert.equal(x.pose,'front');assert.equal(x.listening,false);}});

test('every independent business presentation combination remains front-facing',()=>{
  for(let bits=0;bits<32;bits++){
    const input={working:!!(bits&1),speaking:!!(bits&2),ready:!!(bits&4),attention:!!(bits&8),confirmedUrgent:!!(bits&16)},x=derive(input);
    assert.equal(x.pose,'front');assert.equal(x.listening,false);
    for(const key of ['working','speaking','ready','attention'])assert.equal(x[key],input[key]);assert.equal(x.urgent,input.confirmedUrgent);
  }
});

test('only an explicit listening fact creates attentive pose and it resets without latching',()=>{
  const x=derive({listening:true,working:true,speaking:true,ready:true,attention:true,confirmedUrgent:true});
  assert.equal(x.pose,'attentive');assert.equal(x.listening,true);assert.ok(x.working&&x.speaking&&x.ready&&x.attention&&x.urgent);
  for(const input of [{},{listening:false},{listening:'true'},{listening:1}]){assert.equal(derive(input).pose,'front');assert.equal(derive(input).listening,false);}
});

test('truthy strings and numbers cannot manufacture working speech readiness attention listening or urgency',()=>{
  for(const value of ['true',1,'READY_FOR_REVIEW']){
    const x=derive({working:value,speaking:value,ready:value,attention:value,listening:value,confirmedUrgent:value});
    assert.equal(x.pose,'front');for(const key of ['working','speaking','ready','attention','listening','urgent'])assert.equal(x[key],false);
  }
});
test('work completion clears only ended presentation facts while ready and urgency remain',()=>{const x=derive({speaking:false,working:false,ready:true,attention:true,confirmedUrgent:true});assert.equal(x.pose,'front');assert.equal(x.working,false);assert.equal(x.speaking,false);assert.equal(x.ready,true);assert.equal(x.attention,true);assert.equal(x.urgent,true);});
