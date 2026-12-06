import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {webcrypto} from 'node:crypto';
const source=readFileSync(new URL('../src/api.js',import.meta.url),'utf8');
async function run({status=409,reason,path='/api/rokovi/r-1/potvrdi',method='POST',fail=false,body={detail:'PRIVATE RAW ERROR'}}={}){
  let calls=0;
  const window={crypto:webcrypto,location:{origin:'http://127.0.0.1:1'},fetch:async()=>{
    calls++;if(fail)throw Error('transport');
    return new Response(JSON.stringify(body),{status,headers:reason?{'X-Vindex-Source-Reason':reason}:{}});
  }};
  vm.runInNewContext(source,{window,URLSearchParams,FormData,Uint8Array});
  const r=await window.VxApi.send(path,{metod:method,token:'synthetic',telo:{}});
  assert.equal(calls,1);assert.ok(!JSON.stringify(r).includes('PRIVATE RAW ERROR'));
  return r;
}
for(const action of ['potvrdi','ispravi'])for(const [status,reason] of [[409,'SOURCE_WITHDRAWN'],[503,'SOURCE_CHECK_UNAVAILABLE']]){
  test(`${action}: exact source reason ${status}`,async()=>{
    const r=await run({status,reason,path:`/api/rokovi/r-1/${action}`});
    assert.equal(r.greska.kod,reason);assert.equal(r.greska.ishodNepoznat,false);
    assert.match(r.greska.poruka,/Ovaj pokušaj nije zabeležio novu odluku/);
  });
}
for(const c of [
  {reason:'UNKNOWN'}, {reason:'SOURCE_WITHDRAWN',status:503},
  {reason:'SOURCE_CHECK_UNAVAILABLE',status:409}, {status:503}, {},
  {reason:'SOURCE_WITHDRAWN',path:'/api/rokovi/r-1/odbij'},
  {reason:'SOURCE_WITHDRAWN',path:'/api/other'},
  {reason:'SOURCE_WITHDRAWN',method:'PATCH'},
])test(`old/unknown/out-of-contract ${JSON.stringify(c)}`,async()=>{
  const r=await run(c);assert.equal(r.greska.kod,(c.status||409)>=500?'SERVER_ERROR':'CONFLICT');
  assert.equal(r.greska.ishodNepoznat,(c.status||409)>=500);
});
test('lost response is unknown and never retried',async()=>{
  const r=await run({fail:true});assert.equal(r.greska.kod,'OUTCOME_UNKNOWN');assert.equal(r.greska.ishodNepoznat,true);
});
test('idempotency unknown has priority over a source header',async()=>{
  const r=await run({reason:'SOURCE_WITHDRAWN',body:{kod:'IDEMPOTENCY_IN_PROGRESS'}});
  assert.equal(r.greska.kod,'OUTCOME_UNKNOWN');assert.equal(r.greska.ishodNepoznat,true);
});

for(const action of ['potvrdi','ispravi'])test(`S07 exact changed revision ${action}`,async()=>{
  const r=await run({status:409,reason:'SOURCE_CHANGED',path:`/api/rokovi/r-1/${action}`});
  assert.equal(r.greska.kod,'SOURCE_CHANGED');assert.equal(r.greska.ishodNepoznat,false);
});
test('S07 source reason cannot be applied to rejection',async()=>{
  const r=await run({status:409,reason:'SOURCE_CHANGED',path:'/api/rokovi/r-1/odbij'});
  assert.equal(r.greska.kod,'CONFLICT');
});
