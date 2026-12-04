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
test('Gmail ignores a bounded extension in a code response and sends only code and state',async()=>{
  const r=await exercise('gmail','state='+state+'&code=4%2Fsynthetic-code&provider_hint=v%201&new.field=private-synthetic-value');
  assert.equal(r.calls.length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(r.calls[0].options.telo)),{state,code:'4/synthetic-code'});
  assert.deepEqual(r.erased,['/api/mailboxes/gmail/callback']);
  assert.doesNotMatch(r.out.textContent,/provider_hint|private-synthetic-value/);
});
test('Gmail reports the wrong return channel without forwarding or displaying its contents',async()=>{
  for(const channel of ['?', '?unexpected=1#']) {
    const r=await exercise('gmail','code=synthetic&state='+state,{channel});
    assert.equal(r.calls.length,0);
    assert.deepEqual(r.erased,['/api/mailboxes/gmail/callback']);
    assert.match(r.out.textContent,/izvan očekivanog dela/);
    assert.doesNotMatch(r.out.textContent,/unexpected|synthetic/);
  }
});
test('reopening the cleared Gmail return directs the user to check existing connections',async()=>{
  const r=await exercise('gmail','',{channel:''});
  assert.equal(r.calls.length,0);
  assert.match(r.out.textContent,/više nema Google odgovora/);
  assert.match(r.out.textContent,/osvežite veze/);
});
test('Microsoft session_state is accepted but not forwarded as identity',async()=>{
  const r=await exercise('microsoft','code=synthetic-code&state='+state+'&session_state=synthetic-session');
  assert.equal(r.calls.length,1);assert.equal(Object.keys(r.calls[0].options.telo).length,2);
});
test('Microsoft still rejects extension fields',async()=>{
  const r=await exercise('microsoft','code=synthetic&state='+state+'&provider_hint=synthetic');
  assert.equal(r.calls.length,0);
  assert.match(r.out.textContent,/Povezivanje nije potvrđeno/);
});
test('Google rejects credentials, error metadata and ambiguous names in a success response',async()=>{
  for(const field of ['access_token','id_token','refresh_token','token_type','expires_in','response',
    'client_secret','code_verifier','authorization_code','error_uri','error_description','Code']){
    const r=await exercise('gmail','code=synthetic&state='+state+'&'+field+'=private-synthetic-detail');
    assert.equal(r.calls.length,0,field);
    assert.match(r.out.textContent,/neočekivan oblik/,field);
    assert.doesNotMatch(r.out.textContent,/private-synthetic-detail/);
  }
});
test('Google bounds extension count, key and value size, encoding and aggregate length',async()=>{
  for(const extra of [
    'provider_hi%ZZ=1','provider_hint=prefix%FF','provider_hint=private%0Avalue',
    'Provider_hint=1&provider_hint=2','x'.repeat(65)+'=1','provider_hint='+'x'.repeat(4097),
    new URLSearchParams(Array.from({length:31},(_,i)=>['field'+i,'value'])).toString(),
    new URLSearchParams(Array.from({length:5},(_,i)=>['field'+i,'x'.repeat(4096)])).toString(),
  ]){
    const r=await exercise('gmail','code=synthetic&state='+state+'&'+extra);
    assert.equal(r.calls.length,0);
    assert.match(r.out.textContent,/neočekivan oblik/);
  }
});
test('Google extensions do not make missing authority, malformed codes or cancellation valid',async()=>{
  for(const query of ['provider_hint=one','code=synthetic&provider_hint=one',
    'state='+state+'&provider_hint=one','code=with%20space&state='+state+'&provider_hint=one',
    'code=&error=access_denied&state='+state,'error=access_denied&provider_hint=one']){
    const r=await exercise('gmail',query);
    assert.equal(r.calls.length,0);
    assert.match(r.out.textContent,/neočekivan oblik/);
  }
});
for(const query of [
  'code=synthetic&state='+state+'&state='+state,
  'code=synthetic&state='+state+'&code=other',
  'code=synthetic&state='+state+'&provider_hint=one&provider_hint=two',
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
