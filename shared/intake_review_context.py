"""Source-bound read-only proposals. Reuse hearing/deadline parsers, no writer.

An OCR/document date never becomes a confirmed delivery date. Calculating a
legal deadline and scheduling a hearing remain existing lawyer workflows.
"""
import re

from shared.rociste_iz_teksta import nadji_rocista, preslovi


def review_context(text, provenance, pages=None):
    from uploaded_doc.deadline_parser import ekstrahuj_rokove
    head=' '.join(preslovi(text[:400]).upper().split())
    summons='SUDSKI POZIV' in head
    lawsuit=bool(re.search(r'\bTU[ŽZ]B',head))
    kind='ambiguous' if summons and lawsuit else ('court_summons' if summons else ('lawsuit' if lawsuit else 'other'))
    hearings=[]
    for h in nadji_rocista(text):
        quote=h['citat']; normalized=' '.join(quote.split())
        located=[i+1 for i,p in enumerate(pages or []) if normalized in ' '.join(preslovi(p).split())]
        hearings.append({'date':h['datum'].isoformat(),'time':h['vreme'],'room':h['sudnica'],
                         'source_quote':quote,'quote_transliterated':quote not in text,
                         'pages':located,'state':'PROPOSED'})
    relative=[]; source=preslovi(text)
    for r in ekstrahuj_rokove(source):
        if r['tip']!='relativni':continue
        tail=source[r['kraj']:r['kraj']+80]
        trigger=re.match(r'\s*(?:od\s+)?(?:dana\s+)?(prijema|dostave|uru[čc]enja)\b',tail,re.I)
        relative.append({'text':r['vrednost'],'trigger_text':trigger.group(0).strip() if trigger else None,
                         'trigger':'receipt' if trigger else 'unconfirmed',
                         'confirmed_receipt_date':None,'calendar_date':None,
                         'source_quote':r['kontekst'],'quote_transliterated':source!=text,
                         'state':'NEEDS_LAWYER_REVIEW'})
    # Explicit limits, not a silently complete first page. Original is kept.
    truncated=len(hearings)>64 or len(relative)>64
    return {'version':1,'source_id':provenance['source_id'],'original_sha256':provenance['original_sha256'],
            'document_kind':kind,'requires_review':summons or truncated,
            'hearing_proposals':hearings[:64],'relative_deadlines':relative[:64],
            'truncated':truncated,'delivery_date_confirmed':False}
