"""Fresh real GoTrue/PostgREST/Storage setup; no precreated invoice or tokens."""
import asyncio,base64,json,os,secrets,re
from pathlib import Path
from uuid import uuid4
import httpx
ROOT=Path(__file__).resolve().parents[2]
PHASE={'phase':'BOOTSTRAP','http_status':None,'code':None}

def stage(name,status=None):
    PHASE.update(phase=name,http_status=status,code=None)

def failed(control,error):
    # Name the failing step/class, never response bodies, credentials or IDs.
    target=control/'output10-fixture-failure.json'
    if not target.exists():
        code=str(error)
        if not re.fullmatch('OUTPUT10_[A-Z0-9_]{1,100}',code):code='FIXTURE_'+type(error).__name__.upper()
        target.write_text(json.dumps({**PHASE,'code':code}))

def ensure_private_bucket(client,name,post):
    if name not in ('intake-dokumenti','klijent-dokumenti','portal-uploads'):
        raise ValueError('OUTPUT10_BUCKET_NAME_REFUSED')
    path='/storage/v1/bucket/'+name
    stage('PRIVATE_BUCKET_LOOKUP');r=client.get(path);PHASE['http_status']=r.status_code
    if r.status_code in (400,404):
        # This pinned Storage API returns400 for a missing bucket. Creation is
        # confined to our admitted fresh LAB and cannot modify an existing one.
        # Do not infer success from400 or the create response: reread metadata.
        post('/storage/v1/bucket',{'id':name,'name':name,'public':False})
        stage('PRIVATE_BUCKET_READBACK');r=client.get(path);PHASE['http_status']=r.status_code
    if r.status_code!=200 or r.json().get('id')!=name or r.json().get('public') is not False:
        raise ValueError('OUTPUT10_PRIVATE_OWNED_BUCKET_REQUIRED')

def check_rls(table,is_owner,rows,expected_id):
    if table not in ('predmeti','klijent_dokumenti','client_portal_uploads'):
        raise ValueError('OUTPUT10_RLS_TABLE_REFUSED')
    # Canonical002 kdok_service_all intentionally denies *every* authenticated
    # direct vault read. The positive owner path is the guarded backend reader
    # and exact original bytes in the browser ZIP, never a new RLS grant.
    wanted=[{'id':expected_id}] if is_owner and table!='klijent_dokumenti' else []
    if rows!=wanted:raise ValueError('OUTPUT10_REAL_RLS_PROBE_FAILED')
    return len(rows)

async def saved_reply_metadata(supa,owner,matter,text,revision,previous=None):
    # Starting data only: no generation, approval, source override or model.
    # Use the exact source reader that the normal staging GET verifies again.
    from routers.multi_agent import _kontekst_predmeta,_javni_izvori
    from routers.drafting import _n06_json_sha,_n06_sha
    task='SYNTHETIC saved reply for output review only; no sending or legal approval.'
    message='SYNTHETIC manual input; this is not a verified email.'
    _,verified,sources=await _kontekst_predmeta(supa,owner,matter,zahtev=task,procesno=False,n06_snimak=True,pomocni_kontekst=False)
    snapshot=(sources or {}).get('_n06_source_snapshot')
    if not verified or not isinstance(snapshot,dict) or snapshot.get('predmet_id')!=matter or snapshot.get('korekcije_pouzdano_proverene') is not True:
        raise ValueError('OUTPUT10_REAL_SAVED_SOURCE_NOT_VERIFIED')
    digest=_n06_sha(text)
    meta={'verzija':1,'rev':revision,'tekst_sha256':digest,'odobrenje':None,
      'poruka_klijenta':{'tekst':message,'poreklo':'RUČNO_UNETA','email_potvrdjen':False,'sha256':_n06_sha(message)},
      'zadatak_advokata':{'tekst':task,'sha256':_n06_sha(task)},
      'izvori':snapshot,'izvori_sha256':_n06_json_sha(snapshot),'evidencija_izvora':_javni_izvori(sources,text)}
    return {'n06_rev':revision,'n06_text_sha256':digest,'n06_client_reply':meta,
      'revision_history':[{'rev':1,'tekst':previous,'sha256':_n06_sha(previous)}] if previous is not None else []}

def main():
    assert os.environ.get('R13_OUTPUT10_ACCEPTANCE')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    control=Path('/lab/control');target=control/'output10-private.json';assert not target.exists()
    from scripts.r13_ci_lab.s13_app import install_network_guard,verify_tokenizer_cache
    install_network_guard();verify_tokenizer_cache()
    expected=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text())
    headers={'apikey':os.environ['SUPABASE_SERVICE_KEY'],'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY'],'Prefer':'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000',headers=headers,trust_env=False,timeout=20) as client:
        def post(path,body):
            stage(path.split('?')[0])
            r=client.post(path,json=body)
            PHASE['http_status']=r.status_code
            if r.status_code not in (200,201):
                try:code=r.json().get('code')
                except (ValueError,AttributeError):code=None
                diagnostic={'phase':path.split('?')[0],'http_status':r.status_code,
                  'code':code if isinstance(code,str) and re.fullmatch('[A-Z0-9_]{1,32}',code) else None}
                (control/'output10-fixture-failure.json').write_text(json.dumps(diagnostic))
                raise ValueError('OUTPUT10_FIXTURE_HTTP_'+str(r.status_code))
            return r.json()
        actors=[]
        for who in ('owner','foreign','reader'):
            email='output10-'+who+'-'+uuid4().hex+'@example.invalid';password=secrets.token_urlsafe(24)+'Aa1!'
            user=post('/auth/v1/admin/users',{'email':email,'password':password,'email_confirm':True})
            from scripts.output10_lab.service_access import profile
            post('/rest/v1/profiles',profile(who,user['id'],email))
            post('/rest/v1/user_roles',{'user_id':user['id'],'rola':'advokat'})
            actors.append({'id':user['id'],'email':email,'password':password})
        owner,foreign,reader=[x['id'] for x in actors]
        # Same bounded synthetic allowance as the established r13 acceptance.
        # No real model/provider is reachable in this LAB.
        allowance=client.patch('/rest/v1/user_credits',params={'user_id':'eq.'+owner},
            json={'credits_remaining':200})
        if allowance.status_code!=200 or len(allowance.json())!=1:
            raise ValueError('OUTPUT10_SYNTHETIC_ALLOWANCE_READBACK_FAILED')
        from scripts.output10_lab.service_access import readback
        (control/'output10-entitlement.json').write_text(json.dumps(readback(client,actors),default=str))
        for key,uid,label in (('matter_a',owner,'A'),('matter_b',owner,'B'),('matter_y',foreign,'Y')):
            post('/rest/v1/predmeti',{'id':expected[key],'user_id':uid,'naziv':'SYNTHETIC OUTPUT '+label,'tip':'parnicno','opis':'SYNTHETIC '+label+' PRESERVE'})
        for n,amount in ((1,'1200.50'),(2,'800.25')):
            post('/rest/v1/billing_entries',{'id':'00000000-0010-4000-8000-00000000930'+str(n),'user_id':owner,
              'predmet_id':expected['matter_b'],'opis':'SYNTHETIC ordinary OFF '+str(n),'iznos_rsd':amount,'datum':'2030-03-10'})
        stage('MEMORANDUM')
        memo={'naziv':'SYNTHETIC OFFICE X','adresa':'Test ulica 10','kontakt':'synthetic-office@example.invalid','podnozje':'SYNTHETIC OFFICE X — samo za pregled',
          'logo_png_b64':base64.b64encode((ROOT/'tests/fixtures/output10/office-x.png').read_bytes()).decode()}
        for key,uid,name in (('office_x',owner,'SYNTHETIC OFFICE X'),('office_y',foreign,'SYNTHETIC OFFICE Y')):
            post('/rest/v1/kancelarije',{'id':expected[key],'admin_uid':uid,'naziv':name,'settings':{'memorandum':{**memo,'naziv':name}}})
        post('/rest/v1/kancelarija_clanovi',{'kancelarija_id':expected['office_x'],'email':actors[2]['email'],'user_id':reader,'uloga':'citanje','status':'aktivan','invited_by':owner})
        post('/rest/v1/kancelarija_clanovi',{'kancelarija_id':expected['office_x'],'email':actors[0]['email'],'user_id':owner,'uloga':'citanje','status':'aktivan','invited_by':owner})
        post('/rest/v1/predmet_delegiranja',{'predmet_id':expected['matter_a'],'od_user_id':owner,'na_user_id':reader,'status':'aktivno'})
        for key,uid in (('a',owner),('b',owner),('y',foreign)):
            mid=expected['matter_'+key];cid=expected['controls']['client_'+key+'_id']
            name=expected['controls']['client_y_name'] if key=='y' else expected['client_'+key]
            post('/rest/v1/klijenti',{'id':cid,'user_id':uid,'ime':name,'adresa':'SYNTHETIC '+key+' address'})
            post('/rest/v1/predmet_klijenti',{'predmet_id':mid,'klijent_id':cid,'uloga':'stranka'})
        post('/rest/v1/sef_podesavanja',{'user_id':owner,'api_key':'SYNTHETIC_UNUSED','seller_pib':'123456789','seller_naziv':'SYNTHETIC OFFICE X','seller_adresa':'Test ulica 10','seller_mesto':'SYNTHETIC CITY'})
        post('/rest/v1/recurring_templates',{'id':'00000000-0010-4000-8000-000000009401','user_id':owner,
          'klijent_id':expected['controls']['client_b_id'],'predmet_id':expected['matter_b'],'naziv':'SYNTHETIC recurring',
          'opis':'SYNTHETIC recurring','ucestalost':'mesecno','iznos_rsd':'0.15','pdv_procenat':'10','sledeci_datum':'2030-01-31'})
        for n in (1,2):
            post('/rest/v1/billing_entries',{'id':expected['billing']['entry_'+str(n)],'user_id':owner,'predmet_id':expected['matter_a'],
              'opis':'SYNTHETIC approved N5 '+str(n),'iznos_rsd':expected['billing']['entry_'+str(n)+'_rsd'],'datum':expected['billing']['date']})
        def bucket(name):
            ensure_private_bucket(client,name,post)
        def upload(name,path,raw):
            stage('ORIGINAL_UPLOAD')
            r=client.post('/storage/v1/object/'+name+'/'+path,content=raw,headers={'Content-Type':'application/octet-stream','x-upsert':'false'})
            PHASE['http_status']=r.status_code
            if r.status_code not in (200,201):raise ValueError('OUTPUT10_STORAGE_FIXTURE_FAILED')
            stage('ORIGINAL_READBACK')
            r=client.get('/storage/v1/object/'+name+'/'+path)
            PHASE['http_status']=r.status_code
            if r.status_code!=200 or r.content!=raw:raise ValueError('OUTPUT10_STORAGE_FIXTURE_READBACK_FAILED')
        bucket('intake-dokumenti');bucket('klijent-dokumenti');bucket('portal-uploads')
        stage('CANONICAL_ENCRYPT_IMPORT')
        from routers.smart_intake import _encrypt
        # A's intake jobs/documents and draft are deliberately absent. The
        # browser must create them through the real upload/worker/finalizer
        # and canonical drafting writer. Vault/portal below are named source
        # preconditions, never claimed as output of that upload.
        linked=json.loads((ROOT/'tests/fixtures/output10/linked_originals_expected.json').read_text())
        stage('CANONICAL_VAULT_IMPORT')
        from security.crypto import encrypt_field
        for kind,table in (('vault','klijent_dokumenti'),('portal','client_portal_uploads')):
            raw=(ROOT/'tests/fixtures/output10'/linked[kind]['file']).read_bytes()
            oid=linked[kind+'_id']
            if kind=='vault':
                object_key='encrypted_blob_'+oid;upload('klijent-dokumenti',object_key,_encrypt(raw))
                row={'id':oid,'klijent_id':expected['controls']['client_a_id'],'predmet_id':expected['matter_a'],
                  'uploaded_by':owner,'storage_key':object_key,'naziv_fajla_encrypted':encrypt_field(linked['name']),
                  'mime_type':'application/pdf','velicina':len(raw)}
            else:
                object_key=owner+'/'+expected['matter_a']+'/synthetic-original.pdf';upload('portal-uploads',object_key,raw)
                row={'id':oid,'predmet_id':expected['matter_a'],'advokat_user_id':owner,'token_hash':'SYNTHETIC_UNUSED_PORTAL',
                  'storage_path':object_key,'fajl_naziv':linked['name'],'fajl_velicina':len(raw),'content_type':'application/pdf'}
            post('/rest/v1/'+table,row)
        stage('CANONICAL_SAVED_REPLY_SOURCE')
        from shared.deps import _get_supa
        from routers.drafting import _n06_izvori_svezi
        supa=_get_supa()
        for key,text,revision in (('b',expected['draft_b_text'],1),):
            qd=asyncio.run(saved_reply_metadata(supa,owner,expected['matter_'+key],text,revision,
                expected['text_revision_1'] if key=='a' else None))
            row={'id':expected['draft_'+key],'user_id':owner,'predmet_id':expected['matter_'+key],
              'kancelarija_id':expected['office_x'],'tip':'odgovor_klijentu','naziv':'SYNTHETIC saved '+key,
              'tekst':text,'quality_detail':qd,'status':'pending'}
            post('/rest/v1/staging_memory',row)
            stage('CANONICAL_SAVED_REPLY_READBACK')
            if not asyncio.run(_n06_izvori_svezi(supa,row,qd['n06_client_reply'])):
                raise ValueError('OUTPUT10_SAVED_SOURCE_NOT_CURRENT')
        rls=[]
        owner_session=None
        for actor in actors[:2]:
            token=post('/auth/v1/token?grant_type=password',{'email':actor['email'],'password':actor['password']})['access_token']
            if actor['id']==owner:owner_session=token
            for table in ('predmeti','klijent_dokumenti','client_portal_uploads'):
                key='id' if table=='predmeti' else 'predmet_id'
                stage('REAL_RLS_'+table.upper())
                r=client.get('/rest/v1/'+table,params={'select':'id',key:'eq.'+expected['matter_a']},
                    headers={'Authorization':'Bearer '+token,'apikey':os.environ['SUPABASE_ANON_KEY']})
                PHASE['http_status']=r.status_code
                if r.status_code!=200:raise ValueError('OUTPUT10_REAL_RLS_PROBE_UNAVAILABLE')
                expected_id=expected['matter_a'] if table=='predmeti' else linked['portal_id']
                count=check_rls(table,actor['id']==owner,r.json(),expected_id)
                rls.append({'table':table,'actor':'owner' if actor['id']==owner else 'foreign','rows':count})
        stage('GMAIL_CLAIM_SCHEMA_BACKEND')
        ready=post('/rest/v1/rpc/matter_gmail_draft_ready',{'p_actor':owner,'p_matter':expected['matter_a']})
        if ready is not True:raise ValueError('OUTPUT10_GMAIL_CLAIM_SCHEMA_NOT_READY')
        stage('GMAIL_CLAIM_OWNER_DIRECT_DENIED')
        denied=client.post('/rest/v1/rpc/matter_gmail_draft_ready',json={'p_actor':owner,'p_matter':expected['matter_a']},
            headers={'Authorization':'Bearer '+owner_session,'apikey':os.environ['SUPABASE_ANON_KEY']})
        if denied.status_code not in (403,404):raise ValueError('OUTPUT10_GMAIL_DIRECT_RPC_NOT_DENIED')
        stage('PRIVATE_SESSION_SAVE')
        cfg={'actors':actors,'expected':expected,'auth':'REAL_GOTRUE','transport':'REAL_POSTGREST','storage':'REAL_STORAGE','precreated_invoices':0,
          'ingress_expected':json.loads((ROOT/'tests/fixtures/output10/scan_service_expected.json').read_text())}
        with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:json.dump(cfg,f)
        (control/'output10-fixture-proof.json').write_text(json.dumps({'synthetic':True,'users':3,'invoices':0,'schema_roles':'real existing','stored_originals':2,'precreated_intake_jobs':0,'precreated_intake_documents':0,'precreated_draft_a':0,'control_draft_b_preseeded':True,'rls':rls,
            'gmail_claim_backend_ready':True,'gmail_claim_direct_owner_denied':True,'live_gmail_calls':0}))

if __name__=='__main__':
    try:main()
    except BaseException as error:
        if os.environ.get('R13_OUTPUT10_ACCEPTANCE')=='1' and Path('/lab/control').is_dir():failed(Path('/lab/control'),error)
        raise
