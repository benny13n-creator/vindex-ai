"""Diagnostic counterexample: legacy global FIFO is not an Office fairness proof."""
import asyncio,json
from pathlib import Path
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import postavi_solo,A,B
from tests.beni_night.support import receipt_storage,reaper_filters

def main():
    mp=pytest.MonkeyPatch()
    try:
        client,db=postavi_solo(mp);receipt_storage(mp);reaper_filters(mp)
        from shared.intake_worker import IntakeWorker
        from uploaded_doc.extractor import extract
        mp.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
        def receive(h,label):
            r=client.post('/api/smart-intake/documents',headers=h,data={'receipt_ids':str(uuid4())},files=[('files',(label+'.txt',('NIGHT SYNTHETIC '+label+'. Source waiting for review.').encode(),'text/plain'))])
            assert r.status_code==202 and r.json()['rezultati'][0]['ok'];return r.json()['rezultati'][0]['job_id']
        a=[receive(A,'A-'+str(i)) for i in range(20)]
        b=receive(B,'URGENT-B');worker=IntakeWorker(worker_id='night-existing-legacy-fifo')
        completed_before_b=[]
        for _ in range(21):
            assert asyncio.run(worker._tick())
            if next(j for j in db.tabele['intake_jobs'] if j['id']==b)['status']=='awaiting_review':break
            completed_before_b=[j['id'] for j in db.tabele['intake_jobs'] if j['id'] in a and j['status']=='awaiting_review']
        passed=len(completed_before_b)<20
        out={'criterion':'S09-08','outcome':'PASS' if passed else 'FAIL_LEGACY_COUNTEREXAMPLE','scope':'actual legacy API and worker, memory Auth/DB; NOT the scoped Office path','A_backlog':20,'A_processed_before_B':len(completed_before_b),'B_readable_by_B':client.get('/api/smart-intake/jobs/'+b,headers=B).status_code==200,'B_denied_to_A':client.get('/api/smart-intake/jobs/'+b,headers=A).status_code==404,'required_scoped_office_service_probe':'BLOCKED_DOCKER_UNAVAILABLE','new_priority_service':False}
        Path('../evidence/S09-fairness.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8');print(json.dumps(out))
        return 0 if passed else 2
    finally:mp.undo()

if __name__=='__main__':
    from tests.beni_night import offline
    from tests import conftest  # existing isolated test-only key/bootstrap, dotenv disabled
    code=main();assert offline.snapshot()['unexpected_outbound_attempts']==0;raise SystemExit(code)
