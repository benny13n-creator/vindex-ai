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
  const doc={createElementNS(ns,tag){assert.equal(ns,'http://www.w3.org/2000/svg');return {tag,attrs:{},children:[],classList:new Set(),style:{setProperty(){}},setAttribute(k,v){this.attrs[k]=String(v);},append(...nodes){this.children.push(...nodes);}};}};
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
test('both clearer oval eyes and the small tie belong to the same front-only group',()=>{
  const mark=vector(52),front=matching(mark,'beni-sheet-front');assert.equal(front.length,1);
  const eyes=descendants(mark).filter(n=>n.tag==='ellipse');assert.equal(eyes.length,2);
  for(const eye of eyes){assert.ok(descendants(front[0]).includes(eye));assert.ok(Number(eye.attrs.rx)>=1.2);assert.ok(Number(eye.attrs.ry)>=2.5);assert.ok(Number(eye.attrs.ry)>Number(eye.attrs.rx)*1.5);}
  const tie=matching(mark,'beni-sheet-tie');assert.equal(tie.length,1);assert.ok(descendants(front[0]).includes(tie[0]));
  assert.equal(matching(mark,'beni-sheet-tie-blade').length,1);assert.equal(matching(mark,'beni-sheet-tie-knot').length,1);
  assert.match(matching(mark,'beni-sheet-tie-blade')[0].attrs.fill,/^var\(--beni-tie,#[0-9a-f]{6}\)$/);
  assert.match(matching(mark,'beni-sheet-tie-knot')[0].attrs.fill,/^var\(--beni-tie-knot,#[0-9a-f]{6}\)$/);
});
test('tie stays small below the eyes and fold shading has a restrained vector crease',()=>{
  const mark=vector(56),tie=matching(mark,'beni-sheet-tie')[0],points=[];
  for(const node of tie.children){assert.match(node.attrs.d,/^[MLZ0-9. -]+$/);const coordinates=node.attrs.d.match(/-?\d+(?:\.\d+)?/g).map(Number);assert.equal(coordinates.length%2,0);for(let i=0;i<coordinates.length;i+=2)points.push([coordinates[i],coordinates[i+1]]);}
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);assert.ok(Math.max(...xs)-Math.min(...xs)<=3.5);assert.ok(Math.max(...ys)-Math.min(...ys)<=8);
  const eyeBottom=Math.max(...descendants(mark).filter(n=>n.tag==='ellipse').map(n=>Number(n.attrs.cy)+Number(n.attrs.ry)));
  assert.ok(Math.min(...ys)>eyeBottom&&Math.max(...ys)<35);
  const crease=matching(mark,'beni-sheet-fold-crease')[0];assert.equal(crease.attrs.fill,'none');assert.ok(Number(crease.attrs['stroke-width'])<=0.6);
  assert.equal(crease.attrs['stroke-linecap'],'round');assert.match(crease.attrs.stroke,/^var\(--beni-fold-line,#[0-9a-f]{6}\)$/);
});
