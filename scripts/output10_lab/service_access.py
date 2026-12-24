"""Only disposable #10 fixture data; never replace PermissionService or Auth."""
from datetime import datetime, timezone

def profile(actor, identity, email):
    if actor not in ('owner','foreign','reader'):
        raise ValueError('OUTPUT10_ACTOR_REFUSED')
    # Only the designated generator receives the existing minimum paid-tier
    # entitlement. This is synthetic LAB metadata, never a purchase or founder.
    return {'id':identity,'email':email,
            'subscription_type':'professional' if actor=='owner' else 'basic'}

def policy_evidence(row):
    if row.get('feature_key')!='multi_agent':
        raise ValueError('OUTPUT10_POLICY_IDENTITY')
    fields=('feature_key','minimum_plan','addon','aktivno','status','feature_type',
            'krediti','dnevni_limit','mesecni_limit','version')
    result={k:row.get(k) for k in fields}
    if (row.get('minimum_plan')!='professional' or row.get('addon') is not None
        or row.get('aktivno') is not True or row.get('status') not in ('ACTIVE','BETA')
        or row.get('feature_type')=='ROLLOUT'):
        raise ValueError('OUTPUT10_ENTITLEMENT_POLICY_REVIEW_REQUIRED')
    return result

def mutate(action, control):
    """Four exact owned-LAB negative states, through real PostgREST metadata."""
    import json,os
    import httpx
    if os.environ.get('R13_OUTPUT10_ACCEPTANCE')!='1' or os.environ.get('SUPABASE_URL')!='http://api-gw:8000':
        raise ValueError('OUTPUT10_ACCESS_MUTATION_LAB_REQUIRED')
    values={'access-revoke':('profiles',{'subscription_type':'basic'}),
      'access-restore':('profiles',{'subscription_type':'professional','subscription_expires_at':None}),
      'access-expire':('profiles',{'subscription_type':'professional','subscription_expires_at':'2000-01-01T00:00:00+00:00'}),
      'access-disable':('feature_registry',{'aktivno':False}),
      'access-enable':('feature_registry',{'aktivno':True})}
    if action not in (*values,'access-state'):raise ValueError('OUTPUT10_ACCESS_ACTION_REFUSED')
    cfg=json.loads((control/'output10-private.json').read_text())
    if cfg.get('auth')!='REAL_GOTRUE':raise ValueError('OUTPUT10_REAL_ACTOR_REQUIRED')
    headers={'apikey':os.environ['SUPABASE_SERVICE_KEY'],
      'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY'],'Prefer':'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000',headers=headers,trust_env=False,timeout=15) as client:
        if action=='access-state':return readback(client,cfg['actors'])
        table,body=values[action]
        selector={'id':'eq.'+cfg['actors'][0]['id']} if table=='profiles' else {'feature_key':'eq.multi_agent'}
        response=client.patch('/rest/v1/'+table,params=selector,json=body)
        if response.status_code!=200 or len(response.json())!=1 or any(response.json()[0].get(k)!=v for k,v in body.items()):
            raise ValueError('OUTPUT10_ACCESS_MUTATION_NOT_CONFIRMED')
    return {'action':action,'confirmed':True}

async def negative_browser(page,login,control,cfg,api_base,out):
    """Normal real-Auth HTTP denials; positive draft remains the V2 click path."""
    import hashlib,json
    from scripts.output10_lab.service_diagnostics import response_identity
    before=(await control('snapshot'))['state']
    entitlement=(await control('access-state'))['entitlement']
    rows=[]
    async def deny(label,session,matter,statuses):
        prior=(await control('snapshot'))['state']
        response=await page.request.post(api_base+'/api/agents/run',
          headers={'Authorization':'Bearer '+session['access_token']},
          data={'agent':'drafting','task':'SYNTHETIC negative authorization control',
            'predmet_id':matter,'namena':'odgovor_klijentu','poruka_klijenta':'SYNTHETIC local only'})
        after=(await control('snapshot'))['state']
        unchanged=prior==after
        payload=await response.json();detail=payload.get('detail','')
        diagnostic=response_identity(response.headers)
        reason=('PLAN_REQUIRED' if isinstance(detail,str) and 'tarifu' in detail else
          'FEATURE_DISABLED' if isinstance(detail,str) and 'onemogućena' in detail else
          'MATTER_ACCESS_DENIED' if isinstance(detail,str) and 'redmet' in detail else 'REDACTED_OTHER')
        if response.status>=500:reason=diagnostic['cause']
        rows.append({'case':label,'http':response.status,'reason':reason,
          'diagnostic':diagnostic,'business_unchanged':unchanged,
          'before_sha256':hashlib.sha256(json.dumps(prior,sort_keys=True).encode()).hexdigest(),
          'after_sha256':hashlib.sha256(json.dumps(after,sort_keys=True).encode()).hexdigest(),
          'detail_sha256':hashlib.sha256(json.dumps(detail,sort_keys=True).encode()).hexdigest()})
        if not unchanged:raise ValueError('OUTPUT10_AGENT_DENIAL_BUSINESS_EFFECT')
        if response.status not in statuses:raise ValueError('OUTPUT10_AGENT_DENIAL_'+label.upper())
        if label=='disabled' and (diagnostic['cause']!='AUTH_FEATURE_DISABLED' or diagnostic['request_id'] is None):
            raise ValueError('OUTPUT10_DISABLED_REASON_NOT_PROVEN')
    restored=False
    try:
        reader=await login(cfg['actors'][2])
        await deny('basic_member',reader,cfg['expected']['matter_a'],(403,))
        foreign=await login(cfg['actors'][1])
        await deny('foreign_actor',foreign,cfg['expected']['matter_a'],(403,404))
        owner=await login(cfg['actors'][0])
        await deny('foreign_matter',owner,cfg['expected']['matter_y'],(403,404))
        for change,label,status in [('access-revoke','revoked',403),('access-expire','expired',403)]:
            await control(change);await deny(label,owner,cfg['expected']['matter_a'],(status,))
            await control('access-restore')
        await control('access-disable')
        await deny('disabled',owner,cfg['expected']['matter_a'],(503,))
    finally:
        try:
            await control('access-enable');await control('access-restore')
            current=(await control('access-state'))['entitlement']
            restored=current==entitlement
            if not restored:raise ValueError('OUTPUT10_ENTITLEMENT_NOT_RESTORED')
        finally:
            (out/'agent-denial.json').write_text(json.dumps({'cases':rows,'restored':restored,
                'entitlement_before':entitlement,'entitlement_after':current if restored else None},indent=2))
    after=(await control('snapshot'))['state']
    for key in ('invoices','linked_entries','approvals','a_drafts','intake_jobs','intake_documents'):
        if before[key]!=after[key]:raise ValueError('OUTPUT10_AGENT_DENIAL_BUSINESS_EFFECT')
    return await login(cfg['actors'][0])

def readback(client, actors):
    r=client.get('/rest/v1/feature_registry',params={'feature_key':'eq.multi_agent','select':'*'})
    if r.status_code!=200 or len(r.json())!=1:
        raise ValueError('OUTPUT10_POLICY_READBACK_FAILED')
    result={'policy':policy_evidence(r.json()[0]),'actors':[]}
    deps=client.get('/rest/v1/feature_dependencies',params={'feature_key':'eq.multi_agent','select':'feature_key,depends_on'})
    if deps.status_code!=200:raise ValueError('OUTPUT10_POLICY_DEPENDENCIES_UNAVAILABLE')
    result['dependencies']=deps.json()
    for who,actor in zip(('owner','foreign','reader'),actors):
        cols='subscription_type,addons,subscription_expires_at,rollout_flags'
        r=client.get('/rest/v1/profiles',params={'id':'eq.'+actor['id'],'select':cols})
        if r.status_code!=200 or len(r.json())!=1:
            raise ValueError('OUTPUT10_PROFILE_READBACK_FAILED')
        row=r.json()[0];wanted='professional' if who=='owner' else 'basic'
        if row.get('subscription_type')!=wanted or row.get('addons') not in (None,[]):
            raise ValueError('OUTPUT10_UNEXPECTED_ENTITLEMENT')
        expiry=row.get('subscription_expires_at')
        if expiry and datetime.fromisoformat(expiry.replace('Z','+00:00'))<=datetime.now(timezone.utc):
            raise ValueError('OUTPUT10_EXPIRED_ENTITLEMENT')
        result['actors'].append({'actor':who,**row})
    result['boundary']='REAL_POSTGREST_METADATA_READBACK_NOT_A_STORED_DRAFT_PASS'
    return result


if __name__=='__main__':
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser();p.add_argument('action');args=p.parse_args()
    print(json.dumps(mutate(args.action,Path('/lab/control'))))
