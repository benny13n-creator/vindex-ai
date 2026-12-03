-- PROPOSAL ONLY. Not an applied migration or a production approval.
-- Exact source for future disposable-lab qualification. No old Calendar/auth/RLS
-- objects, generic db push, startup auto-migration or production SQLite fallback.
-- Requires reviewed postgres operator, existing PostgREST service-role contract.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $mailbox_preflight$
DECLARE v_name text;
BEGIN
  IF current_user <> 'postgres' THEN RAISE EXCEPTION 'MAILBOX_PREFLIGHT_OPERATOR' USING ERRCODE='55000'; END IF;
  FOREACH v_name IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
    IF pg_catalog.to_regrole(v_name) IS NULL THEN RAISE EXCEPTION 'MAILBOX_PREFLIGHT_ROLE' USING ERRCODE='55000'; END IF;
  END LOOP;
  FOREACH v_name IN ARRAY ARRAY['beni_mailbox_connections','beni_mailbox_oauth_states','beni_mailbox_receipts','beni_mailbox_intake_links'] LOOP
    IF pg_catalog.to_regclass('public.'||v_name) IS NOT NULL THEN RAISE EXCEPTION 'MAILBOX_PREFLIGHT_OBJECT_NOT_ABSENT' USING ERRCODE='55000'; END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='public' AND p.proname='beni_mailbox_repository') THEN
    RAISE EXCEPTION 'MAILBOX_PREFLIGHT_FUNCTION_NOT_ABSENT' USING ERRCODE='55000';
  END IF;
  IF NOT pg_catalog.has_schema_privilege('service_role','public','USAGE') THEN RAISE EXCEPTION 'MAILBOX_PREFLIGHT_SCHEMA' USING ERRCODE='55000'; END IF;
END
$mailbox_preflight$;

CREATE TABLE public.beni_mailbox_connections (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL,
  provider text NOT NULL CHECK(provider IN ('gmail','microsoft')),
  account_id text NOT NULL CHECK(length(account_id) BETWEEN 1 AND 512),
  mailbox text NOT NULL CHECK(length(mailbox) BETWEEN 1 AND 512),
  granted_scopes text[] NOT NULL CHECK(cardinality(granted_scopes) BETWEEN 1 AND 16),
  selection jsonb NOT NULL CHECK(jsonb_typeof(selection)='object'),
  credential_envelope text CHECK(credential_envelope ~ '^mbx1:[A-Za-z0-9_-]{1,32}:[A-Za-z0-9_-]+$'
    AND length(split_part(credential_envelope,':',3)) BETWEEN 40 AND 32768),
  token_expires_at timestamptz,
  state text NOT NULL CHECK(state IN ('ACTIVE','PAUSED','REAUTH_REQUIRED','REVOKED','ERROR')),
  version bigint NOT NULL DEFAULT 1 CHECK(version >= 1),
  cursor jsonb NOT NULL CHECK(jsonb_typeof(cursor)='object'),
  lease_owner uuid,
  lease_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(user_id,provider,account_id),
  CHECK((provider='gmail' AND granted_scopes @> ARRAY['https://www.googleapis.com/auth/gmail.readonly']::text[]
    AND granted_scopes <@ ARRAY['https://www.googleapis.com/auth/gmail.readonly','openid','email','profile','offline_access']::text[])
    OR (provider='microsoft' AND granted_scopes @> ARRAY['Mail.Read']::text[]
    AND granted_scopes <@ ARRAY['Mail.Read','openid','email','profile','offline_access']::text[])),
  CHECK((lease_owner IS NULL)=(lease_until IS NULL)),
  CHECK((state='REVOKED' AND credential_envelope IS NULL AND lease_owner IS NULL)
     OR (state<>'REVOKED' AND credential_envelope IS NOT NULL)),
  CHECK(selection ?& ARRAY['kind','id','allow_processing']
    AND selection - ARRAY['kind','id','allow_processing']='{}'::jsonb
    AND selection->'allow_processing'='false'::jsonb
    AND jsonb_typeof(selection->'id')='string' AND length(selection->>'id') BETWEEN 1 AND 512
    AND selection->>'kind'=CASE provider WHEN 'gmail' THEN 'label' ELSE 'folder' END)
);

CREATE TABLE public.beni_mailbox_oauth_states (
  state_hash text PRIMARY KEY CHECK(state_hash ~ '^[0-9a-f]{64}$'),
  user_id uuid NOT NULL,
  session_hash text NOT NULL CHECK(session_hash ~ '^[0-9a-f]{64}$'),
  provider text NOT NULL CHECK(provider IN ('gmail','microsoft')),
  verifier_envelope text NOT NULL CHECK(verifier_envelope ~ '^mbx1:[A-Za-z0-9_-]{1,32}:[A-Za-z0-9_-]+$'
    AND length(split_part(verifier_envelope,':',3)) BETWEEN 40 AND 32768),
  expected_account text NOT NULL CHECK(length(expected_account) BETWEEN 1 AND 512),
  redirect_uri text NOT NULL CHECK(length(redirect_uri) BETWEEN 1 AND 2048),
  selection jsonb NOT NULL CHECK(jsonb_typeof(selection)='object'),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK((selection ?& ARRAY['kind','id','allow_processing']
    AND selection - ARRAY['kind','id','allow_processing']='{}'::jsonb
    AND selection->'allow_processing'='false'::jsonb
    AND jsonb_typeof(selection->'id')='string' AND length(selection->>'id') BETWEEN 1 AND 512
    AND selection->>'kind'=CASE provider WHEN 'gmail' THEN 'label' ELSE 'folder' END)
    OR (provider='gmail' AND selection ?& ARRAY['kind','name','allow_processing']
      AND selection - ARRAY['kind','name','allow_processing']='{}'::jsonb
      AND selection->>'kind'='label' AND selection->'allow_processing'='false'::jsonb
      AND jsonb_typeof(selection->'name')='string' AND length(selection->>'name') BETWEEN 1 AND 256))
);

CREATE TABLE public.beni_mailbox_receipts (
  connection_id uuid NOT NULL REFERENCES public.beni_mailbox_connections(id),
  occurrence_id text NOT NULL CHECK(length(occurrence_id) BETWEEN 1 AND 512),
  fingerprint text NOT NULL CHECK(fingerprint ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(connection_id,occurrence_id)
);

CREATE TABLE public.beni_mailbox_intake_links (
  receipt_id uuid PRIMARY KEY,
  connection_id uuid NOT NULL REFERENCES public.beni_mailbox_connections(id),
  user_id uuid NOT NULL,
  matter_id uuid NOT NULL,
  occurrence_id text NOT NULL CHECK(length(occurrence_id) BETWEEN 1 AND 512),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  admission_sha256 text NOT NULL CHECK(admission_sha256 ~ '^[0-9a-f]{64}$'),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE public.beni_mailbox_intake_links OWNER TO postgres;
ALTER TABLE public.beni_mailbox_intake_links ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.beni_mailbox_intake_links FROM PUBLIC,anon,authenticated,service_role;

ALTER TABLE public.beni_mailbox_connections OWNER TO postgres;
ALTER TABLE public.beni_mailbox_oauth_states OWNER TO postgres;
ALTER TABLE public.beni_mailbox_receipts OWNER TO postgres;
ALTER TABLE public.beni_mailbox_connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_mailbox_oauth_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_mailbox_receipts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.beni_mailbox_connections, public.beni_mailbox_oauth_states, public.beni_mailbox_receipts
  FROM PUBLIC, anon, authenticated, service_role;

CREATE FUNCTION public.beni_mailbox_repository(p_action text,p_data jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path=pg_catalog,public
SET lock_timeout='3s'
AS $mailbox_rpc$
DECLARE
  v_claims jsonb;
  v_connection public.beni_mailbox_connections%ROWTYPE;
  v_oauth public.beni_mailbox_oauth_states%ROWTYPE;
  v_uid uuid;
  v_id uuid;
  v_version bigint;
  v_owner uuid;
  v_now timestamptz := clock_timestamp();
  v_receipt jsonb;
  v_fingerprint text;
  v_count integer := 0;
  v_expected_keys text[];
  v_list jsonb;
  v_link public.beni_mailbox_intake_links%ROWTYPE;
  v_job public.intake_jobs%ROWTYPE;
BEGIN
  BEGIN v_claims := NULLIF(pg_catalog.current_setting('request.jwt.claims',true),'')::jsonb;
  EXCEPTION WHEN OTHERS THEN RAISE EXCEPTION 'MAILBOX_SERVER_ROLE_REQUIRED' USING ERRCODE='42501'; END;
  IF pg_catalog.current_setting('role',true) IS DISTINCT FROM 'service_role'
     OR v_claims->>'role' IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'MAILBOX_SERVER_ROLE_REQUIRED' USING ERRCODE='42501';
  END IF;
  IF jsonb_typeof(p_data) IS DISTINCT FROM 'object' OR octet_length(p_data::text)>131072 THEN
    RAISE EXCEPTION 'MAILBOX_INVALID_REQUEST' USING ERRCODE='22023';
  END IF;
  v_expected_keys := CASE p_action
    WHEN 'begin_oauth' THEN ARRAY['state_hash','user_id','session_hash','provider','verifier_envelope','expected_account','redirect_uri','selection','expires_at']
    WHEN 'consume_oauth' THEN ARRAY['state_hash','user_id','session_hash','provider']
    WHEN 'get_connection' THEN ARRAY['user_id','connection_id']
    WHEN 'list_connections' THEN ARRAY['user_id']
    WHEN 'get_by_account' THEN ARRAY['user_id','provider','account_id']
    WHEN 'link_connection' THEN ARRAY['id','user_id','provider','account_id','mailbox','granted_scopes','selection','credential_envelope','token_expires_at','cursor','expected_version']
    WHEN 'claim' THEN ARRAY['user_id','connection_id','expected_version','lease_owner']
    WHEN 'replace_credentials' THEN ARRAY['user_id','connection_id','expected_version','lease_owner','credential_envelope','token_expires_at']
    WHEN 'commit_page' THEN ARRAY['user_id','connection_id','expected_version','lease_owner','expected_cursor','next_cursor','receipts']
    WHEN 'release' THEN ARRAY['user_id','connection_id','expected_version','lease_owner']
    WHEN 'revoke' THEN ARRAY['user_id','connection_id','expected_version']
    WHEN 'register_intake_links' THEN ARRAY['user_id','connection_id','expected_version','lease_owner','links']
    WHEN 'authorize_receipt' THEN ARRAY['user_id','receipt_id','content_sha256']
    WHEN 'authorize_intake' THEN ARRAY['user_id','job_id']
    ELSE NULL END;
  IF v_expected_keys IS NULL OR NOT p_data ?& v_expected_keys OR p_data-v_expected_keys<>'{}'::jsonb THEN
    RAISE EXCEPTION 'MAILBOX_INVALID_REQUEST' USING ERRCODE='22023';
  END IF;
  v_uid := (p_data->>'user_id')::uuid;
  IF v_uid IS NULL THEN RAISE EXCEPTION 'MAILBOX_OWNER_REQUIRED' USING ERRCODE='22023'; END IF;

  IF p_action IN ('authorize_receipt','authorize_intake') THEN
    IF p_action='authorize_intake' THEN
      SELECT * INTO v_job FROM public.intake_jobs WHERE id=(p_data->>'job_id')::uuid AND uploaded_by=v_uid::text;
      IF NOT FOUND OR v_job.source<>'email' OR v_job.idempotency_key NOT LIKE v_uid::text||':mailbox:v1:%' THEN
        RETURN jsonb_build_object('status','not_found','row',NULL);
      END IF;
      SELECT * INTO v_link FROM public.beni_mailbox_intake_links
        WHERE receipt_id=NULLIF(split_part(v_job.idempotency_key,':',4),'')::uuid AND user_id=v_uid
          AND content_sha256=v_job.content_sha256
          AND v_job.storage_path=v_uid::text||'/receipt/'||receipt_id::text;
    ELSE
      SELECT * INTO v_link FROM public.beni_mailbox_intake_links
        WHERE receipt_id=(p_data->>'receipt_id')::uuid AND user_id=v_uid AND content_sha256=p_data->>'content_sha256';
    END IF;
    IF NOT FOUND OR v_link.expires_at<=v_now THEN RETURN jsonb_build_object('status','not_found','row',NULL); END IF;
    SELECT * INTO v_connection FROM public.beni_mailbox_connections WHERE id=v_link.connection_id AND user_id=v_uid AND state='ACTIVE';
    IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM public.predmeti WHERE id=v_link.matter_id AND user_id=v_uid) THEN
      RETURN jsonb_build_object('status','not_found','row',NULL);
    END IF;
    RETURN jsonb_build_object('status','ok','row',to_jsonb(v_link)||jsonb_build_object('selection_id',v_connection.selection->>'id'));
  ELSIF p_action='begin_oauth' THEN
    IF (p_data->>'expires_at')::timestamptz <= v_now
       OR (p_data->>'expires_at')::timestamptz > v_now+interval '10 minutes'
       OR p_data->>'redirect_uri' !~ '^https://[^/?#]+/[^?#]*$' THEN
      RAISE EXCEPTION 'MAILBOX_INVALID_OAUTH_BOUNDARY' USING ERRCODE='22023';
    END IF;
    -- Opportunistic owner-scoped expiry cleanup; no token history/archive.
    DELETE FROM public.beni_mailbox_oauth_states WHERE user_id=v_uid AND expires_at<=v_now;
    INSERT INTO public.beni_mailbox_oauth_states(state_hash,user_id,session_hash,provider,verifier_envelope,expected_account,redirect_uri,selection,expires_at)
    VALUES(p_data->>'state_hash',v_uid,p_data->>'session_hash',p_data->>'provider',p_data->>'verifier_envelope',
           p_data->>'expected_account',p_data->>'redirect_uri',p_data->'selection',(p_data->>'expires_at')::timestamptz)
    ON CONFLICT(state_hash) DO NOTHING RETURNING * INTO v_oauth;
    IF NOT FOUND THEN RETURN jsonb_build_object('status','conflict','row',NULL); END IF;
    RETURN jsonb_build_object('status','ok','row',to_jsonb(v_oauth));
  ELSIF p_action='consume_oauth' THEN
    DELETE FROM public.beni_mailbox_oauth_states
      WHERE state_hash=p_data->>'state_hash' AND user_id=v_uid AND session_hash=p_data->>'session_hash'
        AND provider=p_data->>'provider' AND expires_at>v_now
      RETURNING * INTO v_oauth;
    IF NOT FOUND THEN RETURN jsonb_build_object('status','conflict','row',NULL); END IF;
    RETURN jsonb_build_object('status','ok','row',to_jsonb(v_oauth));
  ELSIF p_action='list_connections' THEN
    SELECT jsonb_build_object('items',COALESCE(jsonb_agg(to_jsonb(c) ORDER BY c.created_at,c.id),'[]'::jsonb),
                              'total_count',count(*)) INTO v_list
      FROM (SELECT * FROM public.beni_mailbox_connections WHERE user_id=v_uid ORDER BY created_at,id LIMIT 101) c;
    IF (v_list->>'total_count')::integer>100 THEN
      RAISE EXCEPTION 'MAILBOX_SCOPE_INCOMPLETE' USING ERRCODE='54000';
    END IF;
    RETURN jsonb_build_object('status','ok','row',v_list);
  ELSIF p_action IN ('get_connection','get_by_account') THEN
    IF p_action='get_connection' THEN
      SELECT * INTO v_connection FROM public.beni_mailbox_connections WHERE id=(p_data->>'connection_id')::uuid AND user_id=v_uid;
    ELSE
      SELECT * INTO v_connection FROM public.beni_mailbox_connections WHERE user_id=v_uid AND provider=p_data->>'provider' AND account_id=p_data->>'account_id';
    END IF;
    RETURN jsonb_build_object('status',CASE WHEN FOUND THEN 'ok' ELSE 'not_found' END,
      'row',CASE WHEN v_connection.id IS NULL THEN NULL ELSE to_jsonb(v_connection) END);
  ELSIF p_action='link_connection' THEN
    v_id := (p_data->>'id')::uuid;
    IF p_data->'expected_version'='null'::jsonb THEN
      INSERT INTO public.beni_mailbox_connections(id,user_id,provider,account_id,mailbox,granted_scopes,selection,credential_envelope,token_expires_at,state,cursor)
      VALUES(v_id,v_uid,p_data->>'provider',p_data->>'account_id',p_data->>'mailbox',
        ARRAY(SELECT jsonb_array_elements_text(p_data->'granted_scopes')),p_data->'selection',p_data->>'credential_envelope',
        (p_data->>'token_expires_at')::timestamptz,'ACTIVE',p_data->'cursor')
      ON CONFLICT DO NOTHING RETURNING * INTO v_connection;
    ELSE
      v_version := (p_data->>'expected_version')::bigint;
      UPDATE public.beni_mailbox_connections SET
        mailbox=p_data->>'mailbox',granted_scopes=ARRAY(SELECT jsonb_array_elements_text(p_data->'granted_scopes')),
        credential_envelope=p_data->>'credential_envelope',token_expires_at=(p_data->>'token_expires_at')::timestamptz,
        state='ACTIVE',version=version+1,lease_owner=NULL,lease_until=NULL,updated_at=v_now
      WHERE id=v_id AND user_id=v_uid AND provider=p_data->>'provider' AND account_id=p_data->>'account_id'
        AND version=v_version AND selection=p_data->'selection' AND cursor IS NOT DISTINCT FROM p_data->'cursor'
        AND (lease_until IS NULL OR lease_until<=v_now)
      RETURNING * INTO v_connection;
    END IF;
    IF NOT FOUND THEN RETURN jsonb_build_object('status','conflict','row',NULL); END IF;
    IF p_data->'expected_version'<>'null'::jsonb THEN
      -- Reconsent must never revive a previous processing admission.
      UPDATE public.beni_mailbox_intake_links SET expires_at=LEAST(expires_at,v_now) WHERE connection_id=v_id AND user_id=v_uid;
    END IF;
    RETURN jsonb_build_object('status','ok','row',to_jsonb(v_connection));
  END IF;

  v_id := (p_data->>'connection_id')::uuid;
  v_version := (p_data->>'expected_version')::bigint;
  IF v_id IS NULL OR v_version IS NULL OR v_version<1 THEN RAISE EXCEPTION 'MAILBOX_VERSION_REQUIRED' USING ERRCODE='22023'; END IF;
  IF p_action='claim' THEN
    v_owner := (p_data->>'lease_owner')::uuid;
    IF v_owner IS NULL THEN RAISE EXCEPTION 'MAILBOX_LEASE_REQUIRED' USING ERRCODE='22023'; END IF;
    UPDATE public.beni_mailbox_connections SET lease_owner=v_owner,lease_until=v_now+interval '60 seconds',version=version+1,updated_at=v_now
      WHERE id=v_id AND user_id=v_uid AND version=v_version AND state='ACTIVE' AND (lease_until IS NULL OR lease_until<=v_now)
      RETURNING * INTO v_connection;
  ELSIF p_action='revoke' THEN
    UPDATE public.beni_mailbox_connections SET state='REVOKED',credential_envelope=NULL,token_expires_at=NULL,
      lease_owner=NULL,lease_until=NULL,version=version+1,updated_at=v_now
      WHERE id=v_id AND user_id=v_uid AND version=v_version RETURNING * INTO v_connection;
    IF FOUND THEN
      UPDATE public.beni_mailbox_intake_links SET expires_at=LEAST(expires_at,v_now) WHERE connection_id=v_id AND user_id=v_uid;
      RETURN jsonb_build_object('status','ok','row',to_jsonb(v_connection));
    END IF;
  ELSE
    v_owner := (p_data->>'lease_owner')::uuid;
    -- Lock the exact current connection before receipts/cursor publication. A
    -- lost lease/version cannot publish a cursor or accept a stale token.
    SELECT * INTO v_connection FROM public.beni_mailbox_connections
      WHERE id=v_id AND user_id=v_uid AND version=v_version AND state='ACTIVE'
        AND lease_owner=v_owner AND lease_until>v_now FOR UPDATE;
    IF NOT FOUND THEN
      IF p_action='commit_page' THEN RETURN jsonb_build_object('status','conflict','row',NULL,'receipt_count',0); END IF;
      RETURN jsonb_build_object('status','conflict','row',NULL);
    END IF;
    IF v_connection.lease_until<=clock_timestamp() THEN
      IF p_action='commit_page' THEN RETURN jsonb_build_object('status','conflict','row',NULL,'receipt_count',0); END IF;
      RETURN jsonb_build_object('status','conflict','row',NULL);
    END IF;
    IF p_action='register_intake_links' THEN
      IF jsonb_typeof(p_data->'links') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'links') NOT BETWEEN 1 AND 20 THEN
        RAISE EXCEPTION 'MAILBOX_LINKS_REQUIRED' USING ERRCODE='22023';
      END IF;
      FOR v_receipt IN SELECT value FROM jsonb_array_elements(p_data->'links') LOOP
        IF NOT v_receipt ?& ARRAY['receipt_id','matter_id','occurrence_id','content_sha256','admission_sha256','expires_at']
          OR v_receipt-ARRAY['receipt_id','matter_id','occurrence_id','content_sha256','admission_sha256','expires_at']<>'{}'::jsonb
          OR (v_receipt->>'expires_at')::timestamptz<=v_now
          OR NOT EXISTS(SELECT 1 FROM public.predmeti WHERE id=(v_receipt->>'matter_id')::uuid AND user_id=v_uid) THEN
          RAISE EXCEPTION 'MAILBOX_INTAKE_BINDING_UNCONFIRMED' USING ERRCODE='22023';
        END IF;
        INSERT INTO public.beni_mailbox_intake_links(receipt_id,connection_id,user_id,matter_id,occurrence_id,content_sha256,admission_sha256,expires_at)
          VALUES((v_receipt->>'receipt_id')::uuid,v_id,v_uid,(v_receipt->>'matter_id')::uuid,v_receipt->>'occurrence_id',
                 v_receipt->>'content_sha256',v_receipt->>'admission_sha256',(v_receipt->>'expires_at')::timestamptz)
          ON CONFLICT(receipt_id) DO NOTHING;
        SELECT * INTO STRICT v_link FROM public.beni_mailbox_intake_links WHERE receipt_id=(v_receipt->>'receipt_id')::uuid;
        IF v_link.connection_id<>v_id OR v_link.user_id<>v_uid OR v_link.matter_id<>(v_receipt->>'matter_id')::uuid
          OR v_link.occurrence_id<>v_receipt->>'occurrence_id' OR v_link.content_sha256<>v_receipt->>'content_sha256'
          OR v_link.admission_sha256<>v_receipt->>'admission_sha256' OR v_link.expires_at<>(v_receipt->>'expires_at')::timestamptz THEN
          RAISE EXCEPTION 'MAILBOX_INTAKE_RECEIPT_CONFLICT' USING ERRCODE='22023';
        END IF;
      END LOOP;
      IF v_connection.lease_until<=clock_timestamp() THEN RAISE EXCEPTION 'MAILBOX_LEASE_EXPIRED' USING ERRCODE='PT409'; END IF;
      UPDATE public.beni_mailbox_connections SET version=version+1,updated_at=v_now WHERE id=v_id RETURNING * INTO v_connection;
    ELSIF p_action='replace_credentials' THEN
      UPDATE public.beni_mailbox_connections SET credential_envelope=p_data->>'credential_envelope',
        token_expires_at=(p_data->>'token_expires_at')::timestamptz,version=version+1,updated_at=v_now
        WHERE id=v_id RETURNING * INTO v_connection;
    ELSIF p_action='release' THEN
      UPDATE public.beni_mailbox_connections SET lease_owner=NULL,lease_until=NULL,version=version+1,updated_at=v_now
        WHERE id=v_id RETURNING * INTO v_connection;
    ELSIF p_action='commit_page' THEN
      IF v_connection.cursor IS DISTINCT FROM NULLIF(p_data->'expected_cursor','null'::jsonb)
        OR jsonb_typeof(p_data->'next_cursor') IS DISTINCT FROM 'object'
        OR octet_length((p_data->'next_cursor')::text)>16384
        OR jsonb_typeof(p_data->'receipts') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'receipts')>100 THEN
        RETURN jsonb_build_object('status','conflict','row',NULL,'receipt_count',0);
      END IF;
      FOR v_receipt IN SELECT value FROM jsonb_array_elements(p_data->'receipts') LOOP
        IF jsonb_typeof(v_receipt) IS DISTINCT FROM 'object' OR NOT v_receipt ?& ARRAY['occurrence_id','fingerprint']
          OR v_receipt-ARRAY['occurrence_id','fingerprint']<>'{}'::jsonb THEN
          RAISE EXCEPTION 'MAILBOX_INVALID_RECEIPT' USING ERRCODE='22023';
        END IF;
        INSERT INTO public.beni_mailbox_receipts(connection_id,occurrence_id,fingerprint)
          VALUES(v_id,v_receipt->>'occurrence_id',v_receipt->>'fingerprint') ON CONFLICT(connection_id,occurrence_id) DO NOTHING;
        SELECT fingerprint INTO STRICT v_fingerprint FROM public.beni_mailbox_receipts
          WHERE connection_id=v_id AND occurrence_id=v_receipt->>'occurrence_id';
        IF v_fingerprint IS DISTINCT FROM v_receipt->>'fingerprint' THEN
          RAISE EXCEPTION 'MAILBOX_OCCURRENCE_CONFLICT' USING ERRCODE='PT409';
        END IF;
        v_count:=v_count+1;
      END LOOP;
      IF v_connection.lease_until<=clock_timestamp() THEN
        RAISE EXCEPTION 'MAILBOX_LEASE_EXPIRED' USING ERRCODE='PT409';
      END IF;
      UPDATE public.beni_mailbox_connections SET cursor=p_data->'next_cursor',version=version+1,updated_at=v_now
        WHERE id=v_id RETURNING * INTO v_connection;
      RETURN jsonb_build_object('status','ok','row',to_jsonb(v_connection),'receipt_count',v_count);
    END IF;
  END IF;
  IF NOT FOUND THEN RETURN jsonb_build_object('status','conflict','row',NULL); END IF;
  RETURN jsonb_build_object('status','ok','row',to_jsonb(v_connection));
END
$mailbox_rpc$;
ALTER FUNCTION public.beni_mailbox_repository(text,jsonb) OWNER TO postgres;
REVOKE ALL ON FUNCTION public.beni_mailbox_repository(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_mailbox_repository(text,jsonb) TO service_role;

DO $mailbox_postconditions$
DECLARE v_table text; v_role text; v_oid oid; v_rpc oid := 'public.beni_mailbox_repository(text,jsonb)'::regprocedure;
BEGIN
  FOREACH v_table IN ARRAY ARRAY['beni_mailbox_connections','beni_mailbox_oauth_states','beni_mailbox_receipts','beni_mailbox_intake_links'] LOOP
    v_oid:=pg_catalog.to_regclass('public.'||v_table);
    IF NOT EXISTS(SELECT 1 FROM pg_catalog.pg_class WHERE oid=v_oid AND relowner='postgres'::regrole AND relrowsecurity)
      OR EXISTS(SELECT 1 FROM pg_catalog.pg_policy WHERE polrelid=v_oid)
      OR EXISTS(SELECT 1 FROM pg_catalog.pg_class c,
        LATERAL pg_catalog.aclexplode(COALESCE(c.relacl,pg_catalog.acldefault('r',c.relowner))) a
        WHERE c.oid=v_oid AND a.grantee<>c.relowner) THEN
      RAISE EXCEPTION 'MAILBOX_POSTCONDITION_TABLE_BOUNDARY';
    END IF;
    FOREACH v_role IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
      -- Explicit ACL inspection alone misses inherited privileges such as
      -- pg_read_all_data. Never repair unrelated memberships here: refuse
      -- and roll back the new objects instead, including for BYPASSRLS role.
      IF pg_catalog.has_table_privilege(v_role,v_oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') THEN
        RAISE EXCEPTION 'MAILBOX_POSTCONDITION_EFFECTIVE_TABLE_PRIVILEGE';
      END IF;
    END LOOP;
  END LOOP;
  IF NOT EXISTS(SELECT 1 FROM pg_catalog.pg_proc WHERE oid=v_rpc AND prosecdef AND proowner='postgres'::regrole
      AND proconfig=ARRAY['search_path=pg_catalog, public','lock_timeout=3s']::text[])
    OR pg_catalog.has_function_privilege('anon',v_rpc,'EXECUTE')
    OR pg_catalog.has_function_privilege('authenticated',v_rpc,'EXECUTE')
    OR NOT pg_catalog.has_function_privilege('service_role',v_rpc,'EXECUTE')
    OR EXISTS(SELECT 1 FROM pg_catalog.pg_proc p,
      LATERAL pg_catalog.aclexplode(COALESCE(p.proacl,pg_catalog.acldefault('f',p.proowner))) a
      WHERE p.oid=v_rpc AND a.grantee NOT IN (p.proowner,'service_role'::regrole)) THEN
    RAISE EXCEPTION 'MAILBOX_POSTCONDITION_RPC_BOUNDARY';
  END IF;
END
$mailbox_postconditions$;
NOTIFY pgrst,'reload schema';
COMMIT;
