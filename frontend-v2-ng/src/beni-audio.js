/* Explicit, reference-only server audio. No microphone or native speech engine. */
(function(root){'use strict';
  var UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,HASH=/^[0-9a-f]{64}$/,POLICY=/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
  function reference(v){return !!v&&['item','draft'].includes(v.kind)&&typeof v.reference_id==='string'&&UUID.test(v.reference_id)&&Number.isSafeInteger(v.expected_revision)&&v.expected_revision>=1;}
  function refCopy(v){return {kind:v.kind,reference_id:v.reference_id,expected_revision:v.expected_revision};}
  function sameRef(a,b){return a&&b&&a.kind===b.kind&&a.reference_id===b.reference_id&&a.expected_revision===b.expected_revision;}
  async function validate(value,ref,crypto){
    if(!value||value.kind!==ref.kind||value.reference_id!==ref.reference_id||value.revision!==ref.expected_revision||typeof value.text!=='string'||!value.text.trim()||Array.from(value.text).length>6000||!HASH.test(value.text_sha256)||!HASH.test(value.source_fence_sha256)||!POLICY.test(value.policy_revision)||value.provider!=='elevenlabs'||value.model!=='eleven_v4'||value.region!=='standard'||value.endpoint!=='api.elevenlabs.io')throw Error('manifest');
    if(value.locale!=='sr'||value.voice!=='6WwXjDDEMyNmFG95zycZ'||!Array.isArray(value.segments)||!value.segments.length||value.segments.length>6000)throw Error('manifest');
    var parts=value.segments.map(function(p,i){if(!p||p.index!==i||typeof p.text!=='string'||!p.text.trim()||Array.from(p.text).length>400)throw Error('manifest');return {index:i,text:p.text};});
    if(parts.map(function(p){return p.text;}).join('')!==value.text)throw Error('manifest');
    for(var i=1;i<parts.length;i++)if(!/\s$/.test(parts[i-1].text)&&!/^\s/.test(parts[i].text))throw Error('manifest');
    if(!crypto||!crypto.subtle)throw Error('crypto');
    var digest=await crypto.subtle.digest('SHA-256',new root.TextEncoder().encode(value.text));
    if(Array.from(new Uint8Array(digest)).map(function(b){return b.toString(16).padStart(2,'0');}).join('')!==value.text_sha256)throw Error('hash');
    parts.forEach(Object.freeze);Object.freeze(parts);
    return Object.freeze({kind:value.kind,reference_id:value.reference_id,revision:value.revision,text:value.text,text_sha256:value.text_sha256,source_fence_sha256:value.source_fence_sha256,segments:parts,locale:value.locale,voice:value.voice,provider:value.provider,model:value.model,region:value.region,endpoint:value.endpoint,policy_revision:value.policy_revision});
  }
  function create(o){
    var epoch=0,phase='idle',selected=null,plan=null,index=0,context=null,audio=null,url=null,timer=0,watchdog=0,pending=new Set(),lastError='';
    var schedule=o.setTimeout||root.setTimeout.bind(root),unschedule=o.clearTimeout||root.clearTimeout.bind(root),urls=o.URL||root.URL,Audio=o.Audio||root.Audio,crypto=o.crypto||root.crypto;
    function notify(message){lastError=message||'';if(o.onChange)o.onChange(phase,lastError);}
    function current(mine){return mine===epoch&&context&&o.valid(context)&&(!o.visible||o.visible());}
    function clearTimer(){if(timer)unschedule(timer);timer=0;}
    function clearWatchdog(){if(watchdog)unschedule(watchdog);watchdog=0;}
    function watchPlayback(mine){if(watchdog)return;watchdog=schedule(function(){watchdog=0;if(mine===epoch)fail('Zvuk nije pokrenut ili je reprodukcija zastala. Pokušaj je zaustavljen.',false);},10000);}
    function discardAudio(){var old=audio;audio=null;if(old){old.onplaying=old.onpause=old.onended=old.onerror=old.onwaiting=null;old.pause();old.removeAttribute('src');old.load();}if(url){urls.revokeObjectURL(url);url=null;}}
    function reset(next,message){epoch++;clearTimer();clearWatchdog();pending.forEach(function(c){c.abort();});pending.clear();discardAudio();selected=null;plan=null;context=null;index=0;phase=next;if(o.onPreview)o.onPreview(null);notify(message);}
    function stop(){reset('idle','');}
    function fail(message,invalid){reset('error',message);if(invalid&&o.onInvalid)o.onInvalid(message);}
    async function request(fn,deadline){
      var controller=new root.AbortController(),timeout;pending.add(controller);
      try{return await Promise.race([fn(controller.signal),new Promise(function(_,reject){timeout=schedule(function(){controller.abort();reject(Error('timeout'));},deadline);})]);}
      finally{unschedule(timeout);pending.delete(controller);}
    }
    async function prepare(mine){
      if(!current(mine))throw Error('context');
      var r=await request(function(signal){return o.prepare(refCopy(selected),{signal:signal,context:context});},5000);
      if(!current(mine))throw Error('context');
      if(!r||!r.ok)throw Error('authorization');
      var value=await validate(r.podaci,selected,crypto);
      if(!current(mine))throw Error('context');
      if(plan&&JSON.stringify(value)!==JSON.stringify(plan))throw Error('changed');
      return value;
    }
    function polling(mine){
      if(timer||!current(mine)||!audio||!['playing','paused','loading'].includes(phase))return;
      timer=schedule(async function(){timer=0;try{await prepare(mine);if(current(mine))polling(mine);else if(mine===epoch)fail('Govor je zaustavljen: kontekst nije potvrđen.',true);}catch(e){if(mine===epoch)fail('Govor je zaustavljen: prava ili izvor nisu potvrđeni.',true);}},5000);
    }
    async function startAudio(mine,resume){
      if(!current(mine))return;
      if(resume){phase='checking';notify('Provera prava pre nastavka…');try{await prepare(mine);}catch(e){if(mine===epoch)fail('Nastavak nije potvrđen: prava ili izvor su promenjeni.',true);return;}if(!current(mine))return;}
      try{
        // A fulfilled play promise alone is not a playing/audibility claim.
        phase='loading';notify('Pokretanje čitanja…');watchPlayback(mine);polling(mine);await audio.play();
      }catch(e){if(mine!==epoch)return;if(!current(mine)){fail('Govor je zaustavljen: kontekst nije potvrđen.',true);return;}clearWatchdog();audio.pause();phase='paused';notify('Pregledač nije pokrenuo zvuk. Pritisnite Nastavi za novi izričit pokušaj.');polling(mine);}
    }
    async function segment(mine){
      if(!current(mine))return;
      clearTimer();clearWatchdog();discardAudio();phase='loading';notify('Priprema zvuka na zahtev…');
      var body=Object.assign(refCopy(selected),{expected_text_sha256:plan.text_sha256,expected_source_fence_sha256:plan.source_fence_sha256,expected_policy_revision:plan.policy_revision,segment_index:index}),r;
      // Client deadline includes server permission/source checks around its 20s provider budget.
      try{r=await request(function(signal){return o.audio(body,{signal:signal,context:context});},50000);}catch(e){if(mine===epoch)fail('Govor nije dostupan. Tekst ostaje dostupan.',false);return;}
      if(mine!==epoch)return;
      if(!current(mine)){fail('Govor je zaustavljen: kontekst nije potvrđen.',true);return;}
      if(r&&!r.ok&&r.greska){
        if(r.status===429&&r.greska.kod==='SPEECH_MONTHLY_BUDGET_EXHAUSTED'){fail('Mesečni opseg od 300.000 znakova za govor je iskorišćen. Tekst ostaje dostupan.',false);return;}
        if(r.status===503&&r.greska.kod==='SPEECH_BUDGET_UNAVAILABLE'){fail('Provera mesečnog opsega za govor nije dostupna. Tekst ostaje dostupan.',false);return;}
      }
      if(!r||!r.ok||!r.blob||r.blob.type!=='audio/wav'||!r.blob.size||r.blob.size>4*1024*1024){fail('Govor nije potvrđen. Tekst ostaje dostupan.',true);return;}
      try{
        audio=new Audio();url=urls.createObjectURL(r.blob);audio.preload='none';audio.src=url;
        var node=audio;
        node.onplaying=function(){if(mine!==epoch||node!==audio||node.paused||phase==='checking')return;if(!current(mine)){fail('Govor je zaustavljen: kontekst nije potvrđen.',true);return;}clearWatchdog();phase='playing';notify('Čitanje na zahtev');polling(mine);};
        node.onpause=function(){if(mine!==epoch||node!==audio||!node.paused||['idle','error','checking'].includes(phase))return;clearWatchdog();phase='paused';notify('Pauzirano');polling(mine);};
        node.onwaiting=function(){if(mine!==epoch||node!==audio||node.paused||['idle','error','checking','paused'].includes(phase))return;phase='loading';notify('Zvuk čeka reprodukciju…');watchPlayback(mine);polling(mine);};
        node.onerror=function(){if(mine===epoch&&node===audio)fail('Reprodukcija nije uspela. Tekst ostaje dostupan.',false);};
        node.onended=async function(){
          if(mine!==epoch||node!==audio)return;clearTimer();clearWatchdog();discardAudio();
          if(!current(mine)){fail('Govor je zaustavljen: kontekst nije potvrđen.',true);return;}
          index++;if(index>=plan.segments.length){reset('idle','Čitanje je završeno.');return;}
          phase='checking';notify('Provera naredne deonice…');try{await prepare(mine);}catch(e){if(mine===epoch)fail('Naredna deonica nije potvrđena. Govor je zaustavljen.',true);return;}
          if(current(mine))segment(mine);
        };
        await startAudio(mine,false);
      }catch(e){if(mine===epoch)fail('Audio reprodukcija nije dostupna. Tekst ostaje dostupan.',false);}
    }
    async function play(ref){
      if(!reference(ref)){fail('Referenca za čitanje nije potvrđena.',true);return;}
      if(phase==='paused'&&sameRef(selected,ref)&&audio)return resume();
      if(sameRef(selected,ref)&&['checking','loading','playing'].includes(phase))return;
      stop();selected=refCopy(ref);context=o.context();var mine=epoch;
      if(!current(mine)){stop();return;}
      phase='checking';notify('Provera teksta i prava pre čitanja…');
      var prepared;try{prepared=await prepare(mine);}catch(e){if(mine===epoch)fail('Govor nije odobren ili nije dostupan. Tekst ostaje dostupan.',true);return;}
      if(!current(mine))return;
      plan=prepared;
      if(o.onPreview)o.onPreview(plan); // Exact text is displayed before the first audio/provider request.
      if(current(mine))await segment(mine);
    }
    async function resume(){if(phase!=='paused'||!audio||!selected)return;clearTimer();return startAudio(epoch,true);}
    function pause(){if(phase!=='playing'||!audio)return;audio.pause();phase='paused';notify('Pauzirano');polling(epoch);}
    return Object.freeze({play:play,pause:pause,resume:resume,stop:stop,phase:function(){return phase;}});
  }
  root.VxBeniAudio=Object.freeze({create:create,validate:validate});
})(window);
