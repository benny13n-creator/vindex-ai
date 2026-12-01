import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import {readFileSync} from 'node:fs';
const window={};vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});const derive=window.VxBeniState.derive;
test('neutral front does not imply resolved work or urgency',()=>{const x=derive({});assert.equal(x.pose,'front');assert.equal(x.working,false);assert.equal(x.urgent,false);});
test('working is explicit active work, never waiting/failure/unknown',()=>{for(const state of ['WAITING_INPUT','FAILED','STALE','UNKNOWN'])assert.equal(derive({state}).working,false);assert.equal(derive({working:true}).pose,'back');});
test('speaking must be actual playback input, not a Play click',()=>{assert.equal(derive({playRequested:true}).speaking,false);assert.equal(derive({speaking:true}).speaking,true);});
test('work, speech, ready and confirmed urgency coexist without priority loss',()=>{const x=derive({working:true,speaking:true,ready:true,confirmedUrgent:true});assert.equal(x.pose,'back');assert.ok(x.working&&x.speaking&&x.ready&&x.urgent);});
test('ready is not urgent; untrusted status/urgency strings do not confirm it',()=>{assert.equal(derive({ready:true,urgent:true,state:'URGENT'}).urgent,false);});
test('attentive front is distinct from work and ready',()=>{assert.equal(derive({attention:true}).pose,'attentive');assert.equal(derive({attention:true,ready:true}).pose,'front');});
test('exit clears only facts that actually ended',()=>{const x=derive({speaking:false,working:false,confirmedUrgent:true});assert.equal(x.pose,'front');assert.equal(x.speaking,false);assert.equal(x.urgent,true);});
