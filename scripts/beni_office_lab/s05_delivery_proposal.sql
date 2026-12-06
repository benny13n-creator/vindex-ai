-- Disposable S05 LAB continuation. Not a numbered/released migration.
-- Reuses existing push_subscriptions; never changes a legacy subscription.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regclass('public.beni_office_notices') IS NULL OR to_regclass('public.push_subscriptions') IS NULL
 OR to_regclass('public.beni_office_notice_devices') IS NOT NULL
 THEN RAISE EXCEPTION 'OFFICE_DELIVERY_SCHEMA_REQUIRES_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE TABLE public.beni_office_notice_devices(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 actor_id uuid NOT NULL, subscription_id uuid NOT NULL, fingerprint text NOT NULL,
 revision bigint NOT NULL DEFAULT 1, active boolean NOT NULL DEFAULT true, expires_at timestamptz NOT NULL,
 last_request_id uuid NOT NULL,
 UNIQUE(instance_id,actor_id,subscription_id),UNIQUE(instance_id,actor_id,last_request_id)
);
CREATE TABLE public.beni_office_notice_deliveries(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 notice_id uuid NOT NULL REFERENCES public.beni_office_notices(id), device_id uuid NOT NULL REFERENCES public.beni_office_notice_devices(id),
 device_revision bigint NOT NULL, state text NOT NULL DEFAULT 'ready'
 CHECK(state IN ('ready','claimed','in_flight','accepted','unknown','gone','blocked','failed')),
 generation bigint NOT NULL DEFAULT 0, attempts integer NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
 lease_until timestamptz, next_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(notice_id,device_id)
);
CREATE TABLE public.beni_office_notice_device_requests(
 instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),actor_id uuid NOT NULL,request_id uuid NOT NULL,
 device_id uuid NOT NULL REFERENCES public.beni_office_notice_devices(id),fingerprint text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(instance_id,actor_id,request_id)
);
ALTER TABLE public.beni_office_notice_devices OWNER TO beni_office_store;
ALTER TABLE public.beni_office_notice_deliveries OWNER TO beni_office_store;
ALTER TABLE public.beni_office_notice_device_requests OWNER TO beni_office_store;
ALTER TABLE public.beni_office_notice_devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_devices FORCE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_deliveries FORCE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_device_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_device_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY own_device ON public.beni_office_notice_devices TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
CREATE POLICY own_delivery ON public.beni_office_notice_deliveries TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
CREATE POLICY own_device_request ON public.beni_office_notice_device_requests TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
REVOKE ALL ON public.beni_office_notice_devices,public.beni_office_notice_deliveries,public.beni_office_notice_device_requests FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
GRANT SELECT ON public.push_subscriptions TO beni_office_store;
GRANT INSERT ON public.push_subscriptions TO beni_office_store;
-- Scoped store only, not callers. RPC still matches the exact authenticated
-- actor/device and current matter access before returning any subscription.
CREATE POLICY office_notice_subscription ON public.push_subscriptions FOR SELECT TO beni_office_store USING(
 EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.instance_id=public.beni_office_instance()
 AND s.actor_id=push_subscriptions.user_id AND public.beni_office_actor(s.actor_id,s.matter_id)));
CREATE POLICY office_notice_subscription_insert ON public.push_subscriptions FOR INSERT TO beni_office_store WITH CHECK(
 EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.instance_id=public.beni_office_instance()
 AND s.actor_id=push_subscriptions.user_id AND public.beni_office_actor(s.actor_id,s.matter_id)));

CREATE FUNCTION public.beni_office_notice_delivery(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; device public.beni_office_notice_devices; delivery public.beni_office_notice_deliveries;
 notice public.beni_office_notices; sub public.push_subscriptions; result jsonb; expiry timestamptz; outcome text;
 previous public.beni_office_notice_device_requests; request_fingerprint text;
BEGIN
 SELECT instance_id INTO inst FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='control';
 IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_DELIVERY_DENIED' USING ERRCODE='42501'; END IF;
 IF action='subscribe' AND a-ARRAY['actor_id','matter_id','endpoint','p256dh','auth','expires_at','request_id']='{}'::jsonb THEN
  IF NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
    OR coalesce(a->>'endpoint','')!~'^https://web[.]push[.]apple[.]com/[^?#[:space:]]+$'
    OR length(a->>'endpoint')>2048
    OR coalesce(a->>'p256dh','')!~'^[A-Za-z0-9_-]{87}=?$' OR coalesce(a->>'auth','')!~'^[A-Za-z0-9_-]{22}(==)?$'
   THEN RAISE EXCEPTION 'OFFICE_DEVICE_DENIED' USING ERRCODE='42501'; END IF;
  INSERT INTO public.push_subscriptions(user_id,endpoint,p256dh,auth)
   VALUES((a->>'actor_id')::uuid,a->>'endpoint',a->>'p256dh',a->>'auth') ON CONFLICT(endpoint) DO NOTHING;
  SELECT * INTO sub FROM public.push_subscriptions WHERE endpoint=a->>'endpoint' AND user_id=(a->>'actor_id')::uuid
   AND p256dh=a->>'p256dh' AND auth=a->>'auth';
  IF sub.id IS NULL THEN RAISE EXCEPTION 'OFFICE_DEVICE_DENIED' USING ERRCODE='42501'; END IF;
  RETURN public.beni_office_notice_delivery('enroll',jsonb_build_object('actor_id',sub.user_id,'matter_id',a->>'matter_id',
   'subscription_id',sub.id,'expires_at',a->>'expires_at','request_id',a->>'request_id'));
 ELSIF action='enroll' AND a-ARRAY['actor_id','matter_id','subscription_id','expires_at','request_id']='{}'::jsonb THEN
  expiry=(a->>'expires_at')::timestamptz;
  IF expiry IS NULL OR expiry<=clock_timestamp() OR expiry>clock_timestamp()+interval '30 days'
   OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
   THEN RAISE EXCEPTION 'OFFICE_DEVICE_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO sub FROM public.push_subscriptions WHERE id=(a->>'subscription_id')::uuid AND user_id=(a->>'actor_id')::uuid;
  IF sub.id IS NULL THEN RAISE EXCEPTION 'OFFICE_DEVICE_DENIED' USING ERRCODE='42501'; END IF;
  IF (a->>'request_id')::uuid IS NULL THEN RAISE EXCEPTION 'OFFICE_DEVICE_REQUEST_REQUIRED'; END IF;
  -- Short transaction-only lock, never held during network/provider work.
  PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(inst::text||sub.user_id::text,0));
  request_fingerprint=encode(sha256(convert_to(sub.id::text||chr(10)||sub.endpoint||chr(10)||sub.p256dh||chr(10)||sub.auth||chr(10)||(a->>'matter_id')::uuid::text,'UTF8')),'hex');
  SELECT * INTO previous FROM public.beni_office_notice_device_requests WHERE instance_id=inst AND actor_id=sub.user_id AND request_id=(a->>'request_id')::uuid;
  IF previous.request_id IS NOT NULL THEN
   IF previous.fingerprint<>request_fingerprint THEN RAISE EXCEPTION 'OFFICE_DEVICE_REPLAY_CONFLICT' USING ERRCODE='PT409'; END IF;
   SELECT * INTO device FROM public.beni_office_notice_devices WHERE id=previous.device_id AND instance_id=inst AND actor_id=sub.user_id;
   RETURN jsonb_build_object('id',device.id,'revision',device.revision,'active',device.active AND device.expires_at>clock_timestamp(),'expires_at',device.expires_at);
  END IF;
  SELECT * INTO device FROM public.beni_office_notice_devices WHERE instance_id=inst AND actor_id=sub.user_id AND subscription_id=sub.id;
  IF (SELECT count(*) FROM public.beni_office_notice_devices d WHERE d.instance_id=inst AND d.actor_id=sub.user_id
   AND d.active AND d.expires_at>clock_timestamp() AND (device.id IS NULL OR d.id<>device.id))>=3
   THEN RAISE EXCEPTION 'OFFICE_DEVICE_LIMIT' USING ERRCODE='PT409'; END IF;
  IF device.last_request_id=(a->>'request_id')::uuid THEN
   IF device.fingerprint<>encode(sha256(convert_to(sub.endpoint||chr(10)||sub.p256dh||chr(10)||sub.auth,'UTF8')),'hex') THEN RAISE EXCEPTION 'OFFICE_DEVICE_REPLAY_CONFLICT' USING ERRCODE='PT409'; END IF;
   RETURN jsonb_build_object('id',device.id,'revision',device.revision,'active',device.active AND device.expires_at>clock_timestamp(),'expires_at',device.expires_at);
  END IF;
  INSERT INTO public.beni_office_notice_devices(instance_id,actor_id,subscription_id,fingerprint,expires_at,last_request_id)
   VALUES(inst,sub.user_id,sub.id,encode(sha256(convert_to(sub.endpoint||chr(10)||sub.p256dh||chr(10)||sub.auth,'UTF8')),'hex'),expiry,(a->>'request_id')::uuid)
   ON CONFLICT(instance_id,actor_id,subscription_id) DO UPDATE SET
    revision=CASE WHEN beni_office_notice_devices.last_request_id=EXCLUDED.last_request_id THEN beni_office_notice_devices.revision ELSE beni_office_notice_devices.revision+1 END,
    active=CASE WHEN beni_office_notice_devices.last_request_id=EXCLUDED.last_request_id THEN beni_office_notice_devices.active ELSE true END,
    expires_at=CASE WHEN beni_office_notice_devices.last_request_id=EXCLUDED.last_request_id THEN beni_office_notice_devices.expires_at ELSE EXCLUDED.expires_at END,
    fingerprint=CASE WHEN beni_office_notice_devices.last_request_id=EXCLUDED.last_request_id THEN beni_office_notice_devices.fingerprint ELSE EXCLUDED.fingerprint END,
    last_request_id=EXCLUDED.last_request_id
   RETURNING * INTO device;
  IF device.fingerprint<>encode(sha256(convert_to(sub.endpoint||chr(10)||sub.p256dh||chr(10)||sub.auth,'UTF8')),'hex') THEN RAISE EXCEPTION 'OFFICE_DEVICE_REPLAY_CONFLICT' USING ERRCODE='PT409'; END IF;
  INSERT INTO public.beni_office_notice_device_requests(instance_id,actor_id,request_id,device_id,fingerprint)
   VALUES(inst,sub.user_id,(a->>'request_id')::uuid,device.id,request_fingerprint);
  RETURN jsonb_build_object('id',device.id,'revision',device.revision,'active',device.active AND device.expires_at>clock_timestamp(),'expires_at',device.expires_at);
 ELSIF action='status' AND a-ARRAY['notice_id','actor_id']='{}'::jsonb THEN
  IF public.beni_office_notice('locate',jsonb_build_object('id',a->>'notice_id','actor_id',a->>'actor_id')) IS NULL THEN RETURN NULL; END IF;
  SELECT coalesce(jsonb_agg(jsonb_build_object('device_id',d.device_id,'state',CASE
   WHEN d.state='in_flight' AND d.lease_until<=clock_timestamp() THEN 'unknown'
   WHEN d.state='claimed' AND d.lease_until<=clock_timestamp() THEN CASE WHEN d.attempts<3 THEN 'ready' ELSE 'failed' END
   ELSE d.state END,
   'device_active',v.active AND v.expires_at>clock_timestamp()) ORDER BY d.id),'[]'::jsonb) INTO result
   FROM public.beni_office_notice_deliveries d JOIN public.beni_office_notice_devices v ON v.id=d.device_id
   WHERE d.instance_id=inst AND d.notice_id=(a->>'notice_id')::uuid AND v.actor_id=(a->>'actor_id')::uuid;
  RETURN jsonb_build_object('deliveries',result);
 ELSIF action='request_status' AND a-ARRAY['request_id','actor_id']='{}'::jsonb THEN
  SELECT * INTO previous FROM public.beni_office_notice_device_requests WHERE instance_id=inst AND actor_id=(a->>'actor_id')::uuid AND request_id=(a->>'request_id')::uuid;
  SELECT * INTO device FROM public.beni_office_notice_devices WHERE id=previous.device_id AND instance_id=inst AND actor_id=(a->>'actor_id')::uuid;
  RETURN CASE WHEN device.id IS NULL THEN NULL ELSE jsonb_build_object('id',device.id,'revision',device.revision,'active',device.active AND device.expires_at>clock_timestamp(),'expires_at',device.expires_at) END;
 ELSIF action='revoke' AND a-ARRAY['id','actor_id']='{}'::jsonb THEN
  UPDATE public.beni_office_notice_devices SET active=false,revision=revision+1
   WHERE id=(a->>'id')::uuid AND actor_id=(a->>'actor_id')::uuid AND instance_id=inst AND active RETURNING * INTO device;
  IF device.id IS NULL THEN SELECT * INTO device FROM public.beni_office_notice_devices WHERE id=(a->>'id')::uuid AND actor_id=(a->>'actor_id')::uuid AND instance_id=inst; END IF;
  RETURN CASE WHEN device.id IS NULL THEN NULL ELSE jsonb_build_object('id',device.id,'active',device.active AND device.expires_at>clock_timestamp()) END;
 ELSIF action='plan' AND a='{}'::jsonb THEN
  INSERT INTO public.beni_office_notice_deliveries(instance_id,notice_id,device_id,device_revision)
   SELECT inst,n.id,d.id,d.revision FROM public.beni_office_notices n JOIN public.beni_office_notice_devices d
    ON d.instance_id=n.instance_id AND d.actor_id=n.actor_id
   WHERE n.instance_id=inst AND d.active AND d.expires_at>clock_timestamp()
    AND NOT EXISTS(SELECT FROM public.beni_office_notice_deliveries x WHERE x.notice_id=n.id AND x.device_id=d.id)
    AND public.beni_office_notice('locate',jsonb_build_object('id',n.id,'actor_id',n.actor_id)) IS NOT NULL
   ORDER BY n.created_at,n.id,d.id LIMIT 50 ON CONFLICT DO NOTHING;
  RETURN jsonb_build_object('planned',true);
 ELSIF action='claim' AND a='{}'::jsonb THEN
  -- A crashed in-flight request is ambiguous, never made ready automatically.
  UPDATE public.beni_office_notice_deliveries SET state='unknown',updated_at=clock_timestamp()
   WHERE instance_id=inst AND state='in_flight' AND lease_until<=clock_timestamp();
  UPDATE public.beni_office_notice_deliveries SET state='failed',updated_at=clock_timestamp()
   WHERE instance_id=inst AND attempts>=3 AND (state='ready' OR (state='claimed' AND lease_until<=clock_timestamp()));
  SELECT d.* INTO delivery FROM public.beni_office_notice_deliveries d WHERE instance_id=inst AND attempts<3
   AND (state='ready' OR (state='claimed' AND lease_until<=clock_timestamp())) AND next_at<=clock_timestamp()
   -- Operational stop gets priority only while its authoritative job is still
   -- failed. No inferred legal deadline, urgency from text or new calculation.
   ORDER BY CASE WHEN EXISTS(SELECT FROM public.beni_office_notices n JOIN public.intake_jobs j ON j.id=n.source_id
    WHERE n.id=d.notice_id AND n.reason='processing_stopped' AND j.status='failed') THEN 0 ELSE 1 END,
    next_at,id LIMIT 1 FOR UPDATE OF d SKIP LOCKED;
  IF delivery.id IS NULL THEN RETURN NULL; END IF;
  UPDATE public.beni_office_notice_deliveries SET state='claimed',generation=generation+1,attempts=attempts+1,
   lease_until=clock_timestamp()+interval '30 seconds',updated_at=clock_timestamp() WHERE id=delivery.id RETURNING * INTO delivery;
  RETURN jsonb_build_object('id',delivery.id,'notice_id',delivery.notice_id,'generation',delivery.generation);
 ELSIF action IN ('begin','complete','readback','quarantine') AND a-ARRAY['id','generation','outcome']='{}'::jsonb THEN
  SELECT * INTO delivery FROM public.beni_office_notice_deliveries WHERE id=(a->>'id')::uuid AND instance_id=inst FOR UPDATE;
  IF delivery.id IS NULL OR delivery.generation IS DISTINCT FROM (a->>'generation')::bigint THEN
   RAISE EXCEPTION 'OFFICE_DELIVERY_STALE' USING ERRCODE='PT409'; END IF;
  IF action='readback' THEN RETURN to_jsonb(delivery.state); END IF;
  IF action='quarantine' THEN
   UPDATE public.beni_office_notice_deliveries SET state='unknown',lease_until=NULL,updated_at=clock_timestamp()
    WHERE id=delivery.id AND state IN ('ready','claimed','in_flight') RETURNING * INTO delivery;
   RETURN to_jsonb(delivery.state);
  END IF;
  IF delivery.lease_until IS NULL OR delivery.lease_until<=clock_timestamp() THEN RAISE EXCEPTION 'OFFICE_DELIVERY_STALE' USING ERRCODE='PT409'; END IF;
  IF action='complete' THEN
   IF delivery.state<>'in_flight' THEN RAISE EXCEPTION 'OFFICE_DELIVERY_PHASE' USING ERRCODE='PT409'; END IF;
   outcome=a->>'outcome';
   IF outcome NOT IN ('accepted','gone','rate_limited','not_sent','unknown') OR outcome IS NULL THEN RAISE EXCEPTION 'OFFICE_DELIVERY_OUTCOME'; END IF;
   UPDATE public.beni_office_notice_deliveries SET state=CASE
    WHEN outcome IN ('rate_limited','not_sent') THEN CASE WHEN attempts<3 THEN 'ready' ELSE 'failed' END ELSE outcome END,
    next_at=clock_timestamp()+interval '60 seconds',lease_until=NULL,updated_at=clock_timestamp()
    WHERE id=delivery.id RETURNING * INTO delivery;
   IF outcome='gone' THEN UPDATE public.beni_office_notice_devices SET active=false,revision=revision+1 WHERE id=delivery.device_id; END IF;
   RETURN to_jsonb(delivery.state);
  END IF;
  IF delivery.state<>'claimed' THEN RAISE EXCEPTION 'OFFICE_DELIVERY_PHASE' USING ERRCODE='PT409'; END IF;
  SELECT * INTO device FROM public.beni_office_notice_devices WHERE id=delivery.device_id AND instance_id=inst;
  SELECT * INTO notice FROM public.beni_office_notices WHERE id=delivery.notice_id AND instance_id=inst;
  SELECT * INTO sub FROM public.push_subscriptions WHERE id=device.subscription_id AND user_id=device.actor_id;
  result=public.beni_office_notice('locate',jsonb_build_object('id',notice.id,'actor_id',notice.actor_id));
  IF device.id IS NULL OR NOT device.active OR device.expires_at<=clock_timestamp()
   OR device.revision<>delivery.device_revision OR sub.id IS NULL
   OR encode(sha256(convert_to(sub.endpoint||chr(10)||sub.p256dh||chr(10)||sub.auth,'UTF8')),'hex')<>device.fingerprint OR result IS NULL THEN
   UPDATE public.beni_office_notice_deliveries SET state='blocked',lease_until=NULL,updated_at=clock_timestamp() WHERE id=delivery.id;
   RETURN NULL;
  END IF;
  UPDATE public.beni_office_notice_deliveries SET state='in_flight',updated_at=clock_timestamp() WHERE id=delivery.id;
  RETURN jsonb_build_object('endpoint',sub.endpoint,'keys',jsonb_build_object('p256dh',sub.p256dh,'auth',sub.auth));
 END IF;
 RAISE EXCEPTION 'OFFICE_DELIVERY_ACTION_INVALID' USING ERRCODE='22023';
END $$;
ALTER FUNCTION public.beni_office_notice_delivery(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_notice_delivery(text,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_notice_delivery(text,jsonb) TO beni_office_control;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
