/* Beni-local vector identity. No workflow, permission or priority decisions. */
(function(root){'use strict';
  var NS='http://www.w3.org/2000/svg';
  // These immutable paths use only absolute point-pair commands. Compute the
  // two native vector poses once; CSS interpolates geometry, never a bitmap.
  function leanedPoint(x,y,degrees){var a=degrees*Math.PI/180,c=Math.cos(a),s=Math.sin(a);return [16+(x-16)*c-(y-37.5)*s,37.5+(x-16)*s+(y-37.5)*c];}
  function leanedPath(d,degrees){
    if(/[^MLCQZ0-9.\s-]/.test(d))throw Error('Unsupported Beni vector command');
    var tokens=d.match(/[MLCQZ]|-?\d+(?:\.\d+)?/g),out=[];
    for(var i=0;i<tokens.length;){if(/^[MLCQZ]$/.test(tokens[i]))out.push(tokens[i++]);else {var p=leanedPoint(Number(tokens[i++]),Number(tokens[i++]),degrees);out.push(p.map(function(n){return String(Math.round(n*100000)/100000);}).join(' '));}}
    return out.join(' ');
  }
  function mark(doc,size){
    var svg=doc.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 32 40');svg.setAttribute('width',size);svg.setAttribute('height',size*1.25);svg.style.setProperty('--beni-mark-size',size+'px');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');svg.setAttribute('shape-rendering','geometricPrecision');svg.setAttribute('data-beni-asset','living-sheet');svg.classList.add('beni-mark');
    var life=doc.createElementNS(NS,'svg');life.classList.add('beni-sheet-life');life.setAttribute('x','0');life.setAttribute('y','0');life.setAttribute('width','32');life.setAttribute('height','40');life.setAttribute('viewBox','0 0 32 40');life.setAttribute('preserveAspectRatio','none');life.setAttribute('overflow','visible');life.setAttribute('focusable','false');svg.append(life);
    function path(d,cls,parent){var p=doc.createElementNS(NS,'path');p.setAttribute('d',d);if(cls)p.classList.add(cls);p.classList.add('beni-geometry-path');p.style.setProperty('--beni-path-rest','path("'+d+'")');p.style.setProperty('--beni-path-left','path("'+leanedPath(d,-2.4)+'")');p.style.setProperty('--beni-path-right','path("'+leanedPath(d,2.4)+'")');(parent||life).append(p);return p;}
    // One paper outline, drawn from the approved Living Sheet reference.
    // The fold has restrained paper shading, never a second lobe or B notch.
    path('M9 3C6 3 5 5 4.5 8L2.2 31Q1 37 6.5 37.5L24.6 37.3Q27 37.2 27.6 33L30.5 15C31 12 26 6 22.6 4.7Q20.5 3.5 17.5 3.3Z','beni-sheet-body');
    path('M6.5 37.5Q24 34 29.6 18L27.6 33Q27 37.2 24.6 37.3Z','beni-sheet-edge');
    path('M20.7 4.1Q23 6 23.1 11.1Q23.3 14.2 28.7 14.3L30.4 16.9L30.5 15Q28.5 10 20.7 4.1Z','beni-sheet-fold-shadow');
    path('M20.2 3.8Q22.8 5.5 23.1 9.5Q23.5 12 25.1 12.5L29.1 13.7Q30.4 14.2 30.5 15C30.5 12 26 6 22.6 4.7Z','beni-sheet-fold');
    var crease=path('M20.7 4.1C22.9 5.9 23 8.8 23.6 10.5C24.2 12 26.5 12.5 29.2 13.9','beni-sheet-fold-crease');crease.setAttribute('fill','none');crease.setAttribute('stroke','var(--beni-fold-line,#b29b76)');crease.setAttribute('stroke-width','0.55');crease.setAttribute('stroke-linecap','round');
    // The only front-only features are the two eyes. The back hides both.
    var front=doc.createElementNS(NS,'g');front.classList.add('beni-sheet-front');life.append(front);
    var eyes=doc.createElementNS(NS,'g');eyes.classList.add('beni-sheet-eyes');
    [[12.4,17.7],[20.7,18.3]].forEach(function(point){
      var eye=doc.createElementNS(NS,'ellipse');eye.setAttribute('cx',point[0]);eye.setAttribute('cy',point[1]);eye.setAttribute('rx','2');eye.setAttribute('ry','3.8');eye.setAttribute('transform','rotate(12 '+point[0]+' '+point[1]+')');eye.style.setProperty('--beni-eye-x',point[0]+'px');eye.style.setProperty('--beni-eye-y',point[1]+'px');
      [-1,1].forEach(function(side){var p=leanedPoint(point[0],point[1],side*2.4),a=-12*Math.PI/180,dx=p[0]-point[0]+side*.45,dy=p[1]-point[1],name=side<0?'left':'right';eye.style.setProperty('--beni-eye-'+name+'-x',(point[0]+dx*Math.cos(a)-dy*Math.sin(a))+'px');eye.style.setProperty('--beni-eye-'+name+'-y',(point[1]+dx*Math.sin(a)+dy*Math.cos(a))+'px');});
      eyes.append(eye);
    });front.append(eyes);
    path('M25.8 2.2L26.4 0.8M28.2 4.3L29.6 3.1M29.1 6.6L30.7 6.3','beni-sheet-ready');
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
    var flags=root.VxBeniState.derive({confirmedUrgent:model.confirmedUrgent===true,working:!!(model.working||context.working),speaking:context.speaking===true,ready:model.state==='ready',attention:model.attention===true}),oldWorking=target.dataset.beniWorking,oldSpeaking=target.dataset.beniSpeaking;
    target.dataset.beniPose=flags.pose;target.dataset.beniWorking=String(flags.working);target.dataset.beniSpeaking=String(flags.speaking);target.dataset.beniUrgent=String(flags.urgent);target.dataset.beniReady=String(flags.ready);
    var pill=target.querySelector('.beni-urgent');
    if(flags.urgent&&!pill){pill=target.ownerDocument.createElement('span');pill.className='beni-urgent';pill.textContent='Hitno';target.append(pill);}else if(!flags.urgent&&pill)pill.remove();
    var extra=(flags.working?' · Beni radi…':'')+(flags.speaking?' · Čitanje na zahtev':'');
    if(target.__beniLabel)target.__beniLabel.textContent=target.tagName==='BUTTON'?(flags.working?'Beni radi…':target.__beniBase)+(flags.speaking?' · Čita naglas':''):target.dataset.beniScope+' · '+target.__beniBase+extra;
    if(target.tagName==='BUTTON')target.setAttribute('aria-label','Beni — '+target.dataset.beniScope+': '+target.__beniBase+extra+(flags.urgent?' · Hitno':''));
    var reduced=root.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if(reduced)Array.from(target.querySelectorAll('svg *')).forEach(function(n){if(n.getAnimations)n.getAnimations().forEach(function(a){if(['beni-ready-lift','beni-working','beni-speaking'].includes(a.id))a.cancel();});});
    function movement(node,kind,active,previous){
      if(!node)return;
      if(node.getAnimations)node.getAnimations().forEach(function(a){if(a.id==='beni-'+kind&&(!active||reduced))a.cancel();});
      if(reduced||!active||previous==='true'||!node.animate||!target.getClientRects().length)return;
      node.animate([{transform:'translateY(0)'},{transform:'translateY(-0.8px)',offset:0.5},{transform:'translateY(0)'}],{id:'beni-'+kind,duration:420,iterations:1,easing:'ease-in-out'});
    }
    movement(target.querySelector('.beni-sheet-fold'),'working',flags.working,oldWorking);movement(target.querySelector('.beni-sheet-body'),'speaking',flags.speaking,oldSpeaking);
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
      if(!target.getClientRects().length)return;
      var upper=target.querySelector('.beni-sheet-fold');
      if(upper&&upper.animate)upper.animate([{transform:'translateY(0)'},{transform:'translateY(-1.5px)',offset:0.45},{transform:'translateY(0)'}],{id:'beni-ready-lift',duration:360,iterations:1,easing:'cubic-bezier(.2,0,.2,1)'});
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
