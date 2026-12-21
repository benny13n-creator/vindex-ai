-- Local additive proposal. Read-only search, not a business identity key.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
CREATE FUNCTION public.fold_serbian_search(p_text text) RETURNS text
LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE r text:=p_text; k text; v text;
BEGIN
 FOR k,v IN SELECT key,value FROM jsonb_each_text('{"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "dj", "е": "e", "ж": "z", "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n", "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "c", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "c", "џ": "dz", "ш": "s", "č": "c", "ć": "c", "đ": "dj", "š": "s", "ž": "z", "А": "a", "Б": "b", "В": "v", "Г": "g", "Д": "d", "Ђ": "dj", "Е": "e", "Ж": "z", "З": "z", "И": "i", "Ј": "j", "К": "k", "Л": "l", "Љ": "lj", "М": "m", "Н": "n", "Њ": "nj", "О": "o", "П": "p", "Р": "r", "С": "s", "Т": "t", "Ћ": "c", "У": "u", "Ф": "f", "Х": "h", "Ц": "c", "Ч": "c", "Џ": "dz", "Ш": "s", "Č": "c", "Ć": "c", "Đ": "dj", "Š": "s", "Ž": "z"}'::jsonb) LOOP
  r:=replace(r,k,v);
 END LOOP;
 RETURN btrim(regexp_replace(lower(r),'[^a-z0-9]+',' ','g'));
END $$;
REVOKE ALL ON FUNCTION public.fold_serbian_search(text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.fold_serbian_search(text) TO service_role;
CREATE FUNCTION public.search_matter_text(p_actor uuid,p_query text,p_limit integer DEFAULT 5)
RETURNS TABLE(id uuid,naziv text,opis text,tip text,status text,broj_predmeta text,sud_naziv text)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public AS $$
 WITH q AS (SELECT public.fold_serbian_search(left(p_query,200)) AS value)
 SELECT p.id,p.naziv::text,p.opis::text,p.tip::text,p.status::text,p.broj_predmeta::text,p.sud_naziv::text
 FROM public.predmeti p CROSS JOIN q
 WHERE p.user_id=p_actor AND p.brisanje_zapoceto IS NULL AND q.value<>'' AND (
  position(q.value IN public.fold_serbian_search(coalesce(p.naziv,'')))>0 OR
  position(q.value IN public.fold_serbian_search(coalesce(p.opis,'')))>0 OR
  position(q.value IN public.fold_serbian_search(coalesce(p.sud_naziv,'')))>0 OR
  position(q.value IN public.fold_serbian_search(coalesce(p.tuzilac,'')))>0 OR
  position(q.value IN public.fold_serbian_search(coalesce(p.tuzeni,'')))>0 OR
  position(replace(q.value,' ','') IN replace(public.fold_serbian_search(coalesce(p.broj_predmeta,'')),' ',''))>0)
 ORDER BY p.created_at DESC,p.id LIMIT least(greatest(coalesce(p_limit,5),1),200);
$$;
REVOKE ALL ON FUNCTION public.search_matter_text(uuid,text,integer) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.search_matter_text(uuid,text,integer) TO service_role;
COMMIT;
