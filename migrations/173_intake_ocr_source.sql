-- LOCAL ADDITIVE PROPOSAL ONLY. Requires 073/074. No startup application.
-- A confirmed source policy and parsing metadata commit with the queued job,
-- audit and event. Legacy RPC/signature and existing NULL policies are preserved.
BEGIN;
ALTER TABLE public.intake_jobs ADD COLUMN ocr_language text
 CHECK (ocr_language IS NULL OR ocr_language IN ('eng','srp_latn+eng','srp+eng'));
CREATE FUNCTION public.enqueue_intake_job_with_source(
 p_source text,p_content_sha256 text,p_storage_path text,p_uploaded_by text,
 p_kancelarija_id text,p_idempotency_key text,
 p_ocr_language text,p_original_filename text,p_mime_type text
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE jid uuid; previous public.intake_jobs;
BEGIN
 IF p_ocr_language IS NOT NULL AND p_ocr_language NOT IN ('eng','srp_latn+eng','srp+eng') THEN
  RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='OCR_SOURCE_LANGUAGE_UNCONFIRMED';
 END IF;
 IF p_idempotency_key IS NULL OR p_idempotency_key='' THEN
  RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='SOURCE_RECEIPT_REQUIRED';
 END IF;
 INSERT INTO public.intake_jobs(source,content_sha256,storage_path,uploaded_by,
  kancelarija_id,idempotency_key,ocr_language,original_filename,mime_type)
 VALUES(p_source,p_content_sha256,p_storage_path,p_uploaded_by,p_kancelarija_id,
  p_idempotency_key,p_ocr_language,p_original_filename,p_mime_type)
 ON CONFLICT (idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING RETURNING id INTO jid;
 IF jid IS NULL THEN
  SELECT * INTO previous FROM public.intake_jobs WHERE idempotency_key=p_idempotency_key FOR SHARE;
  IF previous.id IS NULL OR previous.content_sha256 IS DISTINCT FROM p_content_sha256
   OR previous.uploaded_by IS DISTINCT FROM p_uploaded_by OR previous.source IS DISTINCT FROM p_source
   OR previous.kancelarija_id IS DISTINCT FROM p_kancelarija_id
   OR previous.ocr_language IS DISTINCT FROM p_ocr_language OR previous.mime_type IS DISTINCT FROM p_mime_type THEN
   RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='INTAKE_SOURCE_POLICY_CONFLICT';
  END IF;
  RETURN previous.id;
 END IF;
 INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after)
 VALUES(jid,'job_created','system',jsonb_build_object('status','received','source',p_source,'ocr_language',p_ocr_language));
 INSERT INTO public.events(event_type,user_id,payload)
 VALUES('DocumentJobEnqueued',p_uploaded_by,jsonb_build_object('intake_job_id',jid,'source',p_source));
 RETURN jid;
END $$;
REVOKE ALL ON FUNCTION public.enqueue_intake_job_with_source(text,text,text,text,text,text,text,text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_intake_job_with_source(text,text,text,text,text,text,text,text,text) TO service_role;
COMMIT;
