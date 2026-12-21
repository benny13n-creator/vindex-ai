-- Local review proposal; one unfinished input per actor. No case creation.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
CREATE TABLE public.intake_drafts (
 user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
 version bigint NOT NULL DEFAULT 0 CHECK(version>=0),
 content jsonb NOT NULL DEFAULT '{"fields":{},"jobs":[]}'::jsonb
   CHECK(jsonb_typeof(content)='object' AND octet_length(content::text)<=24000),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE public.intake_drafts ENABLE ROW LEVEL SECURITY;
CREATE POLICY intake_draft_owner ON public.intake_drafts FOR SELECT TO authenticated USING(user_id=auth.uid());
REVOKE ALL ON public.intake_drafts FROM PUBLIC,anon,authenticated,service_role;
GRANT SELECT ON public.intake_drafts TO authenticated;
GRANT SELECT,INSERT,UPDATE ON public.intake_drafts TO service_role;
CREATE FUNCTION public.intake_draft(p_actor uuid,p_expected bigint DEFAULT NULL,p_content jsonb DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE r public.intake_drafts; j text;
BEGIN
 IF p_actor IS NULL THEN RAISE EXCEPTION USING ERRCODE='P0002',MESSAGE='INTAKE_DRAFT_UNAVAILABLE'; END IF;
 IF p_content IS NOT NULL THEN
  IF p_expected IS NULL OR p_expected<0 OR jsonb_typeof(p_content)<>'object'
   OR p_content-'fields'-'jobs'<>'{}'::jsonb OR NOT(p_content?'fields' AND p_content?'jobs')
   OR jsonb_typeof(p_content->'fields')<>'object' OR jsonb_typeof(p_content->'jobs')<>'array'
   OR jsonb_array_length(p_content->'jobs')>50 OR octet_length(p_content::text)>24000
   THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='INVALID_INTAKE_DRAFT'; END IF;
  IF EXISTS(SELECT FROM jsonb_each(p_content->'fields') x WHERE x.key NOT IN
   ('nov-naziv','nov-tip','nov-opis','npo-opis','nov-tax-postupak','nov-tax-oblast','nov-tax-zahtev','nov-tax-faza','nov-tax-nasa_stranka_ime','nov-tax-nasa_stranka_uloga')
   OR jsonb_typeof(x.value)<>'string' OR length(x.value#>>'{}')>4000)
   THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='INVALID_INTAKE_DRAFT_FIELD'; END IF;
  FOR j IN SELECT jsonb_array_elements_text(p_content->'jobs') LOOP
   IF NOT EXISTS(SELECT FROM public.intake_jobs q WHERE q.id=j::uuid AND q.uploaded_by=p_actor::text
    AND (q.predmet_id IS NULL OR EXISTS(SELECT FROM public.predmeti p WHERE p.id::text=q.predmet_id AND p.user_id=p_actor AND p.brisanje_zapoceto IS NULL)))
   THEN RAISE EXCEPTION USING ERRCODE='P0002',MESSAGE='INTAKE_DRAFT_UNAVAILABLE'; END IF;
  END LOOP;
  INSERT INTO public.intake_drafts(user_id) VALUES(p_actor) ON CONFLICT DO NOTHING;
  SELECT * INTO r FROM public.intake_drafts WHERE user_id=p_actor FOR UPDATE;
  IF r.version>0 AND r.content=p_content THEN
   RETURN jsonb_build_object('ok',true,'version',r.version,'saved',r.content,'replayed',true);
  END IF;
  IF r.version<>p_expected THEN RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='INTAKE_DRAFT_CHANGED'; END IF;
  UPDATE public.intake_drafts SET content=p_content,version=version+1,updated_at=clock_timestamp()
   WHERE user_id=p_actor RETURNING * INTO r;
 ELSE
  SELECT * INTO r FROM public.intake_drafts WHERE user_id=p_actor;
 END IF;
 RETURN jsonb_build_object('ok',true,'version',coalesce(r.version,0),'saved',CASE WHEN r.version>0 THEN r.content ELSE NULL END);
END $$;
REVOKE ALL ON FUNCTION public.intake_draft(uuid,bigint,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.intake_draft(uuid,bigint,jsonb) TO service_role;
COMMIT;
