-- #10 REVIEW / LAB ONLY: version the two existing ordinary invoice API fields.
-- Preserve all historical values. No guessed proforma flag, due-date backfill,
-- default, invoice issue, data rewrite, role, RLS or tariff change.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
DO $$
BEGIN
 PERFORM id FROM public.fakture LIMIT 0;
 IF EXISTS(SELECT FROM pg_attribute a
  LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
  WHERE a.attrelid='public.fakture'::regclass AND NOT a.attisdropped
   AND a.attname IN ('is_proforma','datum_dospeca')
   AND (a.atttypid<>CASE a.attname WHEN 'is_proforma' THEN 'boolean'::regtype ELSE 'date'::regtype END
       OR a.attnotnull OR a.attgenerated<>'' OR a.attidentity<>'' OR d.oid IS NOT NULL))
 THEN RAISE EXCEPTION 'OUTPUT10_LEGACY_INVOICE_FIELD_DRIFT'; END IF;
END $$;
ALTER TABLE public.fakture ADD COLUMN IF NOT EXISTS is_proforma boolean;
ALTER TABLE public.fakture ADD COLUMN IF NOT EXISTS datum_dospeca date;
COMMIT;
