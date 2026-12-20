-- LOCAL additive proposal. Existing S08 Office functions/guards are untouched.
-- Normal intake can persist source evidence when the existing provenance flag
-- is explicitly enabled, after this schema is qualified. Never a startup DDL.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
-- Do not create/alter source_provenance: the preserved S08 Office proposal
-- owns that column and requires its absence at its own initial preflight.
-- Normal intake evidence lives inside this one source_review snapshot.
ALTER TABLE public.intake_documents ADD COLUMN source_review jsonb
 CHECK (source_review IS NULL OR (jsonb_typeof(source_review)='object'
   AND (source_review->>'version') IS NOT DISTINCT FROM '1' AND octet_length(source_review::text)<=2097152));
COMMIT;
