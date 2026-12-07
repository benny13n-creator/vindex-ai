"""500 actual mixed files through scoped Auth/PG/Storage/worker/readback.

Supplementary to the regular intake/finalize proof: this proves the protected
prepared-document boundary, never claims legacy archive/Genome finalization.
"""
from tests.beni_night.s09_corpus import build
from tests.s08_archive_service import qualify as archive


def inventory(folder, mixed):
    frozen=build(folder)
    events=[]
    for row in frozen['events']:
        office=('B' if row['owner_B']=='B' else 'A') if mixed else 'A'
        name=row['input_id']
        # Preserve the existing conflict/restricted-access controls in the helper.
        if row['index']==0:name='A/E1';office='A'
        if row['index']==19:name='A/E9'
        events.append({'event':name,'office':office,'matter':'TEST-01','file':row['filename'],
            'path':row['path'],'raw_sha256':row['sha256'],'byte_count':row['byte_count'],
            'mime':row['mime'],'ocr_language':'eng','pages':row['physical_pages'],
            'markers':[], 'expect':'awaiting_review' if row['expect']=='review' else row['expect']})
    return {'events':events,'accepted_jobs':sum(x['expect']!='rejected' for x in events)}


def qualify(c,db,rows,sessions,anon,secret,admin_key):
    results=[]
    for mixed in (False,True):
        result=archive(c,db,rows,sessions,anon,secret,admin_key,
            inventory_factory=lambda folder:inventory(folder,mixed),timeout=900,
            crash_receipts=185 if not mixed else None)
        assert result['inputs']==500 and result['accepted']==470
        assert result['review_results']==450 and result['failed']==20 and result['rejected']==30
        if mixed:assert result['B_completed_before_A_backlog_empty'],'S09_SCOPED_FAIRNESS_NOT_OBSERVED'
        results.append(result)
    return {'criterion':'S09_REAL_SCOPED_SUPPLEMENT','outcome':'PASS','cycles':results,
            'regular_legacy_finalizer_and_downstream':'NOT_VERIFIED_BY_THIS_PROOF'}
