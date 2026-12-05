-- Authenticated readback and trusted MIME for the same S02 intake path.
-- LAB candidate; no startup/production application or historical rewrite.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_user_result(jsonb)') IS NOT NULL
 OR to_regprocedure('public.beni_office_control_read(uuid)') IS NOT NULL
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_receive(jsonb)'::regprocedure)<>'10502565d93b9ed0a80cb21057d93b79'
 OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='public.beni_office_receive(jsonb)'::regprocedure)<>'beni_office_store'
 THEN RAISE EXCEPTION 'OFFICE_READBACK_SCHEMA_REQUIRES_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE OR REPLACE FUNCTION public.beni_office_receive(a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; office uuid; job public.intake_jobs; source public.beni_processing_sources; event_key text;
BEGIN
 SELECT c.instance_id,i.kancelarija_id INTO inst,office FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller() AND c.kind='control';
 IF inst IS NULL OR a-ARRAY['source_id','event_id','actor_id','matter_id','content_sha256','storage_path','classification','mime_type']<>'{}'::jsonb
  OR coalesce(a->>'mime_type','text/plain') NOT IN ('text/plain','image/png','application/pdf')
  OR a->>'classification' IS DISTINCT FROM 'SYNTHETIC' OR coalesce(a->>'content_sha256','')!~'^[0-9a-f]{64}$'
  OR a->>'storage_path' NOT LIKE 'beni-office/'||inst::text||'/%'
  OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
  THEN RAISE EXCEPTION 'OFFICE_RECEIPT_DENIED' USING ERRCODE='42501'; END IF;
 event_key='office:'||inst::text||':'||(a->>'event_id')::uuid::text;
 INSERT INTO public.intake_jobs(id,source,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id,idempotency_key,beni_office_instance_id,mime_type)
  VALUES((a->>'source_id')::uuid,'api',a->>'content_sha256',a->>'storage_path',a->>'actor_id',office::text,a->>'matter_id',event_key,inst,coalesce(a->>'mime_type','text/plain'))
  ON CONFLICT(idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING;
 SELECT * INTO job FROM public.intake_jobs WHERE idempotency_key=event_key;
 IF job.id IS NULL OR job.id<>(a->>'source_id')::uuid OR job.content_sha256<>a->>'content_sha256' OR job.uploaded_by<>a->>'actor_id'
  OR job.mime_type IS DISTINCT FROM coalesce(a->>'mime_type','text/plain')
  OR job.storage_path<>a->>'storage_path' OR job.predmet_id<>a->>'matter_id'
  THEN RAISE EXCEPTION 'OFFICE_RECEIPT_CONFLICT' USING ERRCODE='PT409'; END IF;
 INSERT INTO public.beni_processing_sources(id,instance_id,actor_id,matter_id,storage_path,classification,purpose,content_sha256)
  VALUES(job.id,inst,(a->>'actor_id')::uuid,(a->>'matter_id')::uuid,job.storage_path,'SYNTHETIC','document_preparation',job.content_sha256)
  ON CONFLICT(id) DO NOTHING RETURNING * INTO source;
 IF source.id IS NOT NULL THEN
  INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after) VALUES(job.id,'office_received','user',jsonb_build_object('received',true));
 ELSE
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=job.id AND instance_id=inst AND actor_id=(a->>'actor_id')::uuid
   AND matter_id=(a->>'matter_id')::uuid AND content_sha256=job.content_sha256 AND storage_path=job.storage_path AND classification='SYNTHETIC';
  IF source.id IS NULL THEN RAISE EXCEPTION 'OFFICE_RECEIPT_CONFLICT' USING ERRCODE='PT409'; END IF;
 END IF;
 RETURN jsonb_build_object('source_id',job.id,'state',job.status);
END $$;
ALTER FUNCTION public.beni_office_receive(jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_receive(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_receive(jsonb) TO beni_office_control;
-- Reading a saved result is not a new processing mandate. Current actor/case
-- rights are still mandatory. The NOLOGIN store has no direct user entry.
CREATE FUNCTION public.beni_office_control_read(job uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.id=job AND s.instance_id=public.beni_office_instance()
 AND public.beni_office_actor(s.actor_id,s.matter_id) AND EXISTS(SELECT FROM public.beni_office_credentials
 WHERE role_name=public.beni_office_caller() AND kind='control'))
$$;
ALTER FUNCTION public.beni_office_control_read(uuid) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_control_read(uuid) FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE POLICY beni_office_control_saved_result ON public.intake_documents FOR SELECT TO beni_office_store USING(public.beni_office_control_read(intake_job_id));
CREATE POLICY beni_office_control_saved_result ON public.intake_processing_outcomes FOR SELECT TO beni_office_store USING(public.beni_office_control_read(intake_job_id));
CREATE POLICY beni_office_control_saved_result ON public.intake_review_queue FOR SELECT TO beni_office_store USING(public.beni_office_control_read(intake_job_id));
CREATE POLICY beni_office_control_saved_result ON public.extracted_entities FOR SELECT TO beni_office_store USING(EXISTS(SELECT FROM public.intake_documents d WHERE d.id=document_id AND public.beni_office_control_read(d.intake_job_id)));
CREATE FUNCTION public.beni_office_user_result(a jsonb) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE permitted jsonb; source public.beni_processing_sources; job public.intake_jobs; document jsonb='null'; entities jsonb='[]'; reviews jsonb='[]'; ready boolean=false;
BEGIN
 permitted=public.beni_office_source_control(a);
 IF permitted IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=(permitted->>'id')::uuid AND instance_id=public.beni_office_instance();
 SELECT * INTO job FROM public.intake_jobs WHERE id=source.id;
 IF job.id IS NULL THEN RAISE EXCEPTION 'OFFICE_RESULT_UNCONFIRMED' USING ERRCODE='PT409'; END IF;
 IF job.status IN ('awaiting_review','completed') THEN
  IF source.result_document_id IS NULL OR source.result_outcome_id IS NULL THEN
   RAISE EXCEPTION 'OFFICE_RESULT_UNCONFIRMED' USING ERRCODE='PT409'; END IF;
  SELECT jsonb_build_object('id',d.id,'document_type',d.document_type,'ocr_used',d.ocr_used,'ocr_confidence',d.ocr_confidence)
   INTO document FROM public.intake_documents d WHERE d.id=source.result_document_id AND d.intake_job_id=source.id;
  IF document IS NULL OR NOT EXISTS(SELECT FROM public.intake_processing_outcomes WHERE id=source.result_outcome_id AND intake_job_id=source.id)
   THEN RAISE EXCEPTION 'OFFICE_RESULT_UNCONFIRMED' USING ERRCODE='PT409'; END IF;
  SELECT coalesce(jsonb_agg(jsonb_build_object('entity_type',e.entity_type,'value',e.value,'corrected_value',e.corrected_value,'reviewed',e.reviewed) ORDER BY e.id),'[]'::jsonb)
   INTO entities FROM public.extracted_entities e WHERE e.document_id=source.result_document_id;
  SELECT coalesce(jsonb_agg(jsonb_build_object('reason',r.reason,'resolved',r.resolved_at IS NOT NULL) ORDER BY r.id),'[]'::jsonb)
   INTO reviews FROM public.intake_review_queue r WHERE r.intake_job_id=source.id;
  ready=true;
 END IF;
 RETURN jsonb_build_object('source_id',source.id,'matter_id',source.matter_id,'state',job.status,'ready_for_review',ready,
  'stop_reason',CASE WHEN job.status='failed' THEN CASE WHEN job.last_error='OFFICE_PROVIDER_OUTCOME_UNKNOWN' THEN 'OFFICE_PROVIDER_OUTCOME_UNKNOWN' ELSE 'OFFICE_PROCESSING_STOPPED' END ELSE NULL END,
  'document',document,'entities',entities,'reviews',reviews);
END $$;
ALTER FUNCTION public.beni_office_user_result(jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_user_result(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_user_result(jsonb) TO beni_office_control;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
