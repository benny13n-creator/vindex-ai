/* One contextual read-model panel; all content is text, all actions rechecked server-side. */
(function(root){'use strict';
  function napravi(o){
    var d=root.document,api=o.api,s=o.sesija,gen=0,mode='personal',history=false,offset=0;
    var identity=root.VxBeniIdentity,motion=null,motionActor=null,lastGlobal=null,lastCurrent=null,refreshing=false,panelContext=null;
    var autoRefresh=null,autoContext=0,loadSerial=0,readBusy=false,readAbort=null,lastFingerprint=null,voiceRef=null,lastRepairKey=null;
    function el(tag,text,cls){var n=d.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;}
    function icon(name){
      var svg=d.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','20');svg.setAttribute('height','20');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
      var paths={play:'M8 5l11 7-11 7Z',pause:'M6 5h4v14H6ZM14 5h4v14h-4Z',stop:'M6 6h12v12H6Z',close:'M6 6l12 12M18 6L6 18',refresh:'M20 7v5h-5M4 17v-5h5M6.1 6.1A8 8 0 0 1 19.5 9M4.5 15a8 8 0 0 0 13.4 2.9',check:'M5 12l4 4L19 6',source:'M14 3h5v5M19 3l-9 9M10 5H5v14h14v-5',read:'M3 9h4l5-4v14l-5-4H3ZM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14',draft:'M14 3H5v18h14V8ZM14 3v5h5M9 11l6 3.5L9 18Z'};
      paths.wave='M3 12c2-6 4-6 6 0s4 6 6 0s4-6 6 0';
      var path=d.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d',paths[name]||paths.play);if(['play','pause','stop'].includes(name)){path.setAttribute('fill','currentColor');path.setAttribute('stroke','none');}svg.append(path);return svg;
    }
    function iconButton(label,name,extra){var n=el('button',null,'text-btn beni-icon-btn'+(extra?' '+extra:''));n.type='button';n.setAttribute('aria-label',label);n.title=label;n.append(icon(name));return n;}
    var button=el('button',null,'text-btn beni-button beni-identity');button.id='beni-button';button.type='button';button.hidden=true;button.setAttribute('aria-haspopup','dialog');button.setAttribute('aria-controls','beni-panel');button.setAttribute('aria-expanded','false');
    button.prepend(root.VxBeniIdentity.mark(d,64));
    var copy=el('span',null,'beni-trigger-copy'),name=el('span','Beni'),triggerStatus=el('span',null,'beni-trigger-status'),triggerNotice=el('span',null,'beni-trigger-notice'),badge=el('span',null,'beni-badge');name.className='beni-trigger-name';triggerNotice.id='beni-new-change';triggerNotice.hidden=true;triggerNotice.setAttribute('role','status');triggerNotice.setAttribute('aria-live','polite');triggerNotice.setAttribute('aria-atomic','true');badge.hidden=true;badge.setAttribute('aria-hidden','true');copy.append(name,triggerStatus,triggerNotice);button.append(copy,badge);
    var panel=el('dialog',null,'beni-panel');panel.id='beni-panel';panel.setAttribute('aria-labelledby','beni-title');
    var head=el('header',null,'beni-head'),title=el('h2','Beni');title.id='beni-title';
    title.prepend(root.VxBeniIdentity.mark(d,64));
    title.classList.add('beni-identity');var headerStatus=el('p',null,'beni-caption');headerStatus.id='beni-header-status';
    var close=iconButton('Zatvori Beni','close');close.id='beni-close';var heading=el('div',null,'beni-heading');heading.append(title,el('p','Operativni pregled','beni-subtitle'));
    var ambientPreference;try{ambientPreference=identity.ambient(root.sessionStorage);}catch(e){ambientPreference=identity.ambient(null);}
    var ambientMedia=root.matchMedia('(prefers-reduced-motion: reduce)'),ambientToggle=iconButton('Animacija Benija','wave','beni-motion'),headActions=el('div',null,'beni-head-actions');ambientToggle.id='beni-motion-toggle';headActions.setAttribute('role','group');headActions.setAttribute('aria-label','Kontrole Beni panela');headActions.append(ambientToggle,close);head.append(heading,headActions);
    function syncAmbient(){
      var reduced=ambientMedia.matches,available=ambientPreference.available(),enabled=available&&ambientPreference.enabled()&&!reduced;
      button.dataset.beniAmbient=title.dataset.beniAmbient=String(enabled);ambientToggle.disabled=reduced||!available;ambientToggle.setAttribute('aria-pressed',String(enabled));
      ambientToggle.title=reduced?'Animacija je isključena zbog smanjenog pokreta na uređaju.':!available?'Animacija je isključena jer podešavanje ovog taba nije dostupno.':enabled?'Zaustavi animaciju Benija':'Pokreni animaciju Benija';
    }
    ambientToggle.onclick=function(){if(!ambientToggle.disabled){ambientPreference.toggle();syncAmbient();}};syncAmbient();
    var tabs=el('nav',null,'beni-tabs'),personal=el('button','Čeka na mene','text-btn'),matter=el('button','Ovaj predmet','text-btn'),past=el('button','Istorija','text-btn'),refresh=iconButton('Osveži pregled','refresh');tabs.setAttribute('aria-label','Beni prikaz');
    personal.id='beni-personal';matter.id='beni-matter';past.id='beni-history';refresh.id='beni-refresh';tabs.append(matter,personal,past);
    var sync=el('div',null,'beni-sync'),autoStatus=el('span','Automatski pregled','beni-sync-status');autoStatus.id='beni-auto-status';sync.append(autoStatus,refresh);
    var status=el('p',null,'notice'),scope=el('p',null,'field__help'),list=el('div',null,'beni-list');status.id='beni-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');list.id='beni-list';
    var pages=el('div',null,'beni-tools'),prev=el('button','Prethodne stavke','text-btn'),next=el('button','Sledeće stavke','text-btn');pages.id='beni-pages';pages.hidden=true;pages.append(prev,next);
    var voiceControls=el('section',null,'beni-voice'),voiceTitle=el('h3','Čitanje naglas'),voiceHelp=el('p','ElevenLabs · cloud obrada · sintetički primeri.','field__help beni-voice-help'),voiceStatus=el('p','Izaberite ▶ uz stavku za čitanje.','field__help'),voiceButtons=el('div',null,'beni-tools beni-transport'),pause=iconButton('Pauziraj čitanje','pause'),resume=iconButton('Nastavi čitanje','play','beni-play'),stop=iconButton('Zaustavi čitanje','stop'),previewCaption=el('p',null,'field__help'),preview=el('p',null,'field__help');
    voiceControls.id='beni-voice';voiceTitle.id='beni-voice-title';voiceControls.setAttribute('aria-labelledby',voiceTitle.id);voiceStatus.id='beni-voice-status';voiceStatus.tabIndex=-1;voiceStatus.setAttribute('role','status');voiceStatus.setAttribute('aria-live','polite');pause.id='beni-voice-pause';resume.id='beni-voice-resume';stop.id='beni-voice-stop';pause.disabled=resume.disabled=stop.disabled=true;preview.id='beni-voice-preview';preview.style.whiteSpace='pre-wrap';preview.style.overflowWrap='anywhere';preview.hidden=previewCaption.hidden=true;voiceButtons.append(resume,pause,stop);var voiceTop=el('div',null,'beni-voice-top');voiceTop.append(voiceTitle,voiceButtons);voiceControls.append(voiceTop,voiceHelp,voiceStatus,previewCaption,preview);
    var scroll=el('div',null,'beni-scroll');scroll.id='beni-scroll';scroll.append(status,list,pages);var coverage=el('details',null,'beni-coverage');coverage.append(el('summary','Obuhvat i ažurnost'),scope);scroll.append(coverage);panel.append(head,headerStatus,tabs,sync,scroll,voiceControls);d.body.append(button,panel);
    voiceButtons.setAttribute('role','group');voiceButtons.setAttribute('aria-label','Kontrole čitanja');
    var voice=root.VxBeniAudio.create({
      context:function(){return {actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash,generation:gen};},
      valid:function(c){return authenticated()&&panel.open&&c.actor===s.stanje().korisnik&&c.token===s.token()&&c.hash===root.location.hash&&c.generation===gen;},
      visible:function(){return d.visibilityState==='visible';},
      prepare:function(ref,options){return api.send('/api/beni/speech/prepare',{metod:'POST',token:options.context.token,signal:options.signal,telo:ref});},
      audio:function(ref,options){return api.preuzmi('/api/beni/speech/audio',{metod:'POST',token:options.context.token,signal:options.signal,telo:ref,tip:'audio/wav'});},
      onPreview:function(plan){preview.textContent=plan?plan.text:'';previewCaption.textContent=plan?'Tekst za čitanje · '+(plan.kind==='draft'?'sačuvani nacrt, revizija ':'stavka, verzija ')+plan.revision+' · '+plan.locale:'';preview.hidden=previewCaption.hidden=!plan;},
      onChange:function(phase,message){
        voiceControls.dataset.phase=phase;voiceStatus.textContent=message||'Govor je zaustavljen. Tekst ostaje dostupan.';pause.disabled=phase!=='playing';resume.disabled=phase==='paused'?false:!voiceRef||['playing','checking','loading'].includes(phase);resume.setAttribute('aria-label',phase==='paused'?'Nastavi čitanje':'Pročitaj izabrani tekst');resume.title=resume.getAttribute('aria-label');stop.disabled=['idle','error'].includes(phase);
        var context={speaking:phase==='playing',working:refreshing||['checking','loading'].includes(phase)};identity.pose(button,identity.presentation(lastGlobal),context);identity.pose(title,identity.presentation(lastCurrent),context);
      },
      onInvalid:function(){voiceRef=null;gen++;list.replaceChildren();pages.hidden=true;scope.textContent='';status.textContent='Govor je prekinut; proveravamo aktuelni dozvoljeni pregled.';visuals(null,null);fetchList(undefined,true);}
    });
    function playVoice(ref){
      voiceRef=Object.assign({},ref);
      var result=voice.play(ref);
      if(panel.open&&voiceStatus.isConnected){
        if(typeof voiceStatus.focus==='function')voiceStatus.focus({preventScroll:true});
        if(typeof voiceControls.scrollIntoView==='function')voiceControls.scrollIntoView({behavior:'auto',block:'start',inline:'nearest'});
      }
      return result;
    }
    pause.onclick=function(){voice.pause();};resume.onclick=function(){if(voice.phase()==='paused')voice.resume();else if(voiceRef)playVoice(voiceRef);};stop.onclick=function(){voice.stop();};
    function dismissNotice(){triggerNotice.hidden=true;triggerNotice.textContent='';delete button.dataset.beniNotice;}
    function visuals(globalValue,currentValue){
      refreshing=false;
      var globalModel=identity.presentation(globalValue),currentModel=identity.presentation(currentValue),actor=s.stanje().korisnik;
      lastGlobal=globalValue;lastCurrent=currentValue;
      var phase=voice.phase(),context={speaking:phase==='playing',working:refreshing||['checking','loading'].includes(phase)};
      identity.paint(button,triggerStatus,globalModel,'Čeka na mene',context);identity.paint(title,headerStatus,currentModel,mode==='matter'?'Ovaj predmet':'Čeka na mene',context);
      var known=globalValue&&globalModel.state!=='unknown';badge.hidden=!known||globalValue.total_count===0;badge.textContent=known?(globalValue.total_count>99?'99+':String(globalValue.total_count)):'';
      if(!known)dismissNotice();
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
    function clear(keepVoiceError){voiceRef=null;if(!(keepVoiceError&&voice.phase()==='error'))voice.stop();else resume.disabled=true;gen++;loadSerial++;autoContext++;lastFingerprint=null;readBusy=false;refresh.disabled=false;if(readAbort)readAbort.abort();readAbort=null;if(autoRefresh)autoRefresh.reset();dismissNotice();list.replaceChildren();pages.hidden=true;status.textContent='';scope.textContent='';visuals(null,null);}
    function closed(){
      // Native close is queued. A close from the previous route/session must
      // not invalidate a newer authorized read or a newly opened dialog.
      if(panel.open)return;
      voiceRef=null;voice.stop();
      var same=panelContext&&panelContext.actor===s.stanje().korisnik&&panelContext.token===s.token()&&panelContext.hash===root.location.hash;
      if(same){gen++;if(refreshing)visuals(null,null);}
      panel.removeAttribute('aria-modal');button.setAttribute('aria-expanded','false');if(same&&!button.hidden)button.focus();
    }
    function rememberPanelContext(){if(panel.open)panelContext={actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash};}
    function hide(){if(motion)motion.clear();motion=null;motionActor=null;lastRepairKey=null;clear();if(autoRefresh)autoRefresh.stop();button.hidden=true;delete d.documentElement.dataset.beni;if(panel.open)panel.close();if(o.onClear)o.onClear();}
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
      c.append(el('h3',row.predmet_naziv),el('p',row.what,'beni-card-summary'),el('p',row.why,'field__help'));
      var labels={WAITING_INPUT:'Čeka podatak',PROCESSING:'Priprema se',READY_FOR_REVIEW:'Spremno za pregled',STALE:'Zastarelo — proverite izvor',FAILED:'Obrada nije uspela',RESOLVED:'Prethodna obaveza razrešena',REFRESH_REQUIRED:'Čeka osvežavanje'};
      c.append(el('p',(labels[row.state]||'Stanje nije potvrđeno')+' · '+(row.unread?'Novo u ovoj verziji':'Pročitana verzija'),'field__help beni-card-state'));
      var src=row.source;c.append(el('p','Izvor: sačuvani zadatak, revizija '+src.task_revision+(src.result_revision?' · nacrt, revizija '+src.result_revision:''),'field__help beni-source'));
      var actions=el('div',null,'beni-tools beni-card-actions');
      if(row.action){var action=el('button',row.state==='FAILED'?'Proveri pripremu':row.state==='PROCESSING'?'Prikaži pripremu':row.action.kind==='question'?'Odgovori na pitanje':'Pregledaj nacrt','text-btn text-btn--line');action.dataset.beniAction='primary';action.onclick=function(){navigate(row,'primary');};actions.append(action);}
      if(row.action&&src.currently_available_document_ids.length){var source=iconButton('Otvori izvor','source');source.dataset.beniAction='source';source.onclick=function(){navigate(row,'source');};actions.append(source);}
      var read=el('button','Označi kao pročitano','text-btn beni-read');read.dataset.beniRead=row.id;read.disabled=!row.unread;
      read.onclick=async function(){var g=gen;read.disabled=true;var r=await api.send('/api/beni/items/'+row.id+'/read',{metod:'POST',token:s.token(),telo:{version:row.version}});if(g!==gen)return;if(r.ok)await fetchList();else{clear();status.textContent='Čitanje nije potvrđeno. Učitajte aktuelni pregled.';}};
      var speak=iconButton('Pročitaj stavku','play');speak.dataset.beniSpeak=row.id;speak.onclick=function(){playVoice({kind:'item',reference_id:row.id,expected_revision:row.version});};actions.append(speak);
      if(row.active===true&&row.state==='READY_FOR_REVIEW'&&src.freshness==='CURRENT'&&typeof src.result_id==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(src.result_id)&&Number.isSafeInteger(src.result_revision)&&src.result_revision>=1){var draftSpeech=iconButton('Pročitaj sačuvani nacrt','draft');draftSpeech.dataset.beniSpeakDraft=src.result_id;draftSpeech.onclick=function(){playVoice({kind:'draft',reference_id:src.result_id,expected_revision:src.result_revision});};actions.append(draftSpeech);}
      actions.append(read);c.append(actions);return c;
    }
    async function readScope(matter,includeHistory,request){
      var items=[],total=null,coverage=null,latest=null;
      for(var page=0;page<5;page++){
        if(request.signal.aborted)return null;
        var r=await api.get('/api/beni',{token:request.token,signal:request.signal,parametri:{matter_id:matter,history:includeHistory,offset:page*100,limit:100}});
        if(!r.ok||!r.podaci||!Array.isArray(r.podaci.items))return null;
        var v=r.podaci;if(!v.enabled)return v;
        if(total===null){total=v.total_count;coverage=v.coverage;}if(total!==v.total_count||v.coverage!==coverage)return null;
        latest=v;items=items.concat(v.items);
        if(items.length>=total){if(items.length!==total||new Set(items.map(function(x){return x.id;})).size!==total)return null;return Object.assign({},latest,{items:items});}
      }
      return null;
    }
    function onlyActive(value){var items=value.items.filter(function(x){return x.active;});return Object.assign({},value,{items:items,count:items.length,total_count:items.length});}
    function selectedStillCurrent(value){
      if(!voiceRef)return true;
      if(!value||value.coverage!=='COMPLETE_SUPPORTED_SCOPE')return false;
      return value.items.some(function(row){
        if(!row.active||!row.source)return false;
        // A current question has no saved draft and therefore no draft-freshness
        // claim. Its authorized item version is the speech reference. The
        // existing speech resolver independently rechecks its exact source fence.
        if(voiceRef.kind==='item')return row.id===voiceRef.reference_id&&row.version===voiceRef.expected_revision&&row.state!=='REFRESH_REQUIRED';
        return row.state==='READY_FOR_REVIEW'&&row.source.freshness==='CURRENT'&&row.source.result_id===voiceRef.reference_id&&row.source.result_revision===voiceRef.expected_revision;
      });
    }
    function focusReceipt(){
      var focused=d.activeElement,row=focused&&focused.closest?focused.closest('[data-beni-item]'):null;
      if(!row||!list.contains(row))return null;
      return {item:row.dataset.beniItem,action:focused.dataset.beniAction,read:focused.dataset.beniRead,speak:focused.dataset.beniSpeak,draft:focused.dataset.beniSpeakDraft};
    }
    function restoreFocus(receipt){
      if(!receipt)return;
      var row=Array.from(list.children).find(function(n){return n.dataset.beniItem===receipt.item;});
      var control=row&&Array.from(row.querySelectorAll('button')).find(function(n){return receipt.action?n.dataset.beniAction===receipt.action:receipt.read?n.dataset.beniRead===receipt.read:receipt.speak?n.dataset.beniSpeak===receipt.speak:receipt.draft?n.dataset.beniSpeakDraft===receipt.draft:false;});
      if(control&&!control.disabled)control.focus({preventScroll:true});
      else{status.tabIndex=-1;status.focus({preventScroll:true});}
    }
    async function fetchList(start,preserveVoiceError,quiet){
      if(!authenticated()||(quiet&&readBusy))return null;
      if(readAbort)readAbort.abort();
      var controller=new root.AbortController(),serial=++loadSerial;
      readAbort=controller;readBusy=true;refresh.disabled=false;
      var deadline=root.setTimeout(function(){controller.abort();},12000);
      if(!quiet){
        if(!preserveVoiceError){voiceRef=null;voice.stop();}
        offset=typeof start==='number'?start:0;gen++;
        list.replaceChildren();pages.hidden=true;status.textContent='Provera podržanih poslova…';scope.textContent='';working();
      }
      var g=gen,actor=s.stanje().korisnik,token=s.token(),hash=root.location.hash,m=mode==='matter'?pid():null,request={token:token,signal:controller.signal};
      function current(){return serial===loadSerial&&g===gen&&actor===s.stanje().korisnik&&token===s.token()&&hash===root.location.hash&&authenticated();}
      function unavailable(){
        clear(preserveVoiceError);autoStatus.dataset.state='unknown';autoStatus.textContent='Pregled nije potvrđen';
        status.textContent='Pregled nije pouzdano učitan. To ne znači da nema obaveza.';
        return null;
      }
      try{
        var personalValue=await readScope(null,false,request);
        if(!current())return null;
        if(!personalValue)return unavailable();
        if(!personalValue.enabled){hide();return null;}
        // Read selected scope last: never render an older view after observing
        // newer permission/source state in the global identity read.
        var value=!m&&!history?personalValue:await readScope(m,history,request);
        if(!current())return null;
        if(!value)return unavailable();
        if(!value.enabled){hide();return null;}
        var currentValue=onlyActive(value);
        if(!m)personalValue=currentValue;
        else{
          var combined=personalValue.items.filter(function(x){return x.predmet_id!==m;}).concat(currentValue.items);
          personalValue=Object.assign({},personalValue,{items:combined,total_count:combined.length,coverage:personalValue.coverage==='COMPLETE_SUPPORTED_SCOPE'&&currentValue.coverage==='COMPLETE_SUPPORTED_SCOPE'?'COMPLETE_SUPPORTED_SCOPE':'REFRESH_REQUIRED'});
        }
        var phase=voice.phase();
        if(quiet&&['checking','loading','playing','paused'].includes(phase)&&!selectedStillCurrent(personalValue)){
          voiceRef=null;voice.stop();gen++;
        }
        offset=Math.min(offset,Math.max(0,Math.floor((value.total_count-1)/30)*30));
        var fingerprint=JSON.stringify({items:value.items,coverage:value.coverage,count:value.count,total:value.total_count,mode:mode,history:history,offset:offset});
        var changed=!quiet||fingerprint!==lastFingerprint,receipt=quiet&&changed?focusReceipt():null,scrollTop=scroll.scrollTop;
        button.hidden=false;d.documentElement.dataset.beni='da';matter.disabled=!pid();visuals(personalValue,currentValue);
        personal.setAttribute('aria-pressed',String(mode==='personal'));matter.setAttribute('aria-pressed',String(mode==='matter'));past.setAttribute('aria-pressed',String(history));
        autoStatus.dataset.state=value.coverage==='COMPLETE_SUPPORTED_SCOPE'?'current':'unknown';
        autoStatus.textContent=value.coverage==='COMPLETE_SUPPORTED_SCOPE'?'Automatski pregled'+(value.last_successful_source_check?' · '+new Date(value.last_successful_source_check).toLocaleTimeString('sr-Latn',{hour:'2-digit',minute:'2-digit'}):''):'Pregled čeka proveru';
        scope.textContent='Dodeljene podržane pripreme; redosled po nastanku, ne pravna hitnost. '+(value.last_successful_source_check?'Poslednja provera: '+new Date(value.last_successful_source_check).toLocaleString('sr-Latn')+'. ':'')+'Ovaj pregled ne potvrđuje ažurnost email sandučeta. Status veze je u Podešavanja → Integracije.';
        if(changed){
          list.replaceChildren();
          status.textContent=value.coverage==='COMPLETE_SUPPORTED_SCOPE'?(value.count?'Stavke u ovom prikazu: '+value.count+'. Pročitano ne znači rešeno.':'Nema aktivnih stavki u proverenom obuhvatu podržanih priprema.'):'Pregled je nepotpun ili čeka osvežavanje; primarni posao je sačuvan.';
          var shown=value.items.slice(offset,offset+30);shown.forEach(function(row){list.append(card(row));});
          pages.hidden=value.total_count<=30;prev.disabled=offset===0;next.disabled=offset+shown.length>=value.total_count;
          if(!pages.hidden)status.textContent+=' Prikazano '+shown.length+' od '+value.total_count+'.';
          scroll.scrollTop=quiet?scrollTop:0;restoreFocus(receipt);lastFingerprint=fingerprint;
        }
        if(autoRefresh){
          var added=autoRefresh.observe(personalValue);
          if(added&&!panel.open){triggerNotice.textContent=added===1?'Nova stavka — pregledaj':added+' novih promena — pregledaj';triggerNotice.hidden=false;button.dataset.beniNotice='true';}
        }
        return personalValue;
      }catch(e){
        if(!current())return null;
        return unavailable();
      }finally{
        root.clearTimeout(deadline);
        if(readAbort===controller){readAbort=null;readBusy=false;}
      }
    }
    async function repairView(value,quiet){
      if(!authenticated()||readBusy)return;
      // One existing, server-authorized derived-view repair per observed state.
      // It never starts business work; an uncertain/failed POST is not retried
      // merely because its response was lost. The manual repair remains.
      if(value&&value.coverage==='REFRESH_REQUIRED'){
        var key=JSON.stringify({actor:s.stanje().korisnik,last:value.last_received_change,items:value.items.map(function(x){return [x.id,x.version,x.state];})});
        if(quiet&&key===lastRepairKey)return;lastRepairKey=key;
      }
      if(!quiet){voiceRef=null;voice.stop();gen++;list.replaceChildren();working();status.textContent='Osvežavanje pregleda…';}
      var g=gen,actor=s.stanje().korisnik,token=s.token(),hash=root.location.hash,serial=++loadSerial,controller=new root.AbortController(),ok=false;
      readAbort=controller;readBusy=true;refresh.disabled=true;
      var deadline=root.setTimeout(function(){controller.abort();},12000);
      function current(){return g===gen&&serial===loadSerial&&actor===s.stanje().korisnik&&token===s.token()&&hash===root.location.hash&&authenticated()&&d.visibilityState==='visible';}
      try{
        autoStatus.textContent='Obnavljam operativni pregled…';
        var result=await api.send('/api/beni/reconcile',{metod:'POST',token:token,signal:controller.signal,telo:{}});
        if(!current())return;
        if(!result.ok){clear(true);autoStatus.dataset.state='unknown';autoStatus.textContent='Obnova pregleda nije potvrđena';status.textContent='Primarni posao je sačuvan. Operativni pregled još nije potvrđen.';return;}
        ok=true;
      }catch(e){
        if(current()){clear(true);autoStatus.dataset.state='unknown';autoStatus.textContent='Obnova pregleda nije potvrđena';status.textContent='Primarni posao je sačuvan. Operativni pregled još nije potvrđen.';}
      }finally{
        root.clearTimeout(deadline);if(readAbort===controller){readAbort=null;readBusy=false;refresh.disabled=false;}
      }
      if(ok&&current())await fetchList(undefined,true,quiet);
    }
    async function automaticRefresh(){
      var value=await fetchList(undefined,true,true);
      if(value&&value.coverage==='REFRESH_REQUIRED'&&['idle','error'].includes(voice.phase()))await repairView(value,true);
    }
    prev.onclick=function(){fetchList(Math.max(0,offset-30));};next.onclick=function(){fetchList(offset+30);};
    button.onclick=function(){dismissNotice();mode=pid()?'matter':'personal';history=false;panelContext={actor:s.stanje().korisnik,token:s.token(),hash:root.location.hash};panel.showModal();panel.setAttribute('aria-modal','true');button.setAttribute('aria-expanded','true');close.focus();fetchList();};
    close.onclick=function(){voiceRef=null;voice.stop();panel.close();};
    // Escape's native close event is queued; stop sensitive playback at the
    // cancel gesture too, before the dialog disappears or focus is restored.
    panel.addEventListener('cancel',function(){voiceRef=null;voice.stop();});panel.addEventListener('close',closed);
    panel.addEventListener('keydown',function(e){
      if(e.key!=='Tab')return;
      var controls=Array.from(panel.querySelectorAll('button:not([disabled]),a[href],summary,[tabindex]:not([tabindex="-1"])')).filter(function(n){return n.getClientRects().length&&n.tabIndex>=0;});
      var first=controls[0],last=controls[controls.length-1];
      if(first&&((e.shiftKey&&d.activeElement===first)||(!e.shiftKey&&d.activeElement===last))){e.preventDefault();(e.shiftKey?last:first).focus();}
    });
    personal.onclick=function(){mode='personal';fetchList();};matter.onclick=function(){mode='matter';fetchList();};past.onclick=function(){history=!history;fetchList();};
    refresh.onclick=function(){return repairView(lastGlobal,false);};
    root.addEventListener('hashchange',function(){clear();if(authenticated()){mode=panel.open&&pid()?'matter':'personal';rememberPanelContext();fetchList();}});
    root.addEventListener('vx:beni-source-read',function(){if(authenticated())fetchList();});
    s.naPromenu(function(n,old){voice.stop();if(n.korisnik!==old.korisnik||n.stanje!==old.stanje){hide();if(authenticated()){fetchList();if(autoRefresh)autoRefresh.start();}}else if(authenticated()){clear();rememberPanelContext();fetchList();if(autoRefresh)autoRefresh.start();}});
    d.addEventListener('visibilitychange',function(){clear();if(d.visibilityState==='visible'&&authenticated()){fetchList();autoRefresh.start();}else autoRefresh.stop();});
    root.addEventListener('offline',function(){clear();autoStatus.dataset.state='unknown';autoStatus.textContent='Van mreže · pregled nije potvrđen';autoRefresh.stop();});
    root.addEventListener('online',function(){if(authenticated()&&d.visibilityState==='visible'){clear();fetchList();autoRefresh.start();}});
    root.addEventListener('pagehide',function(){clear();autoRefresh.stop();});
    root.addEventListener('pageshow',function(e){if(e.persisted&&authenticated()&&d.visibilityState==='visible'){clear();fetchList();autoRefresh.start();}});
    ambientMedia.addEventListener('change',function(){syncAmbient();var phase=voice.phase(),context={working:refreshing||['checking','loading'].includes(phase),speaking:phase==='playing'};identity.pose(button,identity.presentation(lastGlobal),context);identity.pose(title,identity.presentation(lastCurrent),context);});
    autoRefresh=root.VxBeniRefresh.create({active:function(){return authenticated()&&d.visibilityState==='visible'&&root.navigator.onLine!==false;},busy:function(){return readBusy||['checking','loading'].includes(voice.phase());},context:function(){return autoContext;},refresh:automaticRefresh});
    if(authenticated()){fetchList();autoRefresh.start();}
    return {clear:hide};
  }
  root.VxBeni=Object.freeze({napravi:napravi});
})(window);
