import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {runRules} from './sprint15-rules.mjs';

// Actual local API input, not a task/projector call. Auth/provider boundaries
// remain the established synthetic ones; no Beni item or approved flag is sent.
export async function runConnected(o){
  const {BASE,SHOTS,fixture,kind,chromium,external,jsErrors}=o;
  const check=(v,m)=>{if(!v)throw Error('S16 connected '+kind+': '+m);};
  async function request(path,options={}){
    check(path.startsWith('/')&&!path.startsWith('//'),'loopback path');
    const r=await fetch(BASE+path,{...options,headers:{Authorization:'Bearer tok-A',...(options.headers||{})}});
    const body=await r.json();check(r.ok,'API '+path+' '+r.status+' '+JSON.stringify(body));return body;
  }
  let reopened,page,storage,closedProof,question,readyProof;
  try{
    await runRules({...o,gate:'15.14-'+kind,hooks:{
      async intake(){
        storage=await o.context.storageState();await o.browser.close();check(!o.browser.isConnected(),'initial browser closed before new input');
        const before=await request('/__s16/projection-proof');
        const form=new FormData();form.append('files',new Blob([Buffer.from(fixture.s04_pdf_base64,'base64')],{type:'application/pdf'}),'s16-new-'+kind+'.pdf');
        const upload=await request('/api/smart-intake/documents',{method:'POST',body:form});
        const job=upload.rezultati[0].job_id;check(job,'new intake identity');
        await request('/__s04/process',{method:'POST'});
        const status=await request('/api/smart-intake/jobs/'+job);
        if(status.job.status==='awaiting_review')await request('/api/smart-intake/jobs/'+job+'/review/resolve',{method:'POST'});
        const intake=await request('/api/smart-intake/jobs/'+job+'/finalize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({predmet_id:fixture.predmet_id,use_preparation_rules:true})});
        const after=await request('/__s16/projection-proof');
        check(after.business_tasks===before.business_tasks+1,'one real task from resolver');
        const sid=intake.preparation.staging_id;
        question=after.items.find(r=>r.task_id===sid&&r.payload.kind==='clarification');
        check(question&&question.payload.state==='WAITING_INPUT','persisted question before browser/list opens');
        check(after.provider_attempts===before.provider_attempts,'question does not call model');
        closedProof={browser_closed_before_event:true,source:'MANUAL_APPLICATION_INTAKE',simulated_human_intake_review:true,before,after,intake,job};
        await writeFile(join(SHOTS,'closed-browser-projection.json'),JSON.stringify(closedProof,null,2));return intake;
      },
      async beforeOpen(){
        reopened=await chromium.launch({headless:true,downloadsPath:process.env.VX_BROWSER_DOWNLOADS,args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
        const context=await reopened.newContext({storageState:storage,viewport:{width:1440,height:1000},reducedMotion:'reduce'});
        await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==BASE){external.push(u.hostname);return route.abort();}return route.continue();});
        page=await context.newPage();page.setDefaultTimeout(10000);page.on('pageerror',e=>jsErrors.push(String(e)));
        await page.goto(BASE+'/app#/predmeti/'+fixture.predmet_id+'/nacrt');await page.locator('#beni-button').click();
        await page.locator('[data-beni-item="'+question.id+'"][data-state="WAITING_INPUT"]').waitFor();await page.screenshot({path:join(SHOTS,'beni-question-before-workflow.png'),fullPage:true});
        const afterRead=await request('/__s16/projection-proof');check(afterRead.business_tasks===closedProof.after.business_tasks&&afterRead.provider_attempts===closedProof.after.provider_attempts,'opening panel creates no work');
        await page.locator('[data-beni-item="'+question.id+'"] [data-beni-action="primary"]').click();return {page,context,browser:reopened};
      },
      async afterDraft({prepared,draft}){
        await page.locator('#beni-button').click();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();
        readyProof=await request('/api/beni?matter_id='+fixture.predmet_id);
        check(readyProof.items.some(r=>r.task_id===question.task_id&&r.kind==='review'&&r.state==='READY_FOR_REVIEW'),'saved review decision');
        if(kind==='court'){
          check(readyProof.items.some(r=>r.task_id===question.task_id&&r.kind==='delivery'&&r.state==='WAITING_INPUT'),'independent unknown-delivery obligation');
          check(draft.court_notice.rok.krajnji_datum===null&&!draft.court_notice.dostava.izvor,'no fabricated deadline or delivery');
        }
        if(kind==='expert')check(draft.expert_review.radnja==='pregled'&&!draft.expert_review.structured.primedbe.length,'review is not objections');
        await page.screenshot({path:join(SHOTS,'beni-ready-'+kind+'.png'),fullPage:true});await page.locator('#beni-close').click();
      }
    }});
    await page.locator('#beni-button').click();await page.locator('[data-state="STALE"]').waitFor();
    const final=await request('/api/beni?matter_id='+fixture.predmet_id+'&history=true');
    const review=final.items.find(r=>r.task_id===question.task_id&&r.kind==='review');
    check(review.state==='STALE'&&review.source.result_revision===3,'same decision tracks edited revision and changed source');
    check(final.items.find(r=>r.id===question.id).state==='RESOLVED','same question remains resolved');
    await page.screenshot({path:join(SHOTS,'beni-stale-edits-preserved-'+kind+'.png'),fullPage:true});
    check(!external.length&&!jsErrors.length,'no outbound/JS errors');
    await writeFile(join(SHOTS,'beni-connected-proof.json'),JSON.stringify({kind,run_id:fixture.run_id,question_id:question.id,task_id:question.task_id,ready:readyProof,final,no_model_for_beni:true,browser_closed_before_event:true},null,2));
    console.log('PASS S16 '+kind+' actual closed-browser intake -> durable item -> panel -> S14 -> two edits/DOCX -> stale');
  }catch(error){if(page&&!page.isClosed()){await page.screenshot({path:join(SHOTS,'beni-connected-failure.png'),fullPage:true});await writeFile(join(SHOTS,'beni-connected-failure.txt'),await page.locator('body').innerText());}throw error;}
  finally{if(reopened)await reopened.close();await writeFile(join(SHOTS,'reopened-browser-cleanup.json'),JSON.stringify({created:!!reopened,closed:!reopened||!reopened.isConnected()}));}
}
