-- S05 disposable LAB proposal only. Not a production migration or startup hook.
-- Delivery and device enrollment are deliberately separate from this ledger.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regclass('public.beni_office_notices') IS NOT NULL
 OR to_regprocedure('public.beni_office_notice(text,jsonb)') IS NOT NULL
 OR to_regprocedure('public.beni_office_user_result(jsonb)') IS NULL
 THEN RAISE EXCEPTION 'OFFICE_NOTICE_SCHEMA_REQUIRES_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE TABLE public.beni_office_notices(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 source_id uuid NOT NULL REFERENCES public.beni_processing_sources(id),
 actor_id uuid NOT NULL, matter_id uuid NOT NULL,
 source_sha256 text NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'),
 reason text NOT NULL CHECK(reason IN ('received','ready_for_review','processing_stopped')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(instance_id,source_id,actor_id,source_sha256,reason)
);
ALTER TABLE public.beni_office_notices OWNER TO beni_office_store;
ALTER TABLE public.beni_office_notices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notices FORCE ROW LEVEL SECURITY;
CREATE POLICY own_notice ON public.beni_office_notices TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
REVOKE ALL ON public.beni_office_notices FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE FUNCTION public.beni_office_notice(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; s public.beni_processing_sources; n public.beni_office_notices;
 result jsonb; why text; item record; notices jsonb='[]'; last_id uuid; seen integer=0;
BEGIN
 SELECT instance_id INTO inst FROM public.beni_office_credentials
 WHERE role_name=public.beni_office_caller() AND kind='control';
 IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_NOTICE_DENIED' USING ERRCODE='42501'; END IF;
 IF action='scan' AND a-ARRAY['after']='{}'::jsonb THEN
  -- Bounded keyset scan, including previously received jobs: a later final
  -- result can add its own reason. Cursor wrap belongs to the reconciler.
  FOR item IN SELECT id FROM public.beni_processing_sources WHERE instance_id=inst
    AND classification='SYNTHETIC' AND ((a->>'after') IS NULL OR id>(a->>'after')::uuid)
    ORDER BY id LIMIT 50 LOOP
   result=public.beni_office_notice('reconcile',jsonb_build_object('source_id',item.id));
   IF result IS NOT NULL THEN notices=notices||jsonb_build_array(result); END IF;
   last_id=item.id; seen=seen+1;
  END LOOP;
  RETURN jsonb_build_object('notices',notices,'next',CASE WHEN seen=50 THEN last_id ELSE NULL END);
 ELSIF action='reconcile' AND a-ARRAY['source_id']='{}'::jsonb THEN
  SELECT * INTO s FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=inst AND classification='SYNTHETIC';
  IF s.id IS NULL THEN RETURN NULL; END IF;
  -- The existing authoritative readback validates the current actor/source,
  -- and refuses a final state without its saved result. No model is called.
  result=public.beni_office_user_result(jsonb_build_object('id',s.id,'actor_id',s.actor_id,'matter_id',s.matter_id));
  IF result IS NULL THEN RETURN NULL; END IF;
  why=CASE WHEN (result->>'ready_for_review')::boolean THEN 'ready_for_review'
    WHEN result->>'state'='failed' THEN 'processing_stopped' ELSE 'received' END;
  INSERT INTO public.beni_office_notices(instance_id,source_id,actor_id,matter_id,source_sha256,reason)
   VALUES(inst,s.id,s.actor_id,s.matter_id,s.content_sha256,why) ON CONFLICT DO NOTHING;
  SELECT * INTO n FROM public.beni_office_notices WHERE instance_id=inst AND source_id=s.id
   AND actor_id=s.actor_id AND source_sha256=s.content_sha256 AND reason=why;
  RETURN jsonb_build_object('id',n.id,'reason',n.reason,'delivered',false);
 ELSIF action IN ('locate','resolve') AND a-ARRAY['id','actor_id']='{}'::jsonb THEN
  SELECT * INTO n FROM public.beni_office_notices WHERE id=(a->>'id')::uuid AND instance_id=inst AND actor_id=(a->>'actor_id')::uuid;
  IF n.id IS NULL THEN RETURN NULL; END IF;
  SELECT * INTO s FROM public.beni_processing_sources WHERE id=n.source_id AND instance_id=inst
   AND actor_id=n.actor_id AND matter_id=n.matter_id AND content_sha256=n.source_sha256;
  IF s.id IS NULL THEN RETURN NULL; END IF;
  IF NOT public.beni_office_actor(s.actor_id,s.matter_id) THEN RETURN NULL; END IF;
  IF action='locate' THEN RETURN jsonb_build_object('matter_id',s.matter_id); END IF;
  result=public.beni_office_user_result(jsonb_build_object('id',s.id,'actor_id',s.actor_id,'matter_id',s.matter_id));
  IF result IS NULL THEN RETURN NULL; END IF;
  RETURN jsonb_build_object('id',n.id,'reason',n.reason,'result',result);
 END IF;
 RAISE EXCEPTION 'OFFICE_NOTICE_ACTION_INVALID' USING ERRCODE='22023';
END $$;
ALTER FUNCTION public.beni_office_notice(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_notice(text,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_notice(text,jsonb) TO beni_office_control;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
