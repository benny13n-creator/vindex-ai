import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import vm from 'node:vm';
const identitySource=readFileSync(new URL('../src/beni-identity.js',import.meta.url),'utf8');
const scriptURL='https://app.example.invalid/v2/app/@review42/src/beni-identity.js';
const window={matchMedia:()=>({matches:false}),document:{currentScript:{src:scriptURL}}};vm.runInNewContext(identitySource,{window,URL});const I=window.VxBeniIdentity;
const value=items=>({coverage:'COMPLETE_SUPPORTED_SCOPE',total_count:items.length,items});
const row=(state='WAITING_INPUT',extra={})=>({id:'item-1',active:true,state,unread:false,source:{result_id:'result-1',result_revision:1,freshness:'CURRENT'},...extra});
const state=v=>I.presentation(v).state;
test('complete empty scope is idle',()=>assert.equal(state(value([])),'idle'));
test('read but active question retains attention',()=>assert.equal(state(value([row()])),'attention'));
test('current saved result is ready, independent of unread',()=>assert.equal(state(value([row('READY_FOR_REVIEW')])),'ready'));
test('untrusted urgency fields cannot establish urgent',()=>assert.equal(state({...value([]),urgent:true,confirmedUrgent:true}),'idle'));
test('unknown coverage is not empty success',()=>assert.equal(state({...value([]),coverage:'REFRESH_REQUIRED'}),'unknown'));
test('missing response is unknown',()=>assert.equal(state(null),'unknown'));
test('truncated page cannot establish an aggregate status',()=>assert.equal(state({...value([row()]),total_count:2}),'unknown'));
test('duplicate decision IDs cannot establish completeness',()=>assert.equal(state(value([row(),row()])),'unknown'));
test('ready without saved result is unknown',()=>assert.equal(state(value([row('READY_FOR_REVIEW',{source:{freshness:'CURRENT'}})])),'unknown'));
test('stale result is attention, not ready',()=>assert.equal(state(value([row('STALE')])),'attention'));
test('resolved history creates no attention',()=>assert.equal(state(value([row('RESOLVED',{active:false})])),'idle'));
test('processing-only is described as processing, not resolved',()=>assert.match(I.presentation(value([row('PROCESSING')])).label,/Priprema je u toku/));
test('unsupported state is unknown, never approval',()=>assert.equal(state(value([row('APPROVED')])),'unknown'));
function storage(){const m=new Map();return {getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)};}
const waiting=()=>I.presentation(value([row()]));const ready=()=>I.presentation(value([row('READY_FOR_REVIEW')]));
const keys=x=>JSON.stringify(x);
test('initial ready read seeds a silent baseline',()=>assert.equal(keys(I.motion('A',storage()).observe(ready())),'[]'));
test('observed waiting to new ready has one motion receipt',()=>{const m=I.motion('A',storage());m.observe(waiting());assert.equal(keys(m.observe(ready())),'["item-1:result-1"]');});
test('same result/rerender/revision never repeats',()=>{const m=I.motion('A',storage());m.observe(waiting());m.observe(ready());assert.equal(keys(m.observe(ready())),'[]');const edited=value([row('READY_FOR_REVIEW',{version:99,source:{result_id:'result-1',result_revision:3,freshness:'CURRENT'}})]);assert.equal(keys(m.observe(I.presentation(edited))),'[]');});
test('reload with serialized receipts remains still',()=>{const s=storage(),a=I.motion('A',s);a.observe(waiting());a.observe(ready());assert.equal(keys(I.motion('A',s).observe(ready())),'[]');});
test('unknown never animates or consumes a new trusted ready transition',()=>{const m=I.motion('A',storage());m.observe(waiting());assert.equal(keys(m.observe(I.presentation(null))),'[]');assert.equal(keys(m.observe(ready())),'["item-1:result-1"]');});
test('unavailable receipt storage disables motion without disabling information',()=>{const m=I.motion('A',{getItem(){throw Error('unavailable');},setItem(){throw Error('unavailable');}});m.observe(waiting());assert.equal(keys(m.observe(ready())),'[]');assert.equal(ready().label,'Spremno za pregled');});
test('clearing one user does not clear another users motion receipts',()=>{const s=storage(),a=I.motion('A',s),b=I.motion('B',s);a.observe(ready());b.observe(ready());a.clear();assert.equal(s.getItem('vindex.beni.motion.v1:A'),null);assert.ok(s.getItem('vindex.beni.motion.v1:B'));});
test('initial unknown then initial ready stays still',()=>{const m=I.motion('A',storage());m.observe(I.presentation(null));assert.equal(keys(m.observe(ready())),'[]');});
test('reduced motion creates no native animation',()=>{const saved=window.matchMedia;try{window.matchMedia=()=>({matches:true});let calls=0;I.lift([{getClientRects:()=>[1],querySelector:()=>({animate(){calls++;}})}]);assert.equal(calls,0);}finally{window.matchMedia=saved;}});

function vector(size,identity=I){
  const doc={createElementNS(ns,tag){assert.equal(ns,'http://www.w3.org/2000/svg');return {tag,attrs:{},children:[],listeners:{},classList:new Set(),style:{values:{},setProperty(k,v){this.values[k]=String(v);}},setAttribute(k,v){this.attrs[k]=String(v);},append(...nodes){this.children.push(...nodes);},addEventListener(name,callback){assert.equal(typeof callback,'function');this.listeners[name]=callback;}};}};
  return identity.mark(doc,size);
}
const descendants=node=>[node,...node.children.flatMap(descendants)];
const matching=(node,cls)=>descendants(node).filter(n=>n.classList.has(cls));
function identityTarget(tagName='BUTTON'){
  return {tagName,dataset:{},attrs:{},querySelector:()=>null,querySelectorAll:()=>[],getClientRects:()=>[1],setAttribute(k,v){this.attrs[k]=v;}};
}
test('quiet paint preserves actual playback and a short label with full accessible scope',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  const target=identityTarget(),label={},model=ready();
  I.paint(target,label,model,'Čeka na mene',{speaking:true});
  assert.equal(target.dataset.beniSpeaking,'true');assert.equal(target.dataset.beniReady,'true');
  assert.equal(label.textContent,'Spremno za pregled · Čita naglas');
  assert.match(target.attrs['aria-label'],/^Beni — Čeka na mene: Spremno za pregled/);
  I.paint(target,label,model,'Čeka na mene',{speaking:true});assert.equal(target.dataset.beniSpeaking,'true');
  I.paint(target,label,model,'Čeka na mene',{speaking:false});assert.equal(target.dataset.beniSpeaking,'false');
});
test('working paint keeps readiness and independent confirmed urgency visible',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  const target=identityTarget(),label={},pill={remove(){}};
  target.querySelector=selector=>selector==='.beni-urgent'?pill:null;
  I.paint(target,label,{...ready(),confirmedUrgent:true},'Čeka na mene',{working:true,speaking:true});
  assert.equal(target.dataset.beniPose,'front');assert.equal(target.dataset.beniListening,'false');assert.equal(target.dataset.beniUrgent,'true');
  assert.equal(target.dataset.beniReady,'true');assert.equal(target.dataset.beniSpeaking,'true');
  assert.equal(label.textContent,'Beni radi… · Čita naglas');assert.match(target.attrs['aria-label'],/Hitno$/);
  assert.equal(target.__beniBase,'Spremno za pregled');assert.match(target.attrs['aria-label'],/Spremno za pregled/);
  I.pose(target,{...ready(),confirmedUrgent:true},{working:false,speaking:false});assert.equal(target.dataset.beniWorking,'false');assert.equal(target.dataset.beniReady,'true');assert.equal(target.dataset.beniUrgent,'true');
  const header=identityTarget('H2'),headerLabel={};
  I.paint(header,headerLabel,waiting(),'Ovaj predmet',{working:false,speaking:false});
  assert.equal(headerLabel.textContent,'Ovaj predmet · Čeka postupanje');assert.equal(header.dataset.beniPose,'front');assert.equal(header.dataset.beniListening,'false');
});

test('listening is a transient explicit UI context, never an item field or waiting state',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  const target=identityTarget(),label={},model={...waiting(),listening:true};
  I.paint(target,label,model,'Čeka na mene');assert.equal(target.dataset.beniListening,'false');assert.equal(target.dataset.beniPose,'front');
  I.pose(target,model,{listening:true,working:true,speaking:true});assert.equal(target.dataset.beniListening,'true');assert.equal(target.dataset.beniPose,'attentive');assert.equal(target.dataset.beniWorking,'true');assert.equal(target.dataset.beniSpeaking,'true');
  assert.doesNotMatch(label.textContent,/Sluša|mikrofon/);assert.doesNotMatch(target.attrs['aria-label'],/Sluša|mikrofon/);
  I.pose(target,model);assert.equal(target.dataset.beniListening,'false');assert.equal(target.dataset.beniPose,'front');assert.equal(target.dataset.beniWorking,'false');assert.equal(target.dataset.beniSpeaking,'false');
  I.pose(target,model,{listening:'true'});assert.equal(target.dataset.beniListening,'false');assert.equal(target.dataset.beniPose,'front');
});

test('only a current saved ready result enables gold ready presentation, independently of urgency',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  for(const model of [waiting(),I.presentation(value([row('FAILED')])),I.presentation(value([row('STALE')])),I.presentation(value([])),I.presentation(null)]){
    const target=identityTarget(),label={},pill={remove(){}};target.querySelector=selector=>selector==='.beni-urgent'?pill:null;
    I.paint(target,label,{...model,confirmedUrgent:true},'Čeka na mene');assert.equal(target.dataset.beniReady,'false');assert.equal(target.dataset.beniUrgent,'true');assert.equal(target.dataset.beniPose,'front');
  }
  const target=identityTarget(),label={};I.paint(target,label,ready(),'Čeka na mene');assert.equal(target.dataset.beniReady,'true');assert.equal(target.dataset.beniUrgent,'false');assert.equal(target.dataset.beniPose,'front');
});
test('reference artwork stays decorative with the same viewbox at component and actual 64px sizes',()=>{
  const sizes=[20,24,64],marks=sizes.map(size=>vector(size));
  for(let i=0;i<marks.length;i++){
    const mark=marks[i];assert.equal(mark.attrs['data-beni-asset'],'living-sheet');assert.equal(mark.attrs['data-beni-artwork'],'upright-v2');
    assert.equal(mark.attrs.viewBox,'0 0 32 40');assert.equal(mark.attrs.width,String(sizes[i]));assert.equal(mark.attrs.height,String(sizes[i]*1.25));
    assert.equal(mark.attrs['aria-hidden'],'true');assert.equal(mark.attrs.focusable,'false');
    assert.equal(descendants(mark).filter(n=>n.tag==='image').length,2);
    const master=matching(mark,'beni-paper-image')[0],copies=descendants(mark).filter(n=>n.tag==='use');assert.equal(copies.length,2);assert.ok(copies.every(n=>n.attrs.href==='#'+master.attrs.id));
    assert.equal(descendants(mark).some(n=>['text','foreignObject','filter'].includes(n.tag)),false);
  }
});

test('the fixed upright alpha PNG has the supplied candidate bytes and undistorted paper mapping',()=>{
  const mark=vector(64),image=matching(mark,'beni-paper-image')[0],bytes=readFileSync(new URL('../src/beni-assets/beni-paper-upright-v2.png',import.meta.url));
  assert.equal(bytes.length,1364086);assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  assert.equal(bytes.readUInt32BE(16),1086);assert.equal(bytes.readUInt32BE(20),1448);
  assert.equal(createHash('sha256').update(bytes).digest('hex'),'fd7be06a830def1762ccfdf5282075d211d2eda98836a55d0d705b7646062e47');
  assert.equal(image.attrs.x,'0.22985268630849198');assert.equal(image.attrs.y,'-1.5441941074523395');assert.equal(image.attrs.width,'32.46707105719238');assert.equal(image.attrs.height,'43.2894280762565');
  assert.ok(Math.abs(Number(image.attrs.width)/Number(image.attrs.height)-1086/1448)<1e-12);
  assert.equal(image.attrs.preserveAspectRatio,'xMidYMid meet');
  assert.equal(image.attrs.href,'https://app.example.invalid/v2/app/@review42/src/beni-assets/beni-paper-upright-v2.png');
  assert.deepEqual(Object.keys(image.listeners).sort(),['error','load']);
});

test('listening reuses the preserved reference asset with its original square mapping and outline',()=>{
  const mark=vector(64),image=matching(mark,'beni-listening-image')[0],shape=matching(mark,'beni-listening-clip')[0],clip=mark.children[0].children.find(n=>n.children.includes(shape)),bytes=readFileSync(new URL('../src/beni-assets/beni-paper-reference-v1.png',import.meta.url));assert.equal(bytes.length,1043378);
  assert.equal(createHash('sha256').update(bytes).digest('hex'),'7645f7f9992f04d2a047e2bdfb7d768258e693badf55d76a7107c59475bdf252');
  assert.equal(bytes.readUInt32BE(16),1254);assert.equal(bytes.readUInt32BE(20),1254);
  assert.equal(image.attrs.x,'-2.84');assert.equal(image.attrs.y,'.514');assert.equal(image.attrs.width,'38.98');assert.equal(image.attrs.height,'38.98');assert.equal(image.attrs.preserveAspectRatio,'xMidYMid meet');
  assert.equal(image.attrs.href,'https://app.example.invalid/v2/app/@review42/src/beni-assets/beni-paper-reference-v1.png');
  assert.equal(clip.tag,'clipPath');assert.equal(clip.attrs.clipPathUnits,'userSpaceOnUse');assert.equal(image.attrs['clip-path'],'url(#'+clip.attrs.id+')');
  assert.equal((shape.attrs.d.match(/[ML]/g)||[]).length,53);nearBounds(pointBounds(shape.attrs.d),[2.19569,3.00076,30.26502,37.50459]);
  assert.deepEqual(Object.keys(image.listeners).sort(),['error','load']);
});

const pointBounds=d=>{
  const values=d.match(/-?\d+(?:\.\d+)?/g).map(Number),xs=[],ys=[];
  assert.equal(values.length%2,0);for(let i=0;i<values.length;i+=2){xs.push(values[i]);ys.push(values[i+1]);}
  return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
};
const nearBounds=(actual,expected)=>actual.forEach((n,i)=>assert.ok(Math.abs(n-expected[i])<.00001));

test('the original traced capsules remain unchanged beneath the separate open working frame',()=>{
  // Independent bounds/point-count oracles from approved reference ea000349d3833630dec23833dfdf538d7f3e4e5076b09ea2238b294142044491.
  const mark=vector(64),front=matching(mark,'beni-sheet-front')[0],gaze=matching(mark,'beni-sheet-eyes')[0],expression=matching(mark,'beni-eye-expression')[0],blink=matching(mark,'beni-eye-blink')[0],eyes=matching(mark,'beni-sheet-eye');
  assert.deepEqual(front.children,[gaze,matching(mark,'beni-working-glasses')[0]]);assert.deepEqual(gaze.children,[expression]);assert.deepEqual(expression.children,[blink]);assert.deepEqual(blink.children,eyes);assert.equal(eyes.length,2);
  assert.equal(front.attrs.transform,'translate(-1.6 -0.5)');
  const expected=[{points:108,bounds:[13.18952,15.17238,15.69355,19.7631],sha:'5e3061c5a2be889ad283b44633f742ab0366b039b79c808a530bf44a937a4d9a'},{points:103,bounds:[20.49294,15.9375,22.92742,20.52823],sha:'fd692c234ae7ceb36f2b0a3424712cd1d453e9b7f4bbb731e90e749094449554'}];
  eyes.forEach((eye,i)=>{
    assert.equal(eye.tag,'path');assert.match(eye.attrs.d,/^M[MLZ0-9. -]+Z$/);assert.equal((eye.attrs.d.match(/[ML]/g)||[]).length,expected[i].points);
    assert.equal(eye.attrs.fill,'#30302e');assert.equal(eye.attrs.stroke,'none');assert.equal(eye.attrs.transform,undefined);
    assert.equal(createHash('sha256').update(eye.attrs.d).digest('hex'),expected[i].sha);
    const b=pointBounds(eye.attrs.d);nearBounds(b,expected[i].bounds);assert.ok((b[3]-b[1])/(b[2]-b[0])>1.8);
  });
  assert.equal(descendants(gaze).some(n=>n.tag==='ellipse'),false);
  assert.equal(descendants(mark).some(n=>[...n.classList].some(c=>/mouth|tongue|tie|collar/.test(c))),false);
  assert.equal(matching(mark,'beni-sheet-fold').length,0);assert.equal(matching(mark,'beni-sheet-body').length,0);
});

test('bitmap-only clipping keeps actual painted paper inside the viewport without clipping eyes or accents',()=>{
  const mark=vector(64),defs=mark.children[0],clip=descendants(defs).find(n=>n.tag==='clipPath'),shape=matching(mark,'beni-paper-clip')[0],image=matching(mark,'beni-paper-image')[0],listening=matching(mark,'beni-listening-image')[0],layers=matching(mark,'beni-paper-layer');
  assert.equal(clip.attrs.clipPathUnits,'userSpaceOnUse');assert.deepEqual(clip.children,[shape]);
  assert.equal((shape.attrs.d.match(/[ML]/g)||[]).length,49);nearBounds(pointBounds(shape.attrs.d),[3.51841,3,28.48159,37.5]);
  assert.equal(image.attrs['clip-path'],'url(#'+clip.attrs.id+')');
  assert.equal(layers.length,2);for(const node of descendants(mark).filter(n=>n!==image&&n!==listening&&!layers.includes(n)))assert.equal(node.attrs['clip-path'],undefined);
  // Transparent padding extends above/right of the viewport; paint bounds are the clip, not this image box.
  assert.ok(Number(image.attrs.y)<0);assert.ok(Number(image.attrs.x)+Number(image.attrs.width)>32);
});

test('the default unchanged bitmap master renders two locally clipped halves meeting at the fixed y26 hinge',()=>{
  const mark=vector(64),defs=mark.children[0],image=matching(mark,'beni-paper-image')[0],paper=matching(mark,'beni-sheet-paper')[0],lower=matching(mark,'beni-paper-lower')[0],upper=matching(mark,'beni-paper-upper')[0],lowerUse=lower.children[0],upperUse=upper.children[0],front=matching(mark,'beni-sheet-front')[0],readyGroup=matching(mark,'beni-sheet-ready')[0];
  assert.ok(defs.children.includes(image));assert.equal(descendants(paper).includes(image),false);assert.match(image.attrs.id,/^beni-paper-master-\d+$/);
  assert.deepEqual(paper.children,[lower,upper]);assert.deepEqual(lower.attrs,{});assert.deepEqual(lower.children,[lowerUse]);assert.deepEqual(upper.children,[upperUse,front,readyGroup]);
  const bands=[{node:upperUse,shape:matching(mark,'beni-upper-clip')[0],expected:{x:'0',y:'-4',width:'32',height:'30.6'}},{node:lowerUse,shape:matching(mark,'beni-lower-clip')[0],expected:{x:'0',y:'25.4',width:'32',height:'18.6'}}];
  for(const band of bands){const clip=descendants(defs).find(n=>n.tag==='clipPath'&&n.children.includes(band.shape));assert.equal(clip.attrs.clipPathUnits,'userSpaceOnUse');assert.equal(band.shape.tag,'rect');assert.deepEqual(band.shape.attrs,band.expected);assert.equal(band.node.tag,'use');assert.equal(band.node.attrs.href,'#'+image.attrs.id);assert.equal(band.node.attrs['clip-path'],'url(#'+clip.attrs.id+')');}
  const upperEnd=Number(bands[0].shape.attrs.y)+Number(bands[0].shape.attrs.height),lowerStart=Number(bands[1].shape.attrs.y);assert.ok(Math.abs(upperEnd-lowerStart-1.2)<1e-12);assert.ok(lowerStart<26&&upperEnd>26);
});

test('each mark has a unique subtle stationary contact gradient outside the moving paper plane',()=>{
  const marks=[vector(64),vector(64)],ids=new Set();
  for(const mark of marks){
    const defs=mark.children[0],gradient=descendants(defs).find(n=>n.tag==='radialGradient'),clip=descendants(defs).find(n=>n.tag==='clipPath'),shadow=matching(mark,'beni-sheet-contact')[0],life=matching(mark,'beni-sheet-life')[0],paper=matching(mark,'beni-sheet-paper')[0];
    assert.equal(defs.tag,'defs');assert.equal(gradient.children.length,2);assert.match(gradient.attrs.id,/^beni-paper-contact-\d+$/);
    assert.equal(gradient.children[0].attrs['stop-color'],'#000000');assert.equal(gradient.children[1].attrs['stop-opacity'],'0');
    assert.equal(shadow.tag,'ellipse');assert.equal(shadow.attrs.fill,'url(#'+gradient.attrs.id+')');
    assert.equal(shadow.attrs.cx,'16.1');assert.equal(shadow.attrs.cy,'38.1');assert.equal(shadow.attrs.rx,'12.8');assert.equal(shadow.attrs.ry,'1.1');
    assert.ok(Number(shadow.attrs.opacity)<=.4);assert.equal(shadow.attrs.stroke,'none');
    assert.deepEqual(mark.children,[defs,shadow,life]);assert.deepEqual(life.children,[paper]);
    assert.equal(descendants(paper).includes(shadow),false);assert.equal(descendants(mark).filter(n=>n.tag==='ellipse').length,1);
    const identifiers=descendants(defs).filter(n=>n.attrs.id).map(n=>n.attrs.id);assert.equal(identifiers.length,7);assert.ok(identifiers.includes(gradient.attrs.id)&&identifiers.includes(clip.attrs.id));
    for(const id of identifiers){assert.equal(ids.has(id),false);ids.add(id);}
  }
});

test('native image loading, success and failure only change presentation readiness',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  const mark=vector(64),image=matching(mark,'beni-paper-image')[0],model=waiting(),target=identityTarget(),label={};
  I.paint(target,label,model,'Čeka na mene');const business=JSON.stringify({model,data:target.dataset,label}),href=image.attrs.href,eyes=matching(mark,'beni-sheet-eye').map(n=>n.attrs.d);
  const stableAttrs=()=>{const attrs={...mark.attrs};delete attrs['data-beni-asset-status'];return attrs;},before=stableAttrs();
  assert.equal(mark.attrs['data-beni-asset-status'],'loading');
  image.listeners.load();assert.equal(mark.attrs['data-beni-asset-status'],'ready');
  image.listeners.error();assert.equal(mark.attrs['data-beni-asset-status'],'error');
  assert.deepEqual(stableAttrs(),before);assert.equal(image.attrs.href,href);assert.deepEqual(matching(mark,'beni-sheet-eye').map(n=>n.attrs.d),eyes);
  assert.equal(JSON.stringify({model,data:target.dataset,label}),business);
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8');
  assert.match(css,/\.beni-mark:not\(\[data-beni-asset-status="ready"\]\) \.beni-sheet-life,\s*\.beni-mark:not\(\[data-beni-asset-status="ready"\]\) \.beni-sheet-contact \{ opacity:0; \}/);
});

test('only explicit listening switches both local layers and restores the accepted default artwork',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});
  const mark=vector(64),target=identityTarget(),front=matching(mark,'beni-sheet-front')[0],layers=matching(mark,'beni-paper-layer'),upright=matching(mark,'beni-paper-image')[0],listening=matching(mark,'beni-listening-image')[0],edge=matching(mark,'beni-ready-edge')[0],eyes=matching(mark,'beni-sheet-eye'),originalEyes=eyes.map(n=>n.attrs.d),fixedURLs=[upright.attrs.href,listening.attrs.href],model={...ready(),listening:true,confirmedUrgent:true},pill={remove(){}};
  target.querySelectorAll=selector=>selector==='.beni-mark'?[mark]:[];target.querySelector=selector=>selector==='.beni-urgent'?pill:null;
  const assertArtwork=(artwork,master,transform,edgeD)=>{assert.equal(mark.attrs['data-beni-artwork'],artwork);assert.ok(layers.every(n=>n.attrs.href==='#'+master.attrs.id));assert.equal(front.attrs.transform,transform);assert.equal(edge.attrs.d,edgeD);assert.equal(matching(mark,'beni-sheet-front').length,1);assert.deepEqual(matching(mark,'beni-sheet-eye'),eyes);assert.deepEqual(eyes.map(n=>n.attrs.d),originalEyes);assert.deepEqual([upright.attrs.href,listening.attrs.href],fixedURLs);};
  const defaultEdge='M18 3.1C20.4 3.6 20 7.9 21.2 9.7C22.3 10.8 26.9 10.9 28.2 13.2',referenceEdge='M21.7 4.3C24 6.2 23.6 9.6 25.1 11.3C26.2 12.5 28.3 12.7 29.4 13.4';
  I.pose(target,model,{working:true,speaking:true});assertArtwork('upright-v2',upright,'translate(-1.6 -0.5)',defaultEdge);
  I.pose(target,model,{listening:true,working:true,speaking:true});assertArtwork('listening-ref',listening,'translate(0 0)',referenceEdge);
  for(const name of ['Listening','Working','Speaking','Ready','Urgent'])assert.equal(target.dataset['beni'+name],'true');
  for(const context of [{},{listening:false},{listening:'true'}]){
    I.pose(target,model,{listening:true});I.pose(target,model,context);assertArtwork('upright-v2',upright,'translate(-1.6 -0.5)',defaultEdge);assert.equal(target.dataset.beniListening,'false');
  }
});

test('late background master load and error events never overwrite the selected pose readiness',()=>{
  const mark=vector(64),upright=matching(mark,'beni-paper-image')[0],listening=matching(mark,'beni-listening-image')[0],status=()=>mark.attrs['data-beni-asset-status'];
  assert.equal(status(),'loading');mark.__beniSelectArtwork(true);assert.equal(status(),'loading');
  upright.listeners.load();assert.equal(status(),'loading','a late upright load does not make the listening image ready');
  mark.__beniSelectArtwork(false);assert.equal(status(),'ready');listening.listeners.error();assert.equal(status(),'ready');
  mark.__beniSelectArtwork(true);assert.equal(status(),'error');upright.listeners.error();assert.equal(status(),'error');
  listening.listeners.load();assert.equal(status(),'ready');upright.listeners.error();assert.equal(status(),'ready');
  mark.__beniSelectArtwork(false);assert.equal(status(),'error');upright.listeners.load();assert.equal(status(),'ready');
  listening.listeners.error();assert.equal(status(),'ready');mark.__beniSelectArtwork(true);assert.equal(status(),'error');
});

test('asset URL captures the loaded same-origin script prefix for primary, preview and local rendering',()=>{
  for(const [script,expected] of [
    ['https://app.example.invalid/v2/app/@token77/src/beni-identity.js','https://app.example.invalid/v2/app/@token77/src/beni-assets/beni-paper-upright-v2.png'],
    ['http://127.0.0.1:4317/v2/preview/src/beni-identity.js','http://127.0.0.1:4317/v2/preview/src/beni-assets/beni-paper-upright-v2.png'],
    ['http://127.0.0.1:4317/src/beni-identity.js','http://127.0.0.1:4317/src/beni-assets/beni-paper-upright-v2.png']
  ]){
    const sandbox={matchMedia:()=>({matches:false}),document:{currentScript:{src:script}}};vm.runInNewContext(identitySource,{window:sandbox,URL});
    sandbox.document.currentScript=null;const mark=vector(64,sandbox.VxBeniIdentity),image=matching(mark,'beni-paper-image')[0],listening=matching(mark,'beni-listening-image')[0];
    assert.equal(image.attrs.href,expected);assert.equal(new URL(image.attrs.href).origin,new URL(script).origin);
    assert.equal(listening.attrs.href,expected.replace('beni-paper-upright-v2.png','beni-paper-reference-v1.png'));assert.equal(new URL(listening.attrs.href).origin,new URL(script).origin);
  }
});

test('missing loaded script base leaves artwork unavailable without an unversioned or foreign fallback',()=>{
  for(const document of [undefined,{currentScript:null},{currentScript:{src:''}}]){
    const sandbox={matchMedia:()=>({matches:false}),document};vm.runInNewContext(identitySource,{window:sandbox,URL});
    const mark=vector(64,sandbox.VxBeniIdentity),image=matching(mark,'beni-paper-image')[0],listening=matching(mark,'beni-listening-image')[0];
    assert.equal(mark.attrs['data-beni-asset-status'],'error');assert.equal(image.attrs.href,undefined);assert.equal(listening.attrs.href,undefined);
    mark.__beniSelectArtwork(true);assert.equal(mark.attrs['data-beni-asset-status'],'error');assert.equal(listening.attrs.href,undefined);
    assert.equal(descendants(mark).filter(n=>n.tag==='image').length,2);
  }
});

test('idle four-second fidget and distinct work clocks preserve front paper without hover or focus freezing',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),loops=[...css.matchAll(/@keyframes (beni-[a-z-]+) \{([\s\S]*?)\n\}/g)],frames=Object.fromEntries(loops.map(x=>[x[1],x[2]]));
  assert.deepEqual(loops.map(x=>x[1]),['beni-weight-shift','beni-weight-lean','beni-weight-look','beni-upper-look','beni-upper-gaze','beni-natural-blink','beni-focused-shift','beni-focused-nod','beni-read-look','beni-work-expression','beni-listening-nod']);
  assert.equal((css.match(/:beni-weight-[a-z]+ 4s ease-in-out infinite/g)||[]).length,3);assert.equal((css.match(/7\.4s ease-in-out infinite/g)||[]).length,1);
  const work=css.match(/\.beni-identity\[data-beni-ambient="true"\]\[data-beni-working="true"\] \{([^}]+)\}/);assert.ok(work);
  assert.match(work[1],/--beni-life-animation:beni-focused-shift 2\.8s ease-in-out infinite/);assert.match(work[1],/--beni-paper-animation:beni-focused-nod 2\.8s ease-in-out infinite/);assert.match(work[1],/--beni-eye-animation:beni-read-look 2\.2s ease-in-out infinite/);assert.match(work[1],/--beni-expression-animation:beni-work-expression 3\.2s ease-in-out infinite/);
  const lean=frames['beni-weight-lean'],shift=frames['beni-weight-shift'],look=frames['beni-weight-look'],blink=frames['beni-natural-blink'],paper=css.match(/(?:^|\n)\.beni-sheet-paper\s*\{([^}]+)\}/)[1];
  assert.match(lean,/0%,12%,88%,100% \{ rotate:0deg; \}/);assert.match(lean,/28%,42% \{ rotate:4\.2deg; \}/);assert.match(lean,/58%,72% \{ rotate:-4\.2deg; \}/);
  assert.match(shift,/0%,12%,88%,100% \{ x:0; y:0; width:32px; \}/);assert.match(shift,/28%,42% \{ x:2\.13px; y:0; width:31\.04px; \}/);assert.match(shift,/58%,72% \{ x:-1\.17px; y:0; width:31\.04px; \}/);assert.ok([...shift.matchAll(/\by:([^;]+);/g)].every(x=>x[1]==='0'));
  assert.match(paper,/transform-box:view-box/);assert.match(paper,/transform-origin:16px 37\.5px/);assert.match(paper,/animation:var\(--beni-paper-animation,none\)/);
  assert.match(look,/translate:\.32px 0px/);assert.match(look,/translate:-\.32px \.04px/);
  assert.match(blink,/0%,96%,100% \{ scale:1 1; \}/);assert.match(blink,/97\.5% \{ scale:1 \.06; \}/);assert.match(blink,/99% \{ scale:1 1; \}/);
  assert.match(css,/\.beni-eye-blink \{[^}]*scale:1 1;[^}]*animation:var\(--beni-blink-animation,none\)/);
  assert.doesNotMatch(css,/(?:\{|;)\s*d\s*:|--beni-eye-(?:x|y)|\.beni-sheet-eye\s*\{\s*animation/);
  assert.match(css,/\[data-beni-working="true"\]/);assert.doesNotMatch(css,/\[data-beni-speaking="false"\]/);
  assert.doesNotMatch(css,/animation-play-state\s*:\s*paused|\[data-beni-pose="back"\]|scaleX\(/);
  assert.match(css,/\.beni-sheet-front \{ visibility:visible; opacity:1; \}/);
  assert.match(css,/\.beni-sheet-life,\.beni-sheet-paper,\.beni-paper-upper,\.beni-sheet-eyes,\.beni-eye-expression,\.beni-eye-blink \{ animation:none!important; \}/);
  assert.match(css,/\.beni-sheet-life,\.beni-sheet-front,\.beni-eye-expression \{ transition:none!important; \}/);
  assert.doesNotMatch(css,/\[data-beni-listening="true"\][^{]*\.beni-sheet-life\s*\{[^}]*rotate/);
  assert.match(css,/transition:transform 200ms ease-in-out/);
});

test('five-second upper look keeps the y26 join fixed and gives no extra motion to the lower paper',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),upper=css.match(/(?:^|\n)\.beni-paper-upper \{([^}]+)\}/),look=css.match(/@keyframes beni-upper-look \{([\s\S]*?)\n\}/),gaze=css.match(/@keyframes beni-upper-gaze \{([\s\S]*?)\n\}/);
  assert.ok(upper&&look&&gaze);assert.match(upper[1],/transform-origin:16px 26px/);assert.match(upper[1],/transform:skewX\(0deg\)/);assert.match(upper[1],/animation:var\(--beni-upper-animation,none\)/);
  assert.match(look[1],/0%,50%,100% \{ transform:skewX\(0deg\); \}/);assert.match(look[1],/62%,68% \{ transform:skewX\(7\.5deg\); \}/);assert.match(look[1],/82%,88% \{ transform:skewX\(-7\.5deg\); \}/);
  assert.match(gaze[1],/62%,68% \{ translate:-\.65px 0px; \}/);assert.match(gaze[1],/82%,88% \{ translate:\.65px 0px; \}/);
  const gate=css.match(/\.beni-identity\[data-beni-ambient="true"\]:is\(\[data-beni-visual="idle"\],\[data-beni-visual="attention"\],\[data-beni-visual="ready"\]\):not\(\[data-beni-working="true"\]\):not\(\[data-beni-listening="true"\]\):not\(\[data-beni-speaking="true"\]\) \{([^}]+)\}/);assert.ok(gate);
  assert.match(gate[1],/--beni-upper-animation:beni-upper-look 5s ease-in-out infinite/);assert.match(gate[1],/--beni-eye-animation:beni-upper-gaze 5s ease-in-out infinite/);
  assert.doesNotMatch(css,/\.beni-paper-lower[^{}]*\{[^}]*(?:animation|transform|translate|rotate)\s*:/);
  for(const degrees of [-7.5,7.5]){const displacement=y=>(y-26)*Math.tan(degrees*Math.PI/180);assert.equal(Math.abs(displacement(26)),0);assert.ok(Math.abs(displacement(3))>3&&Math.abs(displacement(3))<3.1);assert.ok(Math.abs(displacement(26.6))<.079&&Math.abs(displacement(25.4))<.079);}
});

test('three gold rays and curl edge appear only for ready without active work',()=>{
  const mark=vector(64),group=matching(mark,'beni-sheet-ready')[0],rays=matching(mark,'beni-ready-rays')[0],edge=matching(mark,'beni-ready-edge')[0];
  assert.deepEqual(group.children,[rays,edge]);assert.equal((rays.attrs.d.match(/M/g)||[]).length,3);assert.equal((rays.attrs.d.match(/L/g)||[]).length,3);
  const p=rays.attrs.d.match(/-?\d+(?:\.\d+)?/g).map(Number);assert.equal(p.length,12);
  for(let i=0;i<p.length;i+=4){const length=Math.hypot(p[i+2]-p[i],p[i+3]-p[i+1]);assert.ok(length>=2.1&&length<=2.7);}
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8');assert.match(css,/\.beni-sheet-ready \{ display:none;[^}]*stroke:var\(--beni-brass\)/);
  assert.match(css,/\.beni-ready-rays \{ stroke-width:1\.35; \}/);assert.match(css,/\.beni-ready-edge \{ stroke-width:\.65; opacity:1; \}/);
  assert.match(css,/\[data-beni-ready="true"\]\[data-beni-working="false"\] \.beni-sheet-ready \{ display:block; \}/);
  assert.doesNotMatch(css,/\[data-beni-ready="true"\] \.beni-sheet-ready|\[data-beni-(?:working|speaking|urgent|listening)="true"\] \.beni-sheet-ready/);
});

test('actual work alone selects two thin round open black rims while keeping the real eyes and business flags',()=>{
  const mark=vector(64),front=matching(mark,'beni-sheet-front')[0],gaze=matching(mark,'beni-sheet-eyes')[0],expression=matching(mark,'beni-eye-expression')[0],blink=matching(mark,'beni-eye-blink')[0],glasses=matching(mark,'beni-working-glasses')[0],rims=matching(mark,'beni-glasses-rim'),bridge=matching(mark,'beni-glasses-bridge')[0];
  assert.ok(front.children.includes(glasses));assert.equal(descendants(gaze).includes(glasses),false);assert.equal(descendants(expression).includes(glasses),false);assert.equal(descendants(blink).includes(glasses),false);
  assert.equal(glasses.attrs.fill,'none');assert.equal(glasses.attrs.stroke,'#232422');assert.equal(glasses.attrs['stroke-width'],'.36');assert.deepEqual(glasses.children,[...rims,bridge]);assert.equal(rims.length,2);
  const expected=[{cx:'14.44',cy:'17.85',r:'2.8'},{cx:'21.71',cy:'17.85',r:'2.8'}];
  rims.forEach((rim,i)=>{assert.equal(rim.tag,'circle');assert.deepEqual(rim.attrs,expected[i]);});assert.equal(bridge.tag,'path');assert.equal(bridge.attrs.d,'M17.21 17.45Q18.075 16.95 18.94 17.45M11.73 17.15L10.65 16.95M24.42 17.15L25.5 16.95');
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8');assert.match(css,/\.beni-working-glasses \{ display:none; fill:none; stroke:#232422; \}/);
  assert.match(css,/\[data-beni-working="true"\] \.beni-working-glasses \{ display:block; \}/);assert.doesNotMatch(css,/\[data-beni-(?:ready|speaking|urgent|listening)="true"\] \.beni-working-glasses/);
});

test('only working aligns the unchanged capsule pair with level round rims and shared restrained gaze',()=>{
  const eyes=matching(vector(64),'beni-sheet-eye');assert.equal(eyes[0].classList.has('beni-eye-left'),true);assert.equal(eyes[1].classList.has('beni-eye-right'),true);
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8');assert.match(css,/\.beni-sheet-eye \{ translate:0px 0px; \}/);
  assert.match(css,/\[data-beni-working="true"\]:not\(\[data-beni-listening="true"\]\) \.beni-eye-left \{ translate:0px \.38px; \}/);assert.match(css,/\[data-beni-working="true"\]:not\(\[data-beni-listening="true"\]\) \.beni-eye-right \{ translate:0px -\.38px; \}/);
  assert.doesNotMatch(css,/\[data-beni-(?:listening|ready|urgent|speaking|visual)=[^\]]+\] \.beni-eye-(?:left|right)/);
  const centered=eyes.map((eye,i)=>{const b=pointBounds(eye.attrs.d);return (b[1]+b[3])/2+(i===0?.38:-.38);});assert.ok(Math.abs(centered[0]-centered[1])<.006);assert.ok(centered.every(y=>Math.abs(y-17.85)<.003));
  const read=css.match(/@keyframes beni-read-look \{([\s\S]*?)\n\}/);assert.ok(read);assert.match(read[1],/0%,100% \{ translate:0px \.2px; \}/);assert.match(read[1],/35% \{ translate:\.4px \.45px; \}/);assert.match(read[1],/75% \{ translate:-\.4px \.25px; \}/);
  assert.doesNotMatch(css,/\.beni-eye-(?:left|right) \{[^}]*animation:/);
});

test('idle listening and work expressions preserve capsule geometry and meaningful static reduced state',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),base=css.match(/(?:^|\n)\.beni-eye-expression \{([^}]+)\}/),work='[data-beni-working="true"] .beni-eye-expression { scale:1 .78; }',listening='[data-beni-listening="true"] .beni-eye-expression { scale:1 1; }';
  assert.ok(base);assert.match(base[1],/transform-box:view-box/);assert.match(base[1],/transform-origin:18\.075px 17\.85px/);assert.match(base[1],/scale:1 1/);assert.match(base[1],/animation:var\(--beni-expression-animation,none\)/);
  assert.ok(css.indexOf(work)>=0);assert.ok(css.indexOf(listening)>css.indexOf(work),'explicit listening expression wins when work also remains active');
  const focus=css.match(/@keyframes beni-work-expression \{([\s\S]*?)\n\}/);assert.ok(focus);assert.match(focus[1],/0%,100% \{ scale:1 \.78; \}/);assert.match(focus[1],/35% \{ scale:1 \.68; \}/);assert.match(focus[1],/70% \{ scale:1 \.82; \}/);
  assert.match(css,/\[data-beni-ambient="true"\] \.beni-eye-expression \{ transition:scale 160ms ease-in-out; \}/);
  assert.doesNotMatch(css,/\[data-beni-(?:ready|urgent|speaking|visual)=[^\]]+\] \.beni-eye-expression/);
  const reduced=css.slice(css.indexOf('@media(prefers-reduced-motion:reduce)'));assert.match(reduced,/\.beni-sheet-life,\.beni-sheet-front,\.beni-eye-expression \{ transition:none!important; \}/);assert.doesNotMatch(reduced,/\.beni-eye-expression[^}]*scale\s*:/);
});

test('explicit listening adds a foot-anchored lean and small nod while retaining the reference gaze and blink',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),gate=css.match(/\.beni-identity\[data-beni-ambient="true"\]\[data-beni-listening="true"\] \{([^}]+)\}/),nod=css.match(/@keyframes beni-listening-nod \{([\s\S]*?)\n\}/),paper=css.match(/(?:^|\n)\.beni-sheet-paper\s*\{([^}]+)\}/);assert.ok(gate&&nod&&paper);
  for(const name of ['life','upper','eye','expression'])assert.ok(gate[1].includes('--beni-'+name+'-animation:none;'));assert.doesNotMatch(gate[1],/--beni-blink-animation/);
  assert.match(gate[1],/--beni-paper-animation:beni-listening-nod 3\.8s ease-in-out infinite/);
  assert.match(nod[1],/0%,18%,70%,100% \{ scale:1 1; \}/);assert.match(nod[1],/36%,44% \{ scale:1 \.975; \}/);assert.doesNotMatch(nod[1],/rotate|translate|skew|scaleX/);
  assert.match(paper[1],/transform-origin:16px 37\.5px/);assert.match(paper[1],/rotate:0deg; scale:1 1/);
  const nodY=y=>37.5+(y-37.5)*.975;assert.equal(nodY(37.5),37.5);assert.ok(nodY(3)-3>.86&&nodY(3)-3<.87);
  const lean=css.match(/(?:^|\n)\.beni-identity\[data-beni-listening="true"\] \.beni-sheet-life \{([^}]+)\}/);assert.ok(lean);assert.match(lean[1],/transform-origin:16px 37\.5px; transform:skewX\(-6deg\)/);
  const shearX=(x,y)=>x+(y-37.5)*Math.tan(-6*Math.PI/180);for(const x of [3,16,29])assert.equal(shearX(x,37.5),x);assert.ok(shearX(16,3)-16>3.6&&shearX(16,3)-16<3.7);
  // This static explicit-listening selector also applies when ambient motion is paused or reduced.
  assert.equal((css.match(/transform:skewX\(-6deg\)/g)||[]).length,1);const reduced=css.slice(css.indexOf('@media(prefers-reduced-motion:reduce)'));assert.doesNotMatch(reduced,/\.beni-sheet-life[^{}]*\{[^}]*(?:transform|transform-origin)\s*:/);
  assert.match(css,/\[data-beni-listening="true"\] \.beni-sheet-eyes \{ translate:0px 0px; \}/);assert.doesNotMatch(css,/\[data-beni-listening="true"\][^{]*\.beni-sheet-life\s*\{[^}]*rotate/);
  const working=css.indexOf('[data-beni-working="true"] {'),listening=css.indexOf('[data-beni-listening="true"] {');assert.ok(working>=0&&listening>working);
});

test('explicit pause reduced motion and unknown state cancel owned finite gestures without new motion',()=>{
  vm.runInNewContext(readFileSync(new URL('../src/beni-state.js',import.meta.url),'utf8'),{window});const saved=window.matchMedia;
  try{for(const mode of ['paused','reduced','unknown']){
    window.matchMedia=()=>({matches:mode==='reduced'});let created=0;const cancelled=new Set(),animations=['beni-ready-lift','beni-working','beni-speaking'].map(id=>({id,cancel(){cancelled.add(id);}}));
    const paper={getAnimations:()=>animations,animate(){created++;}},target=identityTarget();target.dataset.beniAmbient=mode==='paused'?'false':'true';target.querySelector=selector=>selector==='.beni-sheet-paper'?paper:null;target.querySelectorAll=()=>[paper];
    I.pose(target,mode==='unknown'?I.presentation(null):ready(),mode==='unknown'?{}:{working:true,speaking:true});
    assert.equal(created,0);assert.deepEqual([...cancelled].sort(),['beni-ready-lift','beni-speaking','beni-working']);assert.equal(target.dataset.beniPose,'front');assert.equal(target.dataset.beniListening,'false');
  }}finally{window.matchMedia=saved;}
});

test('inner character viewport locally overrides generic SVG icon dimensions and paint while static',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),global=readFileSync(new URL('../src/app.css',import.meta.url),'utf8');
  const icon=global.match(/(?:^|\n)svg\s*\{([^}]+)\}/),viewport=css.match(/(?:^|\n)\.beni-sheet-life\s*\{([^}]+)\}/);
  assert.ok(icon);assert.ok(viewport);assert.match(icon[1],/width:\s*18px/);assert.match(icon[1],/height:\s*18px/);
  for(const declaration of [/\bx:\s*0\s*;/,/\by:\s*0\s*;/,/\bwidth:\s*32px\s*;/,/\bheight:\s*40px\s*;/,/\bfill:\s*inherit\s*;/,/\bstroke:\s*none\s*;/])assert.match(viewport[1],declaration);
  const life=matching(vector(64),'beni-sheet-life')[0];assert.equal(life.attrs.viewBox,'0 0 32 40');assert.equal(life.attrs.width,'32');assert.equal(life.attrs.height,'40');
});

test('ready gesture targets the actual whole paper and stays off when paused or reduced',()=>{
  const saved=window.matchMedia,calls=[],paper={animate(frames,options){calls.push({frames,options});}},target={dataset:{beniAmbient:'true'},getClientRects:()=>[1],querySelector(selector){assert.equal(selector,'.beni-sheet-paper');return paper;}};
  try{
    window.matchMedia=()=>({matches:false});I.lift([target]);assert.equal(calls.length,1);assert.equal(calls[0].options.id,'beni-ready-lift');assert.equal(calls[0].options.duration,360);
    target.dataset.beniAmbient='false';I.lift([target]);assert.equal(calls.length,1);
    target.dataset.beniAmbient='true';window.matchMedia=()=>({matches:true});I.lift([target]);assert.equal(calls.length,1);
  }finally{window.matchMedia=saved;}
});
test('ambient preference defaults on only after a successful per-tab storage write',()=>{
  const s=storage(),a=I.ambient(s);assert.equal(a.available(),true);assert.equal(a.enabled(),true);assert.equal(s.getItem('vindex.beni.ambient.v1'),'true');
});
test('ambient pause persists across same-tab recreation and resumes only explicitly',()=>{
  const s=storage(),a=I.ambient(s);assert.equal(a.toggle(),false);assert.equal(a.enabled(),false);assert.equal(I.ambient(s).enabled(),false);
  assert.equal(a.toggle(),true);assert.equal(I.ambient(s).enabled(),true);
});
test('ambient preference uses only its non-sensitive boolean key, separate from ready receipts',()=>{
  const calls=[],s={getItem(k){calls.push(['get',k]);return null;},setItem(k,v){calls.push(['set',k,v]);}};
  const a=I.ambient(s);a.toggle();assert.ok(calls.every(x=>x[1]==='vindex.beni.ambient.v1'));assert.deepEqual(calls.filter(x=>x[0]==='set').map(x=>x[2]),['true','false']);
});
test('blocked preference read leaves ambient motion static with no write attempt',()=>{
  let writes=0;const a=I.ambient({getItem(){throw Error('blocked');},setItem(){writes++;}});assert.equal(a.available(),false);assert.equal(a.enabled(),false);assert.equal(a.toggle(),false);assert.equal(writes,0);
});
test('blocked initial write disables ambient motion even when reading is allowed',()=>{
  const a=I.ambient({getItem(){return null;},setItem(){throw Error('blocked');}});assert.equal(a.available(),false);assert.equal(a.enabled(),false);
});
test('malformed saved preference stays static instead of guessing a setting',()=>{
  for(const malformed of ['1','TRUE','{"enabled":true}','null']){const s=storage();s.setItem('vindex.beni.ambient.v1',malformed);const a=I.ambient(s);assert.equal(a.available(),false);assert.equal(a.enabled(),false);}
});
test('failed later preference write stops motion and never silently retries',()=>{
  let writes=0;const a=I.ambient({getItem(){return null;},setItem(){if(++writes>1)throw Error('blocked');}});
  assert.equal(a.enabled(),true);assert.equal(a.toggle(),false);assert.equal(a.available(),false);assert.equal(a.enabled(),false);assert.equal(a.toggle(),false);assert.equal(writes,2);
});
