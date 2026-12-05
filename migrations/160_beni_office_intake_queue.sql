-- One protected slice of the EXISTING intake_jobs queue. No second queue.
-- LAB candidate only. Old jobs are not adopted/backfilled automatically.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_queue(text,jsonb)') IS NOT NULL
  OR EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.intake_jobs'::regclass AND attname='beni_office_instance_id' AND NOT attisdropped)
  OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure)<>'d0911984218618ee4b35c00fa6c95887'
  OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_allowed(uuid,text,text)'::regprocedure)<>'693c0673afb79d135a27b44cc0353b50'
  OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure)<>current_user
  OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='public.beni_office_allowed(uuid,text,text)'::regprocedure)<>'beni_office_store'
 THEN RAISE EXCEPTION 'OFFICE_QUEUE_SCHEMA_REQUIRES_MANIFEST_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
ALTER TABLE public.intake_jobs ADD COLUMN beni_office_instance_id uuid REFERENCES public.beni_office_instances(id);
ALTER TABLE public.beni_processing_sources
 ADD COLUMN admitted_mandate_id uuid REFERENCES public.beni_processing_mandates(id),
 ADD COLUMN admitted_revision bigint,
 ADD COLUMN lease_revision bigint NOT NULL DEFAULT 0,
 ADD COLUMN lease_role name,
 ADD COLUMN lease_until timestamptz,
 ADD COLUMN finished_lease_revision bigint;
DO $$ BEGIN EXECUTE format('GRANT SELECT ON public.beni_processing_sources TO %I',current_user); END $$;

-- The historical claim function keeps its signature, owner and ACL. Its
-- single extra exclusion is evaluated BEFORE locking/updating a candidate.
CREATE OR REPLACE FUNCTION public.claim_intake_job(p_from_status text,p_to_status text)
RETURNS SETOF public.intake_jobs LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 RETURN QUERY UPDATE public.intake_jobs SET status=p_to_status,claimed_at=now()
 WHERE id=(SELECT j.id FROM public.intake_jobs j WHERE j.status=p_from_status
  AND (j.next_retry_at IS NULL OR j.next_retry_at<=now())
  AND j.beni_office_instance_id IS NULL AND j.storage_path NOT LIKE 'beni-office/%'
  AND coalesce(j.idempotency_key,'') NOT LIKE 'office:%'
  AND NOT EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.id=j.id)
  ORDER BY j.created_at FOR UPDATE OF j SKIP LOCKED LIMIT 1) RETURNING *;
END $$;

-- Keep the canonical147 service-only legacy execution boundary explicit.
REVOKE ALL ON FUNCTION public.claim_intake_job(text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.claim_intake_job(text,text) TO service_role;

-- Bounded metadata guard must see a protected binding even for the unbound
-- legacy role. Its existing operator owner does not return any source content.
CREATE FUNCTION public.beni_office_job_fence() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE job public.intake_jobs; source public.beni_processing_sources; inst uuid; kind text;
BEGIN
 IF TG_OP='DELETE' THEN job=OLD; ELSE job=NEW; END IF;
 IF public.beni_office_caller()=current_user THEN
  IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
 END IF;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=job.id;
 IF source.id IS NULL AND job.beni_office_instance_id IS NULL AND job.storage_path NOT LIKE 'beni-office/%'
  AND coalesce(job.idempotency_key,'') NOT LIKE 'office:%' THEN
  IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
 END IF;
 SELECT instance_id,c.kind INTO inst,kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF TG_OP='INSERT' AND source.id IS NULL AND kind='control' AND job.beni_office_instance_id=inst
  AND job.storage_path LIKE 'beni-office/'||inst::text||'/%'
  AND job.kancelarija_id=(SELECT kancelarija_id::text FROM public.beni_office_instances WHERE id=inst)
  AND public.beni_office_actor(job.uploaded_by::uuid,job.predmet_id::uuid) THEN RETURN NEW; END IF;
 IF source.id IS NULL OR inst IS DISTINCT FROM source.instance_id OR kind NOT IN ('worker','control') OR TG_OP='DELETE'
  THEN RAISE EXCEPTION 'OFFICE_PROTECTED_JOB' USING ERRCODE='42501'; END IF;
 IF TG_OP='UPDATE' AND (NEW.storage_path,NEW.content_sha256,NEW.uploaded_by,NEW.kancelarija_id,NEW.predmet_id,NEW.original_filename,NEW.mime_type)
   IS DISTINCT FROM (OLD.storage_path,OLD.content_sha256,OLD.uploaded_by,OLD.kancelarija_id,OLD.predmet_id,OLD.original_filename,OLD.mime_type)
  THEN RAISE EXCEPTION 'OFFICE_SOURCE_IMMUTABLE' USING ERRCODE='42501'; END IF;
 IF NEW.beni_office_instance_id IS DISTINCT FROM source.instance_id
  THEN RAISE EXCEPTION 'OFFICE_BINDING_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_job_fence() FROM PUBLIC,anon,authenticated,service_role;
CREATE TRIGGER beni_office_job_fence BEFORE INSERT OR UPDATE OR DELETE ON public.intake_jobs
 FOR EACH ROW EXECUTE FUNCTION public.beni_office_job_fence();

CREATE OR REPLACE FUNCTION public.beni_office_allowed(source uuid,op text,target text DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s JOIN public.beni_processing_mandates m
  ON m.source_id=s.id AND m.actor_id=s.actor_id AND m.matter_id=s.matter_id AND m.instance_id=s.instance_id
  WHERE s.id=source AND s.instance_id=public.beni_office_instance()
   AND s.classification='SYNTHETIC' AND s.purpose='document_preparation'
   AND m.classification=s.classification AND m.purpose=s.purpose AND m.active AND m.expires_at>clock_timestamp()
   AND (s.admitted_mandate_id IS NULL OR (s.admitted_mandate_id=m.id AND s.admitted_revision=m.revision))
   AND op=ANY(m.operations) AND (target IS NULL OR m.destinations->>op=target)
   AND public.beni_office_actor(s.actor_id,s.matter_id))
$$;

REVOKE ALL ON FUNCTION public.beni_office_allowed(uuid,text,text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_allowed(uuid,text,text) TO beni_office_control,beni_office_worker;

GRANT INSERT,UPDATE ON public.intake_jobs TO beni_office_store;
CREATE POLICY beni_office_store_job_insert ON public.intake_jobs FOR INSERT TO beni_office_store
 WITH CHECK(beni_office_instance_id=public.beni_office_instance());
CREATE POLICY beni_office_store_job_update ON public.intake_jobs FOR UPDATE TO beni_office_store
 USING(EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.id=intake_jobs.id AND s.instance_id=public.beni_office_instance()))
 WITH CHECK(beni_office_instance_id=public.beni_office_instance());
GRANT INSERT ON public.intake_audit_log TO beni_office_store;
CREATE POLICY beni_office_store_audit ON public.intake_audit_log FOR INSERT TO beni_office_store
 WITH CHECK(EXISTS(SELECT FROM public.beni_processing_sources s WHERE s.id=intake_job_id AND s.instance_id=public.beni_office_instance()));

CREATE FUNCTION public.beni_office_receive(a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; office uuid; job public.intake_jobs; source public.beni_processing_sources; event_key text;
BEGIN
 SELECT c.instance_id,i.kancelarija_id INTO inst,office FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller() AND c.kind='control';
 IF inst IS NULL OR a-ARRAY['source_id','event_id','actor_id','matter_id','content_sha256','storage_path','classification']<>'{}'::jsonb
  OR a->>'classification' IS DISTINCT FROM 'SYNTHETIC' OR coalesce(a->>'content_sha256','')!~'^[0-9a-f]{64}$'
  OR a->>'storage_path' NOT LIKE 'beni-office/'||inst::text||'/%'
  OR NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid)
  THEN RAISE EXCEPTION 'OFFICE_RECEIPT_DENIED' USING ERRCODE='42501'; END IF;
 event_key='office:'||inst::text||':'||(a->>'event_id')::uuid::text;
 INSERT INTO public.intake_jobs(id,source,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id,idempotency_key,beni_office_instance_id,mime_type)
  VALUES((a->>'source_id')::uuid,'api',a->>'content_sha256',a->>'storage_path',a->>'actor_id',office::text,a->>'matter_id',event_key,inst,'text/plain')
  ON CONFLICT(idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING;
 SELECT * INTO job FROM public.intake_jobs WHERE idempotency_key=event_key;
 IF job.id IS NULL OR job.id<>(a->>'source_id')::uuid OR job.content_sha256<>a->>'content_sha256' OR job.uploaded_by<>a->>'actor_id'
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

CREATE FUNCTION public.beni_office_queue(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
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
  IF a-ARRAY['lease_seconds']<>'{}'::jsonb THEN RAISE EXCEPTION 'OFFICE_QUEUE_INVALID'; END IF;
  duration=coalesce((a->>'lease_seconds')::int,300);
  IF duration<1 OR duration>300 THEN RAISE EXCEPTION 'OFFICE_LEASE_INVALID'; END IF;
  SELECT j.* INTO job FROM public.intake_jobs j JOIN public.beni_processing_sources s ON s.id=j.id
   WHERE s.instance_id=inst AND s.admitted_mandate_id IS NOT NULL AND j.status='received'
    AND (j.next_retry_at IS NULL OR j.next_retry_at<=clock_timestamp()) AND j.attempts<j.max_attempts
    AND public.beni_office_allowed(j.id,'source_metadata')
   ORDER BY j.created_at FOR UPDATE OF s SKIP LOCKED LIMIT 1;
  IF job.id IS NULL THEN RETURN NULL; END IF;
  UPDATE public.beni_processing_sources SET lease_revision=lease_revision+1,lease_role=public.beni_office_caller(),
   lease_until=clock_timestamp()+make_interval(secs=>duration) WHERE id=job.id RETURNING * INTO source;
  UPDATE public.intake_jobs SET status='preprocessing',claimed_at=clock_timestamp(),beni_office_instance_id=inst WHERE id=job.id;
  RETURN jsonb_build_object('job_id',job.id,'source_id',job.id,'mandate_id',source.admitted_mandate_id,'revision',source.admitted_revision,
   'lease_revision',source.lease_revision,'lease_until',source.lease_until,'actor_id',source.actor_id,'matter_id',source.matter_id,
   'attempts',job.attempts,'max_attempts',job.max_attempts);
 END IF;
 IF action='reap' AND a='{}'::jsonb THEN
  FOR job IN SELECT j.* FROM public.intake_jobs j JOIN public.beni_processing_sources s ON s.id=j.id
   WHERE s.instance_id=inst AND s.lease_until<clock_timestamp() AND j.status IN ('preprocessing','classifying','extracting','matching','dedup_check')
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
ALTER FUNCTION public.beni_office_queue(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_queue(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_queue(text,jsonb) TO beni_office_control,beni_office_worker;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
