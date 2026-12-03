import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const window={matchMedia:()=>({matches:false})};vm.runInNewContext(readFileSync(new URL('../src/beni-identity.js',import.meta.url),'utf8'),{window});const I=window.VxBeniIdentity;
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
test('reduced motion creates no native animation',()=>{window.matchMedia=()=>({matches:true});let calls=0;I.lift([{getClientRects:()=>[1],querySelector:()=>({animate(){calls++;}})}]);assert.equal(calls,0);});

function vector(size){
  const doc={createElementNS(ns,tag){assert.equal(ns,'http://www.w3.org/2000/svg');return {tag,attrs:{},children:[],classList:new Set(),style:{values:{},setProperty(k,v){this.values[k]=String(v);}},setAttribute(k,v){this.attrs[k]=String(v);},append(...nodes){this.children.push(...nodes);}};}};
  return I.mark(doc,size);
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
  assert.equal(target.dataset.beniPose,'back');assert.equal(target.dataset.beniUrgent,'true');
  assert.equal(target.dataset.beniReady,'true');assert.equal(target.dataset.beniSpeaking,'true');
  assert.equal(label.textContent,'Beni radi… · Čita naglas');assert.match(target.attrs['aria-label'],/Hitno$/);
  const header=identityTarget('H2'),headerLabel={};
  I.paint(header,headerLabel,waiting(),'Ovaj predmet',{working:false,speaking:false});
  assert.equal(headerLabel.textContent,'Ovaj predmet · Čeka postupanje');assert.equal(header.dataset.beniPose,'attentive');
});
test('paper identity remains a single decorative vector at small and actual larger sizes',()=>{
  const marks=[20,24,52,56].map(vector);
  for(let i=0;i<marks.length;i++){
    const mark=marks[i],size=[20,24,52,56][i];
    assert.equal(mark.attrs['data-beni-asset'],'living-sheet');assert.equal(mark.attrs.viewBox,'0 0 32 40');
    assert.equal(mark.attrs.width,String(size));assert.equal(mark.attrs.height,String(size*1.25));
    assert.equal(mark.attrs['aria-hidden'],'true');assert.equal(mark.attrs.focusable,'false');
    assert.equal(matching(mark,'beni-sheet-body').length,1);assert.equal(matching(mark,'beni-sheet-fold').length,1);
    assert.equal(matching(mark,'beni-sheet-fold-crease').length,1);
    assert.equal(descendants(mark).some(n=>['text','image','use','foreignObject','filter'].includes(n.tag)),false);
    assert.equal(matching(mark,'beni-sheet-body')[0].attrs.d,matching(marks[0],'beni-sheet-body')[0].attrs.d);
  }
});
test('the front-only group contains exactly two larger original-style oval eyes',()=>{
  const mark=vector(52),front=matching(mark,'beni-sheet-front');assert.equal(front.length,1);
  const eyes=descendants(mark).filter(n=>n.tag==='ellipse');assert.equal(eyes.length,2);
  for(const eye of eyes){assert.ok(descendants(front[0]).includes(eye));assert.equal(Number(eye.attrs.rx),2);assert.equal(Number(eye.attrs.ry),3.8);assert.ok(Number(eye.attrs.ry)>Number(eye.attrs.rx)*1.5);}
  assert.deepEqual(front[0].children,matching(mark,'beni-sheet-eyes'));assert.equal(front[0].children[0].children.length,2);
});
test('paper has no mouth, tongue, necktie or collar geometry and retains its restrained fold crease',()=>{
  const mark=vector(56),nodes=descendants(mark),paths=nodes.filter(n=>n.tag==='path');assert.equal(paths.length,6);
  assert.equal(nodes.some(n=>[...n.classList].some(c=>/mouth|tongue|tie|collar/.test(c))),false);
  assert.deepEqual(paths.map(p=>[...p.classList].find(c=>c!=='beni-geometry-path')),['beni-sheet-body','beni-sheet-edge','beni-sheet-fold-shadow','beni-sheet-fold','beni-sheet-fold-crease','beni-sheet-ready']);
  assert.doesNotMatch(readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),/--beni-tie|beni-sheet-(tie|collar|mouth|tongue)/);
  const crease=matching(mark,'beni-sheet-fold-crease')[0];assert.equal(crease.attrs.fill,'none');assert.ok(Number(crease.attrs['stroke-width'])<=0.6);
  assert.equal(crease.attrs['stroke-linecap'],'round');assert.match(crease.attrs.stroke,/^var\(--beni-fold-line,#[0-9a-f]{6}\)$/);
});

test('native movement preserves every approved paper and fold path with explicit larger eyes only',()=>{
  const mark=vector(52),life=matching(mark,'beni-sheet-life');assert.equal(life.length,1);assert.deepEqual(mark.children,[life[0]]);
  assert.equal(life[0].tag,'svg');assert.deepEqual(life[0].attrs,{x:'0',y:'0',width:'32',height:'40',viewBox:'0 0 32 40',preserveAspectRatio:'none',overflow:'visible',focusable:'false'});
  assert.ok(life[0].children.includes(matching(mark,'beni-sheet-front')[0]));
  assert.deepEqual(descendants(mark).filter(n=>n.tag==='path').map(n=>n.attrs.d),[
    'M9 3C6 3 5 5 4.5 8L2.2 31Q1 37 6.5 37.5L24.6 37.3Q27 37.2 27.6 33L30.5 15C31 12 26 6 22.6 4.7Q20.5 3.5 17.5 3.3Z',
    'M6.5 37.5Q24 34 29.6 18L27.6 33Q27 37.2 24.6 37.3Z',
    'M20.7 4.1Q23 6 23.1 11.1Q23.3 14.2 28.7 14.3L30.4 16.9L30.5 15Q28.5 10 20.7 4.1Z',
    'M20.2 3.8Q22.8 5.5 23.1 9.5Q23.5 12 25.1 12.5L29.1 13.7Q30.4 14.2 30.5 15C30.5 12 26 6 22.6 4.7Z',
    'M20.7 4.1C22.9 5.9 23 8.8 23.6 10.5C24.2 12 26.5 12.5 29.2 13.9',
    'M25.8 2.2L26.4 0.8M28.2 4.3L29.6 3.1M29.1 6.6L30.7 6.3'
  ]);
  assert.deepEqual(descendants(mark).filter(n=>n.tag==='ellipse').map(n=>n.attrs),[
    {cx:'12.4',cy:'17.7',rx:'2',ry:'3.8',transform:'rotate(12 12.4 17.7)'},
    {cx:'20.7',cy:'18.3',rx:'2',ry:'3.8',transform:'rotate(12 20.7 18.3)'}
  ]);
  for(const eye of descendants(mark).filter(n=>n.tag==='ellipse')){
    assert.equal(eye.style.values['--beni-eye-x'],eye.attrs.cx+'px');assert.equal(eye.style.values['--beni-eye-y'],eye.attrs.cy+'px');
    for(const side of ['left','right'])for(const axis of ['x','y'])assert.ok(Number.isFinite(parseFloat(eye.style.values['--beni-eye-'+side+'-'+axis])));
  }
});

test('each native lean uses the same exact commands and a rigid 2.4 degree bottom anchor',()=>{
  const paths=descendants(vector(52)).filter(n=>n.tag==='path');assert.equal(paths.length,6);
  const numbers=d=>d.match(/-?\d+(?:\.\d+)?/g).map(Number);
  for(const path of paths){
    assert.ok(path.classList.has('beni-geometry-path'));assert.equal(path.style.values['--beni-path-rest'],'path("'+path.attrs.d+'")');
    const base=numbers(path.attrs.d);
    for(const [name,degrees] of [['left',-2.4],['right',2.4]]){
      const value=path.style.values['--beni-path-'+name];assert.match(value,/^path\("[MLCQZ0-9. -]+"\)$/);
      const d=value.slice(6,-2),lean=numbers(d);assert.equal(lean.length,base.length);assert.equal(d.match(/[MLCQZ]/g).join(''),path.attrs.d.match(/[MLCQZ]/g).join(''));
      const a=degrees*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
      for(let i=0;i<base.length;i+=2){const x=base[i]-16,y=base[i+1]-37.5;assert.ok(Math.abs(lean[i]-(16+x*c-y*s))<.00001);assert.ok(Math.abs(lean[i+1]-(37.5+x*s+y*c))<.00001);}
    }
  }
});

test('decorative contract has three geometry clocks, continuous real working, and static pause/reduce',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),loops=[...css.matchAll(/@keyframes (beni-weight-[a-z]+) \{([\s\S]*?)\n\}/g)];
  assert.deepEqual(loops.map(x=>x[1]),['beni-weight-shift','beni-weight-lean','beni-weight-look']);
  for(const loop of loops)assert.doesNotMatch(loop[2],/transform|\brx\s*:|\bry\s*:/);
  assert.equal((css.match(/8s ease-in-out infinite/g)||[]).length,3);
  assert.match(css,/\[data-beni-working="true"\]/);assert.doesNotMatch(css,/\[data-beni-working="false"\]|\[data-beni-speaking="false"\]/);
  assert.match(css,/\.beni-identity:is\(:hover,:focus-within\) \.beni-geometry-path/);
  assert.match(css,/\.beni-head:has\(:focus-visible\) \.beni-geometry-path/);
  assert.match(css,/\.beni-sheet-life,\.beni-geometry-path,\.beni-sheet-eyes ellipse \{ animation:none!important; \}/);
  assert.match(css,/transition:transform 300ms ease-in-out/);assert.match(css,/transition:visibility 0s linear 250ms,opacity 50ms linear 250ms/);
  assert.match(css,/\.beni-mark,\.beni-sheet-front \{ transition:none!important; \}/);
});

test('inner character viewport locally overrides generic SVG icon dimensions and paint while static',()=>{
  const css=readFileSync(new URL('../src/beni.css',import.meta.url),'utf8'),global=readFileSync(new URL('../src/app.css',import.meta.url),'utf8');
  const icon=global.match(/(?:^|\n)svg\s*\{([^}]+)\}/),viewport=css.match(/(?:^|\n)\.beni-sheet-life\s*\{([^}]+)\}/);
  assert.ok(icon,'the existing generic SVG icon rule is part of the regression');assert.ok(viewport,'the character has its own higher-specificity viewport rule');
  assert.match(icon[1],/width:\s*18px/);assert.match(icon[1],/height:\s*18px/);
  for(const declaration of [/\bx:\s*0\s*;/,/\by:\s*0\s*;/,/\bwidth:\s*32px\s*;/,/\bheight:\s*40px\s*;/,/\bfill:\s*inherit\s*;/,/\bstroke:\s*none\s*;/])assert.match(viewport[1],declaration);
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
