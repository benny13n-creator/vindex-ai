-- #10 REVIEW / DISPOSABLE LAB ONLY. No startup DDL or production application.
-- Canonical append-only audit remains the only writer; no credential columns.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
CREATE UNIQUE INDEX audit_output10_gmail_draft_once
 ON public.audit_immutable(user_id,action,resource_id)
 WHERE resource_type='matter_gmail_draft'
   AND action IN ('matter_gmail_draft_attempt','matter_gmail_draft_created','matter_gmail_draft_result');
-- Bind the newly created index definition in this same transaction. Never
-- adopt an unknown existing index or derive a baseline from an altered index.
DO $$
DECLARE signature text;
BEGIN
 SELECT 'output10-gmail-v1:'||encode(sha256(convert_to(pg_get_indexdef(
   'public.audit_output10_gmail_draft_once'::regclass),'UTF8')),'hex') INTO signature;
 EXECUTE 'COMMENT ON INDEX public.audit_output10_gmail_draft_once IS '||quote_literal(signature);
END $$;
CREATE FUNCTION public.matter_gmail_draft_ready(p_actor uuid,p_matter uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
 IF current_user<>'service_role' OR p_actor IS NULL OR NOT EXISTS(
  SELECT FROM public.predmeti WHERE id=p_matter AND user_id=p_actor AND brisanje_zapoceto IS NULL)
 THEN RAISE EXCEPTION 'OUTPUT10_GMAIL_CASE_DENIED' USING ERRCODE='42501'; END IF;
 RETURN EXISTS(SELECT FROM pg_index i
  WHERE i.indexrelid=to_regclass('public.audit_output10_gmail_draft_once')
    AND i.indrelid='public.audit_immutable'::regclass
    AND i.indisunique AND i.indisvalid AND i.indisready AND i.indimmediate
    AND i.indnkeyatts=3 AND i.indnatts=3 AND i.indexprs IS NULL AND i.indpred IS NOT NULL
    AND (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM unnest(i.indkey) WITH ORDINALITY k(attnum,ord)
      JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum)=ARRAY['user_id','action','resource_id']
    AND obj_description(i.indexrelid,'pg_class')='output10-gmail-v1:'||
      encode(sha256(convert_to(pg_get_indexdef(i.indexrelid),'UTF8')),'hex'));
END $$;
REVOKE ALL ON FUNCTION public.matter_gmail_draft_ready(uuid,uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.matter_gmail_draft_ready(uuid,uuid) TO service_role;
COMMIT;
