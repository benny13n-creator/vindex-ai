/* Fixed speech budget outcomes; no real provider, credentials or audio. */
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const source=readFileSync(new URL('../src/api.js',import.meta.url),'utf8');
function boundary(status, code, type='application/json') {
  const calls=[];
  let bodyReads=0;
  const window={fetch:async(url, options)=>{
    calls.push({url,options});
    return {ok:status===200,status,headers:{get(name){
      if(name.toLowerCase()==='x-vindex-speech-error')return code;
      if(name.toLowerCase()==='content-type')return type;
      return null;
    }},async text(){bodyReads++;throw Error('Private error body must not be read');},
      async json(){bodyReads++;throw Error('Private error body must not be read');},
      async blob(){bodyReads++;return new Blob(['RIFF'],{type});}};
  }};
  vm.runInNewContext(source,{window,URLSearchParams});
  return {api:window.VxApi,calls,get bodyReads(){return bodyReads;}};
}
const options={token:'synthetic-test-token',tip:'audio/wav',telo:{kind:'item',reference_id:'11111111-1111-4111-8111-111111111111',expected_revision:2}};

for(const [status,code] of [[429,'SPEECH_MONTHLY_BUDGET_EXHAUSTED'],[503,'SPEECH_BUDGET_UNAVAILABLE']]) {
  test('speech download preserves '+code+' without exposing an error body',async()=>{
    const x=boundary(status,code);
    const result=await x.api.preuzmi('/api/beni/speech/audio',options);
    assert.equal(result.ok,false);assert.equal(result.status,status);assert.equal(result.greska.kod,code);
    assert.equal(x.bodyReads,0);assert.equal(x.calls.length,1);
    assert.equal(x.calls[0].options.credentials,'omit');assert.equal(x.calls[0].options.cache,'no-store');
    assert.equal(x.calls[0].options.headers.Authorization,'Bearer synthetic-test-token');
  });
}
for(const [status,header,expected] of [
  [429,'arbitrary-provider-detail','RATE_LIMITED'],
  [429,'SPEECH_BUDGET_UNAVAILABLE','RATE_LIMITED'],
  [503,'SPEECH_MONTHLY_BUDGET_EXHAUSTED','SERVER_ERROR'],
  [401,'SPEECH_MONTHLY_BUDGET_EXHAUSTED','AUTH_REQUIRED'],
])test('unrelated or mismatched speech failure remains '+expected,async()=>{
  const x=boundary(status,header);const r=await x.api.preuzmi('/api/beni/speech/audio',options);
  assert.equal(r.greska.kod,expected);assert.equal(x.bodyReads,0);assert.equal(x.calls.length,1);
  assert.equal(JSON.stringify(r).includes('arbitrary-provider-detail'),false);
});
test('a DOCX failure cannot become a speech-budget outcome',async()=>{
  const x=boundary(429,'SPEECH_MONTHLY_BUDGET_EXHAUSTED');
  const r=await x.api.preuzmi('/api/agents/draft/docx',{...options,tip:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'});
  assert.equal(r.greska.kod,'RATE_LIMITED');assert.equal(x.bodyReads,0);
});
test('a GET failure cannot become the POST speech-budget outcome',async()=>{
  const x=boundary(429,'SPEECH_MONTHLY_BUDGET_EXHAUSTED');
  const r=await x.api.preuzmi('/api/beni/speech/audio',{...options,metod:'GET'});
  assert.equal(r.greska.kod,'RATE_LIMITED');assert.equal(x.bodyReads,0);
});
test('a successful WAV remains the ordinary authenticated file response',async()=>{
  const x=boundary(200,null,'audio/wav');const r=await x.api.preuzmi('/api/beni/speech/audio',options);
  assert.equal(r.ok,true);assert.equal(r.blob.type,'audio/wav');assert.equal(r.blob.size,4);
  assert.equal(x.calls.length,1);assert.equal(x.bodyReads,1);
});
