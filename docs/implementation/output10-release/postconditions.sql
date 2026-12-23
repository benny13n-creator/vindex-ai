-- REVIEW ONLY. Metadata postconditions; ALL rows must be ok=true.
-- Does not prove business behavior, Storage, quota, backup or runtime binding.
BEGIN TRANSACTION READ ONLY;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
WITH checks(name,ok) AS (
 SELECT 'output10_columns_3',count(*)=3 FROM pg_attribute
 WHERE attrelid=to_regclass('public.fakture') AND attname IN
 ('output10_key','output10_request','output10_snapshot') AND NOT attisdropped
 UNION ALL SELECT 'ordinary_invoice_fields_2',count(*)=2 FROM pg_attribute a
 LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
 WHERE a.attrelid=to_regclass('public.fakture') AND NOT a.attisdropped
 AND ((a.attname='is_proforma' AND a.atttypid='boolean'::regtype)
   OR (a.attname='datum_dospeca' AND a.atttypid='date'::regtype))
 AND NOT a.attnotnull AND a.attgenerated='' AND a.attidentity='' AND d.oid IS NULL
 UNION ALL SELECT 'invoice_check_constraint',EXISTS(SELECT FROM pg_constraint
 WHERE conrelid=to_regclass('public.fakture') AND conname='fakture_output10_complete' AND convalidated)
 UNION ALL SELECT 'new_unique_indexes_4',count(*)=4 FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
 JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
 AND c.relname IN ('fakture_output10_key','audit_output10_invoice_approval','audit_output10_test_draft_once','audit_output10_gmail_draft_once')
 AND i.indisvalid AND i.indisunique
 UNION ALL SELECT 'invoice_triggers_2',count(*)=2 FROM pg_trigger
 WHERE (tgrelid=to_regclass('public.fakture') AND tgname='matter_invoice_snapshot_guard'
 OR tgrelid=to_regclass('public.billing_entries') AND tgname='matter_invoice_entry_guard')
 AND NOT tgisinternal AND tgenabled IN ('O','A')
 UNION ALL SELECT 'seven_functions_invoker',count(*)=7 AND bool_and(NOT p.prosecdef)
 FROM pg_proc p WHERE p.oid=ANY(ARRAY[
 to_regprocedure('public.matter_invoice_atomic(uuid,jsonb,boolean)'),
 to_regprocedure('public.matter_invoice_snapshot_guard()'),
 to_regprocedure('public.matter_invoice_entry_guard()'),
 to_regprocedure('public.matter_archive_catalog(uuid,uuid)'),
 to_regprocedure('public.output10_audit_metadata(jsonb)'),
 to_regprocedure('public.matter_archive_decisions(uuid,uuid,jsonb)'),
 to_regprocedure('public.matter_gmail_draft_ready(uuid,uuid)')])
 UNION ALL SELECT 'gmail_claim_index_anchor',EXISTS(SELECT FROM pg_index i
 WHERE i.indexrelid=to_regclass('public.audit_output10_gmail_draft_once')
 AND obj_description(i.indexrelid,'pg_class')='output10-gmail-v1:'||
 encode(sha256(convert_to(pg_get_indexdef(i.indexrelid),'UTF8')),'hex'))
 UNION ALL SELECT 'catalog_closure_v2',EXISTS(SELECT FROM pg_proc
 WHERE oid=to_regprocedure('public.matter_archive_catalog(uuid,uuid)')
 AND prosrc LIKE '%relation_closure_version%' AND prosrc LIKE '%RECURSIVE%')
 UNION ALL SELECT 'billing_columns_3',count(*)=3 FROM pg_attribute WHERE attrelid='public.fakture'::regclass
 AND attname IN('billing_request_key','billing_request','billing_snapshot') AND NOT attisdropped
 UNION ALL SELECT 'billing_functions_invoker',count(*)=4 AND bool_and(NOT prosecdef AND proconfig=ARRAY['search_path=pg_catalog, public']) FROM pg_proc
 WHERE oid=ANY(ARRAY[to_regprocedure('public.billing_invoice_atomic(uuid,uuid,jsonb,boolean)'),to_regprocedure('public.billing_invoice_convert(uuid,uuid)'),to_regprocedure('public.billing_recurring_atomic(uuid,uuid,jsonb,boolean)'),to_regprocedure('public.billing_atomic_guard()')])
 UNION ALL SELECT 'recurring_source_contract',
 (SELECT count(*)=2 FROM pg_attribute WHERE attrelid='public.fakture'::regclass AND attname IN('recurring_template_id','recurring_period') AND NOT attisdropped)
 AND EXISTS(SELECT FROM pg_constraint WHERE conrelid='public.fakture'::regclass AND conname='fakture_recurring_source_complete' AND convalidated)
 AND EXISTS(SELECT FROM pg_index WHERE indexrelid=to_regclass('public.fakture_recurring_period_once') AND indisvalid AND indisunique)
 UNION ALL SELECT 'billing_unique_indexes_2',count(*)=2 AND bool_and(indisvalid AND indisunique) FROM pg_index
 WHERE indexrelid=ANY(ARRAY[to_regclass('public.fakture_billing_request_once'),to_regclass('public.audit_billing_invoice_once')])
 UNION ALL SELECT 'billing_triggers_2',count(*)=2 FROM pg_trigger WHERE NOT tgisinternal AND tgenabled IN('O','A')
 AND ((tgrelid='public.fakture'::regclass AND tgname='billing_atomic_invoice_guard') OR (tgrelid='public.billing_entries'::regclass AND tgname='billing_atomic_entry_guard'))
 UNION ALL SELECT 'billing_constraints_2',count(*)=2 AND bool_and(convalidated) FROM pg_constraint WHERE
 (conrelid='public.fakture'::regclass AND conname='fakture_billing_request_complete') OR (conrelid='public.billing_entries'::regclass AND conname='billing_entries_invoice_link_complete')
)
SELECT name,coalesce(ok,false) AS ok FROM checks ORDER BY name;
-- Only the seven backend RPCs; trigger functions have separate catalog review.
WITH requested(signature) AS (VALUES
 ('public.matter_invoice_atomic(uuid,jsonb,boolean)'),
 ('public.matter_archive_catalog(uuid,uuid)'),('public.output10_audit_metadata(jsonb)'),
 ('public.matter_archive_decisions(uuid,uuid,jsonb)'),
 ('public.matter_gmail_draft_ready(uuid,uuid)'),
 ('public.billing_invoice_atomic(uuid,uuid,jsonb,boolean)'),('public.billing_invoice_convert(uuid,uuid)'),
 ('public.billing_recurring_atomic(uuid,uuid,jsonb,boolean)'))
SELECT r.signature,p.oid IS NOT NULL AND EXISTS(SELECT FROM pg_roles WHERE rolname='service_role')
 AND EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='service_role') AND a.privilege_type='EXECUTE')
 AND EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE a.grantee=p.proowner AND a.privilege_type='EXECUTE')
 AND NOT EXISTS(SELECT FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE a.grantee NOT IN(p.proowner,(SELECT oid FROM pg_roles WHERE rolname='service_role'))
   OR a.grantor<>p.proowner OR a.privilege_type<>'EXECUTE' OR a.is_grantable) AS ok
FROM requested r LEFT JOIN pg_proc p ON p.oid=to_regprocedure(r.signature) ORDER BY r.signature;
-- Exact function bodies from the approved raw Git blobs, final prefix179.
-- Not a substitute for comparing owner/config/ACL/constraints/indexes/triggers.
WITH expected(signature,source_md5) AS (VALUES
 ('public.matter_invoice_atomic(uuid,jsonb,boolean)','55c78b94d4187cb5b1f015759f7329df'),
 ('public.matter_invoice_snapshot_guard()','35cc98c4a86e9af8e40afd027d4461ed'),
 ('public.matter_invoice_entry_guard()','88d0da4aaa085e02d4c025298e49bf92'),
 ('public.matter_archive_catalog(uuid,uuid)','aabaa29c3f2cdee839f9946135acd571'),
 ('public.output10_audit_metadata(jsonb)','e8bf0056af16011ee8593785740561c5'),
 ('public.matter_archive_decisions(uuid,uuid,jsonb)','03fdbbfe38cb0a83c30b6493565201b4'),
 ('public.matter_gmail_draft_ready(uuid,uuid)','87dc7ebe6a225d59528b6ff303a6d0e0'),
 ('public.billing_invoice_atomic(uuid,uuid,jsonb,boolean)','b9fc90c8d66031174a542f359dcf742e'),
 ('public.billing_invoice_convert(uuid,uuid)','ebc11f7220e85bf18390b1a69fc90289'),
 ('public.billing_recurring_atomic(uuid,uuid,jsonb,boolean)','7741e01baa4e29563a8644dee989609f'),
 ('public.billing_atomic_guard()','c1ece9aa9b08d03be30b3376a8344a44'))
SELECT e.signature,p.oid IS NOT NULL AND md5(p.prosrc)=e.source_md5 AS ok
FROM expected e LEFT JOIN pg_proc p ON p.oid=to_regprocedure(e.signature)
ORDER BY e.signature;
COMMIT;
