/* One contextual read-model panel; all content is text, all actions rechecked server-side. */
(function(root){'use strict';
  function napravi(o){
    var d=root.document,api=o.api,s=o.sesija,gen=0,mode='personal',history=false,offset=0;
    var identity=root.VxBeniIdentity,motion=null,motionActor=null,lastGlobal=null,lastCurrent=null,refreshing=false,panelContext=null;
    function el(tag,text,cls){var n=d.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
    var button=el('button',null,'text-btn beni-button beni-identity');button.id='beni-button';button.type='button';button.hidden=true;button.setAttribute('aria-haspopup','dialog');button.setAttribute('aria-controls','beni-panel');button.setAttribute('aria-expanded','false');
    button.prepend(root.VxBeniIdentity.mark(d,24));
    var copy=el('span',null,'beni-trigger-copy'),name=el('span','Beni'),triggerStatus=el('span',null,'beni-trigger-status');name.className='beni-trigger-name';copy.append(name,triggerStatus);button.append(copy);
    var panel=el('dialog',null,'beni-panel');panel.id='beni-panel';panel.setAttribute('aria-labelledby','beni-title');
    var head=el('header',null,'beni-head'),title=el('h2','Beni');title.id='beni-title';
    title.prepend(root.VxBeniIdentity.mark(d,20));
    title.classList.add('beni-identity');var headerStatus=el('p',null,'beni-caption');headerStatus.id='beni-header-status';
    var close=el('button','Zatvori','text-btn');close.id='beni-close';close.setAttribute('aria-label','Zatvori Beni');head.append(title,close);
    var tabs=el('div',null,'beni-tools'),personal=el('button','Čeka na mene','text-btn'),matter=el('button','Ovaj predmet','text-btn'),past=el('button','Istorija','text-btn'),refresh=el('button','Osveži pregled','text-btn');
    personal.id='beni-personal';matter.id='beni-matter';past.id='beni-history';refresh.id='beni-refresh';tabs.append(matter,personal,past,refresh);
    var status=el('p',null,'notice'),scope=el('p',null,'field__help'),list=el('div',null,'beni-list');status.id='beni-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');list.id='beni-list';
    var pages=el('div',null,'beni-tools'),prev=el('button','Prethodne stavke','text-btn'),next=el('button','Sledeće stavke','text-btn');pages.id='beni-pages';pages.hidden=true;pages.append(prev,next);
    var voiceControls=el('section',null,'beni-voice'),voiceTitle=el('h3','Čitanje na zahtev'),voiceHelp=el('p','ElevenLabs · cloud obrada. Trenutno samo za odobrene sintetičke primere.','field__help'),voiceStatus=el('p','Izaberite Pročitaj uz odgovarajuću stavku. Govor se ne pokreće automatski.','field__help'),voiceButtons=el('div',null,'beni-tools'),pause=el('button','Pauza','text-btn'),resume=el('button','Nastavi','text-btn'),stop=el('button','Zaustavi','text-btn'),previewCaption=el('p',null,'field__help'),preview=el('p',null,'field__help');
    voiceControls.id='beni-voice';voiceTitle.id='beni-voice-title';voiceControls.setAttribute('aria-labelledby',voiceTitle.id);voiceStatus.id='beni-voice-status';voiceStatus.tabIndex=-1;voiceStatus.setAttribute('role','status');voiceStatus.setAttribute('aria-live','polite');pause.id='beni-voice-pause';resume.id='beni-voice-resume';stop.id='beni-voice-stop';pause.disabled=resume.disabled=stop.disabled=true;preview.id='beni-voice-preview';preview.style.whiteSpace='pre-wrap';preview.style.overflowWrap='anywhere';preview.hidden=previewCaption.hidden=true;voiceButtons.append(pause,resume,stop);voiceControls.append(voiceTitle,voiceHelp,voiceStatus,voiceButtons,previewCaption,preview);
    panel.append(head,headerStatus,tabs,voiceControls,status,scope,list,pages);d.body.append(button,panel);
    var voice=root.VxBeniAudio.create({
      context:function(){return {actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash,generation:gen};},
      valid:function(c){return authenticated()&&panel.open&&c.actor===s.stanje().korisnik&&c.token===s.token()&&c.hash===root.location.hash&&c.generation===gen;},
      visible:function(){return d.visibilityState==='visible';},
      prepare:function(ref,options){return api.send('/api/beni/speech/prepare',{metod:'POST',token:options.context.token,signal:options.signal,telo:ref});},
      audio:function(ref,options){return api.preuzmi('/api/beni/speech/audio',{metod:'POST',token:options.context.token,signal:options.signal,telo:ref,tip:'audio/wav'});},
      onPreview:function(plan){preview.textContent=plan?plan.text:'';previewCaption.textContent=plan?'Tekst za čitanje · '+(plan.kind==='draft'?'sačuvani nacrt, revizija ':'stavka, verzija ')+plan.revision+' · '+plan.locale:'';preview.hidden=previewCaption.hidden=!plan;},
      onChange:function(phase,message){
        voiceControls.dataset.phase=phase;voiceStatus.textContent=message||'Govor je zaustavljen. Tekst ostaje dostupan.';pause.disabled=phase!=='playing';resume.disabled=phase!=='paused';stop.disabled=['idle','error'].includes(phase);
        var context={speaking:phase==='playing',working:refreshing||['checking','loading'].includes(phase)};identity.pose(button,identity.presentation(lastGlobal),context);identity.pose(title,identity.presentation(lastCurrent),context);
      },
      onInvalid:function(){gen++;list.replaceChildren();pages.hidden=true;scope.textContent='';status.textContent='Govor je prekinut; proveravamo aktuelni dozvoljeni pregled.';visuals(null,null);fetchList(undefined,true);}
    });
    function playVoice(ref){
      var result=voice.play(ref);
      if(panel.open&&voiceStatus.isConnected){
        if(typeof voiceStatus.focus==='function')voiceStatus.focus({preventScroll:true});
        if(typeof voiceControls.scrollIntoView==='function')voiceControls.scrollIntoView({behavior:'auto',block:'start',inline:'nearest'});
      }
      return result;
    }
    pause.onclick=function(){voice.pause();};resume.onclick=function(){voice.resume();};stop.onclick=function(){voice.stop();};
    function visuals(globalValue,currentValue){
      refreshing=false;
      var globalModel=identity.presentation(globalValue),currentModel=identity.presentation(currentValue),actor=s.stanje().korisnik;
      lastGlobal=globalValue;lastCurrent=currentValue;
      identity.paint(button,triggerStatus,globalModel,'Čeka na mene');identity.paint(title,headerStatus,currentModel,mode==='matter'?'Ovaj predmet':'Čeka na mene');
      if(actor){if(actor!==motionActor){if(motion)motion.clear();motionActor=actor;try{motion=identity.motion(actor,root.sessionStorage);}catch(e){motion=null;}}if(motion){var fresh=motion.observe(globalModel);if(fresh.length)identity.lift(currentModel.readyKeys.some(function(k){return fresh.indexOf(k)>=0;})?[button,title]:[button]);}}
    }
    visuals(null,null);
    function working(){
      refreshing=true;
      var globalModel=Object.assign({},identity.presentation(lastGlobal),{working:true}),currentModel=Object.assign({},identity.presentation(lastCurrent),{working:true});
      identity.paint(button,triggerStatus,globalModel,'Čeka na mene');identity.paint(title,headerStatus,currentModel,mode==='matter'?'Ovaj predmet':'Čeka na mene');
    }
    function pid(){var m=/^#\/predmeti\/([0-9a-f-]{36})(?:\/|$)/i.exec(root.location.hash);return m?m[1]:null;}
    function authenticated(){return s.stanje().stanje===s.STANJA.PRIJAVLJEN;}
    function clear(){voice.stop();gen++;list.replaceChildren();pages.hidden=true;status.textContent='';scope.textContent='';visuals(null,null);}
    function closed(){
      // Native close is queued. A close from the previous route/session must
      // not invalidate a newer authorized read or a newly opened dialog.
      if(panel.open)return;
      voice.stop();
      var same=panelContext&&panelContext.actor===s.stanje().korisnik&&panelContext.token===s.token()&&panelContext.hash===root.location.hash;
      if(same){gen++;if(refreshing)visuals(null,null);}
      panel.removeAttribute('aria-modal');button.setAttribute('aria-expanded','false');if(same&&!button.hidden)button.focus();
    }
    function rememberPanelContext(){if(panel.open)panelContext={actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash};}
    function hide(){if(motion)motion.clear();motion=null;motionActor=null;clear();button.hidden=true;delete d.documentElement.dataset.beni;if(panel.open)panel.close();if(o.onClear)o.onClear();}
    async function navigate(row,kind){
      voice.stop();
      var g=gen,actor=s.stanje().korisnik;
      var r=await api.get('/api/beni/items/'+encodeURIComponent(row.id)+'/action',{token:s.token(),parametri:{kind:kind}});
      if(g!==gen||actor!==s.stanje().korisnik)return;
      if(!r.ok){clear();status.textContent='Radnja ili izvor više nisu pouzdano dostupni. Osvežite pregled.';return;}
      var a=r.podaci,uuid=/^[0-9a-f-]{36}$/i;
      if(!uuid.test(a.predmet_id)||!uuid.test(a.target_id)||!['question','draft','source'].includes(a.kind)||(a.kind==='source'&&!uuid.test(a.document_id))){clear();status.textContent='Odredište nije potvrđeno.';return;}
      if(o.navigate(a)!==false)panel.close();
    }
    function card(row){
      var c=el('article',null,'beni-card');c.dataset.beniItem=row.id;c.dataset.state=row.state;
      c.append(el('h3',row.predmet_naziv),el('p',row.what),el('p',row.why,'field__help'));
      var labels={WAITING_INPUT:'Čeka podatak',PROCESSING:'Priprema se',READY_FOR_REVIEW:'Spremno za pregled',STALE:'Zastarelo — proverite izvor',FAILED:'Obrada nije uspela',RESOLVED:'Prethodna obaveza razrešena',REFRESH_REQUIRED:'Čeka osvežavanje'};
      c.append(el('p',(labels[row.state]||'Stanje nije potvrđeno')+' · '+(row.unread?'Novo u ovoj verziji':'Pročitana verzija'),'field__help'));
      var src=row.source;c.append(el('p','Izvor: sačuvani zadatak, revizija '+src.task_revision+(src.result_revision?' · nacrt, revizija '+src.result_revision:''),'field__help'));
      var actions=el('div',null,'beni-tools');
      if(row.action){var action=el('button',row.state==='FAILED'?'Proveri pripremu':row.state==='PROCESSING'?'Prikaži pripremu':row.action.kind==='question'?'Odgovori na pitanje':'Pregledaj nacrt','text-btn text-btn--line');action.dataset.beniAction='primary';action.onclick=function(){navigate(row,'primary');};actions.append(action);}
      if(row.action&&src.currently_available_document_ids.length){var source=el('button','Otvori izvor','text-btn');source.dataset.beniAction='source';source.onclick=function(){navigate(row,'source');};actions.append(source);}
      var read=el('button','Označi kao pročitano','text-btn');read.dataset.beniRead=row.id;read.disabled=!row.unread;
      read.onclick=async function(){var g=gen;read.disabled=true;var r=await api.send('/api/beni/items/'+row.id+'/read',{metod:'POST',token:s.token(),telo:{version:row.version}});if(g!==gen)return;if(r.ok)await fetchList();else{clear();status.textContent='Čitanje nije potvrđeno. Učitajte aktuelni pregled.';}};
      var speak=el('button','Pročitaj stavku','text-btn');speak.dataset.beniSpeak=row.id;speak.onclick=function(){playVoice({kind:'item',reference_id:row.id,expected_revision:row.version});};actions.append(speak);
      if(row.active===true&&row.state==='READY_FOR_REVIEW'&&src.freshness==='CURRENT'&&typeof src.result_id==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(src.result_id)&&Number.isSafeInteger(src.result_revision)&&src.result_revision>=1){var draftSpeech=el('button','Pročitaj sačuvani nacrt','text-btn');draftSpeech.dataset.beniSpeakDraft=src.result_id;draftSpeech.onclick=function(){playVoice({kind:'draft',reference_id:src.result_id,expected_revision:src.result_revision});};actions.append(draftSpeech);}
      actions.append(read);c.append(actions);return c;
    }
    async function readScope(matter,includeHistory){
      var items=[],total=null,coverage=null,latest=null;
      for(var page=0;page<5;page++){
        var r=await api.get('/api/beni',{token:s.token(),parametri:{matter_id:matter,history:includeHistory,offset:page*100,limit:100}});
        if(!r.ok||!r.podaci||!Array.isArray(r.podaci.items))return null;
        var v=r.podaci;if(!v.enabled)return v;
        if(total===null){total=v.total_count;coverage=v.coverage;}if(total!==v.total_count||v.coverage!==coverage)return null;
        latest=v;items=items.concat(v.items);
        if(items.length>=total){if(items.length!==total||new Set(items.map(function(x){return x.id;})).size!==total)return null;return Object.assign({},latest,{items:items});}
      }
      return null; // Never infer a complete personal state from a truncated page.
    }
    function onlyActive(value){var items=value.items.filter(function(x){return x.active;});return Object.assign({},value,{items:items,count:items.length,total_count:items.length});}
    async function fetchList(start,preserveVoiceError){
      // A voice/policy outage does not settle or permanently hide valid text
      // work. Old cards are discarded first; only a new authorized read returns.
      if(!preserveVoiceError)voice.stop();
      offset=typeof start==='number'?start:0;
      var g=++gen,actor=s.stanje().korisnik,m=mode==='matter'?pid():null;list.replaceChildren();pages.hidden=true;status.textContent='Provera podržanih poslova…';scope.textContent='';
      working();
      var personalValue=await readScope(null,false);
      if(g!==gen||actor!==s.stanje().korisnik||!authenticated())return;
      if(!personalValue){list.replaceChildren();visuals(null,null);status.textContent='Pregled nije pouzdano učitan. To ne znači da nema obaveza.';return;}
      if(!personalValue.enabled){hide();return;}
      // Selected cards are read LAST, rather than rendered from an older page
      // after observing newer rights/source state in the identity read.
      var value=!m&&!history?personalValue:await readScope(m,history);
      if(g!==gen||actor!==s.stanje().korisnik||!authenticated())return;
      if(!value){list.replaceChildren();visuals(null,null);status.textContent='Pregled nije pouzdano učitan. To ne znači da nema obaveza.';return;}
      if(!value.enabled){hide();return;}
      var current=onlyActive(value);
      if(!m)personalValue=current;
      else{
        var combined=personalValue.items.filter(function(x){return x.predmet_id!==m;}).concat(current.items);
        personalValue=Object.assign({},personalValue,{items:combined,total_count:combined.length,coverage:personalValue.coverage==='COMPLETE_SUPPORTED_SCOPE'&&current.coverage==='COMPLETE_SUPPORTED_SCOPE'?'COMPLETE_SUPPORTED_SCOPE':'REFRESH_REQUIRED'});
      }
      button.hidden=false;d.documentElement.dataset.beni='da';matter.disabled=!pid();visuals(personalValue,current);
      personal.setAttribute('aria-pressed',String(mode==='personal'));matter.setAttribute('aria-pressed',String(mode==='matter'));past.setAttribute('aria-pressed',String(history));
      status.textContent=value.coverage==='COMPLETE_SUPPORTED_SCOPE'?(value.count?'Stavke u ovom prikazu: '+value.count+'. Pročitano ne znači rešeno.':'Nema aktivnih stavki u proverenom obuhvatu podržanih priprema.'):'Pregled je nepotpun ili čeka osvežavanje; primarni posao je sačuvan.';
      scope.textContent='Dodeljene podržane pripreme; redosled po nastanku, ne pravna hitnost. '+(value.last_successful_source_check?'Poslednja provera: '+new Date(value.last_successful_source_check).toLocaleString('sr-Latn')+'. ':'')+'Ažurnost stvarnog sandučeta nije obuhvaćena.';
      var shown=value.items.slice(offset,offset+30);shown.forEach(function(row){list.append(card(row));});
      pages.hidden=value.total_count<=30;prev.disabled=offset===0;next.disabled=offset+shown.length>=value.total_count;
      if(!pages.hidden)status.textContent+=' Prikazano '+shown.length+' od '+value.total_count+'.';
    }
    prev.onclick=function(){fetchList(Math.max(0,offset-30));};next.onclick=function(){fetchList(offset+30);};
    button.onclick=function(){mode=pid()?'matter':'personal';history=false;panelContext={actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash};panel.showModal();panel.setAttribute('aria-modal','true');button.setAttribute('aria-expanded','true');close.focus();fetchList();};
    close.onclick=function(){voice.stop();panel.close();};
    // Escape's native close event is queued; stop sensitive playback at the
    // cancel gesture too, before the dialog disappears or focus is restored.
    panel.addEventListener('cancel',function(){voice.stop();});panel.addEventListener('close',closed);
    panel.addEventListener('keydown',function(e){
      if(e.key!=='Tab')return;
      var controls=Array.from(panel.querySelectorAll('button:not([disabled]),a[href],[tabindex]:not([tabindex="-1"])')).filter(function(n){return n.getClientRects().length&&n.tabIndex>=0;});
      var first=controls[0],last=controls[controls.length-1];
      if(first&&((e.shiftKey&&d.activeElement===first)||(!e.shiftKey&&d.activeElement===last))){e.preventDefault();(e.shiftKey?last:first).focus();}
    });
    personal.onclick=function(){mode='personal';fetchList();};matter.onclick=function(){mode='matter';fetchList();};past.onclick=function(){history=!history;fetchList();};
    refresh.onclick=async function(){voice.stop();var g=++gen;list.replaceChildren();working();status.textContent='Osvežavanje pregleda…';var r=await api.send('/api/beni/reconcile',{metod:'POST',token:s.token(),telo:{}});if(g!==gen)return;if(r.ok)fetchList();else{visuals(null,null);status.textContent='Osvežavanje nije potvrđeno; ne znamo da li je lista potpuna.';}};
    root.addEventListener('hashchange',function(){clear();if(authenticated()){mode=panel.open&&pid()?'matter':'personal';rememberPanelContext();fetchList();}});
    root.addEventListener('vx:beni-source-read',function(){if(authenticated())fetchList();});
    s.naPromenu(function(n,old){voice.stop();if(n.korisnik!==old.korisnik||n.stanje!==old.stanje){hide();if(authenticated())fetchList();}else if(authenticated()){clear();rememberPanelContext();fetchList();}});
    d.addEventListener('visibilitychange',function(){voice.stop();if(d.visibilityState==='visible'&&panel.open){clear();fetchList();}});
    root.addEventListener('pagehide',function(){voice.stop();});
    root.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change',function(){var phase=voice.phase(),context={working:refreshing||['checking','loading'].includes(phase),speaking:phase==='playing'};identity.pose(button,identity.presentation(lastGlobal),context);identity.pose(title,identity.presentation(lastCurrent),context);});
    if(authenticated())fetchList();
    return {clear:hide};
  }
  root.VxBeni=Object.freeze({napravi:napravi});
})(window);
