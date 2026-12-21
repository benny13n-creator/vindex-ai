import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
const {chromium}=createRequire(new URL('../../frontend-v2-ng/package.json',import.meta.url))('playwright');
for(const trusted of [false,true]) {
 const browser=await chromium.launch({channel:'chromium',args:trusted?['--unsafely-treat-insecure-origin-as-secure=http://app:8000,http://api-gw:8000']:[]});
 try {
  const page=await browser.newPage();let requests=0;
  await page.route('**/*',r=>{assert.equal(r.request().url(),'http://app:8000/');requests++;return r.fulfill({contentType:'text/html',body:'<title>SYNTHETIC LAB</title>'});});
  await page.goto('http://app:8000/');
  const result=await page.evaluate(async()=>({secure:window.isSecureContext,hash:crypto.subtle?Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode('B4')))).map(x=>x.toString(16).padStart(2,'0')).join(''):null}));
  assert.equal(result.secure,trusted);
  assert.equal(result.hash,trusted?createHash('sha256').update('B4').digest('hex'):null);
  assert.equal(requests,1);
  console.log(trusted?'GREEN private LAB origin: real SHA256 available':'RED private HTTP origin: WebCrypto unavailable');
 } finally {await browser.close();}
}
