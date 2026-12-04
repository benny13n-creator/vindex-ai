import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../routers/mailboxes.py',import.meta.url),'utf8');
const script=source.match(/_CALLBACK_SCRIPT = r"""([\s\S]*?)"""/)[1];
const state='A'.repeat(43);
async function exercise(provider,query,{token='synthetic-only-bearer',ok=true,channel=provider==='gmail'?'#':'?'}={}){
  const out={textContent:''},calls=[],erased=[];
  const ctx={URL,URLSearchParams,location:{href:'https://vindex.example.invalid/api/mailboxes/'+provider+'/callback'+channel+query},
    document:{getElementById:()=>out},history:{replaceState:(_a,_b,path)=>erased.push(path)},
    VxSesija:{proveri(){},token(){return token;}},
    VxApi:{send(path,options){calls.push({path,options});return Promise.resolve({ok});}}};
  ctx.window=ctx;
  vm.runInNewContext(script,ctx,{timeout:1000});
  await new Promise(resolve=>setImmediate(resolve));
  return {out,calls,erased};
}
test('realistic Google auxiliary fields are ignored for authority and sent code/state only',async()=>{
  const r=await exercise('gmail','code=synthetic-code&state='+state+'&scope=gmail.readonly&authuser=0&prompt=consent&hd=example.invalid&iss=https%3A%2F%2Faccounts.google.com');
  assert.equal(r.calls.length,1);assert.equal(r.calls[0].path,'/api/mailboxes/gmail/callback');
  assert.deepEqual(JSON.parse(JSON.stringify(r.calls[0].options.telo)),{code:'synthetic-code',state});
  assert.deepEqual(r.erased,['/api/mailboxes/gmail/callback']);
  assert.match(r.out.textContent,/Čitanje pošte još nije pokrenuto/);
});
test('Gmail completes only from a fragment on a clean callback URL',async()=>{
  for(const channel of ['?', '?unexpected=1#']) {
    const r=await exercise('gmail','code=synthetic&state='+state,{channel});
    assert.equal(r.calls.length,0);
    assert.deepEqual(r.erased,['/api/mailboxes/gmail/callback']);
  }
});
test('Microsoft session_state is accepted but not forwarded as identity',async()=>{
  const r=await exercise('microsoft','code=synthetic-code&state='+state+'&session_state=synthetic-session');
  assert.equal(r.calls.length,1);assert.equal(Object.keys(r.calls[0].options.telo).length,2);
});
for(const query of [
  'code=synthetic&state='+state+'&state='+state,
  'code=synthetic&state='+state+'&code=other',
  'code=synthetic&state='+state+'&unknown=1',
  'code=synthetic&state=short',
  'code=synthetic&state='+state+'&error=access_denied',
  'code=synthetic&state='+state+'&scope='+'x'.repeat(4097),
]){
  test('invalid or ambiguous callback cannot trigger a completion POST '+query.slice(0,48),async()=>{
    const r=await exercise('gmail',query);assert.equal(r.calls.length,0);assert.equal(r.erased.length,1);
  });
}
test('explicit consent cancellation is understandable and never posts',async()=>{
  const r=await exercise('gmail','error=access_denied&error_description=private-synthetic-detail&state='+state);
  assert.equal(r.calls.length,0);assert.match(r.out.textContent,/otkazano/);
  assert.doesNotMatch(r.out.textContent,/private-synthetic-detail/);
});
test('missing current session never posts or starts provider IO',async()=>{
  const r=await exercise('gmail','code=synthetic&state='+state,{token:null});
  assert.equal(r.calls.length,0);assert.match(r.out.textContent,/Prijava je potrebna/);
});
test('completion failure remains unconfirmed, without raw provider details',async()=>{
  const r=await exercise('gmail','code=synthetic&state='+state,{ok:false});
  assert.equal(r.calls.length,1);assert.match(r.out.textContent,/nije potvrđeno/);
});
