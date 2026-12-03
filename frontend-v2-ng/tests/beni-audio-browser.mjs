/* Real app CSP/HTTP/resolver + real HTMLAudio; synthetic ElevenLabs HTTP transport only.
 * This proves controls and decoding, never ElevenLabs sound/pronunciation/billing. */
import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
export async function runAudio(o){
  const {page,context,BASE,SHOTS,AUTH_KEY,external,jsErrors}=o,checks=[],requests=[],previewAtAudio=[];
  const check=(value,label)=>{if(!value)throw Error('HTMLAudio '+label);checks.push(label);};
  async function state(){const r=await page.request.get(BASE+'/__voice/state');check(r.status()===200,'test-only source readback');return r.json();}
  async function control(mode){const r=await page.request.post(BASE+'/__voice/control/'+mode);check(r.status()===200,'test-only '+mode+' acknowledged');}
  const cfg=await state(),token='tok-voice-A';
  await page.addInitScript(()=>{
    window.__audioProbe={nodes:[],events:[],created:[],revoked:[],csp:[]};
    const play=HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play=function(...args){if(!__audioProbe.nodes.includes(this)){const node=__audioProbe.nodes.length;__audioProbe.nodes.push(this);for(const kind of ['playing','pause','ended','error','waiting'])this.addEventListener(kind,()=>__audioProbe.events.push({node,kind,time:this.currentTime}));}return play.apply(this,args);};
    const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
    URL.createObjectURL=function(blob){const u=create(blob);__audioProbe.created.push(u);return u;};URL.revokeObjectURL=function(u){__audioProbe.revoked.push(u);return revoke(u);};
    document.addEventListener('securitypolicyviolation',e=>__audioProbe.csp.push({directive:e.effectiveDirective,blocked:e.blockedURI}));
  });
  await page.evaluate(([key,user])=>{localStorage.setItem(key,JSON.stringify({access_token:'tok-voice-A',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:user}}));VxSesija.proveri();},[AUTH_KEY,cfg.actor_id]);
  page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api/beni/speech/'))requests.push({method:r.method(),path:u.pathname,body:r.postDataJSON()});});
  await page.route('**/api/beni/speech/audio',async route=>{previewAtAudio.push(await page.locator('#beni-voice-preview').textContent());await route.continue();});
  await page.setViewportSize({width:1280,height:900});await page.emulateMedia({reducedMotion:'reduce'});
  await page.goto(BASE+'/app#/predmeti/'+cfg.matter_id+'/nacrt');
  // A hash-only navigation has no HTTP response; reload the actual app to
  // inspect its real middleware CSP rather than accepting a missing header.
  const documentResponse=await page.reload();
  const csp=documentResponse.headers()['content-security-policy']||'';check(/media-src 'self' blob:/.test(csp),'actual app CSP permits same-origin Blob media');
  async function open(){await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').waitFor();await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').waitFor();await page.locator('#beni-title[data-beni-working="false"]').waitFor();}
  async function refresh(){await page.locator('#beni-refresh').click();await page.locator('[data-beni-item="'+cfg.question_item_id+'"]').waitFor();}
  async function inPanelView(selector){return page.locator(selector).evaluate(n=>{const r=n.getBoundingClientRect(),p=n.closest('dialog').getBoundingClientRect();return r.width>0&&r.height>0&&r.top>=p.top&&r.bottom<=p.bottom&&r.left>=p.left&&r.right<=p.right;});}
  function speak(){return page.locator('[data-beni-speak="'+cfg.question_item_id+'"]');}
  async function start(keyboard=false){if(keyboard){await speak().focus();await page.keyboard.press('Enter');}else await speak().click();await page.locator('#beni-voice[data-phase="playing"]').waitFor();await page.waitForFunction(()=>__audioProbe.nodes.at(-1).currentTime>0.05);}
  await open();check(await page.locator('#beni-button').count()===1&&await page.locator('#beni-panel').count()===1,'one existing trigger and panel');check(requests.length===0&&(await state()).provider_calls.length===0,'no prepare/provider/autoplay on load or open');
  await control('deny');const denied=page.waitForResponse(r=>r.url().endsWith('/api/beni/speech/prepare'));await speak().click();check((await denied).status()===403,'real server default-deny');await page.locator('#beni-voice[data-phase="error"]').waitFor();await speak().waitFor();check((await state()).provider_calls.length===0,'default-deny made no ElevenLabs transport call');check(await speak().isVisible(),'fresh authorized text list remains available when TTS is unapproved');await control('allow');await refresh();
  const audioResponse=page.waitForResponse(r=>r.url().endsWith('/api/beni/speech/audio'));await start(true);const audio=await audioResponse;
  const audioHTTP={status:audio.status(),content_type:audio.headers()['content-type'],cache_control:audio.headers()['cache-control'],pragma:audio.headers().pragma,vary:audio.headers().vary};console.log('AUDIO_HTTP_PROOF '+JSON.stringify(audioHTTP));
  check(audioHTTP.status===200&&audioHTTP.content_type.startsWith('audio/wav')&&audioHTTP.cache_control==='private, no-store'&&audioHTTP.pragma==='no-cache'&&audioHTTP.vary.split(',').map(s=>s.trim()).includes('Authorization'),'real audio HTTP WAV/private-no-store/Authorization');
  const firstPlanResponse=await page.request.post(BASE+'/api/beni/speech/prepare',{headers:{Authorization:'Bearer '+token},data:{kind:'item',reference_id:cfg.question_item_id,expected_revision:requests.find(r=>r.path.endsWith('/prepare')&&r.body.reference_id===cfg.question_item_id).body.expected_revision}});check(firstPlanResponse.status()===200,'independent real prepare readback');const plan=await firstPlanResponse.json();
  check(plan.provider==='elevenlabs'&&plan.model==='eleven_v4'&&plan.region==='standard'&&plan.endpoint==='api.elevenlabs.io'&&plan.locale==='sr'&&plan.voice==='6WwXjDDEMyNmFG95zycZ','exact ElevenLabs provider model endpoint locale and voice manifest');
  check((await page.locator('#beni-voice').textContent()).includes('ElevenLabs · cloud obrada'),'literal ElevenLabs cloud caption');
  check(await page.locator('#beni-voice-preview').textContent()===plan.text&&previewAtAudio[0]===plan.text,'exact authorized preview precedes provider request');
  check((await page.locator('#beni-voice-preview').evaluate(n=>n.previousElementSibling.textContent)).includes('stavka, verzija '+plan.revision),'item caption identifies projection version');
  check(await page.locator('#beni-title').getAttribute('data-beni-speaking')==='true','actual playing event drives speaking pose');check(await page.locator('#beni-title svg *').evaluateAll(ns=>ns.flatMap(n=>n.getAnimations()).length)===0,'reduced-motion audio remains static');
  await page.screenshot({path:join(SHOTS,'audio-desktop-real-app.png'),fullPage:true});
  await page.locator('#beni-voice-pause').focus();await page.keyboard.press('Space');await page.locator('#beni-voice[data-phase="paused"]').waitFor();const paused=await page.evaluate(()=>__audioProbe.nodes.at(-1).currentTime),calls=(await state()).provider_calls.length;
  check(await page.evaluate(()=>__audioProbe.nodes.at(-1).paused),'keyboard Pause stopped native media');check(await page.evaluate(()=>__audioProbe.nodes.at(-1).currentTime)===paused,'paused position retained');await page.locator('#beni-voice-resume').focus();await page.keyboard.press('Enter');await page.locator('#beni-voice[data-phase="playing"]').waitFor();await page.waitForFunction(t=>__audioProbe.nodes.at(-1).currentTime>t,paused);check((await state()).provider_calls.length===calls,'keyboard resume rechecked without repeated provider/audio call');
  await page.locator('#beni-voice-stop').click();check(await page.locator('#beni-voice').getAttribute('data-phase')==='idle','Stop ends playback');check(await page.evaluate(()=>__audioProbe.nodes.every(n=>n.paused&&!n.getAttribute('src'))&&__audioProbe.created.length===__audioProbe.revoked.length),'Stop detached media and revoked Blob');
  await start();await page.locator('#beni-voice-pause').click();await control('source-change');await page.locator('#beni-voice-resume').click();await page.locator('#beni-voice[data-phase="error"]').waitFor();check(await page.locator('#beni-voice-preview').textContent()==='','unchanged text with changed source cannot resume');await control('source-restore');await refresh();
  await start();await page.locator('#beni-voice-pause').click();await control('revoke');await page.locator('#beni-voice[data-phase="error"]').waitFor({timeout:13000});check(await page.locator('#beni-list').textContent()===''&&await page.locator('#beni-voice-preview').textContent()==='','foreground revoke stops paused audio and clears old context');check(await page.evaluate(()=>__audioProbe.nodes.every(n=>n.paused&&!n.getAttribute('src'))),'revoke discards audio');await control('restore');await refresh();
  await control('provider-error');await page.setViewportSize({width:1280,height:480});await speak().scrollIntoViewIfNeeded();
  check(await inPanelView('#beni-voice-status')&&await inPanelView('#beni-voice-stop'),'docked speech status and controls stay visible before the card action at1280x480');
  const errorRequestStart=requests.length,errorProviderStart=(await state()).provider_calls.length,failedAudio=page.waitForResponse(r=>r.url().endsWith('/api/beni/speech/audio'));
  await speak().click();check((await failedAudio).status()===503,'real adapter provider error reached UI');await page.locator('#beni-voice[data-phase="error"]').waitFor();await speak().waitFor();check(await page.locator('#beni-title').getAttribute('data-beni-speaking')==='false','provider error never claims speaking');check(await speak().isVisible(),'fresh authorized text list remains available on provider503');
  check(await page.locator('#beni-voice-status').textContent()==='Govor nije potvrđen. Tekst ostaje dostupan.','503 leaves an explicit speech error instead of an unchanged card alone');
  check(await page.locator('#beni-voice-status').evaluate(n=>n===document.activeElement&&n.tabIndex===-1),'explicit read focuses the existing voice status without adding a Tab stop');
  check(await inPanelView('#beni-voice-status')&&await inPanelView('#beni-voice-stop'),'speech error and existing controls are inside the panel viewport after the card click');
  const errorAudioRequests=requests.slice(errorRequestStart).filter(r=>r.path.endsWith('/audio'));
  check(errorAudioRequests.length===1&&errorAudioRequests[0].body.kind==='item'&&errorAudioRequests[0].body.reference_id===cfg.question_item_id&&(await state()).provider_calls.length===errorProviderStart+1,'one selected Pročitaj click makes exactly one provider-double call without retry');
  const audio503Visibility={width:1280,height:480,docked_controls_visible_before_click:true,error_visible:true,focused_status:true,provider_double_calls:1,audio_requests:1};
  await page.screenshot({path:join(SHOTS,'audio-error-visible.png'),fullPage:true});await page.setViewportSize({width:1280,height:900});await control('provider-ok');await refresh();
  await start();await page.evaluate(id=>{location.hash='#/predmeti/'+id+'/nacrt';},cfg.other_matter_id);await page.locator('#beni-title[data-beni-working="false"]').waitFor();check(await page.locator('#beni-voice-preview').textContent()===''&&await page.locator('[data-beni-item]').count()===0,'actual A to B route clears voice and cards');check(await page.evaluate(()=>__audioProbe.nodes.every(n=>n.paused&&!n.getAttribute('src'))),'route change stops actual media');
  await control('long-draft');Object.assign(cfg,await state());
  await page.evaluate(id=>{location.hash='#/predmeti/'+id+'/nacrt';},cfg.matter_id);await page.locator('[data-beni-item="'+cfg.review_item_id+'"] [data-beni-action="primary"]').click();await page.locator('#nc-tekst').waitFor();const saved=await page.locator('#nc-tekst').inputValue(),unsaved=saved+'\nUNSAVED HTMLAudio; sačuvati editor.';await page.locator('#nc-tekst').fill(unsaved);await open();
  // Frozen literal oracle is independent of the resolver's segment output.
  // Real native media ends both 20s tone files; no manual ended dispatch,
  // time jump, playback-speed override or claim about synthesized speech.
  const longText=[
    'SYNTHETIC višedeoni nacrt za proveru redosleda.',
    'Prva rečenica ostaje na početku i ne sme biti preskočena.',
    'Rok nije potvrđen. Dokument nije poslat i nacrt nije odobren.',
    'Advokat proverava sadržaj pre bilo kakve dalje radnje.',
    'Drugi pasus sadrži č, ć, š, ž i đ bez promene izvornog teksta.',
    'Predmet i sačuvana revizija moraju ostati isti tokom čitanja.',
    'Ovo je sintetički tekst; ne opisuje stvarnog klijenta ili postupak.',
    'Završna rečenica mora biti uključena samo jednom.',
  ].join('\n'),sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
  check(saved===longText&&Array.from(saved).length===465,'real application edit saved the frozen multi-segment draft');
  const longRead=await page.request.post(BASE+'/api/beni/speech/prepare',{headers:{Authorization:'Bearer '+token},data:{kind:'draft',reference_id:cfg.draft_id,expected_revision:cfg.draft_revision}});check(longRead.status()===200,'new synthetic saved revision passes actual resolver and explicit grant');const longPlan=await longRead.json();
  check(longPlan.text===longText&&longPlan.text_sha256===sha(longText)&&longPlan.revision===cfg.draft_revision,'long preview has exact saved text hash and revision');
  check(longPlan.segments.length===2&&longPlan.segments.every((part,i)=>part.index===i&&Array.from(part.text).length<=400)&&longPlan.segments.map(part=>part.text).join('')===longText,'two actual resolver segments preserve every source character once');
  const longRequestStart=requests.length,longProviderStart=(await state()).provider_calls.length,firstNode=await page.evaluate(()=>__audioProbe.nodes.length);
  await page.locator('[data-beni-speak-draft="'+cfg.draft_id+'"]').click();await page.locator('#beni-voice[data-phase="playing"]').waitFor();check(await page.locator('#beni-voice-preview').textContent()===saved,'draft voice uses exact saved text, never unsaved DOM text');
  check((await page.locator('#beni-voice-preview').evaluate(n=>n.previousElementSibling.textContent)).includes('sačuvani nacrt, revizija '+cfg.draft_revision),'draft caption identifies saved draft revision');
  await page.waitForFunction(index=>__audioProbe.events.some(event=>event.node===index&&event.kind==='ended'),firstNode,{timeout:25000});
  await page.waitForFunction(index=>__audioProbe.nodes.length===index+2&&__audioProbe.nodes[index+1].currentTime>0.05,firstNode);
  check(await page.locator('#beni-voice').getAttribute('data-phase')==='playing'&&await page.locator('#beni-voice-status').textContent()!=='Čitanje je završeno.','first native ended advances to second playing without premature completion');
  check(await page.locator('#beni-voice-preview').textContent()===longText,'second segment retains the complete unchanged preview');
  await page.screenshot({path:join(SHOTS,'audio-multisegment-second-active.png'),fullPage:true});
  await page.waitForFunction(index=>__audioProbe.events.some(event=>event.node===index+1&&event.kind==='ended'),firstNode,{timeout:25000});
  await page.locator('#beni-voice[data-phase="idle"]').waitFor();check(await page.locator('#beni-voice-status').textContent()==='Čitanje je završeno.','completion follows the last actual native ended event');
  const longRequests=requests.slice(longRequestStart),longAudio=longRequests.filter(r=>r.path.endsWith('/audio')),longAfter=await state(),longProvider=longAfter.provider_calls.slice(longProviderStart);
  check(JSON.stringify(longAudio.map(r=>r.body.segment_index))==='[0,1]','only segment zero then segment one are requested once');
  const firstRequest=longRequests.findIndex(r=>r.path.endsWith('/audio')),lastRequest=longRequests.findLastIndex(r=>r.path.endsWith('/audio'));
  check(firstRequest>0&&longRequests.slice(0,firstRequest).some(r=>r.path.endsWith('/prepare'))&&longRequests.slice(firstRequest+1,lastRequest).some(r=>r.path.endsWith('/prepare')),'actual prepare checks precede first and following segment');
  check(longAudio.every(r=>r.body.kind==='draft'&&r.body.reference_id===cfg.draft_id&&r.body.expected_revision===cfg.draft_revision&&r.body.expected_text_sha256===longPlan.text_sha256&&r.body.expected_source_fence_sha256===longPlan.source_fence_sha256),'all segment requests retain exact draft revision text and source fence');
  check(longProvider.length===2&&longProvider.every((call,i)=>call.text_sha256===sha(longPlan.segments[i].text)),'provider double receives both complete ordered source segments without omission or duplication');
  check(await page.evaluate(index=>__audioProbe.nodes.slice(index).length===2&&__audioProbe.nodes.slice(index).every(n=>n.paused&&!n.getAttribute('src')),firstNode),'completion disposes both native media sources');
  const longInterruptionStart=requests.length,longInterruptProviders=longAfter.provider_calls.length;
  await page.locator('[data-beni-speak-draft="'+cfg.draft_id+'"]').click();await page.locator('#beni-voice[data-phase="playing"]').waitFor();await control('revoke');await page.locator('#beni-voice[data-phase="error"]').waitFor({timeout:13000});
  check(await page.locator('#beni-voice-preview').textContent()===''&&await page.locator('#beni-list').textContent()==='','observed revoke clears multi-segment preview and authorized context');
  check(JSON.stringify(requests.slice(longInterruptionStart).filter(r=>r.path.endsWith('/audio')).map(r=>r.body.segment_index))==='[0]'&&(await state()).provider_calls.length===longInterruptProviders+1,'revoke during the first native segment prevents requesting the remaining segment');
  check(await page.evaluate(()=>__audioProbe.nodes.every(n=>n.paused&&!n.getAttribute('src'))),'multi-segment revoke detaches every native source');
  const multiSegment={class:'REAL_HTMLAUDIO_AND_SERVER_RESOLVER_SYNTHETIC_TONE_ONLY',quality:'NOT_TESTED',text_sha256:longPlan.text_sha256,characters:465,revision:cfg.draft_revision,segments:longPlan.segments.map(p=>({index:p.index,text_sha256:sha(p.text),characters:Array.from(p.text).length})),requests:longRequests,provider_calls:longProvider,native_nodes:[firstNode,firstNode+1],revoke_prevented_segment_one:true};
  await control('restore');await refresh();await page.locator('[data-beni-speak-draft="'+cfg.draft_id+'"]').click();await page.locator('#beni-voice[data-phase="playing"]').waitFor();
  await page.setViewportSize({width:390,height:844});check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390 no horizontal overflow');await page.screenshot({path:join(SHOTS,'audio-390-real-panel.png'),fullPage:true});
  await page.locator('#beni-scroll').evaluate(n=>{n.scrollTop=0;});await page.screenshot({path:join(SHOTS,'audio-390-panel-top.png'),fullPage:true});
  await page.keyboard.press('Escape');await page.locator('#beni-panel').waitFor({state:'hidden'});check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'Escape focus restored');check(await page.locator('#nc-tekst').inputValue()===unsaved,'panel/audio preserves unsaved editor');check(await page.locator('#beni-voice-preview').textContent()==='','close clears voice preview');
  const savedRead=await page.request.get(BASE+'/api/staging/'+cfg.draft_id,{headers:{Authorization:'Bearer '+token}});check(savedRead.status()===200&&(await savedRead.json()).tekst===saved,'no hidden draft save');
  await open();await start();await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide')));check(await page.locator('#beni-voice').getAttribute('data-phase')==='idle','controlled pagehide stops audio');
  const callsBeforeRestore=(await state()).provider_calls.length;await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));await speak().waitFor();check(await page.locator('#beni-voice').getAttribute('data-phase')==='idle'&&(await state()).provider_calls.length===callsBeforeRestore,'persisted pageshow reloads authorized text without automatic audio');
  await start();await page.evaluate(([key,user])=>{localStorage.setItem(key,JSON.stringify({access_token:'tok-voice-B',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:user}}));VxSesija.proveri();},[AUTH_KEY,cfg.other_actor_id]);await page.waitForFunction(()=>VxSesija.stanje().korisnik==='22222222-2222-4222-8222-222222222222');check(await page.locator('#beni-voice-preview').textContent()===''&&await page.locator('#beni-list').textContent()==='','session A to B clears old preview/cards');check(await page.evaluate(()=>__audioProbe.nodes.every(n=>n.paused&&!n.getAttribute('src'))),'session switch stops actual media');
  const final=await state(),probe=await page.evaluate(()=>({events:__audioProbe.events,csp:__audioProbe.csp,created:__audioProbe.created.length,revoked:__audioProbe.revoked.length}));check(final.staging_rows_now===final.staging_rows_before,'speech did not create or mutate business jobs');check(!final.external_attempts.length&&!external.length&&!jsErrors.length&&!probe.csp.length,'no external egress, JS error or CSP violation');check(probe.created===probe.revoked,'all audio Blob URLs disposed');
  await writeFile(join(SHOTS,'audio-browser-proof.json'),JSON.stringify({class:final.class,eleven_quality:'NOT_TESTED_SYNTHETIC_TONE_ONLY',browser:await o.browser.version(),widths:[1280,390],headless:true,csp,audioHTTP,audio503Visibility,checks,requests,plan,multiSegment,previewAtAudio,final,probe},null,2));console.log('PASS HTMLAudio actual app CSP/server handlers/resolver, synthetic ElevenLabs transport, lossless multi-segment completion/revoke, visible provider error, controls/context/editor/390; NOT ElevenLabs sound quality');
}
