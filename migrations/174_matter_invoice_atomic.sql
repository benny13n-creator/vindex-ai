-- #10 LOCAL/REVIEW PROPOSAL ONLY. No startup DDL or production application.
-- Preserves canonical N5 entries and invoice numbering; new mode defaults OFF.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $$ BEGIN
 PERFORM brisanje_zapoceto FROM public.predmeti LIMIT 0;
 PERFORM deleted_at,aktivan,azurirano FROM public.klijenti LIMIT 0;
 PERFORM seller_naziv,seller_pib,seller_adresa,seller_mesto,updated_at FROM public.sef_podesavanja LIMIT 0;
 PERFORM id,seq,action,resource_type,resource_id,user_id FROM public.audit_immutable LIMIT 0;
 IF NOT EXISTS(SELECT 1 FROM pg_index i WHERE indexrelid=to_regclass('public.fakture_user_broj_unique')
   AND indrelid='public.fakture'::regclass AND indisunique AND indisvalid AND indpred IS NULL AND indexprs IS NULL
   AND indnkeyatts=2 AND indnatts=2 AND
   (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM unnest(i.indkey) WITH ORDINALITY k(attnum,ord)
     JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum)=ARRAY['user_id','broj_fakture']) THEN
  RAISE EXCEPTION 'OUTPUT10_PREDECESSOR_104_REQUIRED';
 END IF;
END $$;

ALTER TABLE public.fakture ADD COLUMN output10_key uuid;
ALTER TABLE public.fakture ADD COLUMN output10_request jsonb;
ALTER TABLE public.fakture ADD COLUMN output10_snapshot jsonb;
ALTER TABLE public.fakture ADD CONSTRAINT fakture_output10_complete CHECK (
 (output10_key IS NULL AND output10_request IS NULL AND output10_snapshot IS NULL) OR
 (output10_key IS NOT NULL AND output10_request IS NOT NULL AND output10_snapshot IS NOT NULL
  AND jsonb_typeof(output10_request)='object' AND jsonb_typeof(output10_snapshot)='object'));
CREATE UNIQUE INDEX fakture_output10_key ON public.fakture(user_id,output10_key)
 WHERE output10_key IS NOT NULL;
-- New action only: duplicate confirmations cannot append a second approval.
-- Existing audit rows, hash algorithm and historical exception stay untouched.
CREATE UNIQUE INDEX audit_output10_invoice_approval ON public.audit_immutable(user_id,resource_id)
 WHERE action='matter_invoice_approved' AND resource_type='faktura';

CREATE FUNCTION public.matter_invoice_atomic(p_actor uuid,p_body jsonb,p_approve boolean)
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
REVOKE ALL ON FUNCTION public.matter_invoice_atomic(uuid,jsonb,boolean) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.matter_invoice_atomic(uuid,jsonb,boolean) TO service_role;

CREATE FUNCTION public.matter_invoice_snapshot_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  IF current_user<>'service_role' THEN RAISE EXCEPTION 'OUTPUT10_BACKEND_INVOICE_WRITER_REQUIRED'; END IF;
  IF NEW.output10_key IS NOT NULL AND (current_user<>'service_role' OR NEW.output10_request IS NULL OR NEW.output10_snapshot IS NULL) THEN
   RAISE EXCEPTION 'OUTPUT10_BACKEND_APPROVAL_REQUIRED';
  END IF;
  RETURN NEW;
 END IF;
 IF OLD.output10_key IS NOT NULL THEN
  IF current_user<>'service_role' THEN RAISE EXCEPTION 'OUTPUT10_BACKEND_INVOICE_WRITER_REQUIRED'; END IF;
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'OUTPUT10_INVOICE_PRESERVE'; END IF;
  IF (NEW.output10_key,NEW.output10_request,NEW.output10_snapshot,NEW.user_id,NEW.predmet_id)
    IS DISTINCT FROM (OLD.output10_key,OLD.output10_request,OLD.output10_snapshot,OLD.user_id,OLD.predmet_id) THEN
    RAISE EXCEPTION 'OUTPUT10_SNAPSHOT_IMMUTABLE';
  END IF;
  IF (to_jsonb(NEW)-'updated_at'-'status') IS DISTINCT FROM (to_jsonb(OLD)-'updated_at'-'status') OR NEW.status='nacrt' THEN
    RAISE EXCEPTION 'OUTPUT10_ISSUED_INVOICE_IMMUTABLE';
  END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 IF OLD.output10_key IS NULL AND NEW.output10_key IS NOT NULL THEN
   RAISE EXCEPTION 'OUTPUT10_APPROVAL_INSERT_ONLY';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER matter_invoice_snapshot_guard BEFORE INSERT OR UPDATE OR DELETE ON public.fakture
 FOR EACH ROW EXECUTE FUNCTION public.matter_invoice_snapshot_guard();

CREATE FUNCTION public.matter_invoice_entry_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND (NEW.faktura_id IS DISTINCT FROM OLD.faktura_id OR NEW.obracunato IS DISTINCT FROM OLD.obracunato)
    AND current_user<>'service_role' THEN RAISE EXCEPTION 'OUTPUT10_BACKEND_INVOICE_LINK_REQUIRED'; END IF;
 IF OLD.faktura_id IS NOT NULL AND EXISTS(
  SELECT 1 FROM public.fakture WHERE id=OLD.faktura_id AND output10_key IS NOT NULL) THEN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'OUTPUT10_ENTRY_PRESERVE'; END IF;
  IF (to_jsonb(NEW)-'updated_at') IS DISTINCT FROM (to_jsonb(OLD)-'updated_at') THEN
   RAISE EXCEPTION 'OUTPUT10_ENTRY_IMMUTABLE';
  END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER matter_invoice_entry_guard BEFORE UPDATE OR DELETE ON public.billing_entries
 FOR EACH ROW EXECUTE FUNCTION public.matter_invoice_entry_guard();
COMMIT;
