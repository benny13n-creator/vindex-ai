-- S08 additive LAB proposal. NOT a production migration/startup action.
-- Preserve 156-165 and existing data; apply only to the isolated launcher.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ DECLARE f regprocedure; BEGIN
 IF EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.beni_processing_sources'::regclass AND attname='ocr_language' AND NOT attisdropped)
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_operation(jsonb)'::regprocedure)<>'1982a51c8f6e34a51015e35eb7876169'
 OR EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.intake_documents'::regclass AND attname='source_provenance' AND NOT attisdropped)
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_result(text,jsonb)'::regprocedure)<>'d9b6deaef841189d8306471fca5bc42b'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_user_result(jsonb)'::regprocedure)<>'83f722f66fc86bed57c4e114bd50d3ba'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_receive(jsonb)'::regprocedure)<>'2ec10061d1f649d049e443372561d4f2'
 THEN RAISE EXCEPTION 'S08_SCHEMA_PREDECESSOR_REQUIRES_REVIEW'; END IF;
 FOREACH f IN ARRAY ARRAY['public.beni_office_result(text,jsonb)'::regprocedure,'public.beni_office_receive(jsonb)'::regprocedure,'public.beni_office_user_result(jsonb)'::regprocedure,'public.beni_office_operation(jsonb)'::regprocedure] LOOP
  IF NOT EXISTS(SELECT FROM pg_proc p WHERE p.oid=f AND p.proowner='beni_office_store'::regrole AND p.prosecdef AND p.proconfig=ARRAY['search_path=""'])
  OR NOT EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid=f AND a.grantee=CASE WHEN f IN ('public.beni_office_result(text,jsonb)'::regprocedure,'public.beni_office_operation(jsonb)'::regprocedure) THEN 'beni_office_worker'::regrole ELSE 'beni_office_control'::regrole END AND a.privilege_type='EXECUTE' AND NOT a.is_grantable)
  OR EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid=f AND (a.grantee NOT IN ('beni_office_store'::regrole,CASE WHEN f IN ('public.beni_office_result(text,jsonb)'::regprocedure,'public.beni_office_operation(jsonb)'::regprocedure) THEN 'beni_office_worker'::regrole ELSE 'beni_office_control'::regrole END) OR a.is_grantable))
  THEN RAISE EXCEPTION 'S08_FUNCTION_AUTH_REQUIRES_REVIEW'; END IF;
 END LOOP;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
ALTER TABLE public.intake_documents ADD COLUMN source_provenance jsonb;
ALTER TABLE public.beni_processing_sources ADD COLUMN ocr_language text CHECK(ocr_language IN ('eng','srp_latn+eng','srp+eng'));
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE OR REPLACE FUNCTION public.beni_office_result(action text,a jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE source public.beni_processing_sources; p jsonb=a->'payload'; doc public.intake_documents;
 review public.intake_review_queue; result jsonb; rid uuid;
BEGIN
 IF a-ARRAY['source_id','mandate_id','revision','lease_revision','destination','payload']<>'{}'::jsonb
  OR NOT EXISTS(SELECT FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='worker')
 THEN RAISE EXCEPTION 'OFFICE_RESULT_DENIED' USING ERRCODE='42501'; END IF;
 -- Short statement locks serialize publication against revocation and a new
 -- execution owner. No lock/transaction is held during OCR/model transport.
 PERFORM 1 FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid FOR SHARE;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=public.beni_office_instance() FOR UPDATE;
 PERFORM public.beni_office_operation((a-'payload'-'destination')||jsonb_build_object('operation','result_write','destination',a->>'destination'));
 IF source.id IS NULL THEN RAISE EXCEPTION 'OFFICE_RESULT_DENIED' USING ERRCODE='42501'; END IF;
 IF action='document' THEN
  IF p-ARRAY['document_type','classification_confidence','classification_method','ocr_confidence','ocr_used','suggested_filename','source_provenance']<>'{}'::jsonb
  THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
  IF p ? 'source_provenance' AND (
   jsonb_typeof(p->'source_provenance') IS DISTINCT FROM 'object'
   OR (p->'source_provenance')-ARRAY['version','source_id','original_sha256','text_sha256','unit','ocr_used','ocr_language','pages','entity_locations']<>'{}'::jsonb
   OR p#>>'{source_provenance,version}' IS DISTINCT FROM '1'
   OR p#>>'{source_provenance,source_id}' IS DISTINCT FROM source.id::text
   OR p#>>'{source_provenance,original_sha256}' IS DISTINCT FROM source.content_sha256
   OR coalesce(p#>>'{source_provenance,text_sha256}','')!~'^[0-9a-f]{64}$'
   OR coalesce(p#>>'{source_provenance,unit}','') NOT IN ('page','image','document')
   OR p#>>'{source_provenance,ocr_used}' IS DISTINCT FROM p->>'ocr_used'
   OR ((p->>'ocr_used')::boolean AND (source.ocr_language IS NULL OR p#>>'{source_provenance,ocr_language}' IS DISTINCT FROM source.ocr_language))
   OR (NOT (p->>'ocr_used')::boolean AND p#>>'{source_provenance,ocr_language}' IS NOT NULL)
   OR jsonb_typeof(p#>'{source_provenance,pages}') IS DISTINCT FROM 'array'
   OR jsonb_array_length(p#>'{source_provenance,pages}')>2000)
   THEN RAISE EXCEPTION 'S08_SOURCE_EVIDENCE_DENIED'; END IF;
  IF p ? 'source_provenance' THEN
   IF EXISTS(SELECT FROM jsonb_array_elements(p#>'{source_provenance,pages}') WITH ORDINALITY t(x,n)
    WHERE jsonb_typeof(x) IS DISTINCT FROM 'object' OR x-ARRAY['number','text_sha256','characters']<>'{}'::jsonb
    OR x->>'number' IS DISTINCT FROM n::text OR coalesce(x->>'text_sha256','')!~'^[0-9a-f]{64}$'
    OR coalesce(x->>'characters','')!~'^[0-9]{1,8}$')
   THEN RAISE EXCEPTION 'S08_PAGE_EVIDENCE_DENIED'; END IF;
  END IF;
  IF (p->'source_provenance') ? 'entity_locations' THEN
   IF jsonb_typeof(p#>'{source_provenance,entity_locations}') IS DISTINCT FROM 'array'
    OR jsonb_array_length(p#>'{source_provenance,entity_locations}')>64
    THEN RAISE EXCEPTION 'S08_LOCATION_EVIDENCE_DENIED'; END IF;
   IF EXISTS(SELECT FROM jsonb_array_elements(p#>'{source_provenance,entity_locations}') x
    WHERE jsonb_typeof(x) IS DISTINCT FROM 'object'
    OR x-ARRAY['entity_type','value_sha256','pages','status']<>'{}'::jsonb
    OR coalesce(x->>'entity_type','') NOT IN ('case_number','judge','plaintiff','defendant','court','deadline','amount','law_cited')
    OR (x->>'value_sha256' IS NOT NULL AND x->>'value_sha256'!~'^[0-9a-f]{64}$')
    OR coalesce(x->>'status','') NOT IN ('NO_VALUE','FOUND','AMBIGUOUS','NOT_LOCATED')
    OR jsonb_typeof(x->'pages') IS DISTINCT FROM 'array'
    OR EXISTS(SELECT FROM jsonb_array_elements_text(x->'pages') n
      WHERE n!~'^[0-9]{1,4}$' OR n::int<1 OR n::int>jsonb_array_length(p#>'{source_provenance,pages}')))
    THEN RAISE EXCEPTION 'S08_LOCATION_EVIDENCE_DENIED'; END IF;
  END IF;
  IF source.result_document_id IS NULL THEN
   IF EXISTS(SELECT FROM public.intake_documents WHERE intake_job_id=source.id) THEN RAISE EXCEPTION 'OFFICE_EXISTING_RESULT_REQUIRES_REVIEW' USING ERRCODE='PT409'; END IF;
   INSERT INTO public.intake_documents(intake_job_id,document_type,classification_confidence,classification_method,ocr_confidence,ocr_used,suggested_filename,source_provenance)
    VALUES(source.id,p->>'document_type',(p->>'classification_confidence')::numeric,p->>'classification_method',
     (p->>'ocr_confidence')::numeric,(p->>'ocr_used')::boolean,p->>'suggested_filename',p->'source_provenance') RETURNING * INTO doc;
   UPDATE public.beni_processing_sources SET result_document_id=doc.id WHERE id=source.id;
  ELSE SELECT * INTO doc FROM public.intake_documents WHERE id=source.result_document_id AND intake_job_id=source.id;
   IF (doc.document_type,doc.classification_confidence,doc.classification_method,doc.ocr_confidence,doc.ocr_used,doc.suggested_filename,doc.source_provenance)
    IS DISTINCT FROM (p->>'document_type',(p->>'classification_confidence')::numeric,p->>'classification_method',(p->>'ocr_confidence')::numeric,(p->>'ocr_used')::boolean,p->>'suggested_filename',p->'source_provenance')
    THEN RAISE EXCEPTION 'OFFICE_RESULT_CONFLICT' USING ERRCODE='PT409'; END IF;
  END IF;
  RETURN to_jsonb(doc.id);
 ELSIF action='entities' THEN
  IF p-ARRAY['document_id','entities']<>'{}'::jsonb OR source.result_document_id IS DISTINCT FROM (p->>'document_id')::uuid
   OR jsonb_typeof(p->'entities') IS DISTINCT FROM 'array' OR jsonb_array_length(p->'entities')>64
  THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
  IF source.result_entities_digest IS NOT NULL AND source.result_entities_digest<>md5(p::text) THEN RAISE EXCEPTION 'OFFICE_RESULT_CONFLICT' USING ERRCODE='PT409'; END IF;
  IF source.result_entities_digest IS NULL THEN
   IF EXISTS(SELECT FROM jsonb_array_elements(p->'entities') x WHERE x-ARRAY['entity_type','value','confidence','extraction_method']<>'{}'::jsonb)
    THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
   INSERT INTO public.extracted_entities(document_id,entity_type,value,confidence,extraction_method)
    SELECT source.result_document_id,x->>'entity_type',x->>'value',(x->>'confidence')::numeric,x->>'extraction_method' FROM jsonb_array_elements(p->'entities') x;
   UPDATE public.beni_processing_sources SET result_entities_digest=md5(p::text) WHERE id=source.id;
  END IF;
  RETURN (SELECT coalesce(jsonb_agg(to_jsonb(e) ORDER BY id),'[]'::jsonb) FROM public.extracted_entities e WHERE document_id=source.result_document_id);
 ELSIF action='review' THEN
  IF p-ARRAY['document_id','reason','low_confidence_fields']<>'{}'::jsonb OR source.result_document_id IS DISTINCT FROM (p->>'document_id')::uuid
   THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
  SELECT * INTO review FROM public.intake_review_queue WHERE intake_job_id=source.id AND reason=p->>'reason';
  IF review.id IS NOT NULL THEN
   IF review.resolved_at IS NOT NULL OR review.document_id IS DISTINCT FROM source.result_document_id OR review.low_confidence_fields IS DISTINCT FROM p->'low_confidence_fields'
   THEN RAISE EXCEPTION 'OFFICE_REVIEW_ALREADY_CHANGED' USING ERRCODE='PT409'; END IF;
  ELSE
   INSERT INTO public.intake_review_queue(intake_job_id,document_id,reason,low_confidence_fields)
    VALUES(source.id,source.result_document_id,p->>'reason',p->'low_confidence_fields') RETURNING * INTO review;
  END IF;
  RETURN 'null'::jsonb;
 ELSIF action='outcome' THEN
  IF p-ARRAY['document_type','ocr_confidence','entity_confidence','processing_time_ms']<>'{}'::jsonb OR source.result_document_id IS NULL
   THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
  IF source.result_outcome_id IS NULL THEN
   INSERT INTO public.intake_processing_outcomes(intake_job_id,document_type,ocr_confidence,entity_confidence,processing_time_ms)
    VALUES(source.id,p->>'document_type',(p->>'ocr_confidence')::numeric,p->'entity_confidence',(p->>'processing_time_ms')::int) RETURNING id INTO rid;
   UPDATE public.beni_processing_sources SET result_outcome_id=rid WHERE id=source.id;
  END IF;
  RETURN 'null'::jsonb;
 ELSIF action='delete_partial' THEN
  IF p-ARRAY['document_id']<>'{}'::jsonb OR source.result_document_id IS DISTINCT FROM (p->>'document_id')::uuid OR source.result_outcome_id IS NOT NULL
   OR EXISTS(SELECT FROM public.extracted_entities WHERE document_id=source.result_document_id AND (reviewed OR corrected_value IS NOT NULL))
   OR EXISTS(SELECT FROM public.intake_review_queue WHERE intake_job_id=source.id AND resolved_at IS NOT NULL)
   THEN RAISE EXCEPTION 'OFFICE_EXISTING_RESULT_REQUIRES_REVIEW' USING ERRCODE='PT409'; END IF;
  DELETE FROM public.extracted_entities WHERE document_id=source.result_document_id;
  DELETE FROM public.intake_review_queue WHERE document_id=source.result_document_id AND resolved_at IS NULL;
  UPDATE public.beni_processing_sources SET result_document_id=NULL,result_entities_digest=NULL WHERE id=source.id;
  DELETE FROM public.intake_documents WHERE id=source.result_document_id;
  RETURN 'null'::jsonb;
 END IF;
 RAISE EXCEPTION 'OFFICE_RESULT_ACTION_DENIED' USING ERRCODE='42501';
END $$;
CREATE OR REPLACE FUNCTION public.beni_office_receive(a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; office uuid; job public.intake_jobs; source public.beni_processing_sources; event_key text;
BEGIN
 SELECT c.instance_id,i.kancelarija_id INTO inst,office FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller() AND c.kind='control';
 IF inst IS NULL OR a-ARRAY['source_id','event_id','actor_id','matter_id','content_sha256','storage_path','classification','mime_type','ocr_language','original_filename']<>'{}'::jsonb
  OR coalesce(a->>'mime_type','text/plain') NOT IN ('text/plain','image/png','image/jpeg','application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
  OR (a->>'ocr_language' IS NOT NULL AND a->>'ocr_language' NOT IN ('eng','srp_latn+eng','srp+eng'))
  OR (a ? 'original_filename' AND jsonb_typeof(a->'original_filename') NOT IN ('string','null'))
  OR length(coalesce(a->>'original_filename',''))>180
  OR a->>'classification' IS DISTINCT FROM 'SYNTHETIC' OR coalesce(a->>'content_sha256','')!~'^[0-9a-f]{64}$'
  OR a->>'storage_path' NOT LIKE 'beni-office/'||inst::text||'/%'
  OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
  THEN RAISE EXCEPTION 'OFFICE_RECEIPT_DENIED' USING ERRCODE='42501'; END IF;
 event_key='office:'||inst::text||':'||(a->>'event_id')::uuid::text;
 INSERT INTO public.intake_jobs(id,source,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id,idempotency_key,beni_office_instance_id,mime_type,original_filename)
  VALUES((a->>'source_id')::uuid,'api',a->>'content_sha256',a->>'storage_path',a->>'actor_id',office::text,a->>'matter_id',event_key,inst,coalesce(a->>'mime_type','text/plain'),a->>'original_filename')
  ON CONFLICT(idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING;
 SELECT * INTO job FROM public.intake_jobs WHERE idempotency_key=event_key;
 IF job.id IS NULL OR job.id<>(a->>'source_id')::uuid OR job.content_sha256<>a->>'content_sha256' OR job.uploaded_by<>a->>'actor_id'
  OR job.mime_type IS DISTINCT FROM coalesce(a->>'mime_type','text/plain')
  OR job.storage_path<>a->>'storage_path' OR job.predmet_id<>a->>'matter_id'
  THEN RAISE EXCEPTION 'OFFICE_RECEIPT_CONFLICT' USING ERRCODE='PT409'; END IF;
 INSERT INTO public.beni_processing_sources(id,instance_id,actor_id,matter_id,storage_path,classification,purpose,content_sha256,ocr_language)
  VALUES(job.id,inst,(a->>'actor_id')::uuid,(a->>'matter_id')::uuid,job.storage_path,'SYNTHETIC','document_preparation',job.content_sha256,a->>'ocr_language')
  ON CONFLICT(id) DO NOTHING RETURNING * INTO source;
 IF source.id IS NOT NULL THEN
  INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after) VALUES(job.id,'office_received','user',jsonb_build_object('received',true));
 ELSE
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=job.id AND instance_id=inst AND actor_id=(a->>'actor_id')::uuid
   AND matter_id=(a->>'matter_id')::uuid AND content_sha256=job.content_sha256 AND (ocr_language IS NOT DISTINCT FROM (a->>'ocr_language')) AND storage_path=job.storage_path AND classification='SYNTHETIC';
  IF source.id IS NULL THEN RAISE EXCEPTION 'OFFICE_RECEIPT_CONFLICT' USING ERRCODE='PT409'; END IF;
 END IF;
 RETURN jsonb_build_object('source_id',job.id,'state',job.status);
END $$;
CREATE OR REPLACE FUNCTION public.beni_office_user_result(a jsonb) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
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
  SELECT jsonb_build_object('id',d.id,'document_type',d.document_type,'ocr_used',d.ocr_used,'ocr_confidence',d.ocr_confidence,'source_provenance',d.source_provenance)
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
CREATE OR REPLACE FUNCTION public.beni_office_operation(a jsonb) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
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
 IF source.id IS NULL OR NOT public.beni_office_actor(source.actor_id,source.matter_id)
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 result=jsonb_build_object('id',source.id,'instance_id',source.instance_id,'actor_id',source.actor_id,
  'matter_id',source.matter_id,'storage_path',source.storage_path,'content_sha256',source.content_sha256,'ocr_language',source.ocr_language,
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
ALTER FUNCTION public.beni_office_result(text,jsonb) OWNER TO beni_office_store;
ALTER FUNCTION public.beni_office_receive(jsonb) OWNER TO beni_office_store;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
