-- S04 proposal: one-office synthetic Gmail admission, existing intake queue.
-- Disposable LAB only. No startup migration, production application or backfill.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF EXISTS(SELECT FROM pg_roles WHERE rolname='beni_office_store' AND (rolcanlogin OR rolsuper OR rolbypassrls))
 OR has_schema_privilege('beni_office_store','public','CREATE')
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_STORE_ROLE_UNCONFIRMED'; END IF;
 IF current_user NOT IN ('postgres','supabase_admin') OR to_regclass('public.beni_mailbox_connections') IS NULL
 OR to_regclass('public.beni_office_mailbox_grants') IS NOT NULL
 OR to_regprocedure('public.beni_office_mailbox(text,jsonb)') IS NOT NULL
 OR to_regprocedure('public.beni_office_mailbox_connection_scope(uuid)') IS NOT NULL
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid=to_regprocedure('public.beni_office_allowed(uuid,text,text)')) IS DISTINCT FROM 'e82c7751334e96e452911491b0ec54af'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid=to_regprocedure('public.beni_office_operation(jsonb)')) IS DISTINCT FROM '1982a51c8f6e34a51015e35eb7876169'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid=to_regprocedure('public.beni_office_actor(uuid,uuid)')) IS DISTINCT FROM '12afb49dc49ff2eaed9cd131b32ef15c'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid=to_regprocedure('public.beni_office_queue(text,jsonb)')) IS DISTINCT FROM 'a0d158b6ae83f694526ab725e4b072d0'
 OR to_regprocedure('public.beni_office_user_result(jsonb)') IS NULL
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_PREFLIGHT'; END IF;
 IF EXISTS(SELECT FROM pg_proc p WHERE p.oid IN (to_regprocedure('public.beni_office_allowed(uuid,text,text)'),
  to_regprocedure('public.beni_office_operation(jsonb)'),to_regprocedure('public.beni_office_queue(text,jsonb)')) AND (p.proowner<>'beni_office_store'::regrole
  OR NOT p.prosecdef OR p.proconfig IS DISTINCT FROM ARRAY['search_path=""']::text[]))
 OR EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE p.oid IN (to_regprocedure('public.beni_office_allowed(uuid,text,text)'),to_regprocedure('public.beni_office_operation(jsonb)'),to_regprocedure('public.beni_office_queue(text,jsonb)'))
  AND (a.grantee NOT IN ('beni_office_store'::regrole,'beni_office_control'::regrole,'beni_office_worker'::regrole)
   OR a.privilege_type<>'EXECUTE' OR a.is_grantable))
 OR (SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE p.oid=to_regprocedure('public.beni_office_allowed(uuid,text,text)'))<>3
 OR (SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE p.oid=to_regprocedure('public.beni_office_operation(jsonb)'))<>2
 OR (SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE p.oid=to_regprocedure('public.beni_office_queue(text,jsonb)'))<>3
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_PREDECESSOR_ACL'; END IF;
END $$;
-- An existing authorized DDL owner is required. No role escalation, SET ROLE,
-- temporary login or grant workaround. Application identities never use it.
DO $$ BEGIN
 IF NOT has_column_privilege(current_user,'public.beni_processing_sources','id','REFERENCES')
 OR NOT has_column_privilege(current_user,'public.beni_office_instances','id','REFERENCES')
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_DDL_OWNER_REQUIRED'; END IF;
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE FUNCTION public.beni_office_mailbox_connection_scope(actor uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_office_instances i JOIN public.beni_office_credentials c ON c.instance_id=i.id
 WHERE c.role_name=public.beni_office_caller()
 AND (EXISTS(SELECT FROM public.kancelarije k WHERE k.id=i.kancelarija_id AND k.admin_uid=actor::text)
 OR EXISTS(SELECT FROM public.kancelarija_clanovi m WHERE m.kancelarija_id=i.kancelarija_id
 AND m.user_id=actor::text AND lower(m.status) IN ('active','aktivan'))))
$$;
ALTER FUNCTION public.beni_office_mailbox_connection_scope(uuid) OWNER TO postgres;
REVOKE ALL ON FUNCTION public.beni_office_mailbox_connection_scope(uuid) FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_mailbox_connection_scope(uuid) TO beni_office_store;
GRANT SELECT,UPDATE(lease_owner,lease_until,version) ON public.beni_mailbox_connections TO beni_office_store;
CREATE POLICY beni_office_mailbox_scoped_connections ON public.beni_mailbox_connections FOR SELECT TO beni_office_store
 USING(public.beni_office_mailbox_connection_scope(user_id));
CREATE POLICY beni_office_mailbox_scoped_connection_lease ON public.beni_mailbox_connections FOR UPDATE TO beni_office_store
 USING(public.beni_office_mailbox_connection_scope(user_id)) WITH CHECK(public.beni_office_mailbox_connection_scope(user_id));
CREATE TABLE public.beni_office_mailbox_grants(
 id uuid PRIMARY KEY REFERENCES public.beni_processing_sources(id),
 instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 actor_id uuid NOT NULL, matter_id uuid NOT NULL,
 connection_id uuid NOT NULL REFERENCES public.beni_mailbox_connections(id),
 account_id text NOT NULL, selection_id text NOT NULL CHECK(length(selection_id) BETWEEN 1 AND 512),
 occurrence_id text NOT NULL CHECK(length(occurrence_id) BETWEEN 1 AND 512 AND occurrence_id ~ '^[A-Za-z0-9_=-]+$'),
 raw_sha256 text NOT NULL CHECK(raw_sha256 ~ '^[0-9a-f]{64}$'),
 content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
 mime_type text NOT NULL CHECK(mime_type IN ('text/plain','image/png','application/pdf')),
 policy jsonb NOT NULL, initial_request jsonb NOT NULL,
 expires_at timestamptz NOT NULL, active boolean NOT NULL DEFAULT true,
 revision bigint NOT NULL DEFAULT 1, ingress_attempts integer NOT NULL DEFAULT 0 CHECK(ingress_attempts BETWEEN 0 AND 3),
 cursor jsonb NOT NULL, ingested_at timestamptz, last_successful_check timestamptz,
 last_issue text CHECK(last_issue IN ('waiting_event','reauth_required','source_unavailable','rate_limited','temporary','history_expired','input_invalid','revision_conflict','attempt_limit','revoked')),
 UNIQUE(instance_id,connection_id,occurrence_id)
);
ALTER TABLE public.beni_office_mailbox_grants OWNER TO beni_office_store;
ALTER TABLE public.beni_office_mailbox_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_mailbox_grants FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.beni_office_mailbox_grants FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker,beni_office_store;
CREATE POLICY beni_office_mailbox_grants_scope ON public.beni_office_mailbox_grants FOR ALL TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
GRANT SELECT,INSERT,UPDATE ON public.beni_office_mailbox_grants TO beni_office_store;
-- Internal checked helper; no credentials/content in its result. For existing
-- non-mail Office sources preserve the old contract. Missing email provenance
-- is a denial, never a manual-upload fallback.
CREATE FUNCTION public.beni_office_mailbox_allowed(sid uuid,lock_it boolean DEFAULT false) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE g public.beni_office_mailbox_grants; conn public.beni_mailbox_connections; j public.intake_jobs;
BEGIN
 SELECT * INTO j FROM public.intake_jobs WHERE id=sid;
 IF j.id IS NULL THEN RETURN false; END IF;
 IF NOT EXISTS(SELECT FROM public.beni_office_mailbox_grants WHERE id=sid) THEN RETURN coalesce(j.source<>'email',false); END IF;
 IF lock_it THEN
  SELECT * INTO g FROM public.beni_office_mailbox_grants WHERE id=sid FOR SHARE;
  SELECT * INTO conn FROM public.beni_mailbox_connections WHERE id=g.connection_id FOR SHARE;
  PERFORM 1 FROM public.beni_processing_mandates WHERE id=md5('mailbox-mandate:'||sid::text)::uuid FOR SHARE;
 ELSE
  SELECT * INTO g FROM public.beni_office_mailbox_grants WHERE id=sid;
  SELECT * INTO conn FROM public.beni_mailbox_connections WHERE id=g.connection_id;
 END IF;
 IF g.id IS NULL OR conn.id IS NULL THEN RETURN false; END IF;
 RETURN coalesce(g.instance_id=public.beni_office_instance() AND g.active AND g.expires_at>clock_timestamp()
  AND conn.granted_scopes @> ARRAY['https://www.googleapis.com/auth/gmail.readonly']::text[]
  AND conn.granted_scopes <@ ARRAY['https://www.googleapis.com/auth/gmail.readonly','openid','email','profile']::text[]
  AND conn.state='ACTIVE' AND conn.provider='gmail' AND conn.user_id=g.actor_id AND conn.account_id=g.account_id
  AND conn.selection->>'id'=g.selection_id AND public.beni_office_actor(g.actor_id,g.matter_id)
  AND EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.id=g.id AND s.instance_id=g.instance_id
   AND s.actor_id=g.actor_id AND s.matter_id=g.matter_id AND s.classification='SYNTHETIC'
   AND s.purpose='document_preparation' AND s.content_sha256=g.content_sha256
   AND s.storage_path='beni-office/'||g.instance_id::text||'/'||g.id::text)
  AND EXISTS(SELECT FROM public.beni_processing_mandates m WHERE m.id=md5('mailbox-mandate:'||sid::text)::uuid
   AND m.source_id=g.id AND m.instance_id=g.instance_id AND m.actor_id=g.actor_id AND m.matter_id=g.matter_id
   AND m.active AND m.revision=1 AND m.expires_at>clock_timestamp()
   AND m.classification='SYNTHETIC' AND m.purpose='document_preparation'
   AND m.operations @> ARRAY['source_metadata','source_bytes']::text[]),false);
END $$;
ALTER FUNCTION public.beni_office_mailbox_allowed(uuid,boolean) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_mailbox_allowed(uuid,boolean) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_mailbox_allowed(uuid,boolean) TO beni_office_store,beni_office_control,beni_office_worker;

CREATE OR REPLACE FUNCTION public.beni_office_allowed(source uuid,op text,target text DEFAULT NULL) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s JOIN public.beni_processing_mandates m
  ON m.source_id=s.id AND m.actor_id=s.actor_id AND m.matter_id=s.matter_id AND m.instance_id=s.instance_id
  WHERE s.id=source AND s.instance_id=public.beni_office_instance()
   AND s.provider_state NOT IN ('IN_FLIGHT','UNKNOWN') AND s.classification='SYNTHETIC' AND s.purpose='document_preparation'
   AND m.classification=s.classification AND m.purpose=s.purpose AND m.active AND m.expires_at>clock_timestamp()
   AND (s.admitted_mandate_id IS NULL OR (s.admitted_mandate_id=m.id AND s.admitted_revision=m.revision))
   AND op=ANY(m.operations) AND (target IS NULL OR m.destinations->>op=target)
   AND public.beni_office_actor(s.actor_id,s.matter_id)
   AND (op='result_read' OR public.beni_office_mailbox_allowed(s.id)))
$$;
CREATE OR REPLACE FUNCTION public.beni_office_operation(a jsonb) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE source public.beni_processing_sources; mandate public.beni_processing_mandates; result jsonb;
BEGIN
 IF a-ARRAY['source_id','mandate_id','revision','operation','destination','lease_revision']<>'{}'::jsonb OR NOT EXISTS(
   SELECT FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='worker')
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO mandate FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid
  AND instance_id=public.beni_office_instance() AND source_id=(a->>'source_id')::uuid
  AND revision=(a->>'revision')::bigint AND active AND expires_at>clock_timestamp()
  AND (a->>'operation')=ANY(operations) AND destinations->>(a->>'operation')=a->>'destination';
 IF mandate.id IS NULL THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=mandate.source_id
  AND instance_id=mandate.instance_id AND actor_id=mandate.actor_id AND matter_id=mandate.matter_id
  AND classification='SYNTHETIC' AND classification=mandate.classification
  AND purpose='document_preparation' AND purpose=mandate.purpose;
 IF source.provider_state='UNKNOWN' OR (source.provider_state='IN_FLIGHT' AND a->>'operation'<>'model') THEN
  RAISE EXCEPTION 'OFFICE_PROVIDER_OUTCOME_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF source.admitted_mandate_id IS NOT NULL AND (
   source.admitted_mandate_id IS DISTINCT FROM mandate.id OR source.admitted_revision IS DISTINCT FROM mandate.revision
   OR source.lease_revision IS DISTINCT FROM (a->>'lease_revision')::bigint
   OR source.lease_role IS DISTINCT FROM public.beni_office_caller()
   OR source.lease_until IS NULL OR source.lease_until<=clock_timestamp())
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_LEASE_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF (a->>'operation')<>'result_read' AND NOT public.beni_office_mailbox_allowed(source.id,(a->>'operation')='result_write')
  THEN RAISE EXCEPTION 'OFFICE_MAILBOX_PERMISSION_CHANGED' USING ERRCODE='42501'; END IF;
 IF source.id IS NULL OR NOT public.beni_office_actor(source.actor_id,source.matter_id)
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 result=jsonb_build_object('id',source.id,'instance_id',source.instance_id,'actor_id',source.actor_id,
  'matter_id',source.matter_id,'storage_path',source.storage_path,'content_sha256',source.content_sha256,
  'mandate_id',mandate.id,'revision',mandate.revision);
 -- File names are content. Select/return them only after the exact decision
 -- above, in the same DB statement snapshot, never in a preliminary lookup.
 IF a->>'operation'='source_metadata' THEN
  SELECT result||jsonb_build_object('original_filename',original_filename,'mime_type',mime_type)
   INTO result FROM public.intake_jobs WHERE id=source.id;
 END IF;
 IF result IS NULL THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 RETURN result;
END $$;

CREATE FUNCTION public.beni_office_mailbox(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; kind text; sid uuid; g public.beni_office_mailbox_grants;
 conn public.beni_mailbox_connections; p jsonb; mid uuid; result jsonb; path text;
BEGIN
 SELECT instance_id,c.kind INTO inst,kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF inst IS NULL OR kind<>'control' OR jsonb_typeof(a) IS DISTINCT FROM 'object' OR octet_length(a::text)>32768
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_DENIED' USING ERRCODE='42501'; END IF;
 IF action IN ('connections','sources') THEN
  IF a-ARRAY['actor_id','matter_id']<>'{}'::jsonb OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
  THEN RAISE EXCEPTION 'OFFICE_MAILBOX_DENIED' USING ERRCODE='42501'; END IF;
  IF action='sources' THEN
   RETURN (SELECT coalesce(jsonb_agg(jsonb_build_object('source_id',id,'last_issue',CASE WHEN NOT active THEN 'revoked'
    WHEN expires_at<=clock_timestamp() OR NOT public.beni_office_mailbox_allowed(id) THEN 'source_unavailable' ELSE last_issue END)
    ORDER BY id),'[]'::jsonb) FROM public.beni_office_mailbox_grants WHERE instance_id=inst
    AND actor_id=(a->>'actor_id')::uuid AND matter_id=(a->>'matter_id')::uuid);
  END IF;
  SELECT coalesce(jsonb_agg(jsonb_build_object('id',id,'provider',provider,'state',state,'version',version,
   'selection_id',selection->>'id','content_processing_allowed',false) ORDER BY id),'[]'::jsonb) INTO result
   FROM public.beni_mailbox_connections WHERE user_id=(a->>'actor_id')::uuid AND provider='gmail';
  RETURN result;
 ELSIF action='grant' THEN
  IF NOT a ?& ARRAY['actor_id','matter_id','connection_id','selection_id','occurrence_id','raw_sha256','content_sha256','mime_type','policy','classification']
   OR a-ARRAY['actor_id','matter_id','connection_id','selection_id','occurrence_id','raw_sha256','content_sha256','mime_type','policy','classification']<>'{}'::jsonb
   OR a->>'classification' IS DISTINCT FROM 'SYNTHETIC'
   OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
   OR coalesce(a->>'raw_sha256','')!~'^[0-9a-f]{64}$' OR coalesce(a->>'content_sha256','')!~'^[0-9a-f]{64}$'
   OR length(coalesce(a->>'occurrence_id','')) NOT BETWEEN 1 AND 512 OR coalesce(a->>'occurrence_id','')!~'^[A-Za-z0-9_=-]+$'
   OR a->>'mime_type' NOT IN ('text/plain','image/png','application/pdf')
  THEN RAISE EXCEPTION 'OFFICE_MAILBOX_GRANT_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO conn FROM public.beni_mailbox_connections WHERE id=(a->>'connection_id')::uuid AND user_id=(a->>'actor_id')::uuid
   AND provider='gmail' AND state='ACTIVE' AND selection->>'id'=a->>'selection_id';
  IF conn.id IS NULL THEN RAISE EXCEPTION 'OFFICE_MAILBOX_CONNECTION_UNAVAILABLE' USING ERRCODE='42501'; END IF;
  p=a->'policy';
  IF jsonb_typeof(p) IS DISTINCT FROM 'object' OR NOT p ?& ARRAY['operations','destinations','expires_at']
   OR p-ARRAY['operations','destinations','expires_at']<>'{}'::jsonb
   OR (p->>'expires_at')::timestamptz<=clock_timestamp()
  THEN RAISE EXCEPTION 'OFFICE_MAILBOX_POLICY_DENIED' USING ERRCODE='42501'; END IF;
  sid=md5(inst::text||':'||conn.id::text||':'||(a->>'occurrence_id'))::uuid;
  SELECT * INTO g FROM public.beni_office_mailbox_grants WHERE id=sid FOR UPDATE;
  PERFORM 1 FROM public.beni_mailbox_connections WHERE id=conn.id AND state='ACTIVE' AND version=conn.version FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'OFFICE_MAILBOX_CONNECTION_CHANGED' USING ERRCODE='PT409'; END IF;
  IF g.id IS NOT NULL THEN
   IF g.initial_request IS DISTINCT FROM a OR NOT g.active OR g.expires_at<=clock_timestamp()
   THEN RAISE EXCEPTION 'OFFICE_MAILBOX_GRANT_CONFLICT' USING ERRCODE='PT409'; END IF;
   RETURN jsonb_build_object('id',sid,'source_id',sid,'revision',g.revision,'active',g.active);
  END IF;
  path='beni-office/'||inst::text||'/'||sid::text;
  PERFORM public.beni_office_receive(jsonb_build_object('source_id',sid,'event_id',sid,'actor_id',a->>'actor_id',
   'matter_id',a->>'matter_id','content_sha256',a->>'content_sha256','storage_path',path,'classification','SYNTHETIC','mime_type',a->>'mime_type'));
  INSERT INTO public.beni_office_mailbox_grants(id,instance_id,actor_id,matter_id,connection_id,account_id,selection_id,occurrence_id,
   raw_sha256,content_sha256,mime_type,policy,initial_request,expires_at,cursor,last_issue)
   VALUES(sid,inst,(a->>'actor_id')::uuid,(a->>'matter_id')::uuid,conn.id,conn.account_id,a->>'selection_id',a->>'occurrence_id',
   a->>'raw_sha256',a->>'content_sha256',a->>'mime_type',p,a,(p->>'expires_at')::timestamptz,conn.cursor,'waiting_event');
  UPDATE public.intake_jobs SET source='email' WHERE id=sid AND beni_office_instance_id=inst;
  mid=md5('mailbox-mandate:'||sid::text)::uuid;
  PERFORM public.beni_office_mandate('issue',jsonb_build_object('id',mid,'actor_id',a->>'actor_id','matter_id',a->>'matter_id',
   'source_id',sid,'purpose','document_preparation','classification','SYNTHETIC')||p);
  RETURN jsonb_build_object('id',sid,'source_id',sid,'revision',1,'active',true);
 END IF;
 IF a ? 'cursor' AND (jsonb_typeof(a->'cursor') IS DISTINCT FROM 'object' OR NOT (a->'cursor') ?& ARRAY['history_id','page_token']
  OR (a->'cursor')-ARRAY['history_id','page_token']<>'{}'::jsonb
  OR coalesce(a->'cursor'->>'history_id','')!~'^[0-9]+$' OR length(a->'cursor'->>'history_id')>128
  OR length(coalesce(a->'cursor'->>'page_token',''))>2048)
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_CURSOR_INVALID' USING ERRCODE='22023'; END IF;
 IF a-ARRAY['id','revision','actor_id','matter_id','lease_owner','connection_version','issue','cursor']<>'{}'::jsonb
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_INVALID_REQUEST' USING ERRCODE='22023'; END IF;
 SELECT * INTO g FROM public.beni_office_mailbox_grants WHERE id=(a->>'id')::uuid AND instance_id=inst FOR UPDATE;
 IF g.id IS NULL THEN RAISE EXCEPTION 'OFFICE_MAILBOX_UNAVAILABLE' USING ERRCODE='42501'; END IF;
 IF action='readback' THEN
  RETURN jsonb_build_object('source_id',g.id,'ingested',g.ingested_at IS NOT NULL);
 END IF;
 IF action IN ('status','revoke') THEN
  IF g.actor_id IS DISTINCT FROM (a->>'actor_id')::uuid OR g.matter_id IS DISTINCT FROM (a->>'matter_id')::uuid
   OR NOT public.beni_office_actor(g.actor_id,g.matter_id) THEN RAISE EXCEPTION 'OFFICE_MAILBOX_DENIED' USING ERRCODE='42501'; END IF;
  IF action='revoke' THEN
   IF g.revision IS DISTINCT FROM (a->>'revision')::bigint THEN RAISE EXCEPTION 'OFFICE_MAILBOX_REVISION_CONFLICT' USING ERRCODE='PT409'; END IF;
   UPDATE public.beni_office_mailbox_grants SET active=false,revision=revision+1,last_issue='revoked' WHERE id=g.id RETURNING * INTO g;
  END IF;
  SELECT jsonb_build_object('id',g.id,'source_id',g.id,'revision',g.revision,'active',g.active,'last_issue',
    CASE WHEN NOT g.active THEN 'revoked' WHEN g.expires_at<=clock_timestamp() THEN 'source_unavailable'
     WHEN NOT public.beni_office_mailbox_allowed(g.id) THEN 'source_unavailable' ELSE g.last_issue END,
    'last_successful_check',g.last_successful_check,'ingested',g.ingested_at IS NOT NULL,'attempts',g.ingress_attempts,
    'state',j.status,'result_available',j.status IN ('completed','awaiting_review') AND EXISTS(
      SELECT FROM public.beni_processing_sources s JOIN public.intake_documents d ON d.id=s.result_document_id AND d.intake_job_id=s.id
       JOIN public.intake_processing_outcomes o ON o.id=s.result_outcome_id AND o.intake_job_id=s.id WHERE s.id=g.id)) INTO result
   FROM public.intake_jobs j WHERE j.id=g.id;
  RETURN result;
 END IF;
 IF action IN ('lease','note') AND g.ingested_at IS NOT NULL THEN RETURN jsonb_build_object('ingested',true,'source_id',g.id); END IF;
 SELECT * INTO conn FROM public.beni_mailbox_connections WHERE id=g.connection_id FOR UPDATE;
 IF action='note' THEN
  IF g.revision IS DISTINCT FROM (a->>'revision')::bigint OR NOT g.active
   THEN RAISE EXCEPTION 'OFFICE_MAILBOX_REVISION_CHANGED' USING ERRCODE='PT409'; END IF;
  IF conn.lease_owner IS DISTINCT FROM (a->>'lease_owner')::uuid OR conn.version IS DISTINCT FROM (a->>'connection_version')::bigint
   THEN RAISE EXCEPTION 'OFFICE_MAILBOX_LEASE_LOST' USING ERRCODE='PT409'; END IF;
  IF coalesce(a->>'issue','') NOT IN ('waiting_event','reauth_required','source_unavailable','rate_limited','temporary','history_expired','input_invalid','revision_conflict','attempt_limit')
   THEN RAISE EXCEPTION 'OFFICE_MAILBOX_ISSUE_INVALID'; END IF;
  UPDATE public.beni_office_mailbox_grants SET last_issue=a->>'issue',
   ingress_attempts=CASE WHEN a->>'issue'='waiting_event' THEN greatest(ingress_attempts-1,0) ELSE ingress_attempts END,
   last_successful_check=CASE WHEN a->>'issue'='waiting_event' THEN clock_timestamp() ELSE last_successful_check END,
   cursor=CASE WHEN a->>'issue'='waiting_event' AND jsonb_typeof(a->'cursor')='object' THEN a->'cursor' ELSE cursor END WHERE id=g.id;
  UPDATE public.beni_mailbox_connections SET lease_owner=NULL,lease_until=NULL,version=version+1 WHERE id=conn.id;
  RETURN jsonb_build_object('stopped',true);
 END IF;
 IF g.revision IS DISTINCT FROM (a->>'revision')::bigint OR NOT public.beni_office_mailbox_allowed(g.id,true)
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_PERMISSION_CHANGED' USING ERRCODE='42501'; END IF;
 IF action='lease' THEN
  IF conn.token_expires_at IS NULL OR conn.token_expires_at<=clock_timestamp() THEN
   UPDATE public.beni_office_mailbox_grants SET last_issue='reauth_required' WHERE id=g.id;
   RETURN jsonb_build_object('stopped',true,'issue','reauth_required'); END IF;
  IF g.ingress_attempts>=3 OR g.last_issue IN ('input_invalid','revision_conflict','history_expired','reauth_required','source_unavailable') THEN
   UPDATE public.beni_office_mailbox_grants SET last_issue=CASE WHEN ingress_attempts>=3 THEN 'attempt_limit' ELSE last_issue END WHERE id=g.id;
   RETURN jsonb_build_object('stopped',true,'issue',CASE WHEN g.ingress_attempts>=3 THEN 'attempt_limit' ELSE g.last_issue END); END IF;
  IF conn.lease_until>clock_timestamp() THEN RETURN jsonb_build_object('busy',true); END IF;
  UPDATE public.beni_mailbox_connections SET lease_owner=(a->>'lease_owner')::uuid,lease_until=clock_timestamp()+interval '60 seconds',version=version+1
   WHERE id=conn.id RETURNING * INTO conn;
  UPDATE public.beni_office_mailbox_grants SET ingress_attempts=ingress_attempts+1 WHERE id=g.id RETURNING * INTO g;
 ELSIF conn.lease_owner IS DISTINCT FROM (a->>'lease_owner')::uuid OR conn.version IS DISTINCT FROM (a->>'connection_version')::bigint
   OR conn.lease_until IS NULL OR conn.lease_until<=clock_timestamp()
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_LEASE_LOST' USING ERRCODE='PT409'; END IF;
 IF action IN ('lease','check') THEN
  IF conn.token_expires_at IS NULL OR conn.token_expires_at<=clock_timestamp() OR NOT conn.granted_scopes @> ARRAY['https://www.googleapis.com/auth/gmail.readonly']::text[]
  THEN RAISE EXCEPTION 'OFFICE_MAILBOX_TOKEN_UNAVAILABLE' USING ERRCODE='42501'; END IF;
  RETURN jsonb_build_object('id',g.id,'actor_id',g.actor_id,'connection_id',g.connection_id,'selection_id',g.selection_id,
   'occurrence_id',g.occurrence_id,'raw_sha256',g.raw_sha256,'content_sha256',g.content_sha256,'mime_type',g.mime_type,
   'cursor',g.cursor,'revision',g.revision,'storage_path','beni-office/'||inst::text||'/'||g.id::text,
   'connection_version',conn.version,'granted_scopes',conn.granted_scopes,'credential_envelope',conn.credential_envelope);
 ELSIF action='received' THEN
  IF NOT a ? 'cursor' OR jsonb_typeof(a->'cursor')<>'object' THEN RAISE EXCEPTION 'OFFICE_MAILBOX_CURSOR_INVALID'; END IF;
  IF g.ingested_at IS NULL THEN
   PERFORM public.beni_office_queue('admit',jsonb_build_object('source_id',g.id,'mandate_id',md5('mailbox-mandate:'||g.id::text)::uuid,
    'revision',1,'actor_id',g.actor_id));
   UPDATE public.beni_office_mailbox_grants SET ingested_at=clock_timestamp(),last_successful_check=clock_timestamp(),last_issue=NULL,cursor=a->'cursor' WHERE id=g.id;
  END IF;
  UPDATE public.beni_mailbox_connections SET lease_owner=NULL,lease_until=NULL,version=version+1 WHERE id=conn.id;
  RETURN jsonb_build_object('source_id',g.id,'ingested',true);
 END IF;
 RAISE EXCEPTION 'OFFICE_MAILBOX_ACTION_DENIED' USING ERRCODE='42501';
END $$;
ALTER FUNCTION public.beni_office_mailbox(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_mailbox(text,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker,beni_office_store;
GRANT EXECUTE ON FUNCTION public.beni_office_mailbox(text,jsonb) TO beni_office_control;
-- Add a restrictive gate, preserving existing instance/storage policies. A
-- processing revoke does not hide previously saved user-readable results.
CREATE FUNCTION public.beni_office_mailbox_path_allowed(path text) RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path='' AS $$
 SELECT coalesce((SELECT public.beni_office_mailbox_allowed(j.id) FROM public.intake_jobs j
  JOIN public.beni_processing_sources s ON s.id=j.id WHERE path=s.storage_path),true)
$$;
ALTER FUNCTION public.beni_office_mailbox_path_allowed(text) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_mailbox_path_allowed(text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_mailbox_path_allowed(text) TO beni_office_control,beni_office_worker;
CREATE POLICY beni_office_mailbox_storage_read ON storage.objects AS RESTRICTIVE FOR SELECT TO beni_office_control,beni_office_worker
 USING(public.beni_office_mailbox_path_allowed(name));
CREATE POLICY beni_office_mailbox_storage_insert ON storage.objects AS RESTRICTIVE FOR INSERT TO beni_office_control
 WITH CHECK(public.beni_office_mailbox_path_allowed(name));
DO $$ BEGIN
 IF has_function_privilege('authenticated','public.beni_office_mailbox(text,jsonb)','EXECUTE')
 OR has_function_privilege('service_role','public.beni_office_mailbox(text,jsonb)','EXECUTE')
 OR has_table_privilege('beni_office_control','public.beni_mailbox_connections','SELECT')
 OR has_table_privilege('beni_office_worker','public.beni_office_mailbox_grants','SELECT')
 THEN RAISE EXCEPTION 'OFFICE_MAILBOX_POSTCONDITION'; END IF;
END $$;
-- Existing queue owner/lease/reap/UNKNOWN semantics retained; only claim's
-- explicit S04 opt-in and content-free source-kind result are additive.
DO $$ BEGIN IF (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_queue(text,jsonb)'::regprocedure)<>'a0d158b6ae83f694526ab725e4b072d0' THEN RAISE EXCEPTION 'OFFICE_MAILBOX_QUEUE_PREDECESSOR'; END IF; END $$;
CREATE OR REPLACE FUNCTION public.beni_office_queue(action text,a jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; kind text; source public.beni_processing_sources; m public.beni_processing_mandates;
 job public.intake_jobs; amount int=0; duration int; next_attempt int;
BEGIN
 SELECT instance_id,c.kind INTO inst,kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_QUEUE_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF action='admit' AND kind='control' THEN
  IF a-ARRAY['source_id','mandate_id','revision','actor_id']<>'{}'::jsonb THEN RAISE EXCEPTION 'OFFICE_QUEUE_INVALID'; END IF;
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=inst FOR UPDATE;
  SELECT * INTO m FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid AND instance_id=inst AND source_id=source.id
   AND actor_id=(a->>'actor_id')::uuid AND actor_id=source.actor_id AND matter_id=source.matter_id AND revision=(a->>'revision')::bigint
   AND active AND expires_at>clock_timestamp();
  IF source.id IS NULL OR m.id IS NULL OR NOT public.beni_office_allowed(source.id,'source_metadata')
   THEN RAISE EXCEPTION 'OFFICE_QUEUE_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO job FROM public.intake_jobs WHERE id=source.id FOR UPDATE;
  IF source.admitted_mandate_id=m.id AND source.admitted_revision=m.revision THEN
   RETURN jsonb_build_object('accepted',true,'job_id',source.id,'revision',m.revision,'state',job.status);
  END IF;
  IF job.status<>'received' OR source.lease_role IS NOT NULL THEN RAISE EXCEPTION 'OFFICE_QUEUE_CONFLICT' USING ERRCODE='PT409'; END IF;
  UPDATE public.beni_processing_sources SET admitted_mandate_id=m.id,admitted_revision=m.revision WHERE id=source.id;
  UPDATE public.intake_jobs SET beni_office_instance_id=inst WHERE id=source.id;
  RETURN jsonb_build_object('accepted',true,'job_id',source.id,'revision',m.revision,'state',job.status);
 END IF;
 IF kind<>'worker' THEN RAISE EXCEPTION 'OFFICE_WORKER_REQUIRED' USING ERRCODE='42501'; END IF;
 IF action='claim' THEN
  IF a-ARRAY['lease_seconds','mailbox_enabled']<>'{}'::jsonb THEN RAISE EXCEPTION 'OFFICE_QUEUE_INVALID'; END IF;
  duration=coalesce((a->>'lease_seconds')::int,300);
  IF duration<1 OR duration>300 THEN RAISE EXCEPTION 'OFFICE_LEASE_INVALID'; END IF;
  SELECT j.* INTO job FROM public.intake_jobs j JOIN public.beni_processing_sources s ON s.id=j.id
   WHERE s.instance_id=inst AND s.admitted_mandate_id IS NOT NULL AND j.status='received'
    AND (j.next_retry_at IS NULL OR j.next_retry_at<=clock_timestamp()) AND j.attempts<j.max_attempts
    AND (j.source<>'email' OR a->'mailbox_enabled'='true'::jsonb)
    AND public.beni_office_allowed(j.id,'source_metadata')
   ORDER BY j.created_at FOR UPDATE OF s SKIP LOCKED LIMIT 1;
  IF job.id IS NULL THEN RETURN NULL; END IF;
  UPDATE public.beni_processing_sources SET lease_revision=lease_revision+1,lease_role=public.beni_office_caller(),
   lease_until=clock_timestamp()+make_interval(secs=>duration) WHERE id=job.id RETURNING * INTO source;
  UPDATE public.intake_jobs SET status='preprocessing',claimed_at=clock_timestamp(),beni_office_instance_id=inst WHERE id=job.id;
  RETURN jsonb_build_object('job_id',job.id,'source_id',job.id,'mandate_id',source.admitted_mandate_id,'revision',source.admitted_revision,
   'lease_revision',source.lease_revision,'lease_until',source.lease_until,'actor_id',source.actor_id,'matter_id',source.matter_id,
   'attempts',job.attempts,'max_attempts',job.max_attempts,'mailbox_source',job.source='email');
 END IF;
 IF action='reap' AND a-ARRAY['mailbox_enabled']='{}'::jsonb THEN
  FOR job IN SELECT j.* FROM public.intake_jobs j JOIN public.beni_processing_sources s ON s.id=j.id
   WHERE s.instance_id=inst AND s.lease_until<clock_timestamp() AND (j.source<>'email' OR a->'mailbox_enabled'='true'::jsonb) AND j.status IN ('preprocessing','classifying','extracting','matching','dedup_check')
   FOR UPDATE OF s SKIP LOCKED LOOP
   next_attempt=job.attempts+1;
   UPDATE public.intake_jobs SET status=CASE WHEN next_attempt>=max_attempts THEN 'failed' ELSE 'received' END,
    attempts=next_attempt,claimed_at=NULL,last_error='OFFICE_LEASE_EXPIRED',
    next_retry_at=CASE WHEN next_attempt>=max_attempts THEN NULL ELSE clock_timestamp()+make_interval(secs=>least(3600,30*power(2,job.attempts))::int) END
    WHERE id=job.id;
   UPDATE public.beni_processing_sources SET lease_revision=lease_revision+1,lease_role=NULL,lease_until=NULL WHERE id=job.id;
   amount=amount+1;
  END LOOP;
  RETURN to_jsonb(amount);
 END IF;
 IF action IN ('finish','fail') THEN
  IF a-ARRAY['source_id','lease_revision','state','code','retry']<>'{}'::jsonb THEN RAISE EXCEPTION 'OFFICE_QUEUE_INVALID'; END IF;
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=inst FOR UPDATE;
  IF source.id IS NULL THEN RAISE EXCEPTION 'OFFICE_QUEUE_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO job FROM public.intake_jobs WHERE id=source.id FOR UPDATE;
  IF action='finish' AND source.finished_lease_revision=(a->>'lease_revision')::bigint THEN
   RETURN jsonb_build_object('state',job.status,'job_id',job.id);
  END IF;
  IF source.lease_role IS DISTINCT FROM public.beni_office_caller() OR source.lease_revision IS DISTINCT FROM (a->>'lease_revision')::bigint
   OR source.lease_until IS NULL OR source.lease_until<=clock_timestamp() OR job.status NOT IN ('preprocessing','classifying','extracting','matching','dedup_check')
   THEN RAISE EXCEPTION 'OFFICE_STALE_LEASE' USING ERRCODE='PT409'; END IF;
  IF action='finish' THEN
   IF coalesce(a->>'state','') NOT IN ('completed','awaiting_review') OR NOT public.beni_office_allowed(source.id,'source_metadata')
    THEN RAISE EXCEPTION 'OFFICE_QUEUE_DENIED' USING ERRCODE='42501'; END IF;
   UPDATE public.intake_jobs SET status=a->>'state',completed_at=clock_timestamp(),last_error=NULL WHERE id=job.id;
   UPDATE public.beni_processing_sources SET finished_lease_revision=lease_revision,lease_role=NULL,lease_until=NULL WHERE id=job.id;
  ELSE
   IF coalesce(a->>'code','')!~'^[A-Z_]{1,64}$' THEN RAISE EXCEPTION 'OFFICE_QUEUE_INVALID'; END IF;
   next_attempt=job.attempts+1;
   UPDATE public.intake_jobs SET status=CASE WHEN coalesce((a->>'retry')::boolean,false) AND next_attempt<max_attempts THEN 'received' ELSE 'failed' END,
    attempts=next_attempt,last_error=a->>'code',claimed_at=NULL,
    next_retry_at=CASE WHEN coalesce((a->>'retry')::boolean,false) AND next_attempt<max_attempts THEN clock_timestamp()+make_interval(secs=>least(3600,30*power(2,job.attempts))::int) ELSE NULL END WHERE id=job.id;
   UPDATE public.beni_processing_sources SET lease_role=NULL,lease_until=NULL WHERE id=job.id;
  END IF;
  INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after) VALUES(job.id,'office_'||action,'system',jsonb_build_object('lease_revision',source.lease_revision));
  RETURN (SELECT jsonb_build_object('state',status,'job_id',id) FROM public.intake_jobs WHERE id=job.id);
 END IF;
 RAISE EXCEPTION 'OFFICE_QUEUE_OPERATION_DENIED' USING ERRCODE='42501';
END $$;

-- Repeat the reviewed closed ACL explicitly; preflight rejects unknown ACLs.
REVOKE ALL ON FUNCTION public.beni_office_allowed(uuid,text,text) FROM PUBLIC,anon,authenticated,service_role;
REVOKE ALL ON FUNCTION public.beni_office_operation(jsonb) FROM PUBLIC,anon,authenticated,service_role;
REVOKE ALL ON FUNCTION public.beni_office_queue(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
COMMIT;
