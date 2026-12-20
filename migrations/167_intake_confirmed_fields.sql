-- LOCAL REVIEW PROPOSAL. No startup application. Requires 073/074/015/094/095.
-- Field decision and business write commit together. A conflict needs consent.
BEGIN;
ALTER TABLE public.predmeti ADD COLUMN sud_naziv text;
CREATE TABLE public.intake_field_applications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id uuid NOT NULL REFERENCES public.intake_jobs(id) ON DELETE CASCADE,
    predmet_id uuid NOT NULL REFERENCES public.predmeti(id) ON DELETE CASCADE,
    actor_id uuid NOT NULL REFERENCES auth.users(id),
    source_hash text NOT NULL,
    confirmed jsonb NOT NULL,
    provenance jsonb NOT NULL,
    before_values jsonb NOT NULL,
    after_values jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (job_id, confirmed)
);
ALTER TABLE public.intake_field_applications ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.intake_field_applications FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT ON public.intake_field_applications TO authenticated;
GRANT SELECT, INSERT ON public.intake_field_applications TO service_role;
CREATE POLICY intake_fields_owner_read ON public.intake_field_applications
 FOR SELECT TO authenticated USING (actor_id = (SELECT auth.uid()) AND EXISTS (
    SELECT 1 FROM public.predmeti p WHERE p.id = predmet_id AND p.user_id = (SELECT auth.uid())
    AND p.brisanje_zapoceto IS NULL));

-- Serbian amounts only: a foreign currency, range or ambiguous string needs
-- correction. No exchange rate, inferred amount or floating point arithmetic.
CREATE FUNCTION public.intake_rsd_decimal(raw text) RETURNS text
 LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE v text := regexp_replace(btrim(raw), '\s*(RSD|dinara|din\.?|динара|дин\.?)\s*$', '', 'i');
BEGIN
 IF v ~ '^\d{1,3}(\.\d{3})+(,\d{1,2})?$' THEN v := replace(v,'.','');
 ELSIF v !~ '^\d+([,.]\d{1,2})?$' THEN
   RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='INVALID_RSD_AMOUNT';
 END IF;
 RETURN replace(v,',','.')::numeric(18,2)::text;
END $$;
REVOKE ALL ON FUNCTION public.intake_rsd_decimal(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.intake_rsd_decimal(text) TO service_role;

CREATE FUNCTION public.apply_intake_fields(p_actor uuid, p_job uuid,
 p_expected jsonb DEFAULT NULL, p_confirmed jsonb DEFAULT NULL, p_replace text[] DEFAULT '{}')
 RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE j public.intake_jobs; p public.predmeti; e record; item jsonb;
 snap jsonb := '[]'; origins jsonb := '[]'; current_values jsonb; changes jsonb := '{}';
 all_reviewed jsonb := '[]'; field_name text; raw text; val text; receipt public.intake_field_applications;
BEGIN
 -- Short transaction; lock order job -> matter -> entities. A concurrent
 -- correction cannot race a confirmed snapshot. No external calls here.
 SELECT * INTO j FROM public.intake_jobs WHERE id=p_job AND uploaded_by=p_actor::text FOR UPDATE;
 IF NOT FOUND OR j.predmet_id IS NULL OR j.assimilation_complete IS NOT TRUE OR j.status!='completed' THEN
   RAISE EXCEPTION USING ERRCODE='P0002', MESSAGE='JOB_NOT_ATTACHED';
 END IF;
 SELECT * INTO p FROM public.predmeti WHERE id::text=j.predmet_id AND user_id=p_actor
   AND brisanje_zapoceto IS NULL FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0002', MESSAGE='MATTER_NOT_AVAILABLE'; END IF;
 current_values := jsonb_build_object('broj_predmeta',p.broj_predmeta,'tuzilac',p.tuzilac,
   'tuzeni',p.tuzeni,'sud_naziv',p.sud_naziv,'vrednost_spora',p.vrednost_spora);
 IF p_expected IS NOT NULL AND (p_confirmed IS NULL OR jsonb_typeof(p_confirmed)!='array'
   OR jsonb_array_length(p_confirmed) NOT BETWEEN 1 AND 5) THEN
   RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='INVALID_CONFIRMATION'; END IF;
 FOR e IN SELECT x.*, d.intake_job_id FROM public.extracted_entities x
   JOIN public.intake_documents d ON d.id=x.document_id
   WHERE d.intake_job_id=p_job ORDER BY x.id FOR UPDATE OF x
 LOOP
   field_name := CASE e.entity_type WHEN 'case_number' THEN 'broj_predmeta'
     WHEN 'plaintiff' THEN 'tuzilac' WHEN 'defendant' THEN 'tuzeni'
     WHEN 'court' THEN 'sud_naziv' WHEN 'amount' THEN 'vrednost_spora' END;
   raw := coalesce(nullif(e.corrected_value,''),e.value);
   IF field_name IS NULL OR e.reviewed IS NOT TRUE OR raw IS NULL OR btrim(raw)='' THEN CONTINUE; END IF;
   item := jsonb_build_object('id',e.id,'raw',raw);
   all_reviewed := all_reviewed || jsonb_build_array(item || jsonb_build_object('field',field_name));
   IF p_expected IS NULL OR NOT p_confirmed @> jsonb_build_array(item) THEN CONTINUE; END IF;
   IF changes ? field_name THEN RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='CONFLICTING_ENTITIES'; END IF;
   IF length(raw)>300 OR raw ~ '[[:cntrl:]<>]' THEN RAISE EXCEPTION USING ERRCODE='22023',MESSAGE='INVALID_FIELD'; END IF;
   val := CASE WHEN field_name='vrednost_spora' THEN public.intake_rsd_decimal(raw) ELSE btrim(raw) END;
   changes := changes || jsonb_build_object(field_name,val);
   snap := snap || jsonb_build_array(item);
   origins := origins || jsonb_build_array(jsonb_build_object('entity_id',e.id,'document_id',e.document_id,
     'original_value',e.value,'confirmed_value',raw,'field',field_name));
 END LOOP;
 IF p_expected IS NULL THEN RETURN jsonb_build_object('ok',true,'predmet_id',p.id,
   'current',current_values,'source_hash',j.content_sha256,'reviewed',all_reviewed); END IF;
 IF p_expected->>'_source_hash' IS DISTINCT FROM j.content_sha256 THEN
   RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='SOURCE_VERSION_CHANGED'; END IF;
 IF jsonb_array_length(snap)!=jsonb_array_length(p_confirmed) THEN
   RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='ENTITY_SNAPSHOT_CHANGED'; END IF;
 SELECT * INTO receipt FROM public.intake_field_applications WHERE job_id=p_job AND confirmed=snap;
 IF FOUND THEN
   IF receipt.source_hash IS DISTINCT FROM j.content_sha256 OR receipt.actor_id IS DISTINCT FROM p_actor
     OR receipt.predmet_id IS DISTINCT FROM p.id THEN
     RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='SOURCE_VERSION_CHANGED'; END IF;
   RETURN jsonb_build_object('ok',true,'replayed',true,'decision_id',receipt.id,
     'predmet_id',receipt.predmet_id,'values',receipt.after_values);
 END IF;
 -- Selected columns only: unrelated manual edits remain untouched.
 FOR field_name,val IN SELECT key,value FROM jsonb_each_text(changes) LOOP
   IF NOT p_expected ? field_name OR p_expected->field_name IS DISTINCT FROM current_values->field_name THEN
     RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='MATTER_SNAPSHOT_CHANGED'; END IF;
   IF coalesce(current_values->>field_name,'') NOT IN ('',val) AND NOT field_name=ANY(coalesce(p_replace,'{}')) THEN
     RETURN jsonb_build_object('ok',true,'conflict',true,'current',current_values,'proposed',changes);
   END IF;
 END LOOP;
 UPDATE public.predmeti SET
   broj_predmeta=CASE WHEN changes?'broj_predmeta' THEN changes->>'broj_predmeta' ELSE broj_predmeta END,
   tuzilac=CASE WHEN changes?'tuzilac' THEN changes->>'tuzilac' ELSE tuzilac END,
   tuzeni=CASE WHEN changes?'tuzeni' THEN changes->>'tuzeni' ELSE tuzeni END,
   sud_naziv=CASE WHEN changes?'sud_naziv' THEN changes->>'sud_naziv' ELSE sud_naziv END,
   vrednost_spora=CASE WHEN changes?'vrednost_spora' THEN changes->>'vrednost_spora' ELSE vrednost_spora END,
   updated_at=now() WHERE id=p.id;
 INSERT INTO public.intake_field_applications(job_id,predmet_id,actor_id,source_hash,confirmed,provenance,before_values,after_values)
   VALUES(p_job,p.id,p_actor,j.content_sha256,snap,origins,current_values,current_values||changes) RETURNING * INTO receipt;
 RETURN jsonb_build_object('ok',true,'replayed',false,'decision_id',receipt.id,'predmet_id',p.id,'values',receipt.after_values);
END $$;
REVOKE ALL ON FUNCTION public.apply_intake_fields(uuid,uuid,jsonb,jsonb,text[]) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.apply_intake_fields(uuid,uuid,jsonb,jsonb,text[]) TO service_role;
COMMIT;
