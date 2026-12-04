-- Server-only, opt-in INBOX text feed. No subscription is created by this migration.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $preflight$
BEGIN
    IF current_user<>'postgres' OR to_regclass('public.beni_mailbox_connections') IS NULL
       OR to_regprocedure('public.beni_mailbox_repository(text,jsonb)') IS NULL
       OR EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'
                  AND p.proname IN ('beni_inbox_repository','beni_inbox_end_subscription')) THEN
        RAISE EXCEPTION 'INBOX_PREFLIGHT';
    END IF;
END $preflight$;

CREATE TABLE public.beni_inbox_subscriptions (
    connection_id uuid PRIMARY KEY REFERENCES public.beni_mailbox_connections(id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    pending_until timestamptz,
    stopped_through_version bigint CHECK (stopped_through_version>=1),
    generation uuid NOT NULL DEFAULT gen_random_uuid(),
    enabled_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    history_id text NOT NULL CHECK (history_id ~ '^[0-9]{1,30}$'),
    page_token text CHECK (length(page_token) BETWEEN 1 AND 2048 AND page_token !~ '[[:cntrl:]]'),
    refresh_pending boolean NOT NULL DEFAULT false,
    lease_owner uuid,
    lease_until timestamptz,
    last_checked_at timestamptz,
    next_attempt_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    issue text CHECK (issue IN ('temporary','history_expired','reauth_required')),
    failure_count integer NOT NULL DEFAULT 0 CHECK (failure_count BETWEEN 0 AND 10),
    skipped_count bigint NOT NULL DEFAULT 0 CHECK (skipped_count >= 0),
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL))
);

CREATE TABLE public.beni_inbox_previews (
    connection_id uuid NOT NULL REFERENCES public.beni_inbox_subscriptions(connection_id) ON DELETE CASCADE,
    message_id text NOT NULL CHECK (message_id ~ '^[a-f0-9]{64}$'),
    received_at timestamptz NOT NULL,
    -- NULL is a deduplication mark for a skipped message. No original Gmail ID or mail text.
    envelope text CHECK (envelope ~ '^mbx1:[A-Za-z0-9_-]{1,32}:[A-Za-z0-9_-]+$'
       AND length(split_part(envelope,':',3)) BETWEEN 40 AND 32768),
    PRIMARY KEY (connection_id, message_id)
);
CREATE INDEX beni_inbox_feed_order ON public.beni_inbox_previews(connection_id, received_at DESC, message_id DESC);

ALTER TABLE public.beni_inbox_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_inbox_previews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.beni_inbox_subscriptions, public.beni_inbox_previews FROM PUBLIC, anon, authenticated, service_role;

-- SQL154 writes state/mailbox/grant columns on reconsent, even when the values match.
-- Its ordinary claim/release, cursor commit and credential refresh do not target these columns.
CREATE FUNCTION public.beni_inbox_end_subscription() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    DELETE FROM public.beni_inbox_subscriptions WHERE connection_id=OLD.id;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.beni_inbox_end_subscription() FROM PUBLIC, anon, authenticated, service_role;
CREATE TRIGGER beni_inbox_end_on_connection_change
AFTER UPDATE OF state, user_id, provider, account_id, mailbox, granted_scopes, selection ON public.beni_mailbox_connections
FOR EACH ROW EXECUTE FUNCTION public.beni_inbox_end_subscription();

CREATE FUNCTION public.beni_inbox_repository(p_action text, p_data jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET lock_timeout='3s' AS $rpc$
DECLARE
    uid uuid := (p_data->>'user_id')::uuid;
    cid uuid := (p_data->>'connection_id')::uuid;
    worker uuid := (p_data->>'lease_owner')::uuid;
    gen uuid := (p_data->>'generation')::uuid;
    c public.beni_mailbox_connections%ROWTYPE;
    s public.beni_inbox_subscriptions%ROWTYPE;
    item jsonb;
    token jsonb;
    items jsonb;
    mid text;
    stamp timestamptz;
    skipped integer := 0;
    t timestamptz;
    result jsonb;
    extra_keys text[];
    conflict constant jsonb := '{"ok":false,"value":null}'::jsonb;
    missing constant jsonb := '{"ok":true,"value":null}'::jsonb;
BEGIN
    IF current_setting('role', true) IS DISTINCT FROM 'service_role'
       OR (NULLIF(current_setting('request.jwt.claims', true),'')::jsonb->>'role') IS DISTINCT FROM 'service_role' THEN
        RAISE EXCEPTION 'INBOX_SERVICE_REQUIRED' USING ERRCODE='42501';
    END IF;
    extra_keys := CASE p_action
        WHEN 'status' THEN ARRAY[]::text[] WHEN 'stop' THEN ARRAY[]::text[]
        WHEN 'begin_activation' THEN ARRAY['connection_version']
        WHEN 'check_activation' THEN ARRAY['generation']
        WHEN 'cancel_activation' THEN ARRAY['generation']
        WHEN 'activate' THEN ARRAY['connection_version','history_id','generation']
        WHEN 'claim' THEN ARRAY['lease_owner']
        WHEN 'check' THEN ARRAY['lease_owner','generation']
        WHEN 'refresh_intent' THEN ARRAY['lease_owner','generation']
        WHEN 'refresh_done' THEN ARRAY['lease_owner','generation']
        WHEN 'known' THEN ARRAY['lease_owner','generation','ids']
        WHEN 'commit' THEN ARRAY['lease_owner','generation','expected_cursor','next_cursor','items','skipped_ids','skipped']
        WHEN 'fail' THEN ARRAY['lease_owner','generation','reason']
        WHEN 'list' THEN ARRAY['before'] END;
    IF uid IS NULL OR cid IS NULL OR extra_keys IS NULL OR jsonb_typeof(p_data) IS DISTINCT FROM 'object'
       OR octet_length(p_data::text)>1200000 OR p_data-('{"user_id","connection_id"}'::text[] || extra_keys)<>'{}'::jsonb
       OR NOT (p_data ?& extra_keys) THEN
        RAISE EXCEPTION 'INBOX_INVALID_REQUEST' USING ERRCODE='22023';
    END IF;

    -- Serialize against parent revoke, refresh and reconsent before touching the subscription.
    SELECT * INTO c FROM public.beni_mailbox_connections WHERE id=cid AND user_id=uid FOR UPDATE;
    IF NOT FOUND OR c.provider<>'gmail' THEN RETURN missing; END IF;
    IF p_action='stop' THEN
        DELETE FROM public.beni_inbox_subscriptions WHERE connection_id=cid AND user_id=uid;
        -- Fence any start that obtained the previous version before this stop. If a
        -- live refresh holds a lease, it already fences activation until release.
        IF c.lease_until IS NULL OR c.lease_until<=clock_timestamp() THEN
            UPDATE public.beni_mailbox_connections SET version=version+1, updated_at=clock_timestamp() WHERE id=cid;
        ELSE
            -- An abandoned parent refresh lease can expire without advancing its version.
            -- Keep just the closed version, so a delayed activation cannot outlive this stop.
            INSERT INTO public.beni_inbox_subscriptions(connection_id,user_id,history_id,stopped_through_version)
              VALUES (cid,uid,'0',c.version);
        END IF;
        RETURN jsonb_build_object('ok',true,'value',true);
    END IF;
    IF c.state<>'ACTIVE' OR c.credential_envelope IS NULL OR c.mailbox<>c.account_id
       OR c.granted_scopes @> ARRAY['openid','email','https://www.googleapis.com/auth/gmail.readonly'] IS NOT TRUE
       OR cardinality(c.granted_scopes)<>3 OR c.selection->>'allow_processing' IS DISTINCT FROM 'false' THEN
        RETURN missing;
    END IF;
    SELECT * INTO s FROM public.beni_inbox_subscriptions WHERE connection_id=cid AND user_id=uid FOR UPDATE;
    t := clock_timestamp();
    IF s.stopped_through_version IS NOT NULL THEN
        IF p_action<>'begin_activation' THEN RETURN missing; END IF;
        IF c.lease_until>t THEN RETURN conflict; END IF;
        IF s.stopped_through_version>=c.version THEN
            UPDATE public.beni_mailbox_connections SET version=version+1,updated_at=t WHERE id=cid;
            RETURN conflict;
        END IF;
        IF c.version IS DISTINCT FROM (p_data->>'connection_version')::bigint THEN RETURN conflict; END IF;
        DELETE FROM public.beni_inbox_subscriptions WHERE connection_id=cid;
        s := NULL;
    END IF;
    IF p_action='begin_activation' THEN
        IF c.version IS DISTINCT FROM (p_data->>'connection_version')::bigint OR c.lease_until>t THEN RETURN conflict; END IF;
        IF s.connection_id IS NOT NULL THEN
            IF s.pending_until IS NULL OR s.pending_until>t THEN RETURN conflict; END IF;
            DELETE FROM public.beni_inbox_subscriptions WHERE connection_id=cid;
        END IF;
        INSERT INTO public.beni_inbox_subscriptions(connection_id,user_id,history_id,pending_until)
          VALUES (cid,uid,'0',t+interval '5 minutes') RETURNING generation INTO gen;
        RETURN jsonb_build_object('ok',true,'value',gen);
    END IF;
    IF p_action='cancel_activation' THEN
        DELETE FROM public.beni_inbox_subscriptions WHERE connection_id=cid AND generation=gen AND pending_until IS NOT NULL;
        RETURN jsonb_build_object('ok',true,'value',true);
    END IF;
    IF p_action='check_activation' THEN
        RETURN jsonb_build_object('ok',true,'value',coalesce(s.generation=gen AND s.pending_until>t,false));
    END IF;
    IF p_action='activate' THEN
        IF s.generation IS DISTINCT FROM gen OR s.pending_until IS NULL OR s.pending_until<=t
           OR c.version IS DISTINCT FROM (p_data->>'connection_version')::bigint OR c.lease_until>t THEN RETURN conflict; END IF;
        UPDATE public.beni_inbox_subscriptions SET pending_until=NULL,enabled_at=t,history_id=p_data->>'history_id'
          WHERE connection_id=cid RETURNING * INTO s;
    ELSIF s.connection_id IS NULL OR s.pending_until IS NOT NULL THEN
        RETURN missing;
    END IF;

    -- Visibility is capped independently of cleanup. The live worker prunes each tick,
    -- including when history has expired or new consent is required.
    DELETE FROM public.beni_inbox_previews WHERE connection_id=cid AND received_at<=t-interval '7 days';
    IF p_action='list' THEN
        IF p_data->'before' <> 'null'::jsonb AND
           (jsonb_typeof(p_data->'before') IS DISTINCT FROM 'object'
            OR NOT ((p_data->'before') ?& ARRAY['received_at','message_id'])
            OR (p_data->'before')-ARRAY['received_at','message_id'] <> '{}'::jsonb
            OR (p_data#>>'{before,message_id}') !~ '^[a-f0-9]{64}$') THEN
            RAISE EXCEPTION 'INBOX_INVALID_PAGE' USING ERRCODE='22023';
        END IF;
        SELECT coalesce(jsonb_agg(to_jsonb(q) ORDER BY q.received_at DESC, q.message_id DESC),'[]'::jsonb) INTO result
        FROM (SELECT p.received_at,p.message_id,p.envelope,s.generation AS generation FROM public.beni_inbox_previews p
              WHERE p.connection_id=cid AND p.envelope IS NOT NULL AND p.received_at>t-interval '7 days'
                AND (p_data->'before'='null'::jsonb OR (p.received_at,p.message_id) <
                     ((p_data#>>'{before,received_at}')::timestamptz,p_data#>>'{before,message_id}'))
              ORDER BY p.received_at DESC,p.message_id DESC LIMIT 21) q;
        RETURN jsonb_build_object('ok',true,'value',result);
    ELSIF p_action='claim' THEN
        IF worker IS NULL THEN RAISE EXCEPTION 'INBOX_WORKER_REQUIRED'; END IF;
        IF s.issue IN ('history_expired','reauth_required') OR s.next_attempt_at>t OR s.lease_until>t THEN RETURN missing; END IF;
        IF s.refresh_pending THEN
            UPDATE public.beni_inbox_subscriptions SET issue='reauth_required',refresh_pending=false,
                lease_owner=NULL,lease_until=NULL WHERE connection_id=cid;
            RETURN missing;
        END IF;
        UPDATE public.beni_inbox_subscriptions SET lease_owner=worker,lease_until=t+interval '180 seconds'
          WHERE connection_id=cid RETURNING * INTO s;
    ELSIF p_action IN ('check','refresh_intent','refresh_done','known','commit','fail') THEN
        IF worker IS NULL OR worker IS DISTINCT FROM s.lease_owner OR gen IS DISTINCT FROM s.generation
           OR s.lease_until IS NULL OR s.lease_until<=t THEN
            IF p_action='check' THEN RETURN missing; END IF;
            RETURN conflict;
        END IF;
        IF p_action='check' THEN
            UPDATE public.beni_inbox_subscriptions SET lease_until=t+interval '180 seconds' WHERE connection_id=cid RETURNING * INTO s;
        ELSIF p_action IN ('refresh_intent','refresh_done') THEN
            IF s.refresh_pending = (p_action='refresh_intent') THEN RETURN conflict; END IF;
            UPDATE public.beni_inbox_subscriptions SET refresh_pending=(p_action='refresh_intent'),
                lease_until=t+interval '180 seconds' WHERE connection_id=cid RETURNING * INTO s;
        ELSIF p_action='known' THEN
            IF jsonb_typeof(p_data->'ids') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'ids')>500
               OR EXISTS (SELECT FROM jsonb_array_elements_text(p_data->'ids') h WHERE h IS NULL OR h !~ '^[a-f0-9]{64}$') THEN
                RAISE EXCEPTION 'INBOX_INVALID_IDS' USING ERRCODE='22023';
            END IF;
            SELECT coalesce(jsonb_agg(p.message_id),'[]'::jsonb) INTO result FROM public.beni_inbox_previews p
             WHERE p.connection_id=cid AND p.message_id IN (SELECT jsonb_array_elements_text(p_data->'ids'));
            RETURN jsonb_build_object('ok',true,'value',result);
        ELSIF p_action='fail' THEN
            IF coalesce(p_data->>'reason','') NOT IN ('temporary','history_expired','reauth_required') THEN
                RAISE EXCEPTION 'INBOX_INVALID_REASON' USING ERRCODE='22023';
            END IF;
            UPDATE public.beni_inbox_subscriptions SET issue=CASE WHEN refresh_pending THEN 'reauth_required' ELSE p_data->>'reason' END,refresh_pending=false,failure_count=least(10, failure_count+1),
                lease_owner=NULL,lease_until=NULL,
                next_attempt_at=t+make_interval(secs=>least(900, 30*(1 << least(5,failure_count))))
              WHERE connection_id=cid RETURNING * INTO s;
        ELSE
            IF s.refresh_pending THEN RETURN conflict; END IF;
            token := p_data->'next_cursor';
            items := p_data->'items';
            IF jsonb_build_object('history_id',s.history_id,'page_token',s.page_token) IS DISTINCT FROM p_data->'expected_cursor'
                THEN RETURN conflict; END IF;
            IF jsonb_typeof(token) IS DISTINCT FROM 'object' OR NOT (token ?& ARRAY['history_id','page_token'])
               OR token-ARRAY['history_id','page_token'] <> '{}'::jsonb OR jsonb_typeof(token->'history_id')<>'string'
               OR (token->>'history_id') !~ '^[0-9]{1,30}$' OR (token->>'history_id')::numeric < s.history_id::numeric
               OR jsonb_typeof(token->'page_token') NOT IN ('null','string')
               OR (token->'page_token'<>'null'::jsonb AND token->>'history_id'<>s.history_id)
               OR jsonb_typeof(items) IS DISTINCT FROM 'array' OR jsonb_array_length(items)>30
               OR jsonb_typeof(p_data->'skipped_ids') IS DISTINCT FROM 'array' OR jsonb_array_length(p_data->'skipped_ids')>500
               OR jsonb_typeof(p_data->'skipped') IS DISTINCT FROM 'number'
               OR (p_data->>'skipped')::integer <> jsonb_array_length(p_data->'skipped_ids') THEN
                RAISE EXCEPTION 'INBOX_INVALID_PAGE' USING ERRCODE='22023';
            END IF;
            FOR item IN SELECT value FROM jsonb_array_elements(items) LOOP
                IF jsonb_typeof(item) IS DISTINCT FROM 'object' OR NOT (item ?& ARRAY['message_id','received_at','envelope'])
                   OR item-ARRAY['message_id','received_at','envelope'] <> '{}'::jsonb
                   OR jsonb_typeof(item->'envelope') IS DISTINCT FROM 'string' THEN
                    RAISE EXCEPTION 'INBOX_INVALID_ITEM' USING ERRCODE='22023';
                END IF;
                stamp := (item->>'received_at')::timestamptz;
                IF stamp IS NULL OR stamp<s.enabled_at OR stamp>t+interval '5 minutes' THEN
                    RAISE EXCEPTION 'INBOX_ARRIVAL_OUTSIDE_WINDOW' USING ERRCODE='22023';
                END IF;
                IF stamp<=t-interval '7 days' THEN
                    INSERT INTO public.beni_inbox_previews(connection_id,message_id,received_at)
                      VALUES (cid,item->>'message_id',t) ON CONFLICT DO NOTHING;
                    IF FOUND THEN skipped:=skipped+1; END IF;
                ELSE
                    INSERT INTO public.beni_inbox_previews(connection_id,message_id,received_at,envelope)
                      VALUES (cid,item->>'message_id',stamp,item->>'envelope') ON CONFLICT DO NOTHING;
                END IF;
            END LOOP;
            FOR mid IN SELECT jsonb_array_elements_text(p_data->'skipped_ids') LOOP
                INSERT INTO public.beni_inbox_previews(connection_id,message_id,received_at) VALUES (cid,mid,t)
                  ON CONFLICT DO NOTHING;
                IF FOUND THEN skipped:=skipped+1; END IF;
            END LOOP;
            IF s.lease_until<=clock_timestamp() THEN RAISE EXCEPTION 'INBOX_LEASE_EXPIRED' USING ERRCODE='PT409'; END IF;
            UPDATE public.beni_inbox_subscriptions SET history_id=token->>'history_id', page_token=token->>'page_token',
                last_checked_at=t, next_attempt_at=t, failure_count=0,issue=NULL, skipped_count=skipped_count+skipped,
                lease_owner=NULL,lease_until=NULL WHERE connection_id=cid RETURNING * INTO s;
        END IF;
    END IF;
    RETURN jsonb_build_object('ok',true,'value',jsonb_build_object('generation',s.generation,'enabled_at',s.enabled_at,
      'cursor',jsonb_build_object('history_id',s.history_id,'page_token',s.page_token),'last_checked_at',s.last_checked_at,
      'issue',s.issue,'skipped_count',s.skipped_count,'failure_count',s.failure_count,
      'next_attempt_at',s.next_attempt_at,'lease_until',s.lease_until));
END $rpc$;
REVOKE ALL ON FUNCTION public.beni_inbox_repository(text,jsonb) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.beni_inbox_repository(text,jsonb) TO service_role;

DO $postconditions$
DECLARE tbl regclass; member text; fn regprocedure := 'public.beni_inbox_repository(text,jsonb)'::regprocedure;
BEGIN
  IF current_user <> 'postgres' THEN RAISE EXCEPTION 'INBOX_OPERATOR_REQUIRED'; END IF;
  FOREACH tbl IN ARRAY ARRAY['public.beni_inbox_previews'::regclass,'public.beni_inbox_subscriptions'::regclass] LOOP
    IF NOT EXISTS (SELECT FROM pg_class WHERE oid=tbl AND relrowsecurity AND relowner='postgres'::regrole)
       OR EXISTS (SELECT FROM pg_policy WHERE polrelid=tbl)
       OR EXISTS (SELECT FROM pg_class rel, LATERAL aclexplode(coalesce(rel.relacl,acldefault('r',rel.relowner))) acl
                   WHERE rel.oid=tbl AND acl.grantee<>rel.relowner) THEN RAISE EXCEPTION 'INBOX_TABLE_SCOPE'; END IF;
    FOREACH member IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
      IF has_table_privilege(member,tbl,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') THEN
        RAISE EXCEPTION 'INBOX_TABLE_ACCESS'; END IF;
    END LOOP;
  END LOOP;
  IF has_function_privilege('anon',fn,'EXECUTE') OR has_function_privilege('authenticated',fn,'EXECUTE')
     OR NOT has_function_privilege('service_role',fn,'EXECUTE')
     OR EXISTS (SELECT FROM pg_proc p, LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) acl
                 WHERE p.oid=fn AND acl.grantee NOT IN (p.proowner,'service_role'::regrole)) THEN RAISE EXCEPTION 'INBOX_RPC_SCOPE'; END IF;
END $postconditions$;
NOTIFY pgrst,'reload schema';
COMMIT;
