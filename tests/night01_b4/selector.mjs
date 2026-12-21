import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const {chromium}=createRequire(new URL('../../frontend-v2-ng/package.json',import.meta.url))('playwright');
const browser=await chromium.launch();
try {
 const page=await browser.newPage(); let outgoing=0;
 await page.route('**/*',r=>{outgoing++; return r.abort();});
 await page.setContent('<dd class="intake__value" data-polje="court"><button>Prikaži stranu 2 originala</button><button>Ispravi / potvrdi polje</button></dd><dd class="intake__value" data-polje="plaintiff"><button>Prikaži stranu 2 originala</button><button>Ispravi / potvrdi polje</button></dd>');
 await page.evaluate(()=>{window.clicked=[];document.querySelectorAll('button').forEach(b=>b.onclick=()=>window.clicked.push(b.parentElement.dataset.polje));});
 const old=page.getByRole('button',{name:'Prikaži stranu 2 originala',exact:true});
 assert.equal(await old.count(),2);
 await assert.rejects(old.click({timeout:2000}),/strict mode violation/);
 assert.deepEqual(await page.evaluate(()=>window.clicked),[]);
 const row=page.locator('.intake__value[data-polje=court]');
 await row.getByRole('button',{name:'Prikaži stranu 2 originala',exact:true}).click();
 assert.deepEqual(await page.evaluate(()=>window.clicked),['court']);
 await assert.rejects(row.getByRole('button').click({timeout:2000}),/strict mode violation/);
 await row.getByRole('button',{name:'Ispravi / potvrdi polje',exact:true}).click();
 assert.deepEqual(await page.evaluate(()=>window.clicked),['court','court']);
 assert.equal(outgoing,0);
 console.log('PASS: old global selector RED (strict ambiguity); field-scoped selector GREEN; exact court target, zero external requests. Synthetic DOM only.');
} finally {await browser.close();}
