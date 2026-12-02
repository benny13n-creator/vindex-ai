/* OFFICE controls in existing task view; same authenticated API, no separate app. */
(function(root){"use strict";
root.VxOfficeProfile={mount:function(o){
 const api=o.api,sesija=o.sesija,host=document.createElement('details');host.id='ag-office';host.className='notice';
 host.innerHTML='<summary>Stil kancelarije — primeri i pravila za buduće nacrte</summary><p>Izmena nacrta ne potvrđuje pravilo. Ovde delite samo stil, nikada činjenice ili pravni autoritet.</p><button type="button" id="office-refresh">Učitaj primere</button><div id="office-candidates"></div><pre id="office-preview"></pre><label><input type="checkbox" id="office-reviewed">Pregledao/la sam tačne završne revizije; odobravam isključivo stil za kancelariju</label><button type="button" id="office-add">Odobri kao stilske primere</button><p id="office-status" role="status"></p><ul id="office-approved"></ul>';
 document.getElementById('ag-forma').after(host);
 host.querySelector('#office-preview').style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;max-height:220px;overflow:auto';
 host.querySelector('#office-candidates').style.cssText='max-height:170px;overflow:auto';
 host.insertAdjacentHTML('beforeend','<hr><label>Namena profila <select id="office-purpose"><option value="pregled_nalaza">Pregled nalaza veštaka</option><option value="odgovor_klijentu">Odgovor klijentu</option><option value="pregled_sudskog_poziva">Sudski poziv/nalog</option></select></label><button type="button" id="office-propose">Predloži OFFICE stil iz odobrenih primera</button><pre id="office-profile-preview" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>');
 host.insertAdjacentHTML('beforeend','<p>Izmenite samo nacrt u editoru. Sledeće dugme potvrđuje zasebno pravilo za buduće nacrte kancelarije.</p><button type="button" id="office-confirm">Potvrdi OFFICE pravilo za ubuduće</button><button type="button" id="office-revoke">Opozovi OFFICE pravilo</button><button type="button" id="office-reject">Odbaci ovaj predlog</button>');
 host.insertAdjacentHTML('beforeend','<label><input type="checkbox" id="office-use">Za novi zadatak koristi izabrani potvrđeni OFFICE profil</label><select id="office-choice"><option value="">Bez OFFICE profila</option></select>');
 const $=id=>host.querySelector('#'+id);let data=null,epoch=0;
 const status=t=>$('office-status').textContent=t;
 async function send(path,telo){const seq=epoch,uid=sesija.stanje().korisnik;const r=await api.send('/api/style/office'+path,{token:sesija.token(),telo,oblik:x=>!!x});return seq===epoch&&uid===sesija.stanje().korisnik?r:{ok:false,stale:true};}
 async function refresh(){const seq=++epoch,uid=sesija.stanje().korisnik;data=null;$('office-candidates').replaceChildren();const r=await api.get('/api/style/office/examples',{token:sesija.token(),oblik:x=>Array.isArray(x.candidates)});if(seq!==epoch||uid!==sesija.stanje().korisnik)return;
  if(!r.ok){data=null;status('Kancelarijski opseg nije dostupan. Lični profil nije OFFICE.');return;}data=r.podaci;$('office-confirm').disabled=!data.can_confirm;$('office-revoke').disabled=!data.can_confirm;$('office-candidates').replaceChildren();$('office-approved').replaceChildren();
  data.candidates.forEach(c=>{const label=document.createElement('label'),box=document.createElement('input');box.type='checkbox';box.value=c.staging_id;box.dataset.purpose=c.purpose;label.append(box,document.createTextNode(c.purpose+' — revizija '+c.rev));box.onchange=()=>{$('office-preview').textContent=c.text;};$('office-candidates').append(label,document.createElement('br'));});
  data.approved_examples.forEach(c=>{const li=document.createElement('li');li.textContent=c.purpose+' | rev '+c.rev+' | '+(c.approved_example?'ODOBREN STILSKI PRIMER':'OPOZVAN');if(c.approved_example){const btn=document.createElement('button');btn.type='button';btn.textContent='Povuci primer';btn.onclick=async()=>{const r=await send('/examples/'+encodeURIComponent(c.staging_id)+'/revoke',{});if(r.ok)await refresh();else status('Povlačenje nije potvrđeno.');};li.append(btn);}$('office-approved').append(li);});status('Kancelarija: '+data.office_id+'. Obični nacrti nisu automatski odobreni primeri.');await choices();
 }
 $('office-refresh').onclick=refresh;
 async function choices(){const uid=sesija.stanje().korisnik,seq=epoch;const r=await api.get('/api/style/office/profiles',{token:sesija.token(),oblik:x=>Array.isArray(x.profiles)});if(!r.ok||uid!==sesija.stanje().korisnik||seq!==epoch)return;
 $('office-choice').replaceChildren(new Option('Bez OFFICE profila',''));r.podaci.profiles.filter(p=>p.state==='CONFIRMED').forEach(p=>$('office-choice').append(new Option(p.purpose+' — OFFICE verzija '+p.version,p.id)));}
 async function lifecycle(action){const p=host.currentProfile;if(!p)return;
 const r=await send('/profiles/'+encodeURIComponent(p.id)+'/'+action,{version:p.version,sha256:p.sha256});if(!r.ok){status('Promena pravila nije potvrđena. Potrebni su ovlašćenje i aktuelna verzija.');return;}
 host.currentProfile=r.podaci;await choices();$('office-profile-preview').textContent='OFFICE | '+p.purpose+' | '+r.podaci.state+' | verzija '+p.version+'\n'+JSON.stringify(p.style,null,2);status('Server je potvrdio '+r.podaci.state+'. Nije pravno odobrenje nacrta.');}
 $('office-confirm').onclick=()=>lifecycle('confirm');$('office-revoke').onclick=()=>lifecycle('revoke');$('office-reject').onclick=()=>lifecycle('reject');
 $('office-propose').onclick=async()=>{if(!data)return;const purpose=$('office-purpose').value,ids=data.approved_examples.filter(x=>x.approved_example&&x.purpose===purpose).map(x=>x.staging_id);
 const r=await send('/profiles',{purpose,example_ids:ids});if(!r.ok){status('Predlog nije sačuvan; proverite odobrene primere i strukturu.');return;}
 const p=r.podaci;host.currentProfile=p;$('office-profile-preview').textContent='OFFICE | '+p.purpose+' | '+p.state+' — NIJE AKTIVAN | verzija '+p.version+'\n'+JSON.stringify(p.style,null,2)+'\nPoreklo: '+p.examples.length+' odobrena primera; '+p.limitation;status('Sačuvan neaktivan predlog. Nije potvrđen za buduće nacrte.');
 };
 $('office-add').onclick=async()=>{if(!data||!$('office-reviewed').checked){status('Potrebna je izričita potvrda završnog primera i deljenja stila.');return;}
  const selected=[...host.querySelectorAll('#office-candidates input:checked')].map(x=>data.candidates.find(c=>c.staging_id===x.value));if(!selected.length)return;
  for(const c of selected){const r=await send('/examples',{staging_id:c.staging_id,rev:c.rev,sha256:c.sha256,reviewed_final_version:true,share_style_only:true});if(!r.ok){status('Primer nije dodat; proverite aktuelnu reviziju i dozvolu.');return;}}
  $('office-reviewed').checked=false;await refresh();
 };
 sesija.naPromenu(()=>{epoch++;data=null;host.currentProfile=null;host.open=false;$('office-profile-preview').textContent='';$('office-use').checked=false;$('office-choice').replaceChildren(new Option('Bez OFFICE profila',''));$('office-candidates').replaceChildren();$('office-approved').replaceChildren();$('office-preview').textContent='';$('office-reviewed').checked=false;status('');});
 return {refresh,host,selection:()=>($('office-use').checked?$('office-choice').value:null)};
}};
})(window);
