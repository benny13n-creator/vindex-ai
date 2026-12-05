/* S05: opaque notice -> current authenticated saved result. No business writes.
 * Device permission is requested only from the enrollment button click.
 * Session storage contains only a user-bound registration request UUID.
 */
(function (root) {
  'use strict';
  var UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
  function napravi(o) {
    var d=root.document,api=o.api,sesija=o.sesija,gen=0,current=null,request=null,config=null,registration=null,device=null,busy=false;
    function $(id){return d.getElementById('bn-'+id);}
    function poruka(text){$('state').textContent=text;}
    function clear(){
      gen++;if(request)request.abort();request=null;config=null;registration=null;device=null;busy=false;
      $('result').replaceChildren();$('link').hidden=true;$('device').hidden=true;
      $('enable').disabled=true;$('disable').hidden=true;$('device-state').textContent='';
    }
    function same(g){return current&&g===gen&&current.actor===sesija.stanje().korisnik&&sesija.stanje().stanje===sesija.STANJA.PRIJAVLJEN;}
    function key(){return 'vx-office-notice-request-v1:'+current.actor+':'+current.matter;}
    function savedRequest(){try{var id=root.sessionStorage.getItem(key());return UUID.test(id||'')?id:null;}catch(e){return null;}}
    function remember(id){try{root.sessionStorage.setItem(key(),id);return true;}catch(e){return false;}}
    function validDevice(value){return value&&UUID.test(value.id)&&typeof value.active==='boolean'&&Number.isSafeInteger(value.revision)&&value.revision>0&&typeof value.expires_at==='string'&&Number.isFinite(Date.parse(value.expires_at));}
    function showDevice(value){
      device=value;$('disable').hidden=!value.active;$('enable').disabled=value.active;
      $('enable').textContent=value.active?'Obaveštenja su uključena':'Uključi obaveštenja na ovom uređaju';
      $('device-state').textContent=value.active?'Dozvola uređaja je sačuvana do '+new Date(value.expires_at).toLocaleString('sr-Latn-RS')+'. Dostava još nije potvrđena.':'Obaveštenja ovog uređaja nisu uključena.';
    }
    async function readRegistration(g,id){
      var r=await api.get('/api/beni/office/notices/devices/requests/'+id,{token:sesija.token(),parametri:{matter_id:current.matter}});
      if(!same(g))return;
      if(r.ok&&validDevice(r.podaci)){showDevice(r.podaci);return true;}
      if(r.status===404)return false;
      $('device-state').textContent='Status uređaja nije potvrđen. Osvežite pregled pre novog pokušaja.';$('enable').disabled=true;return null;
    }
    async function loadDevice(g){
      var r=await api.get('/api/beni/office/notices/device-config',{token:sesija.token(),parametri:{matter_id:current.matter}});
      if(!same(g)||!r.ok||!r.podaci||r.podaci.platform!=='apple_web_push'||typeof r.podaci.public_key!=='string')return;
      config=r.podaci;$('device').hidden=false;
      var standalone=root.navigator.standalone===true||root.matchMedia('(display-mode: standalone)').matches;
      if(!standalone||!root.Notification||!root.PushManager||!root.navigator.serviceWorker){$('device-state').textContent='Za ovu proveru otvorite Vindex preko ikone na početnom ekranu iPhone-a.';return;}
      if(root.Notification.permission==='denied'){$('device-state').textContent='Obaveštenja su odbijena u podešavanjima uređaja. Sačuvani posao ostaje dostupan.';return;}
      registration=await root.navigator.serviceWorker.getRegistration('/');
      if(!same(g)||!registration){if(same(g))$('device-state').textContent='Podrška za obaveštenja nije spremna. Osvežite instalirani Vindex.';return;}
      $('enable').disabled=false;
      var prior=savedRequest();if(prior)await readRegistration(g,prior);
    }
    async function otvori(id,matter){
      clear();current={id:id||null,matter:matter||null,actor:sesija.stanje().korisnik};
      var g=gen;
      if((id&&!UUID.test(id))||(matter&&!UUID.test(matter))){poruka('Obaveštenje nije dostupno.');return;}
      if(sesija.stanje().stanje!==sesija.STANJA.PRIJAVLJEN){poruka('Prijavite se da biste proverili obaveštenje.');return;}
      if(matter){poruka('Podešavanje diskretnih obaveštenja za ovaj uređaj.');await loadDevice(g);return;}
      poruka('Proveravamo pristup i sačuvani posao…');request=new AbortController();
      var r=await api.get('/api/beni/office/notices/'+id,{token:sesija.token(),signal:request.signal});
      if(!same(g))return;
      if(!r.ok){poruka(r.status===401?'Prijava više nije važeća.':'Obaveštenje trenutno nije dostupno. Posao nije promenjen.');return;}
      var v=r.podaci,x=v&&v.result;
      if(!v||v.id!==id||!x||!UUID.test(x.source_id)||!UUID.test(x.matter_id)||typeof x.ready_for_review!=='boolean'||(x.ready_for_review&&(!x.document||!UUID.test(x.document.id)))){poruka('Sačuvani ishod nije potvrđen.');return;}
      current.matter=x.matter_id;
      poruka(x.ready_for_review?'Spremno za interni pregled':x.state==='failed'?'Priprema je zaustavljena':'Prijem je sačuvan; rezultat još nije potvrđen.');
      var p=d.createElement('p');p.className='notice';p.textContent='Spremno za pregled nije pravno odobreno. Ništa nije poslato klijentu.';$('result').append(p);
      var ref=d.createElement('p');ref.className='field__help';ref.textContent='Referenca izvora: '+x.source_id.slice(0,8);$('result').append(ref);
      (Array.isArray(x.entities)?x.entities:[]).slice(0,100).forEach(function(e){
        var value=e.corrected_value==null?e.value:e.corrected_value;
        if(value==null||String(value).trim()==='')return;
        var item=d.createElement('p');item.textContent=root.VxNazivi.poljePodatka(e.entity_type)+': '+String(value);$('result').append(item);
      });
      if(Array.isArray(x.reviews)&&x.reviews.some(function(review){return review.resolved!==true;})){
        var review=d.createElement('p');review.className='notice';review.textContent='Sačuvani posao ima otvorene stavke za proveru. Pregledajte ih u prijemu predmeta.';$('result').append(review);
      }
      var deliveryText={ready:'Obaveštenje čeka dostavu.',claimed:'Dostava se priprema.',in_flight:'Dostava je započeta; potvrda još nije sačuvana.',
        accepted:'Servis je prihvatio obaveštenje. Prijem na uređaju nije potvrđen.',unknown:'Ishod dostave nije poznat. Slanje se ne ponavlja automatski.',
        gone:'Pretplata uređaja više nije važeća.',blocked:'Dostava je zaustavljena zbog dozvole ili dostupnosti izvora.',failed:'Pokušaji dostave su zaustavljeni. Posao ostaje dostupan.'};
      (Array.isArray(v.delivery_status)?v.delivery_status:[]).forEach(function(delivery){
        var line=d.createElement('p');line.className='field__help';line.textContent=deliveryText[delivery.state]||'Status dostave nije potvrđen.';
        if(delivery.device_active===false)line.textContent+=' Dozvola uređaja trenutno nije važeća.';
        $('result').append(line);
      });
      var activity=v.process_activity;
      if(!activity||!activity.intake||!activity.mailbox||activity.intake.state!=='recent'||activity.mailbox.state!=='recent'){
        var warning=d.createElement('p');warning.className='notice';warning.textContent='Aktivnost prijema ili obrade nije potvrđena. Ovaj pregled ne potvrđuje da nema novih poruka.';$('result').append(warning);
      }
      $('link').href='#/predmeti/'+x.matter_id+'/prijem';$('link').hidden=false;
      await loadDevice(g);
    }
    $('enable').addEventListener('click',async function(){
      if(busy||!current||!config||!registration||!same(gen))return;
      var g=gen;busy=true;$('enable').disabled=true;
      // Invoke permission synchronously within the user's click, never on load.
      try{
        var permission=root.Notification.requestPermission();
        if(await permission!=='granted'){if(same(g))$('device-state').textContent='Dozvola nije data. Posao ostaje dostupan u Vindexu.';return;}
        if(!same(g))return;
        var subscription=await registration.pushManager.getSubscription();
        if(!subscription){
          var raw=root.atob(config.public_key.replace(/-/g,'+').replace(/_/g,'/'));var bytes=Uint8Array.from(raw,function(c){return c.charCodeAt(0);});
          subscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes});
        }
        if(!same(g))return;
        var wire=subscription.toJSON(),id=savedRequest();
        if(!id||device&&!device.active){id=root.crypto.randomUUID();if(!remember(id))throw new Error('PRIVATE_REQUEST_STORE_UNAVAILABLE');}
        var result=await api.send('/api/beni/office/notices/devices',{token:sesija.token(),telo:{request_id:id,matter_id:current.matter,consent:true,
          subscription:{endpoint:wire.endpoint,p256dh:wire.keys.p256dh,auth:wire.keys.auth}}});
        if(!same(g))return;
        if(result.ok&&validDevice(result.podaci))showDevice(result.podaci);
        else if(result.ishodNepoznat||result.greska&&result.greska.ishodNepoznat){$('device-state').textContent='Potvrda nije stigla. Proveravamo sačuvani status bez ponovne registracije.';await readRegistration(g,id);}
        else $('device-state').textContent='Uređaj nije povezan za ova obaveštenja. Posao nije promenjen.';
      }catch(e){if(same(g))$('device-state').textContent='Uključivanje nije potvrđeno. Osvežite pregled pre novog pokušaja.';}
      finally{if(same(g)){busy=false;$('enable').disabled=!!(device&&device.active)||root.Notification.permission==='denied';}}
    });
    $('disable').addEventListener('click',async function(){
      if(busy||!device||!same(gen))return;
      var g=gen;busy=true;$('disable').disabled=true;
      var r=await api.send('/api/beni/office/notices/devices/'+device.id+'/revoke',{token:sesija.token(),telo:{}});
      if(same(g)){
        if(r.ok&&r.podaci&&r.podaci.active===false)showDevice(Object.assign({},device,{active:false}));
        else{var prior=savedRequest();if(prior)await readRegistration(g,prior);}
        busy=false;$('disable').disabled=false;
      }
    });
    $('refresh').addEventListener('click',function(){if(current)otvori(current.id,current.id?null:current.matter);});
    sesija.naPromenu(function(n,s){if(n.korisnik!==s.korisnik||n.stanje!==s.stanje){clear();current=null;poruka('Sesija se promenila. Ponovo otvorite obaveštenje.');}});
    return {otvori:otvori,zatvori:function(){clear();current=null;}};
  }
  root.VxOfficeNotice=Object.freeze({napravi:napravi});
})(window);
