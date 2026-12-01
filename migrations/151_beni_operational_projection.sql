-- S16 additive SOURCE PROPOSAL only. NOT APPLIED to production/cloud.
-- Existing numbering convention; independent Beni object, no old policy changes.
-- Enable application explicitly only after this proposal is separately reviewed/applied.
CREATE TABLE public.beni_projection (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    predmet_id uuid NOT NULL REFERENCES public.predmeti(id) ON DELETE CASCADE,
    task_id uuid NOT NULL REFERENCES public.staging_memory(id) ON DELETE CASCADE,
    record_type text NOT NULL CHECK (record_type IN ('item','receipt')),
    scope text NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    payload jsonb NOT NULL CHECK (
        jsonb_typeof(payload) = 'object' AND (
            (record_type = 'item' AND payload ? 'kind'
             AND jsonb_typeof(payload->'kind') = 'string'
             AND payload->>'kind' IN ('clarification','review','delivery'))
            OR (record_type = 'receipt' AND payload ? 'fingerprint'
                AND jsonb_typeof(payload->'fingerprint') = 'string'
                AND payload->>'fingerprint' ~ '^[0-9a-f]{64}$')
        )
    ),
    read_version integer NOT NULL DEFAULT 0 CHECK (read_version >= 0 AND read_version <= version)
);
CREATE INDEX beni_projection_user_items ON public.beni_projection(user_id,record_type);
CREATE UNIQUE INDEX beni_projection_item_business_key
    ON public.beni_projection(user_id,predmet_id,task_id,(payload->>'kind'))
    WHERE record_type = 'item';
ALTER TABLE public.beni_projection ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.beni_projection FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.beni_projection TO service_role;
COMMENT ON TABLE public.beni_projection IS
 'Server-only derived supported task decisions and versioned personal reading; source records remain authoritative. No startup auto-migration. Deletion follows source user/matter/task cascade. Not an independent legal or approval state.';
