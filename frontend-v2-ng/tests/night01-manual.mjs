// Loopback-only synthetic UI launcher; never mounts routes in the Vindex API.
import {start} from './fixtures/night01-intake.mjs';
import {execFileSync} from 'node:child_process';
import {writeFile,mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';
const home=fileURLToPath(new URL('../../../',import.meta.url)),repo=fileURLToPath(new URL('../../',import.meta.url));
const f=await start({sources:true,manual:true});
const path=home+'runtime/manual-'+randomUUID();await mkdir(path,{recursive:true});
const url='http://127.0.0.1:'+f.port+'/api/__night01';
const git=(...args)=>execFileSync('git',args,{cwd:repo,encoding:'utf8'}).trim();
await writeFile(path+'/manifest.json',JSON.stringify({kind:'SYNTHETIC_HTTP_AUTH_DB_DOUBLE',url,pid:process.pid,head:git('rev-parse','HEAD'),tree:git('rev-parse','HEAD^{tree}'),dirty:git('status','--porcelain').length>0,external_transport:"LOCAL_DOUBLE_ONLY_NO_PROVIDER_CLIENT",production:false},null,2));
console.log('LOCAL_SYNTHETIC_READY '+url);console.log('MANIFEST '+path+'/manifest.json');console.log('Ctrl+C stops only this fixture. Restart creates clean synthetic memory; no existing demo is reset.');
let closed=false;async function stop(){if(closed)return;closed=true;await f.zatvori();process.exit(0);}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
if(process.argv.includes('--check')){
 const {chromium}=await import('playwright');const b=await chromium.launch(),c=await b.newContext();const outside=[];
 await c.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
 try{const p=await c.newPage();await p.goto(url);await p.click('#enter-a');await p.locator('#pd-forma').waitFor();if(outside.length)throw Error('EXTERNAL_REQUEST');console.log('MANUAL_ENTRY_BROWSER_PASS');}
 finally{await c.close();await b.close();await stop();}
}
