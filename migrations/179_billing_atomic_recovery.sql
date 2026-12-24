-- REVIEW/LAB ONLY. No startup or production application.
-- Ordinary invoices remain drafts; no #10 activation or new authority.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
LOCK TABLE public.fakture,public.billing_entries IN SHARE ROW EXCLUSIVE MODE;
DO $$
DECLARE p pg_proc;
BEGIN
 PERFORM is_proforma,datum_dospeca,output10_key,output10_request,output10_snapshot FROM public.fakture LIMIT 0;
 PERFORM brisanje_zapoceto FROM public.predmeti LIMIT 0;
 SELECT * INTO p FROM pg_proc WHERE oid=to_regprocedure('public.matter_invoice_atomic(uuid,jsonb,boolean)');
 IF p.oid IS NULL OR p.proowner<>(SELECT oid FROM pg_roles WHERE rolname=current_user)
   OR p.prosecdef OR p.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, public']
   OR md5(p.prosrc)<>'d2c03edc7028b15b7459732aa8d398f7'
   OR EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
     WHERE a.grantee NOT IN(p.proowner,(SELECT oid FROM pg_roles WHERE rolname='service_role'))
       OR a.grantor<>p.proowner OR a.is_grantable OR a.privilege_type<>'EXECUTE')
   OR NOT EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
     WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='service_role') AND a.privilege_type='EXECUTE')
   OR NOT EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
     WHERE a.grantee=p.proowner AND a.privilege_type='EXECUTE')
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_PREDECESSOR_DRIFT'; END IF;
 IF NOT EXISTS(SELECT FROM pg_index WHERE indexrelid=to_regclass('public.fakture_user_broj_unique')
   AND indrelid='public.fakture'::regclass AND indisunique AND indisvalid AND indpred IS NULL AND indexprs IS NULL)
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_NUMBER_GUARD_REQUIRED'; END IF;
 -- Stop on existing inconsistencies; never rewrite financial history.
 IF EXISTS(SELECT FROM public.billing_entries e LEFT JOIN public.fakture f ON f.id=e.faktura_id
   WHERE e.obracunato IS DISTINCT FROM (e.faktura_id IS NOT NULL)
     OR e.faktura_id IS NOT NULL AND (f.id IS NULL OR f.user_id<>e.user_id OR f.predmet_id IS DISTINCT FROM e.predmet_id))
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_EXISTING_INCONSISTENCY_REVIEW_REQUIRED'; END IF;
 IF EXISTS(SELECT FROM public.audit_immutable WHERE action='faktura_create' AND resource_type='faktura'
   GROUP BY user_id,resource_id HAVING count(*)>1)
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_EXISTING_DUPLICATE_AUDIT_REVIEW_REQUIRED'; END IF;
END $$;

ALTER TABLE public.fakture ADD COLUMN billing_request_key uuid;
ALTER TABLE public.fakture ADD COLUMN billing_request jsonb;
ALTER TABLE public.fakture ADD COLUMN billing_snapshot jsonb;
ALTER TABLE public.fakture ADD CONSTRAINT fakture_billing_request_complete CHECK(
 (billing_request_key IS NULL AND billing_request IS NULL AND billing_snapshot IS NULL) OR
 (billing_request_key IS NOT NULL AND billing_request IS NOT NULL AND billing_snapshot IS NOT NULL
  AND jsonb_typeof(billing_request)='object' AND jsonb_typeof(billing_snapshot)='object'));
CREATE UNIQUE INDEX fakture_billing_request_once ON public.fakture(user_id,billing_request_key) WHERE billing_request_key IS NOT NULL;
CREATE UNIQUE INDEX audit_billing_invoice_once ON public.audit_immutable(user_id,resource_id)
 WHERE action='faktura_create' AND resource_type='faktura';
ALTER TABLE public.billing_entries ADD CONSTRAINT billing_entries_invoice_link_complete CHECK(obracunato=(faktura_id IS NOT NULL));

CREATE FUNCTION public.billing_invoice_atomic(p_actor uuid,p_key uuid,p_body jsonb,p_readonly boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE
 mid uuid; ids uuid[]; pr public.predmeti; inv public.fakture;
 n integer; number text; yr text; base numeric; tax numeric; total numeric; rate numeric;
 due date; items jsonb; snapshot jsonb; linked integer; office uuid;
BEGIN
 IF current_user<>'service_role' OR p_actor IS NULL THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_ROLE_DENIED' USING ERRCODE='42501'; END IF;
 IF p_key IS NULL OR p_readonly IS NULL OR jsonb_typeof(p_body) IS DISTINCT FROM 'object'
  OR octet_length(p_body::text)>100000 OR
  (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(p_body) k) IS DISTINCT FROM
  ARRAY['datum_dospeca','entry_ids','is_proforma','klijent_adresa','klijent_naziv','klijent_pib','napomena','pdv_stopa','predmet_id']::text[]
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_REQUEST_INVALID' USING ERRCODE='22023'; END IF;
 mid:=(p_body->>'predmet_id')::uuid;
 SELECT * INTO pr FROM public.predmeti WHERE id=mid AND user_id=p_actor AND brisanje_zapoceto IS NULL FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'BILLING_ATOMIC_CASE_DENIED' USING ERRCODE='42501'; END IF;
 office:=(to_jsonb(pr)->>'kancelarija_id')::uuid;
 IF office IS NOT NULL AND NOT EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=p_actor::text)
  AND NOT EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=p_actor::text AND lower(status) IN ('active','aktivan'))
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_OFFICE_DENIED' USING ERRCODE='42501'; END IF;
 IF NOT p_readonly THEN PERFORM pg_advisory_xact_lock(hashtextextended('output10-invoice:'||p_actor::text,0)); END IF;
 SELECT * INTO inv FROM public.fakture WHERE user_id=p_actor AND billing_request_key=p_key;
 IF FOUND THEN
  IF inv.predmet_id IS DISTINCT FROM mid OR inv.billing_request IS DISTINCT FROM p_body THEN
   RAISE EXCEPTION 'BILLING_ATOMIC_KEY_CONFLICT' USING ERRCODE='23505'; END IF;
  RETURN jsonb_build_object('faktura',to_jsonb(inv),'stavke',jsonb_array_length(inv.billing_snapshot->'entries'),'replay',true);
 END IF;
 IF p_readonly THEN RETURN NULL; END IF;
 IF jsonb_typeof(p_body->'entry_ids') IS DISTINCT FROM 'array' THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_INVALID' USING ERRCODE='22023'; END IF;
 SELECT array_agg(v::uuid ORDER BY v::uuid) INTO ids FROM jsonb_array_elements_text(p_body->'entry_ids') v;
 IF ids IS NULL OR cardinality(ids)<1 OR cardinality(ids)>100
  OR cardinality(ids)<>(SELECT count(DISTINCT x) FROM unnest(ids) x) THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_INVALID' USING ERRCODE='22023'; END IF;
 PERFORM id FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids) ORDER BY id FOR UPDATE;
 IF (SELECT count(*) FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids))<>cardinality(ids) THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_NOT_FOUND' USING ERRCODE='P0002'; END IF;
 IF EXISTS(SELECT FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids) AND predmet_id<>mid) THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_CASE_MISMATCH' USING ERRCODE='22023'; END IF;
 IF EXISTS(SELECT FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids) AND (obracunato OR faktura_id IS NOT NULL)) THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_BILLED' USING ERRCODE='23505'; END IF;
 IF btrim(coalesce(p_body->>'klijent_naziv',''))='' OR length(p_body->>'klijent_naziv')>300
  OR jsonb_typeof(p_body->'is_proforma')<>'boolean' OR coalesce(p_body->>'pdv_stopa','')!~'^[0-9]+(\.[0-9]+)?$'
  OR EXISTS(SELECT FROM public.billing_entries WHERE id=ANY(ids) AND iznos_rsd::text IN ('NaN','Infinity','-Infinity'))
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_INVALID' USING ERRCODE='22023'; END IF;
 rate:=(p_body->>'pdv_stopa')::numeric;
 IF rate<0 OR rate>100 THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_INVALID' USING ERRCODE='22023'; END IF;
 due:=coalesce((p_body->>'datum_dospeca')::date,current_date+30);
 SELECT jsonb_agg(jsonb_build_object('id',id,'predmet_id',predmet_id,'user_id',user_id,'opis',opis,'iznos_rsd',iznos_rsd) ORDER BY id),sum(iznos_rsd)
  INTO items,base FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids);
 base:=round(base,2);tax:=round(base*rate/100,2);total:=base+tax;
 yr:=extract(year FROM current_date)::text;
 -- Preserve the regular YYYY/NNNN series; PRF takes the next unused PRF
 -- suffix at or above the regular series. Numeric order fixes MAX-text traps.
 -- Conversion changes the header number, not the immutable original number;
 -- that issued PRF number remains reserved and must never be recycled.
 SELECT coalesce(max(regexp_replace(issued.number,'^(PRF-)?[0-9]{4}/','')::integer),0)+1 INTO n
  FROM public.fakture f CROSS JOIN LATERAL
   (VALUES(f.broj_fakture),(f.billing_snapshot->>'initial_number')) issued(number)
  WHERE f.user_id=p_actor AND
   (issued.number ~ ('^'||yr||'/[0-9]{1,9}$') OR
    (p_body->>'is_proforma')::boolean AND issued.number ~ ('^PRF-'||yr||'/[0-9]{1,9}$'));
 IF n>999999999 THEN RAISE EXCEPTION 'BILLING_ATOMIC_NUMBER_EXHAUSTED' USING ERRCODE='22003'; END IF;
 number:=CASE WHEN (p_body->>'is_proforma')::boolean THEN 'PRF-' ELSE '' END||yr||'/'||lpad(n::text,greatest(4,length(n::text)),'0');
 snapshot:=jsonb_build_object('schema',1,'matter_id',mid,'office_id',office,'entries',items,
  'base_rsd',base,'vat_rsd',tax,'total_rsd',total,'currency','RSD','created_at',clock_timestamp(),
  'initial_number',number,'initial_is_proforma',(p_body->>'is_proforma')::boolean,
  'audit_action','faktura_create','audit_reconciliation_required',true);
 PERFORM set_config('vindex.invoice_atomic',pg_current_xact_id()::text,true);
 INSERT INTO public.fakture(user_id,predmet_id,broj_fakture,klijent_naziv,klijent_adresa,klijent_pib,
  iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,napomena,status,is_proforma,datum_dospeca,billing_request_key,billing_request,billing_snapshot)
 VALUES(p_actor,mid,number,p_body->>'klijent_naziv',p_body->>'klijent_adresa',p_body->>'klijent_pib',
  base,tax,total,p_body->>'napomena','nacrt',(p_body->>'is_proforma')::boolean,due,p_key,p_body,snapshot)
 RETURNING * INTO inv;
 UPDATE public.billing_entries SET faktura_id=inv.id,obracunato=true
  WHERE user_id=p_actor AND predmet_id=mid AND id=ANY(ids) AND NOT obracunato AND faktura_id IS NULL;
 GET DIAGNOSTICS linked=ROW_COUNT;
 IF linked<>cardinality(ids) THEN RAISE EXCEPTION 'BILLING_ATOMIC_LINK_CONFLICT' USING ERRCODE='23505'; END IF;
 RETURN jsonb_build_object('faktura',to_jsonb(inv),'stavke',linked,'replay',false);
END $$;
REVOKE ALL ON FUNCTION public.billing_invoice_atomic(uuid,uuid,jsonb,boolean) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.billing_invoice_atomic(uuid,uuid,jsonb,boolean) TO service_role;

CREATE FUNCTION public.billing_invoice_convert(p_actor uuid,p_invoice uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE inv public.fakture; n integer; number text; due date; yr text;
BEGIN
 IF current_user<>'service_role' OR p_actor IS NULL THEN RAISE EXCEPTION 'BILLING_ATOMIC_ROLE_DENIED' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('output10-invoice:'||p_actor::text,0));
 SELECT * INTO inv FROM public.fakture WHERE id=p_invoice AND user_id=p_actor FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_NOT_FOUND' USING ERRCODE='P0002'; END IF;
 IF NOT EXISTS(SELECT FROM public.predmeti WHERE id=inv.predmet_id AND user_id=p_actor AND brisanje_zapoceto IS NULL) THEN
  RAISE EXCEPTION 'BILLING_ATOMIC_CASE_DENIED' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT FROM public.predmeti pr WHERE pr.id=inv.predmet_id AND to_jsonb(pr)->>'kancelarija_id' IS NOT NULL
   AND NOT EXISTS(SELECT FROM public.kancelarije k WHERE k.id=(to_jsonb(pr)->>'kancelarija_id')::uuid AND k.admin_uid=p_actor::text)
   AND NOT EXISTS(SELECT FROM public.kancelarija_clanovi m WHERE m.kancelarija_id=(to_jsonb(pr)->>'kancelarija_id')::uuid
      AND m.user_id=p_actor::text AND lower(m.status) IN ('active','aktivan')))
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_OFFICE_DENIED' USING ERRCODE='42501'; END IF;
 IF inv.is_proforma IS NOT TRUE THEN RAISE EXCEPTION 'BILLING_ATOMIC_NOT_PROFORMA' USING ERRCODE='22023'; END IF;
 yr:=extract(year FROM current_date)::text;due:=current_date+30;
 SELECT coalesce(max(split_part(broj_fakture,'/',2)::integer),0)+1 INTO n FROM public.fakture
  WHERE user_id=p_actor AND broj_fakture ~ ('^'||yr||'/[0-9]{1,9}$');
 IF n>999999999 THEN RAISE EXCEPTION 'BILLING_ATOMIC_NUMBER_EXHAUSTED' USING ERRCODE='22003'; END IF;
 number:=yr||'/'||lpad(n::text,greatest(4,length(n::text)),'0');
 PERFORM set_config('vindex.invoice_atomic',pg_current_xact_id()::text,true);
 UPDATE public.fakture SET is_proforma=false,broj_fakture=number,status='nacrt',datum_fakture=current_date,datum_dospeca=due,
  billing_snapshot=CASE WHEN billing_snapshot IS NULL THEN NULL ELSE billing_snapshot||jsonb_build_object('conversion',
   jsonb_build_object('previous_number',inv.broj_fakture,'number',number,'converted_at',clock_timestamp())) END
 WHERE id=p_invoice AND user_id=p_actor;
 RETURN jsonb_build_object('success',true,'novi_broj',number,'faktura_id',p_invoice,'datum_dospeca',due);
END $$;
REVOKE ALL ON FUNCTION public.billing_invoice_convert(uuid,uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.billing_invoice_convert(uuid,uuid) TO service_role;

-- Source fragment assembled into the not-yet-applied migration179; never startup SQL.
ALTER TABLE public.fakture ADD COLUMN recurring_template_id uuid;
ALTER TABLE public.fakture ADD COLUMN recurring_period date;
CREATE UNIQUE INDEX fakture_recurring_period_once ON public.fakture(user_id,recurring_template_id,recurring_period) WHERE recurring_template_id IS NOT NULL;
ALTER TABLE public.fakture ADD CONSTRAINT fakture_recurring_source_complete CHECK(
 (recurring_template_id IS NULL AND recurring_period IS NULL) OR
 (recurring_template_id IS NOT NULL AND recurring_period IS NOT NULL AND billing_snapshot IS NOT NULL
 AND (billing_snapshot->>'kind') IS NOT DISTINCT FROM 'recurring_template'
 AND (billing_snapshot->>'template_id') IS NOT DISTINCT FROM recurring_template_id::text
 AND (billing_snapshot->>'period') IS NOT DISTINCT FROM recurring_period::text
 AND (billing_snapshot->'entries') IS NOT DISTINCT FROM '[]'::jsonb));

CREATE FUNCTION public.billing_recurring_atomic(p_actor uuid,p_key uuid,p_body jsonb,p_readonly boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE t public.recurring_templates; f public.fakture; cl public.klijenti; pr public.predmeti;
 period date; next_date date; office uuid; n integer; yr text; number text; snap jsonb;
 quote jsonb; intent jsonb; name text; base numeric; tax numeric; total numeric;
BEGIN
 IF current_user<>'service_role' OR p_actor IS NULL THEN RAISE EXCEPTION 'BILLING_ATOMIC_ROLE_DENIED' USING ERRCODE='42501'; END IF;
 IF p_key IS NULL OR p_readonly IS NULL OR jsonb_typeof(p_body) IS DISTINCT FROM 'object'
 OR (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(p_body) k) IS DISTINCT FROM ARRAY['intent','quote','source']::text[]
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_REQUEST_INVALID' USING ERRCODE='22023'; END IF;
 intent:=p_body->'intent';
 IF jsonb_typeof(intent) IS DISTINCT FROM 'object' OR
 (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(intent) k) IS DISTINCT FROM ARRAY['period','revision','template_id']::text[]
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_REQUEST_INVALID' USING ERRCODE='22023'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('output10-invoice:'||p_actor::text,0));
 SELECT * INTO t FROM public.recurring_templates WHERE id=(intent->>'template_id')::uuid AND user_id=p_actor FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'BILLING_ATOMIC_ENTRIES_NOT_FOUND' USING ERRCODE='P0002'; END IF;
 IF t.predmet_id IS NOT NULL THEN
  SELECT * INTO pr FROM public.predmeti WHERE id=t.predmet_id AND user_id=p_actor AND brisanje_zapoceto IS NULL FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'BILLING_ATOMIC_CASE_DENIED' USING ERRCODE='42501'; END IF;
  office:=(to_jsonb(pr)->>'kancelarija_id')::uuid;
 END IF;
 -- An unbound legacy solo account remains owner-scoped; never select an
 -- arbitrary office from multiple memberships.
 IF office IS NULL THEN SELECT CASE WHEN count(*)=1 THEN min(id::text)::uuid ELSE NULL END INTO office FROM public.kancelarije WHERE admin_uid=p_actor::text; END IF;
 IF office IS NOT NULL AND NOT EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=p_actor::text)
 AND NOT EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=p_actor::text AND lower(status) IN('active','aktivan'))
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_OFFICE_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO f FROM public.fakture WHERE user_id=p_actor AND billing_request_key=p_key;
 IF FOUND THEN
  IF f.recurring_template_id IS DISTINCT FROM t.id OR f.billing_request IS DISTINCT FROM intent THEN
   RAISE EXCEPTION 'BILLING_ATOMIC_KEY_CONFLICT' USING ERRCODE='23505'; END IF;
  RETURN jsonb_build_object('faktura',to_jsonb(f),'replay',true,'sledeci_datum',f.billing_snapshot->>'next_period');
 END IF;
 IF p_readonly THEN RETURN NULL; END IF;
 IF t.aktivan IS NOT TRUE THEN RAISE EXCEPTION 'BILLING_ATOMIC_RECURRING_INACTIVE' USING ERRCODE='23505'; END IF;
 period:=coalesce((intent->>'period')::date,t.sledeci_datum);
 IF period IS DISTINCT FROM t.sledeci_datum OR
 (intent->>'revision' IS NOT NULL AND (intent->>'revision')::timestamptz IS DISTINCT FROM t.updated_at)
 OR ((p_body->'source')-'created_at'-'updated_at') IS DISTINCT FROM (to_jsonb(t)-'created_at'-'updated_at')
 OR (p_body->'source'->>'created_at')::timestamptz IS DISTINCT FROM t.created_at
 OR (p_body->'source'->>'updated_at')::timestamptz IS DISTINCT FROM t.updated_at
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_RECURRING_STALE' USING ERRCODE='23505'; END IF;
 IF EXISTS(SELECT FROM public.fakture WHERE user_id=p_actor AND recurring_template_id=t.id AND recurring_period=period)
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_RECURRING_EVENT_SAVED' USING ERRCODE='23505'; END IF;
 SELECT * INTO cl FROM public.klijenti WHERE id=t.klijent_id AND user_id=p_actor::text FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_INVALID' USING ERRCODE='22023'; END IF;
 name:=btrim(concat_ws(' ',nullif(btrim(cl.ime),''),nullif(btrim(cl.prezime),''),nullif(btrim(cl.firma),'')));
 quote:=p_body->'quote';base:=(quote->>'iznos_bez_pdv')::numeric;tax:=(quote->>'pdv_iznos')::numeric;total:=(quote->>'iznos_sa_pdv')::numeric;
 -- Only the existing trusted backend calculator supplies quote; HTTP callers
 -- cannot supply it. Lock/readback of the complete source prevents stale quotes.
 IF name='' OR base IS NULL OR tax IS NULL OR total IS NULL
 OR base::text IN('NaN','Infinity','-Infinity') OR tax::text IN('NaN','Infinity','-Infinity') OR total::text IN('NaN','Infinity','-Infinity')
 OR base<>t.iznos_rsd OR total<>base+tax OR quote->>'klijent_naziv' IS DISTINCT FROM name
 OR quote->>'status' IS DISTINCT FROM 'nacrt' OR (quote->>'user_id')::uuid IS DISTINCT FROM p_actor
 OR (quote->>'predmet_id')::uuid IS DISTINCT FROM t.predmet_id
 THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_INVALID' USING ERRCODE='22023'; END IF;
 next_date:=(period+CASE t.ucestalost WHEN 'mesecno' THEN interval '1 month' WHEN 'kvartalno' THEN interval '3 months' WHEN 'godisnje' THEN interval '1 year' END)::date;
 IF next_date IS NULL THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_INVALID' USING ERRCODE='22023'; END IF;
 yr:=extract(year FROM current_date)::text;
 SELECT coalesce(max(split_part(broj_fakture,'/',2)::integer),0)+1 INTO n FROM public.fakture
 WHERE user_id=p_actor AND broj_fakture ~ ('^'||yr||'/[0-9]{1,9}$');
 IF n>999999999 THEN RAISE EXCEPTION 'BILLING_ATOMIC_NUMBER_EXHAUSTED'; END IF;
 number:=yr||'/'||lpad(n::text,greatest(4,length(n::text)),'0');
 snap:=jsonb_build_object('schema',1,'kind','recurring_template','template_id',t.id,'period',period,'next_period',next_date,
 'source',to_jsonb(t),'office_id',office,'owner_id',p_actor,'matter_id',t.predmet_id,'entries','[]'::jsonb,
 'calculation','canonical_recurring_python_v1_source_checked','base_rsd',base,'vat_rsd',tax,'total_rsd',total,'currency','RSD',
 'created_at',clock_timestamp(),'initial_number',number,'audit_action','faktura_create','audit_reconciliation_required',true);
 PERFORM set_config('vindex.invoice_atomic',pg_current_xact_id()::text,true);
 INSERT INTO public.fakture(user_id,predmet_id,broj_fakture,klijent_naziv,iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status,datum_fakture,napomena,
 is_proforma,billing_request_key,billing_request,billing_snapshot,recurring_template_id,recurring_period)
 VALUES(p_actor,t.predmet_id,number,name,base,tax,total,'nacrt',(quote->>'datum_fakture')::date,quote->>'napomena',false,
 p_key,intent,snap,t.id,period) RETURNING * INTO f;
 UPDATE public.recurring_templates SET sledeci_datum=next_date,updated_at=clock_timestamp() WHERE id=t.id AND user_id=p_actor;
 RETURN jsonb_build_object('faktura',to_jsonb(f),'replay',false,'sledeci_datum',next_date);
END $$;
REVOKE ALL ON FUNCTION public.billing_recurring_atomic(uuid,uuid,jsonb,boolean) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.billing_recurring_atomic(uuid,uuid,jsonb,boolean) TO service_role;

CREATE FUNCTION public.billing_atomic_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE permitted boolean;
BEGIN
 permitted:=current_user='service_role' AND current_setting('vindex.invoice_atomic',true)=pg_current_xact_id()::text;
 IF TG_TABLE_NAME='fakture' THEN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'BILLING_ATOMIC_INVOICE_PRESERVE'; END IF;
  IF TG_OP='INSERT' AND permitted IS NOT TRUE THEN RAISE EXCEPTION 'BILLING_ATOMIC_WRITER_REQUIRED'; END IF;
  IF TG_OP='UPDATE' AND (to_jsonb(NEW)-'status'-'updated_at') IS DISTINCT FROM (to_jsonb(OLD)-'status'-'updated_at')
    AND permitted IS NOT TRUE THEN RAISE EXCEPTION 'BILLING_ATOMIC_FINANCE_IMMUTABLE'; END IF;
  IF TG_OP='UPDATE' AND (NEW.billing_request_key,NEW.billing_request) IS DISTINCT FROM (OLD.billing_request_key,OLD.billing_request) THEN
   RAISE EXCEPTION 'BILLING_ATOMIC_IDENTITY_IMMUTABLE'; END IF;
 ELSE
  IF TG_OP IN ('UPDATE','DELETE') AND OLD.obracunato THEN
   IF TG_OP='DELETE' OR (to_jsonb(NEW)-'updated_at') IS DISTINCT FROM (to_jsonb(OLD)-'updated_at') THEN
    RAISE EXCEPTION 'BILLING_ATOMIC_BILLED_ENTRY_PRESERVE'; END IF;
  END IF;
  IF TG_OP='INSERT' AND (NEW.obracunato OR NEW.faktura_id IS NOT NULL) AND permitted IS NOT TRUE
   OR TG_OP='UPDATE' AND (NEW.faktura_id,NEW.obracunato) IS DISTINCT FROM (OLD.faktura_id,OLD.obracunato) AND permitted IS NOT TRUE
  THEN RAISE EXCEPTION 'BILLING_ATOMIC_LINK_WRITER_REQUIRED'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER billing_atomic_invoice_guard BEFORE INSERT OR UPDATE OR DELETE ON public.fakture
 FOR EACH ROW EXECUTE FUNCTION public.billing_atomic_guard();
CREATE TRIGGER billing_atomic_entry_guard BEFORE INSERT OR UPDATE OR DELETE ON public.billing_entries
 FOR EACH ROW EXECUTE FUNCTION public.billing_atomic_guard();

-- The existing #10 function is replaced below from its exact reviewed174
-- predecessor, adding only the transaction-local writer permit before INSERT.
CREATE OR REPLACE FUNCTION public.matter_invoice_atomic(p_actor uuid,p_body jsonb,p_approve boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog,public AS $$
DECLARE
 mid uuid; cid uuid; ids uuid[]; case_row public.predmeti;
 inv public.fakture; client_row public.klijenti;
 issuer jsonb; items jsonb; snap jsonb; fingerprint text; request_body jsonb;
 base numeric; tax numeric; total numeric; rate numeric; n integer; number text;
 invoice_date date; due_date date; approval_key uuid; office_id uuid; finance_role text;
BEGIN
 -- Backend-only RPC. API derives p_actor from its verified user, never body.
 IF current_user <> 'service_role' OR p_actor IS NULL THEN
   RAISE EXCEPTION 'OUTPUT10_ROLE_DENIED' USING ERRCODE='42501';
 END IF;
 mid := (p_body->>'predmet_id')::uuid;
 cid := (p_body->>'client_id')::uuid;
 SELECT * INTO case_row FROM public.predmeti
  WHERE id=mid AND user_id=p_actor AND brisanje_zapoceto IS NULL FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'OUTPUT10_CASE_DENIED' USING ERRCODE='42501'; END IF;
 -- Reuse actual firm admin / membership authority and existing RBAC billing:w
 -- roles. No mapping of legacy 'saradnik' to a more privileged role, no JWT role.
 SELECT id,'admin' INTO office_id,finance_role FROM public.kancelarije
  WHERE admin_uid=p_actor::text FOR SHARE;
 IF office_id IS NULL THEN
  SELECT kancelarija_id,uloga INTO office_id,finance_role FROM public.kancelarija_clanovi
   WHERE user_id=p_actor::text AND lower(status) IN ('active','aktivan') AND uloga IN ('admin','partner')
   ORDER BY id LIMIT 1 FOR SHARE;
 END IF;
 IF office_id IS NULL THEN RAISE EXCEPTION 'OUTPUT10_FINANCE_DENIED' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT 1 FROM public.kancelarija_clanovi WHERE user_id=p_actor::text
           AND lower(status) IN ('active','aktivan') AND kancelarija_id<>office_id)
    OR (to_jsonb(case_row)->>'kancelarija_id' IS NOT NULL
        AND to_jsonb(case_row)->>'kancelarija_id'<>office_id::text) THEN
   RAISE EXCEPTION 'OUTPUT10_OFFICE_UNCONFIRMED' USING ERRCODE='42501';
 END IF;
 -- All participating new-mode creates use the canonical writer and this lock.
 -- Old binaries must be drained before activation; OFF needs no new schema.
 PERFORM pg_advisory_xact_lock(hashtextextended('output10-invoice:'||p_actor::text,0));
 IF NOT p_approve AND p_body->>'mode'='choices' THEN
   IF (SELECT count(*) FROM public.predmet_klijenti WHERE predmet_id=mid AND uloga='stranka')>100
      OR (SELECT count(*) FROM public.fakture WHERE user_id=p_actor AND predmet_id=mid AND output10_key IS NOT NULL)>100 THEN
     RAISE EXCEPTION 'OUTPUT10_COMPLETE_VIEW_LIMIT' USING ERRCODE='22023';
   END IF;
   RETURN jsonb_build_object('enabled',true,'clients',coalesce((
     SELECT jsonb_agg(jsonb_build_object('id',k.id,'name',btrim(coalesce(nullif(k.firma,''),concat_ws(' ',k.ime,k.prezime))),
        'eligible',k.tip='fizicko' AND btrim(coalesce(k.adresa,''))<>'') ORDER BY k.id)
     FROM public.klijenti k JOIN public.predmet_klijenti l ON l.klijent_id=k.id
     WHERE l.predmet_id=mid AND l.uloga='stranka' AND k.user_id=p_actor::text AND k.aktivan AND k.deleted_at IS NULL),'[]'::jsonb),
     'invoices',coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'number',broj_fakture,'status',status,'total_rsd',iznos_sa_pdv) ORDER BY id)
       FROM public.fakture WHERE user_id=p_actor AND predmet_id=mid AND output10_key IS NOT NULL),'[]'::jsonb));
 END IF;
 request_body := p_body - 'key';
 IF p_approve THEN
   IF p_body->'explicit_approval' IS DISTINCT FROM 'true'::jsonb OR p_body->>'key' IS NULL THEN
     RAISE EXCEPTION 'OUTPUT10_APPROVAL_REQUIRED' USING ERRCODE='22023';
   END IF;
   approval_key := (p_body->>'key')::uuid;
   SELECT * INTO inv FROM public.fakture WHERE user_id=p_actor AND output10_key=approval_key;
   IF FOUND THEN
     IF inv.output10_request IS DISTINCT FROM request_body THEN
       RAISE EXCEPTION 'OUTPUT10_KEY_CONFLICT' USING ERRCODE='23505';
     END IF;
     RETURN jsonb_build_object('faktura',to_jsonb(inv),'replay',true);
   END IF;
 END IF;
 SELECT array_agg(v::uuid ORDER BY v::uuid) INTO ids
  FROM jsonb_array_elements_text(p_body->'entry_ids') v;
 IF ids IS NULL OR cardinality(ids)<1 OR cardinality(ids)>100
    OR cardinality(ids)<>(SELECT count(DISTINCT x) FROM unnest(ids) x) THEN
   RAISE EXCEPTION 'OUTPUT10_ENTRIES_INVALID' USING ERRCODE='22023';
 END IF;
 PERFORM id FROM public.billing_entries WHERE user_id=p_actor AND id=ANY(ids) ORDER BY id FOR UPDATE;
 IF (SELECT count(*) FROM public.billing_entries
      WHERE user_id=p_actor AND predmet_id=mid AND id=ANY(ids)
        AND NOT obracunato AND faktura_id IS NULL AND iznos_rsd>0)<>cardinality(ids) THEN
   RAISE EXCEPTION 'OUTPUT10_ENTRIES_CHANGED' USING ERRCODE='23505';
 END IF;
 SELECT * INTO client_row FROM public.klijenti k
  WHERE k.id=cid AND k.user_id=p_actor::text AND k.aktivan AND k.deleted_at IS NULL
   AND EXISTS(SELECT 1 FROM public.predmet_klijenti l
              WHERE l.predmet_id=mid AND l.klijent_id=cid AND l.uloga='stranka') FOR SHARE;
 IF NOT FOUND OR btrim(coalesce(client_row.adresa,''))='' THEN
   RAISE EXCEPTION 'OUTPUT10_CLIENT_UNCONFIRMED' USING ERRCODE='22023';
 END IF;
 PERFORM 1 FROM public.predmet_klijenti WHERE predmet_id=mid AND klijent_id=cid AND uloga='stranka' FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'OUTPUT10_CLIENT_CHANGED' USING ERRCODE='23505'; END IF;
 IF btrim(p_body->>'klijent_naziv') IS DISTINCT FROM
    btrim(coalesce(nullif(client_row.firma,''),concat_ws(' ',client_row.ime,client_row.prezime))) THEN
   RAISE EXCEPTION 'OUTPUT10_CLIENT_CHANGED' USING ERRCODE='22023';
 END IF;
 IF client_row.tip='pravno' THEN RAISE EXCEPTION 'OUTPUT10_CLIENT_TAX_UNCONFIRMED' USING ERRCODE='22023'; END IF;
 IF p_body->>'klijent_adresa' IS NOT NULL AND p_body->>'klijent_adresa' IS DISTINCT FROM client_row.adresa THEN
   RAISE EXCEPTION 'OUTPUT10_CLIENT_CHANGED' USING ERRCODE='22023';
 END IF;
 -- Only public issuer fields; no API key is selected or returned.
 SELECT jsonb_build_object('name',seller_naziv,'pib',seller_pib,'address',seller_adresa,'city',seller_mesto,'revision',updated_at)
  INTO issuer FROM public.sef_podesavanja WHERE user_id=p_actor FOR SHARE;
 IF issuer IS NULL OR btrim(coalesce(issuer->>'name',''))=''
    OR coalesce(issuer->>'pib','') !~ '^[0-9]{9}$'
    OR btrim(coalesce(issuer->>'address',''))='' OR btrim(coalesce(issuer->>'city',''))='' THEN
   RAISE EXCEPTION 'OUTPUT10_ISSUER_UNCONFIRMED' USING ERRCODE='22023';
 END IF;
 rate := (p_body->>'pdv_stopa')::numeric;
 invoice_date := (p_body->>'datum_fakture')::date; due_date := (p_body->>'datum_dospeca')::date;
 IF rate IS NULL OR rate<0 OR rate>100 OR rate<>round(rate,2)
    OR btrim(coalesce(p_body->>'tax_basis',''))=''
    OR invoice_date IS NULL OR due_date IS NULL OR due_date<invoice_date THEN
   RAISE EXCEPTION 'OUTPUT10_BASIS_UNCONFIRMED' USING ERRCODE='22023';
 END IF;
 SELECT jsonb_agg(jsonb_build_object('id',e.id,'user_id',e.user_id,'predmet_id',e.predmet_id,
  'opis',e.opis,'tip',e.tip,'tarifa_sifra',e.tarifa_sifra,'tarifa_naziv',e.tarifa_naziv,
  'bodovi',e.bodovi,'sati',e.sati,'iznos_rsd',e.iznos_rsd,'datum',e.datum,'updated_at',e.updated_at) ORDER BY e.id),sum(e.iznos_rsd)
  INTO items,base FROM public.billing_entries e WHERE e.user_id=p_actor AND e.id=ANY(ids);
 base:=round(base,2);tax:=round(base*rate/100,2);total:=base+tax;
 snap:=jsonb_build_object('schema',1,'office_id',office_id,'finance_role',finance_role,'matter_id',mid,'matter_name',case_row.naziv,
  'client',jsonb_build_object('id',cid,'name',p_body->>'klijent_naziv','address',client_row.adresa,
                             'revision',client_row.azurirano),
  'issuer',issuer,'entries',items,'base_rsd',base,'vat_rsd',tax,'total_rsd',total,
  'currency','RSD','pdv_stopa',rate,'tax_basis',p_body->>'tax_basis',
  'invoice_date',invoice_date,'due_date',due_date,'note',p_body->>'napomena');
 fingerprint:=encode(sha256(convert_to(snap::text,'UTF8')),'hex');
 IF NOT p_approve THEN RETURN jsonb_build_object('preview',snap,'fingerprint',fingerprint,'invoice_created',false); END IF;
 IF p_body->>'expected_fingerprint' IS DISTINCT FROM fingerprint THEN
   RAISE EXCEPTION 'OUTPUT10_PREVIEW_CHANGED' USING ERRCODE='23505';
 END IF;
 SELECT coalesce(max(split_part(broj_fakture,'/',2)::integer),0)+1 INTO n
  FROM public.fakture WHERE user_id=p_actor
   AND broj_fakture ~ ('^'||extract(year FROM invoice_date)::text||'/[0-9]{1,9}$');
 number:=extract(year FROM invoice_date)::text||'/'||lpad(n::text,greatest(4,length(n::text)),'0');
 IF n>999999999 THEN RAISE EXCEPTION 'OUTPUT10_NUMBER_RANGE_EXHAUSTED' USING ERRCODE='22003'; END IF;
 PERFORM set_config('vindex.invoice_atomic',pg_current_xact_id()::text,true);
 INSERT INTO public.fakture(user_id,predmet_id,broj_fakture,datum_fakture,klijent_naziv,klijent_adresa,
  iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status,napomena,output10_key,output10_request,output10_snapshot)
 VALUES(p_actor,mid,number,invoice_date,p_body->>'klijent_naziv',client_row.adresa,
        base,tax,total,'izdata',p_body->>'napomena',approval_key,request_body,
        snap||jsonb_build_object('approved_by',p_actor,'approved_at',clock_timestamp(),'fingerprint',fingerprint))
 RETURNING * INTO inv;
 UPDATE public.billing_entries SET faktura_id=inv.id,obracunato=true
  WHERE user_id=p_actor AND predmet_id=mid AND id=ANY(ids) AND NOT obracunato AND faktura_id IS NULL;
 GET DIAGNOSTICS n=ROW_COUNT;
 IF n<>cardinality(ids) THEN RAISE EXCEPTION 'OUTPUT10_LINK_CONFLICT' USING ERRCODE='23505'; END IF;
 RETURN jsonb_build_object('faktura',to_jsonb(inv),'replay',false);
END;
$$;
COMMIT;
