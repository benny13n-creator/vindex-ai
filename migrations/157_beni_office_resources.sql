-- S02 resource candidate; requires156 and existing office/matter/intake/Storage schema.
-- Only new scoped roles receive these permissions. Legacy user policies stay.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regclass('public.beni_processing_sources') IS NOT NULL OR to_regprocedure('public.beni_office_resource(text,jsonb)') IS NOT NULL THEN
   RAISE EXCEPTION 'BENI_OFFICE_RESOURCE_SCHEMA_REQUIRES_MANIFEST_REVIEW';
 END IF;
END $$;
DO $$ BEGIN EXECUTE format('GRANT beni_office_store TO %I',current_user); END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
-- The existing operator's bounded metadata helper reads only this role map.
-- The worker/control roles still have no direct SELECT on it.
DO $$ BEGIN
 EXECUTE format('GRANT SELECT ON public.beni_office_credentials,public.beni_office_instances TO %I',current_user);
 EXECUTE format('GRANT EXECUTE ON FUNCTION public.beni_office_caller() TO %I',current_user);
END $$;
CREATE TABLE public.beni_processing_sources(
 id uuid PRIMARY KEY REFERENCES public.intake_jobs(id), instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 actor_id uuid NOT NULL, matter_id uuid NOT NULL, storage_path text NOT NULL UNIQUE,
 classification text NOT NULL CHECK(classification IN ('SYNTHETIC','UNKNOWN','FORMALLY_CLASSIFIED')),
 purpose text NOT NULL CHECK(purpose='document_preparation'), content_sha256 text NOT NULL CHECK(length(content_sha256)=64)
);
ALTER TABLE public.beni_processing_sources OWNER TO beni_office_store;
ALTER TABLE public.beni_processing_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_processing_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_sources ON public.beni_processing_sources TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
REVOKE ALL ON public.beni_processing_sources FROM PUBLIC,anon,authenticated,service_role;
GRANT SELECT ON public.intake_jobs TO beni_office_store;
CREATE POLICY beni_office_store_job_metadata ON public.intake_jobs FOR SELECT TO beni_office_store
 USING(kancelarija_id=(SELECT kancelarija_id::text FROM public.beni_office_instances WHERE id=public.beni_office_instance()));

-- Bounded metadata-only helper: mirror current owner/active delegation contract.
-- No source name/text is selected. Failure remains an error, never solo fallback.
CREATE FUNCTION public.beni_office_actor(actor uuid,matter uuid) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE office uuid; owner_uid text;
BEGIN
 SELECT i.kancelarija_id INTO office FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller();
 IF office IS NULL THEN RETURN false; END IF;
 IF NOT (EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=actor::text)
   OR EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=actor::text AND lower(status) IN ('active','aktivan'))) THEN RETURN false; END IF;
 SELECT user_id INTO owner_uid FROM public.predmeti WHERE id=matter AND brisanje_zapoceto IS NULL;
 IF owner_uid IS NULL THEN RETURN false; END IF;
 IF NOT (EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=owner_uid)
   OR EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=owner_uid AND lower(status) IN ('active','aktivan'))) THEN RETURN false; END IF;
 RETURN owner_uid=actor::text OR EXISTS(SELECT FROM public.predmet_delegiranja WHERE predmet_id=matter AND na_user_id=actor AND status='aktivno');
END $$;
REVOKE ALL ON FUNCTION public.beni_office_actor(uuid,uuid) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_actor(uuid,uuid) TO beni_office_store;

CREATE FUNCTION public.beni_office_allowed(source uuid,op text,target text DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s JOIN public.beni_processing_mandates m
  ON m.source_id=s.id AND m.actor_id=s.actor_id AND m.matter_id=s.matter_id AND m.instance_id=s.instance_id
  WHERE s.id=source AND s.instance_id=public.beni_office_instance()
   AND s.classification='SYNTHETIC' AND s.purpose='document_preparation'
   AND m.classification=s.classification AND m.purpose=s.purpose AND m.active AND m.expires_at>clock_timestamp()
   AND op=ANY(m.operations) AND (target IS NULL OR m.destinations->>op=target)
   AND public.beni_office_actor(s.actor_id,s.matter_id))
$$;
ALTER FUNCTION public.beni_office_allowed(uuid,text,text) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_allowed(uuid,text,text) FROM PUBLIC,anon,authenticated,service_role;

CREATE FUNCTION public.beni_office_resource(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; office uuid; kind text; source public.beni_processing_sources; job public.intake_jobs;
BEGIN
 SELECT c.instance_id,i.kancelarija_id,c.kind INTO inst,office,kind FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller();
 IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_IDENTITY_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF action='identity' AND a='{}'::jsonb THEN RETURN jsonb_build_object('instance_id',inst,'office_id',office,'kind',kind); END IF;
 IF action='actor_access' AND a-ARRAY['actor_id','matter_id']='{}'::jsonb THEN
  RETURN to_jsonb(public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid));
 END IF;
 IF action='register' AND kind='control' AND a-ARRAY['id','actor_id','matter_id','classification']='{}'::jsonb THEN
  IF NOT public.beni_office_actor((a->>'actor_id')::uuid,(a->>'matter_id')::uuid) THEN RAISE EXCEPTION 'OFFICE_SOURCE_UNAVAILABLE' USING ERRCODE='42501'; END IF;
  SELECT * INTO job FROM public.intake_jobs WHERE id=(a->>'id')::uuid;
  IF job.id IS NULL OR job.kancelarija_id IS DISTINCT FROM office::text OR NOT public.beni_office_actor(job.uploaded_by::uuid,(a->>'matter_id')::uuid)
    OR (job.predmet_id IS NOT NULL AND job.predmet_id<>(a->>'matter_id')) OR job.storage_path NOT LIKE 'beni-office/'||inst::text||'/%'
    THEN RAISE EXCEPTION 'OFFICE_SOURCE_UNAVAILABLE' USING ERRCODE='42501'; END IF;
  INSERT INTO public.beni_processing_sources VALUES(job.id,inst,(a->>'actor_id')::uuid,(a->>'matter_id')::uuid,job.storage_path,a->>'classification','document_preparation',job.content_sha256)
   ON CONFLICT(id) DO NOTHING;
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=job.id AND instance_id=inst;
  IF source.id IS NULL OR source.actor_id<>(a->>'actor_id')::uuid OR source.matter_id<>(a->>'matter_id')::uuid OR source.classification<>a->>'classification' THEN RAISE EXCEPTION 'OFFICE_SOURCE_CONFLICT'; END IF;
  RETURN jsonb_build_object('registered',true);
 END IF;
 IF action='authorize' AND a-ARRAY['id','operation','destination']='{}'::jsonb THEN
  IF NOT public.beni_office_allowed((a->>'id')::uuid,a->>'operation',a->>'destination') THEN RAISE EXCEPTION 'OFFICE_PROCESSING_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO source FROM public.beni_processing_sources WHERE id=(a->>'id')::uuid AND instance_id=inst;
  RETURN to_jsonb(source);
 END IF;
 RAISE EXCEPTION 'OFFICE_OPERATION_DENIED' USING ERRCODE='42501';
END $$;
-- Resource access runs as the non-login, forced-RLS store owner. Only the
-- bounded actor helper above reads existing office/matter authorization data.
ALTER FUNCTION public.beni_office_resource(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_resource(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_resource(text,jsonb) TO beni_office_control,beni_office_worker;

CREATE FUNCTION public.beni_office_storage_allowed(bucket text,path text,control_write boolean DEFAULT false) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; kind text; sid uuid;
BEGIN
 SELECT instance_id,c.kind INTO inst,kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF inst IS NULL OR bucket<>'intake-dokumenti' THEN RETURN false; END IF;
 IF control_write AND kind='control' THEN RETURN path LIKE 'beni-office/'||inst::text||'/%'; END IF;
 SELECT id INTO sid FROM public.beni_processing_sources WHERE instance_id=inst AND storage_path=path;
 RETURN sid IS NOT NULL AND public.beni_office_allowed(sid,'source_bytes');
END $$;
ALTER FUNCTION public.beni_office_storage_allowed(text,text,boolean) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_storage_allowed(text,text,boolean) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_storage_allowed(text,text,boolean),public.beni_office_allowed(uuid,text,text) TO beni_office_control,beni_office_worker;
GRANT USAGE ON SCHEMA storage TO beni_office_control,beni_office_worker;
GRANT SELECT ON storage.objects,storage.buckets TO beni_office_control,beni_office_worker;
GRANT INSERT ON storage.objects TO beni_office_control;
CREATE POLICY beni_office_object_read ON storage.objects FOR SELECT TO beni_office_control,beni_office_worker
 USING(public.beni_office_storage_allowed(bucket_id,name));
CREATE POLICY beni_office_object_read_bound ON storage.objects AS RESTRICTIVE FOR SELECT TO beni_office_control,beni_office_worker
 USING(public.beni_office_storage_allowed(bucket_id,name));
CREATE POLICY beni_office_object_upload ON storage.objects FOR INSERT TO beni_office_control
 WITH CHECK(public.beni_office_storage_allowed(bucket_id,name,true));
CREATE POLICY beni_office_object_upload_bound ON storage.objects AS RESTRICTIVE FOR INSERT TO beni_office_control
 WITH CHECK(public.beni_office_storage_allowed(bucket_id,name,true));
CREATE POLICY beni_office_bucket_read ON storage.buckets FOR SELECT TO beni_office_control,beni_office_worker USING(id='intake-dokumenti');
GRANT SELECT ON public.intake_jobs TO beni_office_worker;
CREATE POLICY beni_office_job_read ON public.intake_jobs FOR SELECT TO beni_office_worker USING(public.beni_office_allowed(id,'source_metadata'));
CREATE POLICY beni_office_job_read_bound ON public.intake_jobs AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(public.beni_office_allowed(id,'source_metadata'));
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
