/* Deterministic foreground reads; no DOM, provider, writes, audio or real timers. */
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const window={};
vm.runInNewContext(readFileSync(new URL('../src/beni-refresh.js',import.meta.url),'utf8'),{window});
const create=window.VxBeniRefresh.create;
const flush=async()=>{for(let i=0;i<6;i++)await Promise.resolve();};
function clock(){
  let now=0,last=0;const tasks=new Map();
  return {
    setTimeout(fn,ms){const id=++last;tasks.set(id,{at:now+ms,fn});return id;},
    clearTimeout(id){tasks.delete(id);},
    get size(){return tasks.size;},get now(){return now;},
    next(){return [...tasks.values()].sort((a,b)=>a.at-b.at)[0];},
    async advance(ms){
      const target=now+ms;
      for(;;){const next=[...tasks.entries()].sort((a,b)=>a[1].at-b[1].at)[0];if(!next||next[1].at>target)break;now=next[1].at;tasks.delete(next[0]);next[1].fn();await flush();}
      now=target;await flush();
    }
  };
}
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function fixture(refresh=()=>undefined){
  const time=clock(),state={auth:true,visible:true,online:true,busy:false,context:0},calls=[];
  const controller=create({active:()=>state.auth&&state.visible&&state.online,busy:()=>state.busy,context:()=>state.context,refresh:c=>{calls.push({context:c,at:time.now});return refresh(c);},setTimeout:time.setTimeout,clearTimeout:time.clearTimeout});
  return {controller,time,state,calls};
}
const row=(id='item-a',version=1,extra={})=>({id,version,active:true,unread:true,read_version:0,...extra});
const value=(items=[])=>({enabled:true,coverage:'COMPLETE_SUPPORTED_SCOPE',total_count:items.length,items});

test('start owns one delayed timer and does not duplicate the initial read',async()=>{
  const x=fixture();x.controller.start();x.controller.start();assert.equal(x.calls.length,0);assert.equal(x.time.size,1);
  await x.time.advance(29999);assert.equal(x.calls.length,0);
  await x.time.advance(1);assert.equal(x.calls.length,1);assert.equal(x.calls[0].at,30000);assert.equal(x.time.size,1);
  await x.time.advance(30000);assert.equal(x.calls.length,2);assert.equal(x.time.size,1);
});
for(const inactive of ['auth','visible','online'])test(inactive+' false prevents foreground requests and silently rearms the baseline',async()=>{
  const x=fixture();x.controller.observe(value([row()]));x.controller.start();x.state[inactive]=false;
  await x.time.advance(90000);assert.equal(x.calls.length,0);assert.equal(x.time.size,1);
  x.state[inactive]=true;assert.equal(x.controller.observe(value([row('item-a',2)])),0);
  await x.time.advance(30000);assert.equal(x.calls.length,1);
});
test('busy voice/manual fetch skips each interval without a queued burst',async()=>{
  const x=fixture();x.state.busy=true;x.controller.start();
  await x.time.advance(120000);assert.equal(x.calls.length,0);assert.equal(x.time.size,1);
  x.state.busy=false;await x.time.advance(29999);assert.equal(x.calls.length,0);
  await x.time.advance(1);assert.equal(x.calls.length,1);assert.equal(x.time.size,1);
});
test('a pending refresh has no overlap and starts the next interval only after completion',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);x.controller.start();
  await x.time.advance(30000);assert.equal(x.calls.length,1);assert.equal(x.time.size,0);
  await x.time.advance(300000);assert.equal(x.calls.length,1);
  pending.resolve();await flush();assert.equal(x.time.size,1);
  await x.time.advance(29999);assert.equal(x.calls.length,1);
  await x.time.advance(1);assert.equal(x.calls.length,2);
});
test('reset retains started state but cannot overlap an old generation request',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);x.controller.start();await x.time.advance(30000);
  x.state.context++;x.controller.reset();assert.equal(x.time.size,1);
  await x.time.advance(60000);assert.equal(x.calls.length,1);assert.equal(x.time.size,1);
  pending.resolve();await flush();assert.equal(x.time.size,1);
  await x.time.advance(30000);assert.equal(x.calls.length,2);assert.equal(x.calls[1].context,1);assert.equal(x.time.size,1);
});
test('stop cancels the timer and late completion cannot restart logout',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);x.controller.start();await x.time.advance(30000);
  x.state.auth=false;x.state.context++;x.controller.stop();pending.resolve();await flush();
  assert.equal(x.time.size,0);await x.time.advance(300000);assert.equal(x.calls.length,1);
});
test('stop and start preserve one in-flight slot across generations',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);x.controller.start();await x.time.advance(30000);
  x.controller.stop();x.state.context++;x.controller.start();await x.time.advance(60000);
  assert.equal(x.calls.length,1);assert.equal(x.time.size,1);
  pending.resolve();await flush();assert.equal(x.time.size,1);await x.time.advance(30000);assert.equal(x.calls.length,2);
});
test('context changes before a scheduled tick prevent the old-context request',async()=>{
  const x=fixture();x.controller.start();x.state.context++;
  await x.time.advance(30000);assert.equal(x.calls.length,0);assert.equal(x.time.size,0);
  x.controller.reset();assert.equal(x.time.size,1);await x.time.advance(30000);assert.equal(x.calls[0].context,1);
});
test('stale completion in a changed context does not schedule or observe its response',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);
  x.controller.observe(value([row()]));x.controller.start();await x.time.advance(30000);x.state.context++;
  pending.resolve(value([row('item-a',99)]));await flush();assert.equal(x.time.size,0);
  assert.equal(x.controller.observe(value([row('item-a',2)])),0);
  x.controller.start();assert.equal(x.time.size,1);
});
test('a queued canceled callback never consumes the new owned timer',async()=>{
  const x=fixture();x.controller.start();const stale=x.time.next().fn;
  x.state.context++;x.controller.reset();stale();assert.equal(x.time.size,1);assert.equal(x.calls.length,0);
  await x.time.advance(30000);assert.equal(x.calls.length,1);assert.equal(x.calls[0].context,1);assert.equal(x.time.size,1);
});
test('rejection from an invalid generation cannot erase a new user baseline',async()=>{
  const pending=deferred(),x=fixture(()=>pending.promise);x.controller.start();await x.time.advance(30000);
  x.state.context++;x.controller.reset();assert.equal(x.controller.observe(value([row('user-b',1)])),0);
  pending.reject(Error('old user read failed'));await flush();
  assert.equal(x.time.size,1);assert.equal(x.controller.observe(value([row('user-b',2)])),1);
});
for(const mode of ['throw','reject'])test('refresh '+mode+' waits a bounded normal interval and rearms silently',async()=>{
  const x=fixture(()=>{if(mode==='throw')throw Error('synthetic read failure');return Promise.reject(Error('synthetic read failure'));});
  x.controller.observe(value([row()]));x.controller.start();await x.time.advance(30000);
  assert.equal(x.calls.length,1);assert.equal(x.time.size,1);assert.equal(x.controller.observe(value([row('item-a',2)])),0);
  await x.time.advance(29999);assert.equal(x.calls.length,1);await x.time.advance(1);assert.equal(x.calls.length,2);
});
test('refresh result is ignored; only the caller observes authorized content',async()=>{
  const x=fixture(()=>value([row('item-a',2)]));x.controller.observe(value([row()]));x.controller.start();await x.time.advance(30000);
  assert.equal(x.controller.observe(value([row('item-a',2)])),1);
  assert.equal(x.controller.observe(value([row('item-a',2)])),0);
});
test('first scope and reload seed a silent baseline',()=>{
  const x=fixture();assert.equal(x.controller.observe(value([row('item-a',4)])),0);
  assert.equal(fixture().controller.observe(value([row('item-a',4)])),0);
});
test('starting after the initial authorized read preserves its silent baseline',()=>{
  const x=fixture();x.controller.observe(value([row()]));x.controller.start();x.controller.start();
  assert.equal(x.controller.observe(value([row('item-a',2)])),1);assert.equal(x.time.size,1);
});
test('new items and higher versions count once regardless of ordering or text',()=>{
  const x=fixture();x.controller.observe(value([row()]));
  assert.equal(x.controller.observe(value([row('item-b',1),row('item-a',2)])),2);
  assert.equal(x.controller.observe(value([row('item-a',2,{what:'different presentation'}),row('item-b',1)])),0);
  assert.equal(x.controller.observe(value([row('item-a',1),row('item-b',1)])),0);
  assert.equal(x.controller.observe(value([row('item-a',3),row('item-b',1)])),1);
});
test('read flags are not resolution or a new item version',()=>{
  const x=fixture();x.controller.observe(value([row()]));
  assert.equal(x.controller.observe(value([row('item-a',1,{unread:false,read_version:1})])),0);
  assert.equal(x.controller.observe(value([row('item-a',2,{unread:false,read_version:2})])),1);
});
test('resolved/disappeared items do not announce and old versions do not repeat',()=>{
  const x=fixture();x.controller.observe(value([row()]));
  assert.equal(x.controller.observe(value([row('item-a',2,{active:false,state:'RESOLVED'})])),0);
  assert.equal(x.controller.observe(value([])),0);
  assert.equal(x.controller.observe(value([row()])),0);
  assert.equal(x.controller.observe(value([row('item-a',3)])),1);
});
test('long history caps receipts and stays silent until explicit lifecycle reset',()=>{
  const x=fixture();assert.equal(x.controller.observe(value([row('history-0')])),0);
  for(let i=1;i<1000;i++)assert.equal(x.controller.observe(value([row('history-'+i)])),1);
  assert.equal(x.controller.observe(value([row('overflow')])),0);
  assert.equal(x.controller.observe(value([row('overflow',2)])),0);
  assert.equal(x.controller.observe(null),0);
  assert.equal(x.controller.observe(value([row('later')])),0);
  assert.equal(x.controller.observe(value([row('later',2)])),0);
  x.controller.reset();assert.equal(x.controller.observe(value([row('later',3)])),0);
  assert.equal(x.controller.observe(value([row('later',4)])),1);
});
test('an oversized first active scope cannot seed unbounded receipts',()=>{
  const x=fixture();assert.equal(x.controller.observe(value(Array.from({length:1001},(_,i)=>row('item-'+i)))),0);
  assert.equal(x.controller.observe(value([row('item-0',2)])),0);
  x.state.context++;assert.equal(x.controller.observe(value([row('user-b')])),0);
  assert.equal(x.controller.observe(value([row('user-b',2)])),1);
});
test('reset clears observation receipts but retains one started timer',()=>{
  const x=fixture();x.controller.observe(value([row()]));x.controller.start();x.controller.reset();
  assert.equal(x.time.size,1);assert.equal(x.controller.observe(value([row('item-a',2)])),0);
  x.controller.stop();assert.equal(x.time.size,0);x.controller.reset();assert.equal(x.time.size,0);
  x.controller.start();assert.equal(x.controller.observe(value([row('item-a',3)])),0);
});
test('context/user change seeds a separate silent baseline',()=>{
  const x=fixture();x.controller.observe(value([row('user-a',4)]));x.state.context++;
  assert.equal(x.controller.observe(value([row('user-b',1)])),0);
  assert.equal(x.controller.observe(value([row('user-b',2)])),1);
});
for(const [name,invalid] of [
  ['missing',null],['disabled',{...value(),enabled:false}],['unknown coverage',{...value(),coverage:'REFRESH_REQUIRED'}],
  ['truncated',{...value([row()]),total_count:2}],['missing total',{enabled:true,coverage:'COMPLETE_SUPPORTED_SCOPE',items:[]}],
  ['duplicates',value([row(),row()])],['invalid version',value([row('bad',0)])],
  ['invalid active',value([row('bad',1,{active:'true'})])],['invalid id',value([row('')])]
])test(name+' scope resets trust; the next complete read does not announce',()=>{
  const x=fixture();x.controller.observe(value([row()]));assert.equal(x.controller.observe(invalid),0);
  assert.equal(x.controller.observe(value([row('item-a',2)])),0);
  assert.equal(x.controller.observe(value([row('item-a',3)])),1);
});
test('unsupported or invalid interval cannot create a fast retry loop',()=>{
  for(const intervalMs of [0,-1,0.5,NaN,Infinity,2147483648])assert.throws(()=>create({active:()=>true,context:()=>0,refresh:()=>{},intervalMs}),/interval/);
});
test('an explicit test interval remains delayed and owns one timer',async()=>{
  const time=clock();let calls=0;
  const controller=create({active:()=>true,context:()=>0,refresh:()=>{calls++;},intervalMs:11,setTimeout:time.setTimeout,clearTimeout:time.clearTimeout});
  controller.start();await time.advance(10);assert.equal(calls,0);await time.advance(1);assert.equal(calls,1);assert.equal(time.size,1);
});
