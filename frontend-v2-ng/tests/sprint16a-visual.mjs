import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {runRules,addManual} from './sprint15-rules.mjs';
import {readReferenceGeometry} from './sprint17-living-sheet.mjs';
export async function runVisual(o){
  if(o.gate==='16A.4'||o.gate==='16A.4-sequence')return runStates(o);
  if(o.gate==='16A.5')return runMotion(o);
  if(o.gate==='16A.6')return runIntegration(o);
  if(o.gate==='16A.7')return runScopes(o);
  if(o.gate==='16A.8')return runAccessibility(o);
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A '+m);};
  await page.goto(BASE+'/app');await page.locator('#beni-button .beni-mark[data-beni-asset-status="ready"]').waitFor({state:'visible'});
  check(await page.locator('#beni-button').count()===1&&await page.locator('#beni-panel').count()===1,'one existing trigger and panel');
  await page.locator('#beni-button').screenshot({path:join(SHOTS,'trigger-small.png')});
  await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').waitFor();await page.locator('#beni-title').screenshot({path:join(SHOTS,'header-small.png')});
  await page.evaluate(()=>{
    const box=document.createElement('section');box.className='beni-component-preview';box.id='s16a-geometry';box.style.cssText='position:fixed;inset:100px auto auto 260px;background:#171a1b;color:#f2e9d8;padding:24px;z-index:100000;display:flex;align-items:center;gap:32px';
    box.append(document.createTextNode('KOMPONENTNA PROVERA REFERENTNOG LIKA'));
    [20,24,64].forEach(size=>{const svg=VxBeniIdentity.mark(document,size);svg.id='beni-preview-'+size;box.append(svg);});document.querySelector('#beni-panel').append(box);
  });
  const geometry=await readReferenceGeometry(page,[20,24,64].map(size=>'#beni-preview-'+size));
  check(geometry.every(x=>x.image.count===1&&x.image.masterCount===2&&x.image.layerCount===2&&x.image.tag==='image'&&x.image.naturalWidth===1086&&x.image.naturalHeight===1448&&x.eyes.count===2&&x.frontEllipseCount===0&&x.extraFeatures===0&&x.asset==='living-sheet'&&x.artwork==='upright-v2'&&x.status==='ready'&&x.decorative==='true'),'decoded selected upright paper with two original capsule paths and fixed listening master, no ellipse approximation');
  check(geometry.every(x=>x.image.clipRef==='url(#'+x.clip.id+')'&&x.paintBox.x>=0&&x.paintBox.y>=0&&x.paintBox.x+x.paintBox.width<=32&&x.paintBox.y+x.paintBox.height<=40&&x.contact.count===1),'bitmap clip and actual capsule/contact paint stay inside the viewBox');
  check(geometry.every(x=>JSON.stringify(x.eyes.paths)===JSON.stringify(geometry[0].eyes.paths)&&x.clip.d===geometry[0].clip.d&&x.image.url===geometry[0].image.url),'one reference texture and exact capsule/clip geometry across sizes');
  await writeFile(join(SHOTS,'geometry-readback.json'),JSON.stringify(geometry,null,2));
  check(geometry.every((x,i)=>x.pixels.width===[20,24,64][i]&&x.pixels.height===[25,30,80][i]),'actual rendered dimensions, not only SVG attributes');
  await page.locator('#s16a-geometry').screenshot({path:join(SHOTS,'component-silhouette-sizes.png')});await page.locator('#s16a-geometry').evaluate(n=>n.remove());
  await page.screenshot({path:join(SHOTS,'app-existing-panel.png'),fullPage:true});await page.keyboard.press('Escape');
  await page.locator('#beni-button[aria-expanded="false"]').waitFor(); // The real queued close handler acknowledged completion.
  check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'focus returned');
  check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');
  await writeFile(join(SHOTS,'visual-proof.json'),JSON.stringify({gate:o.gate,geometry,application_integration:true,isolated_geometry_only:true,one_trigger:true},null,2));console.log('PASS 16A real existing trigger/header vector, geometry sizes, panel and focus');
}

async function runAccessibility(o){
  const {page,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A accessibility '+m);};await runVisual({...o,gate:'16A.3'});
  // Stay inside the real page's tab order: the floating trigger can be
  // its last tab stop, so forward-Tab first may move to browser chrome.
  const focusSnapshot=()=>page.evaluate(()=>{const n=document.activeElement;return {tag:n?.tagName,id:n?.id||'',inDocument:!!n&&document.contains(n),body:n===document.body,trigger:n===document.querySelector('#beni-button'),visible:!!n&&n.matches(':focus-visible')};});
  await page.locator('#beni-button').focus();const keyboardTrace={before:await focusSnapshot()};
  await page.keyboard.press('Shift+Tab');keyboardTrace.middle=await focusSnapshot();
  await page.keyboard.press('Tab');keyboardTrace.after=await focusSnapshot();
  console.log('A11Y_KEYBOARD_OBSERVATION '+JSON.stringify(keyboardTrace));
  await writeFile(join(SHOTS,'keyboard-trace.json'),JSON.stringify(keyboardTrace,null,2));
  check(keyboardTrace.middle.inDocument&&!keyboardTrace.middle.body&&!keyboardTrace.middle.trigger,'keyboard reaches an existing preceding page control');
  check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement&&n.matches(':focus-visible')),'visible keyboard focus');
  const colors=await page.locator('#beni-button').evaluate(n=>{const s=getComputedStyle(n);return {ink:s.color,mark:getComputedStyle(n.querySelector('svg')).fill,eyes:getComputedStyle(n.querySelector('.beni-sheet-eyes')).fill,background:s.backgroundColor,brass:s.getPropertyValue('--beni-brass').trim(),focus:s.outlineColor,outline:s.outlineWidth,style:s.outlineStyle};});
  const reference=await readReferenceGeometry(page,['#beni-button .beni-mark']);
  const paperColors=reference[0].paperCompositedSamples.map(p=>'rgb('+p.r+','+p.g+','+p.b+')');colors.paper=paperColors;colors.paperRaw=reference[0].paperSamples;colors.paperBackdrop=reference[0].paperBackdrop;
  function rgb(c){return c.startsWith('#')?c.slice(1).match(/../g).map(x=>parseInt(x,16)):c.match(/[\d.]+/g).slice(0,3).map(Number);}
  function luminance(c){const v=rgb(c).map(x=>{x/=255;return x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4;});return .2126*v[0]+.7152*v[1]+.0722*v[2];}
  function contrast(a,b){const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
  const ratios={eyes:Math.min(...paperColors.map(p=>contrast(colors.eyes,p))),text:contrast(colors.ink,colors.background),icon:Math.min(...paperColors.map(p=>contrast(p,colors.background))),marker:contrast(colors.brass,colors.background),focus:contrast(colors.focus,colors.background)};check(ratios.eyes>=4.5&&ratios.text>=4.5&&ratios.icon>=3&&ratios.marker>=3&&ratios.focus>=3&&colors.outline==='2px'&&colors.style==='solid','measured local contrast and outline');
  await page.screenshot({path:join(SHOTS,'desktop-keyboard-focus.png'),fullPage:true});
  check((await page.locator('#beni-button').getAttribute('aria-label')).startsWith('Beni — Čeka na mene:'),'meaningful scoped accessible name');check(await page.locator('#beni-button').getAttribute('aria-controls')==='beni-panel','existing dialog relationship');
  await page.keyboard.press('Enter');await page.locator('#beni-panel[open][aria-modal="true"]').waitFor();check(await page.locator('#beni-close').evaluate(n=>n===document.activeElement),'opening focus');
  for(let i=0;i<10;i++){await page.keyboard.press('Tab');check(await page.evaluate(()=>document.activeElement.closest('#beni-panel')!==null),'native modal keyboard containment');}
  for(let i=0;i<10;i++){await page.keyboard.press('Shift+Tab');check(await page.evaluate(()=>document.activeElement.closest('#beni-panel')!==null),'reverse modal keyboard containment');}
  check(await page.locator('#beni-button svg[aria-hidden="true"][focusable="false"],#beni-title svg[aria-hidden="true"][focusable="false"]').count()===2,'decorative nonfocusable vectors');
  check(await page.locator('#beni-button[aria-live],#beni-button .beni-mark[aria-live],#beni-button .beni-trigger-name[aria-live],#beni-button .beni-trigger-status[aria-live],#beni-title[aria-live],#beni-title [aria-live],#beni-header-status[aria-live]').count()===0,'ordinary avatar and identity status never become live announcements');
  const versionNotice=await page.locator('#beni-new-change').evaluate(n=>({id:n.id,role:n.getAttribute('role'),live:n.getAttribute('aria-live'),atomic:n.getAttribute('aria-atomic'),hidden:n.hidden,text:n.textContent}));
  check(versionNotice.role==='status'&&versionNotice.live==='polite'&&versionNotice.atomic==='true'&&versionNotice.hidden&&versionNotice.text==='','sole version notice is atomic polite status, initially hidden and silent');
  const liveRegions=await page.locator('#beni-button[aria-live],#beni-button [aria-live],#beni-panel[aria-live],#beni-panel [aria-live]').evaluateAll(nodes=>nodes.map(n=>({id:n.id,live:n.getAttribute('aria-live'),role:n.getAttribute('role')})));
  check(liveRegions.length===3&&new Set(liveRegions.map(n=>n.id)).size===3&&liveRegions.every(n=>['beni-new-change','beni-status','beni-voice-status'].includes(n.id)&&n.live==='polite'&&n.role==='status'),'only the explicit version, existing list and user-requested speech status regions announce politely');
  check(await page.locator('#beni-button[role="alert"],#beni-button [role="alert"],#beni-panel[role="alert"],#beni-panel [role="alert"],#beni-button [aria-live="assertive"],#beni-panel [aria-live="assertive"]').count()===0,'Beni contains no assertive or extra alert region');check(await page.locator('#beni-status').getAttribute('aria-live')==='polite','existing list announcement stays polite');
  await page.keyboard.press('Escape');check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'Escape focus returned');await page.keyboard.press('Space');await page.locator('#beni-panel[open]').waitFor();
  await page.setViewportSize({width:390,height:844});
  // Opening the panel starts its real asynchronous scope read. Establish
  // the required complete idle baseline before the isolated component paint;
  // visibility alone is not completion, and unknown/failed data cannot pass.
  await page.locator('#beni-button[data-beni-working="false"][data-beni-visual="idle"]').waitFor();
  await page.locator('#beni-title[data-beni-working="false"][data-beni-visual="idle"]').waitFor();
  await page.evaluate(()=>{const box=document.createElement('section');box.className='beni-component-preview beni-identity';box.id='a11y-urgent';box.style.cssText='background:#171a1b;color:#f2e9d8;padding:24px;box-sizing:border-box;width:100%';const note=document.createElement('p');note.textContent='KOMPONENTNA PROVERA — NEMA BACKEND HITNOSTI';const label=document.createElement('p');box.append(note,VxBeniIdentity.mark(document,24),label);document.querySelector('#beni-panel').prepend(box);VxBeniIdentity.paint(box,label,{state:'urgent',label:'Hitno',confirmedUrgent:true},'Izolovani izgled');});
  await readReferenceGeometry(page,['#a11y-urgent .beni-mark']);check(await page.locator('#a11y-urgent').getByText('Izolovani izgled · Hitno',{exact:true}).count()===1,'urgent has literal readable text');check(await page.locator('#beni-button').getAttribute('data-beni-visual')==='idle','isolated urgent does not alter runtime state');check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.querySelector('#beni-panel').scrollWidth<=document.querySelector('#beni-panel').clientWidth),'390 no overflow');await page.screenshot({path:join(SHOTS,'mobile-component-only-urgent.png'),fullPage:true});await page.locator('#a11y-urgent').evaluate(n=>n.remove());await page.keyboard.press('Escape');
  check(await page.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches),'reduced-motion preference retained');check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');await writeFile(join(SHOTS,'accessibility-proof.json'),JSON.stringify({colors,ratios,keyboard_enter_space_escape:true,modal_focus:true,decorative_svg:true,no_interrupting_identity_live_region:true,versionNotice,liveRegions,version_notice_dedup_scenario:'beni.upgrade (separate execution)',reduced_motion:true,urgent_component_only:true,backend_urgency:false},null,2));console.log('PASS 16A keyboard/focus/names/contrast, sole polite version-notice contract, reduced-motion and component-only urgent390');
}

async function runScopes(o){
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A scope '+m);};const proof={};
  await page.emulateMedia({reducedMotion:'no-preference'});
  await runRules({...o,gate:'15.6',hooks:{
    async beforeOpen(){await page.locator('#beni-button').click();await page.locator('[data-state="WAITING_INPUT"]').waitFor();await page.locator('[data-beni-action="primary"]').click();},
    async afterDraft(){
      await page.locator('#beni-button').click();await page.locator('#beni-title[data-beni-visual="ready"]').waitFor();
      const b=await page.request.post(BASE+'/api/predmeti',{headers:{Authorization:'Bearer tok-A'},data:{naziv:'16A SYNTHETIC predmet B',tip:'Radni spor'}});check(b.status()===200,'real second matter');const bid=(await b.json()).predmet.id;
      let entered,release,finished;const barrier=new Promise(r=>entered=r),resume=new Promise(r=>release=r),done=new Promise(r=>finished=r);let hold=true;
      await page.route('**/api/beni?*',async route=>{const u=new URL(route.request().url());if(hold&&u.searchParams.get('matter_id')===o.fixture.predmet_id){hold=false;const r=await route.fetch(),held={status:r.status(),headers:r.headers(),body:await r.body()};entered();await resume;await route.fulfill(held);finished();}else await route.continue();});
      await page.locator('#beni-matter').click();await barrier;await page.evaluate(id=>{location.hash='#/predmeti/'+id+'/nacrt';},bid);
      await page.locator('#beni-title[data-beni-visual="idle"][data-beni-scope="Ovaj predmet"]').waitFor();await page.locator('#beni-button[data-beni-visual="ready"][data-beni-scope="Čeka na mene"]').waitFor();release();await done;await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
      check(await page.locator('[data-beni-item]').count()===0,'late A response does not populate B');proof.scope={A:o.fixture.predmet_id,B:bid,global:'ready',matter:'idle',late_A_discarded:true};await page.screenshot({path:join(SHOTS,'global-ready-matter-B-idle.png'),fullPage:true});
      await page.evaluate(()=>{window.__scopeMoves=[];const native=Element.prototype.animate;Element.prototype.animate=function(k,o){if(o?.id==='beni-ready-lift')window.__scopeMoves.push(this.closest('#beni-button,#beni-title').id);return native.call(this,k,o);};});
      const delivery=await page.request.post(BASE+'/__s15/deliver/o1');check(delivery.status()===200,'existing normalized synthetic ingress');const event=await delivery.json();check(event.preparation.state==='READY_FOR_REVIEW','new actual ready result on A');
      await page.evaluate(()=>dispatchEvent(new Event('vx:beni-source-read')));await page.waitForFunction(()=>__scopeMoves.includes('beni-button'));check(await page.evaluate(()=>!__scopeMoves.includes('beni-title')),'unrelated ready result never moves B header');check(await page.locator('#beni-title').getAttribute('data-beni-visual')==='idle','B remains idle');proof.new_ready_other_matter={preparation_id:event.preparation_id,moves:await page.evaluate(()=>__scopeMoves)};
      await page.locator('#beni-personal').click();await page.locator('#beni-title[data-beni-scope="Čeka na mene"][data-beni-visual="ready"]').waitFor();await page.screenshot({path:join(SHOTS,'personal-view-same-identity.png'),fullPage:true});
      await page.evaluate(key=>{const oldValue=localStorage.getItem(key);localStorage.removeItem(key);dispatchEvent(new StorageEvent('storage',{key,oldValue,newValue:null}));},o.AUTH_KEY);await page.locator('#beni-button').waitFor({state:'hidden'});check(await page.locator('#beni-list').textContent()==='','logout clears old cards');check(await page.evaluate(()=>!sessionStorage.getItem('vindex.beni.motion.v1:uid-A')),'logout clears motion context');
      await page.evaluate(key=>{const value=JSON.stringify({access_token:'tok-B',refresh_token:'synthetic-only',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-B'}});location.hash='#/predmeti';localStorage.setItem(key,value);dispatchEvent(new StorageEvent('storage',{key,newValue:value}));},o.AUTH_KEY);
      await page.locator('#beni-button[data-beni-visual="idle"]').waitFor({state:'visible'});await page.locator('#beni-button').click();await page.locator('#beni-title[data-beni-visual="idle"]').waitFor();check(await page.locator('[data-beni-item]').count()===0,'other user receives no prior identity status/cards');await page.screenshot({path:join(SHOTS,'new-user-idle-cleared.png'),fullPage:true});await page.locator('#beni-close').click();proof.logout_and_user_change=true;
    }
  }});
  check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');await writeFile(join(SHOTS,'scope-proof.json'),JSON.stringify(proof,null,2));console.log('PASS 16A personal/matter scopes, late A, scoped motion, logout/user invalidation');
}

async function runIntegration(o){
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A integration '+m);};let mobile;const proof={};
  function bounds(){const panel=document.querySelector('#beni-panel'),p=panel.getBoundingClientRect();return {width:panel.clientWidth,scroll:panel.scrollWidth,overflow:[...panel.querySelectorAll('button')].filter(n=>n.getClientRects().length&&n.getBoundingClientRect().width).map(n=>({text:n.textContent,right:n.getBoundingClientRect().right,left:n.getBoundingClientRect().left})).filter(r=>r.right>p.right+1||r.left<p.left-1)};}
  await runRules({...o,gate:'15.6',hooks:{
    async beforeOpen(){await page.locator('#beni-button').click();await page.locator('[data-state="WAITING_INPUT"]').waitFor();await page.locator('[data-beni-action="primary"]').click();},
    async afterDraft({draft}){
      const exact=await page.locator('#nc-tekst').inputValue(),unsaved=exact+'\n16A NESNIMLJENO; očuvati.';await page.locator('#nc-tekst').fill(unsaved);
      const before=await (await page.request.get(BASE+'/__n10/state')).json();await page.locator('#beni-button').click();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();proof.desktop_bounds=await page.evaluate(bounds);check(proof.desktop_bounds.scroll<=proof.desktop_bounds.width&&proof.desktop_bounds.overflow.length===0,'desktop actions fit');await page.screenshot({path:join(SHOTS,'desktop-panel-unsaved.png'),fullPage:true});await page.keyboard.press('Escape');
      check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'desktop focus returned');check(await page.locator('#nc-tekst').inputValue()===unsaved,'desktop editor unchanged');
      mobile=await o.browser.newContext({storageState:await o.context.storageState(),viewport:{width:390,height:844},hasTouch:true,isMobile:true,reducedMotion:'reduce'});
      await mobile.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==BASE){o.external.push(u.hostname);return route.abort();}return route.continue();});
      const p=await mobile.newPage();p.setDefaultTimeout(10000);p.on('pageerror',e=>o.jsErrors.push(String(e)));
      await p.goto(BASE+'/app#/predmeti/'+o.fixture.predmet_id+'/nacrt');await p.locator('#beni-button[data-beni-visual="ready"]').waitFor();await p.locator('#beni-button').screenshot({path:join(SHOTS,'mobile-trigger-ready.png')});
      proof.trigger=await p.locator('#beni-button').evaluate(n=>{const r=n.getBoundingClientRect(),text=n.querySelector('.beni-trigger-status'),range=document.createRange();range.selectNodeContents(text);return {x:r.x,right:r.right,y:r.y,bottom:r.bottom,width:r.width,height:r.height,textRects:[...range.getClientRects()].map(b=>({right:b.right,bottom:b.bottom})),viewport:innerWidth};});
      check(proof.trigger.width>=48&&proof.trigger.height>=48&&proof.trigger.x>=0&&proof.trigger.right<=390,'visible large touch target');check(proof.trigger.textRects.every(r=>r.right<=proof.trigger.right-5&&r.bottom<=proof.trigger.bottom-3),'full status text fits trigger');
      await p.tap('#beni-button');await p.locator('#beni-panel[open]').waitFor();await p.locator('[data-state="READY_FOR_REVIEW"]').waitFor();proof.mobile_bounds=await p.evaluate(bounds);check(proof.mobile_bounds.scroll<=proof.mobile_bounds.width&&proof.mobile_bounds.overflow.length===0,'390 actions fit');check(await p.locator('#beni-title').getAttribute('data-beni-scope')==='Ovaj predmet','mobile matter scope');await p.screenshot({path:join(SHOTS,'mobile-panel-ready.png'),fullPage:true});
      await p.locator('[data-state="READY_FOR_REVIEW"] [data-beni-action="primary"]').tap();await p.locator('#nc-tekst').waitFor({state:'visible'});await p.locator('#nc-tekst').fill(unsaved);await p.tap('#beni-button');await p.locator('#beni-panel[open]').waitFor();await p.tap('#beni-close');check(await p.locator('#nc-tekst').inputValue()===unsaved,'touch open/close preserves editor');
      await p.locator('#nc-sacuvaj').scrollIntoViewIfNeeded();proof.saveVisible=await p.locator('#nc-sacuvaj').evaluate(n=>{const b=n.getBoundingClientRect(),top=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);return top===n||n.contains(top);});check(proof.saveVisible,'trigger does not cover save');await p.screenshot({path:join(SHOTS,'mobile-editor-save-visible.png'),fullPage:true});
      const after=await (await page.request.get(BASE+'/__n10/state')).json();check(before.provider_calls.length===after.provider_calls.length&&before.client_reply_drafts===after.client_reply_drafts,'identity/panel creates no business job');proof.no_business_effect=true;proof.draft_id=draft.id;proof.editor_preserved=true;
    }
  }}).finally(async()=>{if(mobile)await mobile.close();});
  proof.mobile_context_closed=true;check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');await writeFile(join(SHOTS,'integration-proof.json'),JSON.stringify(proof,null,2));console.log('PASS 16A one existing trigger, desktop/touch390, saved draft route, unsaved text and controls');
}

async function runMotion(o){
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A motion '+m);};
  const instrument=()=>{if(window.__beniMotion)return;window.__beniMotion=[];window.__beniReceipts=[];const nativeSet=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k.startsWith('vindex.beni.motion.v1:'))window.__beniReceipts.push({state:document.querySelector('#beni-button')?.dataset.beniVisual,value:JSON.parse(v)});return nativeSet.call(this,k,v);};const native=Element.prototype.animate;Element.prototype.animate=function(frames,options){const animation=native.call(this,frames,options);if(options?.id==='beni-ready-lift'){const target=this.closest('#beni-button,#beni-title');const r=target.getBoundingClientRect();const row={target:target.id,frames,options,finished:false,before:{x:r.x,y:r.y,width:r.width,height:r.height}};window.__beniMotion.push(row);animation.finished.then(()=>{const r=target.getBoundingClientRect();row.after={x:r.x,y:r.y,width:r.width,height:r.height};row.finished=true;});}return animation;};};
  await page.addInitScript(instrument);await page.evaluate(instrument);await page.emulateMedia({reducedMotion:'no-preference'});const proof={};
  await runRules({...o,gate:'15.6',hooks:{
    async beforeOpen(){await page.locator('#beni-button').click();await page.locator('[data-state="WAITING_INPUT"]').waitFor();await page.locator('[data-beni-action="primary"]').click();},
    async beforeSupplement(){await page.locator('#beni-button[data-beni-visual="attention"]').waitFor();proof.observed_before_supplement='attention';},
    async afterDraft(){
      await page.locator('#beni-button[data-beni-visual="ready"]').waitFor();await writeFile(join(SHOTS,'motion-transition-readback.json'),JSON.stringify(await page.evaluate(()=>({motion:__beniMotion,receipts:__beniReceipts})),null,2));await page.waitForFunction(()=>window.__beniMotion.some(x=>x.target==='beni-button'&&x.finished));
      proof.first=await page.evaluate(()=>window.__beniMotion);const trigger=proof.first.filter(x=>x.target==='beni-button');check(trigger.length===1,'one actual native upper-tab animation');check(trigger[0].options.iterations===1&&trigger[0].options.duration===360,'finite calm duration');check(JSON.stringify(trigger[0].before)===JSON.stringify(trigger[0].after),'click area and layout do not move');
      proof.readyArtwork=await page.locator('#beni-button').evaluate(n=>({ready:n.dataset.beniReady,working:n.dataset.beniWorking,glasses:getComputedStyle(n.querySelector('.beni-working-glasses')).display,visible:getComputedStyle(n.querySelector('.beni-sheet-ready')).display,rays:n.querySelector('.beni-ready-rays').getAttribute('d'),edge:n.querySelector('.beni-ready-edge').getAttribute('d'),stroke:getComputedStyle(n.querySelector('.beni-sheet-ready')).stroke}));
      check(proof.readyArtwork.ready==='true'&&proof.readyArtwork.working==='false'&&proof.readyArtwork.glasses==='none'&&proof.readyArtwork.visible==='block'&&proof.readyArtwork.rays==='M25.8 3L26.5 0.8M28.2 5.1L30.2 3.5M29.3 7.6L31.4 7.2'&&proof.readyArtwork.edge==='M18 3.1C20.4 3.6 20 7.9 21.2 9.7C22.3 10.8 26.9 10.9 28.2 13.2'&&proof.readyArtwork.stroke==='rgb(191, 163, 106)','actual new saved READY result shows exactly three gold rays and the upright curl edge after work glasses clear');
      await page.locator('#beni-button').screenshot({path:join(SHOTS,'ready-after-one-lift.png')});
      for(let i=0;i<2;i++){await page.locator('#beni-button').click();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();await page.locator('#beni-close').click();}
      check(await page.evaluate(()=>__beniMotion.filter(x=>x.target==='beni-button').length)===1,'opening/rerender does not replay');
      const old=await page.locator('#nc-tekst').inputValue();await page.locator('#nc-tekst').fill(old+'\n16A advokatska izmena; bez novog pokreta.');const save=page.waitForResponse(r=>r.url().endsWith('/tekst')&&r.request().method()==='PATCH');await page.locator('#nc-sacuvaj').click();check((await save).status()===200,'real lawyer revision');
      await page.locator('#beni-button').click();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();await page.locator('#beni-close').click();check(await page.evaluate(()=>__beniMotion.filter(x=>x.target==='beni-button').length)===1,'r1 to r2 is not a new ready result');
      await page.reload();await page.locator('#beni-button[data-beni-visual="ready"]').waitFor();check(await page.evaluate(()=>__beniMotion.length)===0,'reload baseline stays still');proof.reload_no_replay=true;
    }
  }});
  await page.emulateMedia({reducedMotion:'reduce'});const intake=await addManual(page,o.fixture,BASE),sid=intake.preparation.staging_id;
  await page.locator('#beni-button').click();await page.locator('[data-beni-item]').filter({has:page.getByText('Potrebna je dopuna zadatka.',{exact:true})}).locator('[data-beni-action="primary"]').click();
  await page.locator('#nc-dopuna-poruka_klijenta').fill('SYNTHETIC message: reduced motion, novi zahtev.');const answer=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');await page.locator('#nc-nastavi').click();check((await answer).status()===200,'real reduced-motion task supplement');
  const refresh=page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'});await Promise.any([refresh.waitFor({state:'visible'}),page.locator('#nc-tekst').waitFor({state:'visible'})]);if(await refresh.isVisible())await refresh.click();await page.locator('#nc-tekst').waitFor({state:'visible'});
  await page.locator('#beni-button').click();await page.locator('#beni-button[data-beni-visual="ready"]').waitFor();const actual=await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json();check(actual.items.some(x=>x.task_id===sid&&x.state==='READY_FOR_REVIEW'),'new actual reduced-motion ready result');check(await page.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches&&__beniMotion.length===0),'reduced-motion uses no animation');
  await page.screenshot({path:join(SHOTS,'reduced-motion-ready.png'),fullPage:true});proof.reduced_motion={new_task:sid,no_animation:true,actual};await page.locator('#beni-close').click();
  check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');await writeFile(join(SHOTS,'motion-proof.json'),JSON.stringify(proof,null,2));console.log('PASS 16A one native lift, stable layout, no rerender/revision/reload replay, reduced motion');
}

async function runStates(o){
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('16A states '+m);};const proof={gate:o.gate};
  await runRules({...o,gate:'15.6',hooks:{
    async afterActivation(){
      await page.locator('#beni-button[data-beni-visual="idle"]').waitFor();check(await page.locator('#beni-button').evaluate(n=>getComputedStyle(n,'::after').content)==='none','idle has no brass');await page.locator('#beni-button').screenshot({path:join(SHOTS,'runtime-idle.png')});
    },
    async beforeOpen({sid}){
      await page.locator('#beni-button').click();await page.locator('#beni-button[data-beni-visual="attention"]').waitFor();
      proof.attention=await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json();check(proof.attention.items.some(x=>x.task_id===sid&&x.state==='WAITING_INPUT'&&x.active),'real saved question source');
      check(await page.locator('#beni-button').evaluate(n=>getComputedStyle(n,'::after').width)==='2px','thin real attention marker');await page.screenshot({path:join(SHOTS,'runtime-attention.png'),fullPage:true});await page.locator('[data-beni-action="primary"]').click();
    },
    async afterDraft(){
      await page.locator('#beni-button').click();await page.locator('#beni-button[data-beni-visual="ready"]').waitFor();proof.ready=await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json();check(proof.ready.items.some(x=>x.state==='READY_FOR_REVIEW'&&x.source.result_id),'real saved ready source');
      check(await page.locator('#beni-panel').getByText('Hitno',{exact:true}).count()===0,'runtime has no fabricated urgency');await page.screenshot({path:join(SHOTS,'runtime-ready.png'),fullPage:true});
      if(o.gate==='16A.4-sequence'){
        await page.locator('#beni-personal').click();await page.locator('#beni-title[data-beni-visual="ready"]').waitFor();
        let entered,release;const barrier=new Promise(r=>entered=r),resume=new Promise(r=>release=r);let hold=true;
        await page.route('**/api/beni?*',async route=>{const u=new URL(route.request().url());if(hold&&!u.searchParams.get('matter_id')&&u.searchParams.get('history')==='false'){hold=false;entered();await resume;}await route.continue();});
        await page.locator('#beni-history').click();await barrier;
        const target=await (await page.request.get(BASE+'/__s14/correction-target')).json();const changed=await page.request.post(BASE+'/api/smart-intake/entities/'+target.entity_id+'/correct',{headers:{Authorization:'Bearer tok-A'},data:{corrected_value:'16A SYNTHETIC relevant new source',reason:'controlled read sequencing regression'}});check(changed.status()===200,'real source change at read barrier');release();
        await page.locator('#beni-title[data-beni-visual="attention"]').waitFor();await page.locator('[data-beni-item]').first().waitFor();
        const state=await page.locator('[data-beni-item]').evaluateAll(ns=>ns.map(n=>({id:n.dataset.beniItem,state:n.dataset.state})));await writeFile(join(SHOTS,'read-sequence-proof.json'),JSON.stringify({source_changed:true,rows:state,actual:await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json()},null,2));await page.screenshot({path:join(SHOTS,'read-sequence.png'),fullPage:true});
        check(state.some(x=>x.state==='STALE')&&!state.some(x=>x.state==='READY_FOR_REVIEW'),'no earlier READY card after newer STALE status read');await page.locator('#beni-close').click();return;
      }
      await page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-read]').click();await page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-read]:disabled').waitFor();check(await page.locator('#beni-button').getAttribute('data-beni-visual')==='ready','read does not resolve review');
      const component=await page.evaluate(()=>{const box=document.createElement('section');box.id='s16a-urgent';box.className='beni-component-preview beni-identity';box.style.cssText='padding:24px;background:#171a1b;color:#f2e9d8';const title=document.createElement('p');title.textContent='KOMPONENTNA PROVERA — NEMA BACKEND SIGNALA HITNOSTI';const label=document.createElement('p');box.append(title,VxBeniIdentity.mark(document,24),label);document.querySelector('#beni-panel').prepend(box);VxBeniIdentity.paint(box,label,{state:'urgent',label:'Hitno',confirmedUrgent:true},'Izolovani izgled');return {text:box.textContent,pill:box.querySelector('.beni-urgent')?.textContent};});
      check(component.text.includes('Hitno')&&component.pill==='Hitno','explicit isolated urgent contract');await page.locator('#s16a-urgent').screenshot({path:join(SHOTS,'component-only-urgent.png')});await page.locator('#s16a-urgent').evaluate(n=>n.remove());proof.urgent={component_only:true,backend_urgency_implemented:false,...component};
      await page.locator('#beni-close').click();await page.request.post(BASE+'/__s16/store-fault/on');await page.locator('#beni-button').click();await page.locator('#beni-button[data-beni-visual="unknown"]').waitFor();check(await page.locator('[data-beni-item]').count()===0,'unavailable data clears earlier cards');check(await page.locator('#beni-button').evaluate(n=>getComputedStyle(n,'::after').content)==='none','unknown is not confirmed attention or idle');await page.screenshot({path:join(SHOTS,'runtime-unknown.png'),fullPage:true});await page.request.post(BASE+'/__s16/store-fault/off');await page.locator('#beni-close').click();
    }
  }});
  check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');await writeFile(join(SHOTS,'visual-proof.json'),JSON.stringify(proof,null,2));console.log('PASS 16A actual idle/attention/ready/read/unknown; urgent component-only');
}
