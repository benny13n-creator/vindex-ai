/* Independent presentation facts; none is an authoritative business status. */
(function(root){'use strict';
  function derive(input){
    input=input||{};
    var working=input.working===true,ready=input.ready===true,attention=input.attention===true;
    return {working:working,speaking:input.speaking===true,urgent:input.confirmedUrgent===true,ready:ready,attention:attention,pose:working?'back':attention&&!ready?'attentive':'front'};
  }
  root.VxBeniState=Object.freeze({derive:derive});
})(window);
