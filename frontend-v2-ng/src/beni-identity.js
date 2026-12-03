/* Beni-local reference artwork. No workflow, permission or priority decisions. */
(function(root){'use strict';
  var NS='http://www.w3.org/2000/svg',nextMark=0;
  // Capture the actual loaded script URL now, before later mark() calls.
  // Resolving beside it preserves primary @build, preview and local prefixes.
  var script=root.document&&root.document.currentScript,paperURL=null,listeningURL=null;
  if(script&&script.src){paperURL=new URL('./beni-assets/beni-paper-upright-v2.png',script.src).href;listeningURL=new URL('./beni-assets/beni-paper-reference-v1.png',script.src).href;}
  // Fixed capsule contours traced from the approved original, ea000349… .
  var eyeContours=["M13.25907 18.23286L13.25907 18.02419L13.32863 18.02419L13.32863 17.74597L13.39819 17.74597L13.39819 17.46774L13.46774 17.46774L13.46774 17.25907L13.5373 17.25907L13.5373 16.98085L13.60685 16.98085L13.60685 16.70262L13.67641 16.70262L13.67641 16.49395L13.74597 16.49395L13.74597 16.28528L13.81552 16.28528L13.81552 16.07661L13.88508 16.07661L13.88508 15.9375L13.95464 15.9375L13.95464 15.79839L14.02419 15.79839L14.02419 15.72883L14.09375 15.72883L14.09375 15.58972L14.16331 15.58972L14.16331 15.52016L14.23286 15.52016L14.23286 15.4506L14.30242 15.4506L14.30242 15.38105L14.37198 15.38105L14.37198 15.31149L14.51109 15.31149L14.51109 15.24194L14.6502 15.24194L14.6502 15.17238L15.1371 15.17238L15.1371 15.24194L15.27621 15.24194L15.27621 15.31149L15.34577 15.31149L15.34577 15.38105L15.41532 15.38105L15.41532 15.4506L15.48488 15.4506L15.48488 15.52016L15.55444 15.52016L15.55444 15.65927L15.62399 15.65927L15.62399 15.9375L15.69355 15.9375L15.69355 16.35484L15.62399 16.35484L15.62399 16.70262L15.55444 16.70262L15.55444 17.0504L15.48488 17.0504L15.48488 17.25907L15.41532 17.25907L15.41532 17.5373L15.34577 17.5373L15.34577 17.81552L15.27621 17.81552L15.27621 18.02419L15.20665 18.02419L15.20665 18.30242L15.1371 18.30242L15.1371 18.51109L15.06754 18.51109L15.06754 18.78931L14.99798 18.78931L14.99798 18.92843L14.92843 18.92843L14.92843 19.06754L14.85887 19.06754L14.85887 19.20665L14.78931 19.20665L14.78931 19.27621L14.71976 19.27621L14.71976 19.41532L14.6502 19.41532L14.6502 19.48488L14.58065 19.48488L14.58065 19.55444L14.44153 19.55444L14.44153 19.62399L14.37198 19.62399L14.37198 19.69355L14.23286 19.69355L14.23286 19.7631L13.74597 19.7631L13.74597 19.69355L13.5373 19.69355L13.5373 19.62399L13.46774 19.62399L13.46774 19.55444L13.39819 19.55444L13.39819 19.48488L13.32863 19.48488L13.32863 19.34577L13.25907 19.34577L13.25907 19.1371L13.18952 19.1371L13.18952 18.37198L13.25907 18.37198L13.25907 18.23286Z","M21.11895 20.52823L20.91028 20.52823L20.91028 20.45867L20.77117 20.45867L20.77117 20.38911L20.70161 20.38911L20.70161 20.31956L20.63206 20.31956L20.63206 20.18044L20.5625 20.18044L20.5625 20.04133L20.49294 20.04133L20.49294 18.99798L20.5625 18.99798L20.5625 18.71976L20.63206 18.71976L20.63206 18.44153L20.70161 18.44153L20.70161 18.23286L20.77117 18.23286L20.77117 17.95464L20.84073 17.95464L20.84073 17.67641L20.91028 17.67641L20.91028 17.46774L20.97984 17.46774L20.97984 17.18952L21.0494 17.18952L21.0494 16.98085L21.11895 16.98085L21.11895 16.84173L21.18851 16.84173L21.18851 16.70262L21.25806 16.70262L21.25806 16.56351L21.32762 16.56351L21.32762 16.4244L21.39718 16.4244L21.39718 16.35484L21.46673 16.35484L21.46673 16.28528L21.53629 16.28528L21.53629 16.21573L21.60585 16.21573L21.60585 16.14617L21.6754 16.14617L21.6754 16.07661L21.74496 16.07661L21.74496 16.00706L21.95363 16.00706L21.95363 15.9375L22.30141 15.9375L22.44052 15.9375L22.44052 16.00706L22.57964 16.00706L22.57964 16.07661L22.71875 16.07661L22.71875 16.21573L22.78831 16.21573L22.78831 16.28528L22.85786 16.28528L22.85786 16.49395L22.92742 16.49395L22.92742 17.39819L22.85786 17.39819L22.85786 17.74597L22.78831 17.74597L22.78831 18.02419L22.71875 18.02419L22.71875 18.30242L22.64919 18.30242L22.64919 18.51109L22.57964 18.51109L22.57964 18.71976L22.51008 18.71976L22.51008 18.99798L22.44052 18.99798L22.44052 19.20665L22.37097 19.20665L22.37097 19.41532L22.30141 19.41532L22.30141 19.62399L22.23185 19.62399L22.23185 19.7631L22.1623 19.7631L22.1623 19.90222L22.09274 19.90222L22.09274 20.04133L22.02319 20.04133L22.02319 20.11089L21.95363 20.11089L21.95363 20.18044L21.88407 20.18044L21.88407 20.25L21.81452 20.25L21.81452 20.31956L21.74496 20.31956L21.74496 20.38911L21.6754 20.38911L21.6754 20.45867L21.53629 20.45867L21.53629 20.52823L21.11895 20.52823Z"];
  function mark(doc,size){
    var svg=doc.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 32 40');svg.setAttribute('width',size);svg.setAttribute('height',size*1.25);svg.style.setProperty('--beni-mark-size',size+'px');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');svg.setAttribute('shape-rendering','geometricPrecision');svg.setAttribute('data-beni-asset','living-sheet');svg.setAttribute('data-beni-artwork','upright-v2');svg.setAttribute('data-beni-asset-status','loading');svg.classList.add('beni-mark');
    function node(tag,attrs,parent,cls){var n=doc.createElementNS(NS,tag);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,attrs[k]);});if(cls)n.classList.add(cls);if(parent)parent.append(n);return n;}
    var defs=node('defs',{},svg),shadowID='beni-paper-contact-'+(++nextMark),clipID='beni-paper-clip-'+nextMark,listeningClipID='beni-listening-clip-'+nextMark,upperClipID='beni-paper-upper-'+nextMark,lowerClipID='beni-paper-lower-'+nextMark,imageID='beni-paper-master-'+nextMark,listeningID='beni-listening-master-'+nextMark,gradient=node('radialGradient',{id:shadowID,cx:'50%',cy:'50%',r:'50%'},defs);
    node('stop',{offset:'0%','stop-color':'#000000','stop-opacity':'.32'},gradient);node('stop',{offset:'100%','stop-color':'#000000','stop-opacity':'0'},gradient);
    // Clip only the bitmap's alpha debris, never the eyes, accents or shadow.
    var clip=node('clipPath',{id:clipID,clipPathUnits:'userSpaceOnUse'},defs);
    node('path',{d:"M12.45732 3.0L10.45429 3.23917L9.52751 3.50823L8.8997 3.7773L8.1224 4.28553L7.52448 4.85355L6.80698 5.89991L6.41833 6.67721L5.82041 8.29159L5.1029 11.04203L4.3854 14.95841L3.90706 18.7253L3.6081 22.58189L3.51841 26.13951L3.6081 32.92591L3.72769 34.27123L3.90706 35.2279L4.08644 35.70624L4.47509 36.36395L4.98332 36.84229L5.52145 37.14125L6.14926 37.35052L6.71729 37.44021L8.98938 37.5L22.3828 37.41031L23.75802 37.32062L24.50542 37.11135L24.92396 36.90208L25.55178 36.36395L26.00022 35.55676L26.17959 34.77946L26.26928 33.55373L26.26928 26.82712L26.47855 23.17981L26.80741 20.63865L27.13627 18.96447L28.3919 14.33059L28.48159 13.16464L28.30221 12.35745L28.03315 11.81932L27.6146 11.2214L26.35897 9.81629L22.29311 5.81023L21.42613 5.03293L20.58904 4.40511L19.54268 3.83709L18.16746 3.38865L16.85204 3.17938L14.60984 3.0Z"},clip,'beni-paper-clip');
    // Historical reference-v1 mapping and outline are reused only for the
    // explicit listening pose; the accepted upright artwork stays unchanged.
    var listeningClip=node('clipPath',{id:listeningClipID,clipPathUnits:'userSpaceOnUse'},defs);
    node('path',{d:"M13.54155 3.00076L14.90927 3.00076L16.33915 3.1251L18.63941 3.56028L20.50448 4.11981L21.40593 4.49282L22.33847 5.02126L23.17775 5.70512L24.0792 6.57548L26.00644 8.72032L27.52959 10.5543L29.02164 12.45046L29.82984 13.60059L30.07852 14.06685L30.26502 14.71963L30.26502 15.49674L30.04743 16.30494L27.93368 20.65678L27.21874 22.52185L26.41054 25.16403L25.94427 27.09127L25.47801 29.6402L24.79415 34.73807L24.42113 35.88819L24.0792 36.38555L23.76836 36.66531L23.30209 36.94507L22.64931 37.16266L21.43702 37.31808L18.857 37.41134L11.8319 37.50459L5.95692 37.50459L4.9933 37.41134L3.96751 37.10049L3.31474 36.69639L2.66196 35.91928L2.44437 35.45301L2.25786 34.73807L2.19569 33.58794L2.50654 30.66599L3.1904 26.09657L3.781 22.77052L5.30415 15.1859L6.17451 11.61118L7.2003 8.12971L7.72874 6.76199L8.28826 5.64295L8.72344 5.02126L9.25188 4.46174L10.18442 3.80896L11.14804 3.40486L12.29817 3.1251L13.54155 3.00076Z"},listeningClip,'beni-listening-clip');
    node('ellipse',{cx:'16.1',cy:'38.1',rx:'12.8',ry:'1.1',fill:'url(#'+shadowID+')',opacity:'.38',stroke:'none'},svg,'beni-sheet-contact');
    // Both copies share the unchanged master bitmap and outline. Their join
    // is y26; a 1.2-unit overlap fully covers the antialiased clip edges.
    // The upper overlap edge moves less than .079 units; the hinge stays fixed.
    var upperClip=node('clipPath',{id:upperClipID,clipPathUnits:'userSpaceOnUse'},defs),lowerClip=node('clipPath',{id:lowerClipID,clipPathUnits:'userSpaceOnUse'},defs);
    node('rect',{x:'0',y:'-4',width:'32',height:'30.6'},upperClip,'beni-upper-clip');
    node('rect',{x:'0',y:'25.4',width:'32',height:'18.6'},lowerClip,'beni-lower-clip');
    var life=node('svg',{x:'0',y:'0',width:'32',height:'40',viewBox:'0 0 32 40',preserveAspectRatio:'none',overflow:'visible',focusable:'false'},svg,'beni-sheet-life');
    var paper=node('g',{},life,'beni-sheet-paper');
    var image=node('image',{id:imageID,x:'0.22985268630849198',y:'-1.5441941074523395',width:'32.46707105719238',height:'43.2894280762565',preserveAspectRatio:'xMidYMid meet','clip-path':'url(#'+clipID+')'},defs,'beni-paper-image');
    var listeningImage=node('image',{id:listeningID,x:'-2.84',y:'.514',width:'38.98',height:'38.98',preserveAspectRatio:'xMidYMid meet','clip-path':'url(#'+listeningClipID+')'},defs,'beni-listening-image');
    var selected='upright-v2',assetStatus={'upright-v2':paperURL?'loading':'error','listening-ref':listeningURL?'loading':'error'};
    function syncAssetStatus(){svg.setAttribute('data-beni-asset-status',assetStatus[selected]);}
    function trackAsset(master,key,url){
      master.addEventListener('load',function(){assetStatus[key]='ready';if(selected===key)syncAssetStatus();});
      master.addEventListener('error',function(){assetStatus[key]='error';if(selected===key)syncAssetStatus();});
      if(url)master.setAttribute('href',url);
    }
    trackAsset(image,'upright-v2',paperURL);trackAsset(listeningImage,'listening-ref',listeningURL);syncAssetStatus();
    var lower=node('g',{},paper,'beni-paper-lower'),upper=node('g',{},paper,'beni-paper-upper');
    var lowerLayer=node('use',{href:'#'+imageID,'clip-path':'url(#'+lowerClipID+')'},lower,'beni-paper-layer');
    var upperLayer=node('use',{href:'#'+imageID,'clip-path':'url(#'+upperClipID+')'},upper,'beni-paper-layer');
    var front=node('g',{transform:'translate(-1.6 -0.5)'},upper,'beni-sheet-front'),gaze=node('g',{},front,'beni-sheet-eyes'),expression=node('g',{},gaze,'beni-eye-expression'),blink=node('g',{},expression,'beni-eye-blink');
    svg.__beniSelectArtwork=function(listening){
      var next=listening?'listening-ref':'upright-v2';if(next===selected)return;
      selected=next;var masterID=listening?listeningID:imageID;
      lowerLayer.setAttribute('href','#'+masterID);upperLayer.setAttribute('href','#'+masterID);
      front.setAttribute('transform',listening?'translate(0 0)':'translate(-1.6 -0.5)');
      readyEdge.setAttribute('d',listening?'M21.7 4.3C24 6.2 23.6 9.6 25.1 11.3C26.2 12.5 28.3 12.7 29.4 13.4':'M18 3.1C20.4 3.6 20 7.9 21.2 9.7C22.3 10.8 26.9 10.9 28.2 13.2');
      svg.setAttribute('data-beni-artwork',selected);syncAssetStatus();
    };
    eyeContours.forEach(function(d,index){var eye=node('path',{d:d,fill:'#30302e',stroke:'none'},blink,'beni-sheet-eye');eye.classList.add(index===0?'beni-eye-left':'beni-eye-right');});
    // Presentation of actual work only: open rims keep the original eyes
    // visible. The frame moves with the paper, never with the gaze or blink.
    var glasses=node('g',{fill:'none',stroke:'#232422','stroke-width':'.36','stroke-linecap':'round','stroke-linejoin':'round'},front,'beni-working-glasses');
    node('circle',{cx:'14.44',cy:'17.85',r:'2.8'},glasses,'beni-glasses-rim');
    node('circle',{cx:'21.71',cy:'17.85',r:'2.8'},glasses,'beni-glasses-rim');
    node('path',{d:'M17.21 17.45Q18.075 16.95 18.94 17.45M11.73 17.15L10.65 16.95M24.42 17.15L25.5 16.95'},glasses,'beni-glasses-bridge');
    // The raster already contains the real curl and shading. These are only
    // operational ready accents; there is no invented vector fold.
    var ready=node('g',{},upper,'beni-sheet-ready');
    node('path',{d:'M25.8 3L26.5 0.8M28.2 5.1L30.2 3.5M29.3 7.6L31.4 7.2'},ready,'beni-ready-rays');
    var readyEdge=node('path',{d:'M18 3.1C20.4 3.6 20 7.9 21.2 9.7C22.3 10.8 26.9 10.9 28.2 13.2'},ready,'beni-ready-edge');
    return svg;
  }
  var labels={idle:'Nema zahteva za pažnju',attention:'Čeka postupanje',ready:'Spremno za pregled',unknown:'Pregled nije potvrđen',urgent:'Hitno'};
  function presentation(value){
    var unknown={state:'unknown',label:labels.unknown,attention:false,readyKeys:[]};
    if(!value||value.coverage!=='COMPLETE_SUPPORTED_SCOPE'||!Array.isArray(value.items)||value.total_count!==value.items.length||new Set(value.items.map(function(x){return x.id;})).size!==value.items.length)return unknown;
    if(value.items.some(function(x){return typeof x.active!=='boolean'||!['WAITING_INPUT','PROCESSING','READY_FOR_REVIEW','STALE','FAILED','RESOLVED'].includes(x.state);}))return unknown;
    var active=value.items.filter(function(x){return x.active;});
    var ready=active.filter(function(x){return x.state==='READY_FOR_REVIEW'&&x.source&&x.source.result_id&&x.source.result_revision&&x.source.freshness==='CURRENT';});
    if(active.some(function(x){return x.state==='READY_FOR_REVIEW'&&ready.indexOf(x)<0;}))return unknown;
    var attention=active.some(function(x){return ['WAITING_INPUT','STALE','FAILED'].includes(x.state);});
    var state=ready.length?'ready':attention?'attention':'idle';
    return {state:state,label:state==='idle'&&active.length?'Priprema je u toku':labels[state],working:active.some(function(x){return x.state==='PROCESSING';}),attention:!!(attention||ready.length),readyKeys:ready.map(function(x){return x.id+':'+x.source.result_id;})};
  }
  function pose(target,model,context){
    context=context||{};
    // Listening is only an explicit UI fact. No production caller currently
    // supplies it; attention, work and speech never imply microphone input.
    var flags=root.VxBeniState.derive({confirmedUrgent:model.confirmedUrgent===true,working:!!(model.working||context.working),speaking:context.speaking===true,listening:context.listening===true,ready:model.state==='ready',attention:model.attention===true}),oldWorking=target.dataset.beniWorking,oldSpeaking=target.dataset.beniSpeaking;
    target.dataset.beniPose=flags.pose;target.dataset.beniListening=String(flags.listening);target.dataset.beniWorking=String(flags.working);target.dataset.beniSpeaking=String(flags.speaking);target.dataset.beniUrgent=String(flags.urgent);target.dataset.beniReady=String(flags.ready);
    Array.from(target.querySelectorAll('.beni-mark')).forEach(function(mark){if(mark.__beniSelectArtwork)mark.__beniSelectArtwork(flags.listening);});
    var pill=target.querySelector('.beni-urgent');
    if(flags.urgent&&!pill){pill=target.ownerDocument.createElement('span');pill.className='beni-urgent';pill.textContent='Hitno';target.append(pill);}else if(!flags.urgent&&pill)pill.remove();
    var extra=(flags.working?' · Beni radi…':'')+(flags.speaking?' · Čitanje na zahtev':'');
    if(target.__beniLabel)target.__beniLabel.textContent=target.tagName==='BUTTON'?(flags.working?'Beni radi…':target.__beniBase)+(flags.speaking?' · Čita naglas':''):target.dataset.beniScope+' · '+target.__beniBase+extra;
    if(target.tagName==='BUTTON')target.setAttribute('aria-label','Beni — '+target.dataset.beniScope+': '+target.__beniBase+extra+(flags.urgent?' · Hitno':''));
    var reduced=root.matchMedia('(prefers-reduced-motion: reduce)').matches,still=reduced||target.dataset.beniAmbient==='false'||(model.state==='unknown'&&!flags.working&&!flags.speaking);
    if(still)Array.from(target.querySelectorAll('svg *')).forEach(function(n){if(n.getAnimations)n.getAnimations().forEach(function(a){if(['beni-ready-lift','beni-working','beni-speaking'].includes(a.id))a.cancel();});});
    function movement(node,kind,active,previous){
      if(!node)return;
      if(node.getAnimations)node.getAnimations().forEach(function(a){if(a.id==='beni-'+kind&&(!active||still))a.cancel();});
      if(still||!active||previous==='true'||!node.animate||!target.getClientRects().length)return;
      node.animate([{transform:'translateY(0)'},{transform:'translateY(-0.8px)',offset:0.5},{transform:'translateY(0)'}],{id:'beni-'+kind,duration:420,iterations:1,easing:'ease-in-out'});
    }
    movement(target.querySelector('.beni-sheet-paper'),'working',flags.working,oldWorking);movement(target.querySelector('.beni-sheet-paper'),'speaking',flags.speaking,oldSpeaking);
  }
  function paint(target,label,model,scope,context){
    target.dataset.beniVisual=model.state;target.dataset.beniScope=scope;
    target.__beniLabel=label;target.__beniBase=model.label;
    pose(target,model,context);
  }
  function motion(actor,storage){
    var key='vindex.beni.motion.v1:'+actor,seen=new Set(),armed=false,disabled=false;
    try{var saved=JSON.parse(storage.getItem(key)||'{}');disabled=!!saved.disabled;(Array.isArray(saved.seen)?saved.seen:[]).filter(function(x){return typeof x==='string'&&x.length<160;}).forEach(function(x){seen.add(x);});}catch(e){disabled=true;}
    return {
      observe:function(model){
        if(model.state==='unknown')return [];
        var added=model.readyKeys.filter(function(x){return !seen.has(x);}),play=armed&&!disabled?added:[];
        model.readyKeys.forEach(function(x){seen.add(x);});armed=true;
        // UI receipt only, never business read-state. If storage cannot be
        // trusted, or a very long tab exhausts the bound, remain static.
        if(seen.size>1000){disabled=true;play=[];seen.clear();}
        try{storage.setItem(key,JSON.stringify({seen:Array.from(seen),disabled:disabled}));}catch(e){disabled=true;play=[];}
        return play;
      },
      clear:function(){armed=false;seen.clear();try{storage.removeItem(key);}catch(e){}}
    };
  }
  function lift(targets){
    if(root.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    targets.forEach(function(target){
      if(!target.getClientRects().length||(target.dataset&&target.dataset.beniAmbient==='false'))return;
      var paper=target.querySelector('.beni-sheet-paper');
      if(paper&&paper.animate)paper.animate([{transform:'translateY(0)'},{transform:'translateY(-1.5px)',offset:0.45},{transform:'translateY(0)'}],{id:'beni-ready-lift',duration:360,iterations:1,easing:'cubic-bezier(.2,0,.2,1)'});
    });
  }
  function ambient(storage){
    // One non-sensitive per-tab preference. Storage refusal stays static.
    var key='vindex.beni.ambient.v1',enabled=false,available=false;
    try{var saved=storage.getItem(key);if(saved!==null&&saved!=='true'&&saved!=='false')throw Error('Invalid ambient preference');enabled=saved===null||saved==='true';storage.setItem(key,String(enabled));available=true;}catch(e){enabled=false;}
    return Object.freeze({
      enabled:function(){return available&&enabled;},
      available:function(){return available;},
      toggle:function(){if(!available)return false;var next=!enabled;try{storage.setItem(key,String(next));enabled=next;}catch(e){available=false;enabled=false;}return available&&enabled;}
    });
  }
  root.VxBeniIdentity=Object.freeze({mark:mark,presentation:presentation,paint:paint,pose:pose,motion:motion,lift:lift,ambient:ambient});
})(window);
