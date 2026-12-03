/* Foreground read scheduling and memory-only version receipts, never business work. */
(function(root){'use strict';
  function create(o){
    if(!o||typeof o.active!=='function'||typeof o.context!=='function'||typeof o.refresh!=='function')throw new TypeError('Refresh callbacks are required.');
    var delay=o.intervalMs===undefined?30000:o.intervalMs;
    if(!Number.isSafeInteger(delay)||delay<1||delay>2147483647)throw new TypeError('Refresh interval is invalid.');
    var set=o.setTimeout||root.setTimeout.bind(root),cancel=o.clearTimeout||root.clearTimeout.bind(root);
    var receiptLimit=1000,limited=false,limitedContext;
    var started=false,generation=0,timer=null,inFlight=null,cycleContext,baselineContext,seen=null;
    function clearBaseline(){seen=null;baselineContext=undefined;}
    function clearReceipts(){clearBaseline();limited=false;limitedContext=undefined;}
    function limitReceipts(c){clearBaseline();limited=true;limitedContext=c;}
    function allowed(){try{return o.active()===true;}catch(e){return false;}}
    function busy(){try{return o.busy?!!o.busy():false;}catch(e){return true;}}
    function valid(g,c){try{return started&&g===generation&&c===cycleContext&&c===o.context();}catch(e){return false;}}
    function clearTimer(){if(timer!==null){cancel(timer.handle);timer=null;}}
    function arm(g,c){
      if(timer!==null||!valid(g,c))return;
      var owner={};timer=owner;
      owner.handle=set(function(){
        // A canceled callback can already be queued; it never owns a newer timer.
        if(timer!==owner)return;
        timer=null;tick(g,c);
      },delay);
    }
    function tick(g,c){
      if(!valid(g,c)){clearBaseline();return;}
      if(!allowed()){clearBaseline();arm(g,c);return;}
      if(inFlight!==null||busy()){arm(g,c);return;}
      var promise;
      try{promise=Promise.resolve(o.refresh(c));}
      catch(e){clearBaseline();arm(g,c);return;}
      inFlight=promise;
      function finish(failed){
        if(inFlight===promise)inFlight=null;
        // The caller owns response authorization/rendering. A stale completion
        // cannot observe content or restart a route/session that has ended.
        if(!valid(g,c))return;
        if(failed||!allowed())clearBaseline();
        arm(g,c);
      }
      promise.then(function(){finish(false);},function(){finish(true);});
    }
    function start(){
      var c;try{c=o.context();}catch(e){stop();return;}
      if(started&&cycleContext===c){if(timer===null&&inFlight===null)arm(generation,c);return;}
      clearTimer();generation++;started=true;cycleContext=c;
      if((seen!==null&&baselineContext!==c)||(limited&&limitedContext!==c))clearReceipts();
      arm(generation,c);
    }
    function stop(){started=false;generation++;clearTimer();clearReceipts();}
    function reset(){
      generation++;clearTimer();clearReceipts();
      if(!started)return;
      try{cycleContext=o.context();}catch(e){return;}
      arm(generation,cycleContext);
    }
    function observe(value){
      var c;try{c=o.context();}catch(e){clearBaseline();return 0;}
      if(!allowed()||!value||value.enabled!==true||value.coverage!=='COMPLETE_SUPPORTED_SCOPE'||!Array.isArray(value.items)||!Number.isSafeInteger(value.total_count)||value.total_count!==value.items.length){clearBaseline();return 0;}
      if(limited){if(limitedContext===c)return 0;clearReceipts();}
      var ids=new Set(),active=new Map();
      for(var i=0;i<value.items.length;i++){
        var row=value.items[i];
        if(!row||typeof row.id!=='string'||!row.id||ids.has(row.id)||!Number.isSafeInteger(row.version)||row.version<1||typeof row.active!=='boolean'){clearBaseline();return 0;}
        ids.add(row.id);
        if(row.active){if(active.size===receiptLimit){limitReceipts(c);return 0;}active.set(row.id,row.version);}
      }
      if(seen===null||baselineContext!==c){seen=active;baselineContext=c;return 0;}
      var added=0;active.forEach(function(version,id){if(!seen.has(id))added++;});
      // A long-lived tab never accumulates an unbounded receipt history.
      // Silence notifications on overflow; text reads and business state continue.
      if(seen.size+added>receiptLimit){limitReceipts(c);return 0;}
      var changed=0;
      active.forEach(function(version,id){
        var previous=seen.get(id);
        if(previous===undefined||version>previous){changed++;seen.set(id,version);}
      });
      // Retain only id/version high-water marks, including disappeared items,
      // so an old version cannot announce again. Read flags/text are not stored.
      return changed;
    }
    return Object.freeze({start:start,stop:stop,reset:reset,observe:observe});
  }
  root.VxBeniRefresh=Object.freeze({create:create});
})(window);
