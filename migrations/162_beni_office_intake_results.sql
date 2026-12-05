-- Existing intake result tables, fenced RPC only. LAB candidate, no auto-DDL.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ DECLARE t text; BEGIN
 IF to_regprocedure('public.beni_office_result(text,jsonb)') IS NOT NULL THEN RAISE EXCEPTION 'OFFICE_RESULT_SCHEMA_REQUIRES_REVIEW'; END IF;
 FOREACH t IN ARRAY ARRAY['intake_documents','extracted_entities','intake_review_queue','intake_processing_outcomes'] LOOP
  IF has_table_privilege('beni_office_worker','public.'||t,'INSERT,UPDATE,DELETE') THEN RAISE EXCEPTION 'OFFICE_DIRECT_RESULT_WRITE_REQUIRES_REVIEW'; END IF;
 END LOOP;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
ALTER TABLE public.beni_processing_sources ADD COLUMN result_document_id uuid REFERENCES public.intake_documents(id),
 ADD COLUMN result_outcome_id uuid REFERENCES public.intake_processing_outcomes(id),ADD COLUMN result_entities_digest text;
GRANT SELECT,INSERT,DELETE ON public.intake_documents,public.extracted_entities,public.intake_review_queue,public.intake_processing_outcomes TO beni_office_store;
CREATE POLICY beni_office_store_result ON public.intake_documents TO beni_office_store USING(public.beni_office_result_read(intake_job_id)) WITH CHECK(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_store_result ON public.intake_review_queue TO beni_office_store USING(public.beni_office_result_read(intake_job_id)) WITH CHECK(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_store_result ON public.intake_processing_outcomes TO beni_office_store USING(public.beni_office_result_read(intake_job_id)) WITH CHECK(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_store_result ON public.extracted_entities TO beni_office_store USING(EXISTS(SELECT FROM public.intake_documents d WHERE d.id=document_id AND public.beni_office_result_read(d.intake_job_id))) WITH CHECK(EXISTS(SELECT FROM public.intake_documents d WHERE d.id=document_id AND public.beni_office_result_read(d.intake_job_id)));
CREATE FUNCTION public.beni_office_result(action text,a jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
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
  IF p-ARRAY['document_type','classification_confidence','classification_method','ocr_confidence','ocr_used','suggested_filename']<>'{}'::jsonb
  THEN RAISE EXCEPTION 'OFFICE_RESULT_PAYLOAD_DENIED'; END IF;
  IF source.result_document_id IS NULL THEN
   IF EXISTS(SELECT FROM public.intake_documents WHERE intake_job_id=source.id) THEN RAISE EXCEPTION 'OFFICE_EXISTING_RESULT_REQUIRES_REVIEW' USING ERRCODE='PT409'; END IF;
   INSERT INTO public.intake_documents(intake_job_id,document_type,classification_confidence,classification_method,ocr_confidence,ocr_used,suggested_filename)
    VALUES(source.id,p->>'document_type',(p->>'classification_confidence')::numeric,p->>'classification_method',
     (p->>'ocr_confidence')::numeric,(p->>'ocr_used')::boolean,p->>'suggested_filename') RETURNING * INTO doc;
   UPDATE public.beni_processing_sources SET result_document_id=doc.id WHERE id=source.id;
  ELSE SELECT * INTO doc FROM public.intake_documents WHERE id=source.result_document_id AND intake_job_id=source.id;
   IF (doc.document_type,doc.classification_confidence,doc.classification_method,doc.ocr_confidence,doc.ocr_used,doc.suggested_filename)
    IS DISTINCT FROM (p->>'document_type',(p->>'classification_confidence')::numeric,p->>'classification_method',(p->>'ocr_confidence')::numeric,(p->>'ocr_used')::boolean,p->>'suggested_filename')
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
ALTER FUNCTION public.beni_office_result(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_result(text,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_result(text,jsonb) TO beni_office_worker;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
