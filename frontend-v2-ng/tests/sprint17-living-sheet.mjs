import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';

// Selectors address outer SVGs, never containers or the nested moving plane.
// The bitmap frame is intentionally larger than its painted, clipped paper.
export async function readReferenceGeometry(page,selectors){
  await page.waitForFunction(list=>list.every(selector=>{const n=document.querySelector(selector);return n instanceof SVGSVGElement&&n.classList.contains('beni-mark')&&n.dataset.beniAssetStatus==='ready';}),selectors);
  return page.evaluate(async list=>Promise.all(list.map(async selector=>{
    const svg=document.querySelector(selector),imageNodes=[...svg.querySelectorAll('.beni-paper-image')],image=imageNodes[0],eyeGroup=svg.querySelector('.beni-sheet-eyes'),eyes=[...svg.querySelectorAll('.beni-sheet-eye')],contacts=[...svg.querySelectorAll('.beni-sheet-contact')],ready=[...svg.querySelectorAll('.beni-sheet-ready path')];
    if(imageNodes.length!==1)throw Error('Reference artwork must contain exactly one bitmap');
    const url=new URL(image.getAttribute('href'),location.href);
    if(url.origin!==location.origin||!['http:','https:'].includes(url.protocol)||!url.pathname.endsWith('/src/beni-assets/beni-paper-reference-v1.png'))throw Error('Unexpected reference artwork URL');
    const clipRef=image.getAttribute('clip-path'),clipMatch=/^url\(#([A-Za-z0-9_-]+)\)$/.exec(clipRef||'');
    if(!clipMatch)throw Error('Reference bitmap has no local clip');
    const clipNode=svg.querySelector('clipPath[id="'+clipMatch[1]+'"]'),clipPath=clipNode&&clipNode.querySelector('path');
    if(!clipPath)throw Error('Reference bitmap clip is missing');
    const box=n=>{const b=n.getBBox();return {x:b.x,y:b.y,width:b.width,height:b.height};},visible=n=>{for(let p=n;p&&p!==svg;p=p.parentElement){const s=getComputedStyle(p);if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)===0)return false;}return true;};
    const relative=n=>svg.getScreenCTM().inverse().multiply(n.getScreenCTM());
    const mapped=(points,n)=>{const m=relative(n),p=points.map(([x,y])=>new DOMPoint(x,y).matrixTransform(m)),xs=p.map(v=>v.x),ys=p.map(v=>v.y);return {x:Math.min(...xs),y:Math.min(...ys),width:Math.max(...xs)-Math.min(...xs),height:Math.max(...ys)-Math.min(...ys)};};
    const projected=(b,n)=>mapped([[b.x,b.y],[b.x+b.width,b.y],[b.x,b.y+b.height],[b.x+b.width,b.y+b.height]],n);
    // The approved alpha-hygiene clip is a polygon. Map its actual vertices,
    // not rotated empty corners of its bbox, into the outer SVG coordinates.
    const clipD=clipPath.getAttribute('d');if(/[^MLZ0-9.\s-]/.test(clipD))throw Error('Unsupported reference clip geometry');
    const coordinates=clipD.match(/-?\d+(?:\.\d+)?/g).map(Number);if(coordinates.length<6||coordinates.length>2048||coordinates.length%2)throw Error('Invalid reference clip polygon');
    const vertices=[];for(let i=0;i<coordinates.length;i+=2)vertices.push([coordinates[i],coordinates[i+1]]);
    const paintedBox=n=>{const b=box(n),style=getComputedStyle(n),pad=style.stroke==='none'?0:parseFloat(style.strokeWidth)/2;return {x:b.x-pad,y:b.y-pad,width:b.width+2*pad,height:b.height+2*pad};};
    const clipBox=box(clipPath),paint=[mapped(vertices,image),...contacts.filter(visible).map(n=>projected(paintedBox(n),n)),...eyes.filter(visible).map(n=>projected(paintedBox(n),n)),...ready.filter(visible).map(n=>projected(paintedBox(n),n))];
    const xs=paint.flatMap(b=>[b.x,b.x+b.width]),ys=paint.flatMap(b=>[b.y,b.y+b.height]),paintBox={x:Math.min(...xs),y:Math.min(...ys),width:Math.max(...xs)-Math.min(...xs),height:Math.max(...ys)-Math.min(...ys)};
    const decoded=new Image();decoded.src=url.href;await decoded.decode();
    const x=Number(image.getAttribute('x')),y=Number(image.getAttribute('y')),width=Number(image.getAttribute('width')),height=Number(image.getAttribute('height'));
    if(!(decoded.naturalWidth>0&&decoded.naturalHeight>0&&width>0&&height>0)||Math.abs(width/height-decoded.naturalWidth/decoded.naturalHeight)>.000001)throw Error('Unexpected reference bitmap mapping');
    const canvas=document.createElement('canvas');canvas.width=canvas.height=1;const ctx=canvas.getContext('2d',{willReadFrequently:true});
    const paperSamples=[[14.44,17.47],[21.71,18.23]].map(([px,py])=>{const sx=Math.floor((px-x)*decoded.naturalWidth/width),sy=Math.floor((py-y)*decoded.naturalHeight/height);if(sx<0||sy<0||sx>=decoded.naturalWidth||sy>=decoded.naturalHeight)throw Error('Paper sample falls outside artwork');ctx.clearRect(0,0,1,1);ctx.drawImage(decoded,sx,sy,1,1,0,0,1,1);const [r,g,b,a]=ctx.getImageData(0,0,1,1).data;return {r,g,b,a};});
    // The approved PNG is subtly translucent (these source pixels have alpha
    // 253). Contrast concerns the rendered source-over color, not fictitious
    // fully opaque source bytes. Resolve the actual solid ancestor surface.
    const colorCanvas=document.createElement('canvas');colorCanvas.width=colorCanvas.height=1;const colorCtx=colorCanvas.getContext('2d',{willReadFrequently:true});
    const over=(front,back)=>{const f=front.a/255,b=back.a/255,a=f+b*(1-f);return a===0?{r:0,g:0,b:0,a:0}:{r:(front.r*f+back.r*b*(1-f))/a,g:(front.g*f+back.g*b*(1-f))/a,b:(front.b*f+back.b*b*(1-f))/a,a:a*255};};
    let surface={r:0,g:0,b:0,a:0},ancestor=image.parentElement,depth=0;const layers=[];
    for(;ancestor&&depth<32;ancestor=ancestor.parentElement,depth++){
      const style=getComputedStyle(ancestor);
      if(Number(style.opacity)!==1||(style.filter&&style.filter!=='none')||(style.backdropFilter&&style.backdropFilter!=='none')||(style.mixBlendMode&&style.mixBlendMode!=='normal'))throw Error('Unsupported reference contrast ancestor effect');
      if(surface.a>=255-.000000001)continue;
      if(style.backgroundImage&&style.backgroundImage!=='none')throw Error('Unsupported reference contrast backdrop image or gradient');
      colorCtx.clearRect(0,0,1,1);colorCtx.fillStyle=style.backgroundColor;colorCtx.fillRect(0,0,1,1);const [r,g,b,a]=colorCtx.getImageData(0,0,1,1).data;
      if(a){layers.push({tag:ancestor.localName,id:String(ancestor.id||'').slice(0,80),rgba:{r,g,b,a}});surface=over(surface,{r,g,b,a});}
    }
    if(ancestor||surface.a<255-.000000001)throw Error('Reference contrast has no bounded opaque ancestor backdrop');
    const paperBackdrop={r:surface.r,g:surface.g,b:surface.b,a:255,layers},paperCompositedSamples=paperSamples.map(raw=>over(raw,paperBackdrop));
    const pixels=svg.getBoundingClientRect();
    return {asset:svg.dataset.beniAsset,artwork:svg.dataset.beniArtwork,status:svg.dataset.beniAssetStatus,viewBox:svg.getAttribute('viewBox'),decorative:svg.getAttribute('aria-hidden'),pixels:{width:pixels.width,height:pixels.height},image:{count:imageNodes.length,tag:image.tagName,url:url.href,x,y,width,height,naturalWidth:decoded.naturalWidth,naturalHeight:decoded.naturalHeight,clipRef},clip:{id:clipMatch[1],d:clipPath.getAttribute('d'),bbox:clipBox},eyes:{count:eyes.length,paths:eyes.map(n=>n.getAttribute('d')),boxes:eyes.map(box),fill:getComputedStyle(eyeGroup).fill},contact:{count:contacts.length,bbox:contacts[0]?box(contacts[0]):null},readyPaths:ready.length,extraFeatures:svg.querySelectorAll('.beni-sheet-tie,.beni-sheet-collar,.beni-sheet-mouth,.beni-sheet-tongue').length,frontEllipseCount:svg.querySelectorAll('.beni-sheet-front ellipse').length,paintBox,rawBBox:box(svg),paperSamples,paperBackdrop,paperCompositedSamples};
  })),selectors);
}

export async function runLivingSheet(o){
  if(o.gate==='17.sheet.3')return runPoses(o);
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('Living Sheet '+m);};
  await page.goto(BASE+'/app');await page.locator('#beni-button[data-beni-working="false"]').waitFor();
  check(await page.locator('#beni-button').count()===1&&await page.locator('#beni-panel').count()===1,'one existing trigger/panel');
  await readReferenceGeometry(page,['#beni-button .beni-mark']);await page.locator('#beni-button').screenshot({path:join(SHOTS,'actual-trigger-64.png')});await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').waitFor();await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  const geometry=await readReferenceGeometry(page,['#beni-button .beni-mark','#beni-title .beni-mark']);
  await page.locator('#beni-title').screenshot({path:join(SHOTS,'actual-panel-64.png')});
  check(geometry.every(x=>x.asset==='living-sheet'&&x.artwork==='reference-v1'&&x.status==='ready'&&x.decorative==='true'&&x.image.count===1&&x.image.tag==='image'&&x.eyes.count===2&&x.frontEllipseCount===0&&x.extraFeatures===0&&x.readyPaths===2&&x.contact.count===1),'loaded reference paper, two capsule contours, contact shadow, no invented front features');
  check(geometry[0].image.url===geometry[1].image.url&&geometry[0].clip.d===geometry[1].clip.d&&geometry[0].clip.id!==geometry[1].clip.id&&JSON.stringify(geometry[0].eyes.paths)===JSON.stringify(geometry[1].eyes.paths),'same artwork and capsule/clip geometry with unique clip IDs');
  check(geometry.every(x=>x.viewBox==='0 0 32 40'&&x.paintBox.x>=0&&x.paintBox.y>=0&&x.paintBox.x+x.paintBox.width<=32&&x.paintBox.y+x.paintBox.height<=40),'actual clipped paint and shadow remain inside viewBox, separately from the transparent raw image box');
  check(geometry.every(x=>x.pixels.width===64&&x.pixels.height===80&&x.paperSamples.length===2&&x.paperSamples.every(p=>p.a>0&&p.a<=255)&&x.paperBackdrop.a===255&&x.paperCompositedSamples.length===2&&x.paperCompositedSamples.every(p=>Math.abs(p.a-255)<.000000001)),'both actual64px marks retain raw paper alpha provenance and an opaque rendered composite beneath the capsule eyes');
  await page.evaluate(()=>{const inspect=document.createElement('section');inspect.id='sheet-inspection';inspect.className='beni-component-preview';inspect.style.cssText='padding:20px;margin-top:20px;background:#171a1b;color:#f2e9d8';inspect.append(document.createTextNode('KOMPONENTNA PROVERA: isti referentni Živi list samo oči i prevoj ·20 /64px'));[20,64].forEach(n=>{const mark=VxBeniIdentity.mark(document,n);mark.id='sheet-inspection-'+n;inspect.append(mark);});document.querySelector('#beni-list').prepend(inspect);});
  const componentGeometry=await readReferenceGeometry(page,['#sheet-inspection-20','#sheet-inspection-64']);check(componentGeometry.every(x=>x.image.url===geometry[0].image.url&&JSON.stringify(x.eyes.paths)===JSON.stringify(geometry[0].eyes.paths)),'small and large component use the same actual reference artwork and capsules');
  await page.screenshot({path:join(SHOTS,'actual-sheet-detail.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:join(SHOTS,'mobile-390-real-panel.png'),fullPage:true});check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390 no horizontal overflow');await page.locator('#sheet-inspection').evaluate(n=>n.remove());await page.keyboard.press('Escape');check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'focus returned');await page.locator('#beni-button').screenshot({path:join(SHOTS,'mobile-390-trigger.png')});
  check(!o.external.length&&!o.jsErrors.length,'no outbound or JS errors');await writeFile(join(SHOTS,'living-sheet-proof.json'),JSON.stringify({geometry,componentGeometry,existing_reference_reused_not_reopened:true,front_features:'eyes_only',actual_app:true,poster_product_asset:false},null,2));console.log('PASS reference Living Sheet actual64 trigger/panel, same component20/64,390px');
}
async function runPoses(o){
  const {page,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('Sheet poses '+m);};
  await page.emulateMedia({reducedMotion:'no-preference'});await page.addInitScript(()=>{window.__sheetAnimations=[];const native=Element.prototype.animate;Element.prototype.animate=function(frames,options){const a=native.call(this,frames,options);if(options.id?.startsWith('beni-'))window.__sheetAnimations.push({frames,options});return a;};});
  await page.goto(BASE+'/app');await page.locator('#beni-button[data-beni-working="false"]').waitFor();await page.locator('#beni-button').click();await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  const frontGeometry=await readReferenceGeometry(page,['#beni-title .beni-mark']);
  let entered,release;const barrier=new Promise(r=>entered=r),resume=new Promise(r=>release=r);let hold=true;await page.route('**/api/beni?*',async route=>{if(hold){hold=false;entered();await resume;}await route.continue();});
  await page.locator('#beni-personal').click();await barrier;await page.locator('#beni-title[data-beni-working="true"]').waitFor();
  await page.waitForFunction(()=>{const life=document.querySelector('#beni-title .beni-sheet-life'),m=new DOMMatrix(getComputedStyle(life).transform);return Math.abs(m.a+1)<.0001&&Math.abs(m.b)<.0001&&!life.getAnimations().some(a=>a.transitionProperty==='transform');});
  const backGeometry=await readReferenceGeometry(page,['#beni-title .beni-mark']);
  const back=await page.locator('#beni-title').evaluate(n=>({eyes:getComputedStyle(n.querySelector('.beni-sheet-eyes')).visibility,extra:n.querySelectorAll('.beni-sheet-tie,.beni-sheet-collar,.beni-sheet-mouth,.beni-sheet-tongue').length,front:getComputedStyle(n.querySelector('.beni-sheet-front')).visibility,paper:getComputedStyle(n.querySelector('.beni-paper-image')).display,planeA:new DOMMatrix(getComputedStyle(n.querySelector('.beni-sheet-life')).transform).a,outerTransform:getComputedStyle(n.querySelector('.beni-mark')).transform,pose:n.dataset.beniPose,text:document.querySelector('#beni-header-status').textContent}));
  check(back.eyes==='hidden'&&back.extra===0&&back.front==='hidden'&&back.paper!=='none'&&back.pose==='back'&&back.planeA===-1&&back.outerTransform==='none'&&back.text.includes('Beni radi…'),'real working back mirrors only the paper plane, retains artwork and hides eyes with correct text');
  check(backGeometry[0].image.url===frontGeometry[0].image.url&&backGeometry[0].clip.d===frontGeometry[0].clip.d&&JSON.stringify(backGeometry[0].eyes.paths)===JSON.stringify(frontGeometry[0].eyes.paths),'working back preserves the same reference paper and capsule source geometry');await page.screenshot({path:join(SHOTS,'actual-working-back.png'),fullPage:true});
  await page.evaluate(()=>{window.__sheetClosed=false;document.querySelector('#beni-panel').addEventListener('close',()=>window.__sheetClosed=true,{once:true});});await page.keyboard.press('Escape');await page.waitForFunction(()=>window.__sheetClosed);check(await page.locator('#beni-button').getAttribute('data-beni-working')==='false','close cancels pending work pose');release();await page.locator('#beni-button').click();await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  const combined=await page.evaluate(()=>{const box=document.createElement('section');box.id='sheet-combined';box.className='beni-component-preview beni-identity';box.style.cssText='padding:24px;position:relative;background:#171a1b;color:#f2e9d8;margin:20px 0';box.append(document.createTextNode('KOMPONENTNA PROVERA POTVRĐENOG SIGNALA — NEMA RUNTIME HITNOSTI'),VxBeniIdentity.mark(document,64));const label=document.createElement('p');box.append(label);document.querySelector('#beni-list').append(box);const model={state:'ready',label:'Spremno za pregled',confirmedUrgent:true};VxBeniIdentity.paint(box,label,model,'Izgled');VxBeniIdentity.pose(box,model,{working:true,speaking:true});const before={...box.dataset};const moving=[...box.querySelectorAll('svg *')].flatMap(n=>n.getAnimations()).map(a=>a.id);VxBeniIdentity.pose(box,model,{working:true,speaking:false});const afterPause={...box.dataset};const speechStopped=[...box.querySelectorAll('svg *')].flatMap(n=>n.getAnimations()).every(a=>a.id!=='beni-speaking');return {before,afterPause,moving,speechStopped,pill:box.querySelector('.beni-urgent').textContent,eyes:getComputedStyle(box.querySelector('.beni-sheet-eyes')).visibility};});
  const combinedGeometry=await readReferenceGeometry(page,['#sheet-combined .beni-mark']);
  check(combined.before.beniWorking==='true'&&combined.before.beniSpeaking==='true'&&combined.before.beniUrgent==='true'&&combined.before.beniReady==='true','independent facts coexist');check(combined.afterPause.beniUrgent==='true'&&combined.speechStopped&&combined.pill==='Hitno','pause stops speech movement and retains urgent text');await page.screenshot({path:join(SHOTS,'component-independent-signals.png'),fullPage:true});
  const readyBarrier=await page.evaluate(()=>{const box=document.querySelector('#sheet-combined');VxBeniIdentity.lift([box]);const a=box.querySelector('.beni-sheet-paper').getAnimations().find(x=>x.id==='beni-ready-lift');if(a)a.pause();return !!a;});check(readyBarrier,'native reference-paper ready animation exists at controlled barrier');
  await page.emulateMedia({reducedMotion:'reduce'});const reduced=await page.evaluate(()=>{const box=document.querySelector('#sheet-combined');VxBeniIdentity.pose(box,{state:'ready',label:'Spremno za pregled',confirmedUrgent:true},{working:true,speaking:true});return {flags:{...box.dataset},running:[...box.querySelectorAll('svg *')].flatMap(n=>n.getAnimations()).filter(a=>a.id.startsWith('beni-')).length,eyes:getComputedStyle(box.querySelector('.beni-sheet-eyes')).visibility};});check(reduced.running===0&&reduced.eyes==='hidden'&&reduced.flags.beniUrgent==='true','static meaningful reduced-motion back and urgent');await page.setViewportSize({width:390,height:844});await page.locator('#sheet-combined').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'mobile-static-back-and-urgent.png'),fullPage:true});
  await page.locator('#sheet-combined').evaluate(n=>n.remove());await page.request.post(BASE+'/__s16/store-fault/on');await page.locator('#beni-personal').click();await page.locator('#beni-button[data-beni-visual="unknown"][data-beni-working="false"]').waitFor();check(!(await page.locator('#beni-button').innerText()).includes('Beni radi…'),'failed read exits work');await page.request.post(BASE+'/__s16/store-fault/off');
  check(!o.external.length&&!o.jsErrors.length,'no outbound or JS errors');await writeFile(join(SHOTS,'pose-proof.json'),JSON.stringify({frontGeometry,backGeometry,combinedGeometry,back,combined,reduced,working_motion:await page.evaluate(()=>__sheetAnimations)},null,2));console.log('PASS reference Living Sheet real work lifecycle, independent urgent/ready/speech, cancellation and reduced motion');
}
