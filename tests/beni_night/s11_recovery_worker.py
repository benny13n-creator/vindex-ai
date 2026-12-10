"""Controlled archive transport and process barrier; no official source adapter."""
import argparse,hashlib,json,os,sqlite3,time
from contextlib import closing
from datetime import date
from pathlib import Path
from tests.beni_night import offline
from shared.beni_legal_feed import FeedResult,LawNotice
from shared.beni_legal_coverage import ArchiveInventory,LegalCoverageLedger


def run(folder,pause_first=False):
    ledger=LegalCoverageLedger(folder/'ledger.sqlite')
    manifest=json.loads((folder/'expected.json').read_text())
    if manifest is None:
        return {'status':'INCOMPLETE_NO_INVENTORY','requested':[], 'pid':os.getpid(),'network':offline.snapshot()}
    day=date.fromisoformat(manifest['day'])
    inventory=ArchiveInventory(day,'SYNTHETIC independent issue catalog',
                               frozenset(item['sha256'] for item in manifest['issues']))
    admitted=ledger.archive_items(inventory)
    known={n.snapshot_hash for n in admitted};requested=[]
    for item in manifest['issues']:
        if item['sha256'] in known:continue
        raw=(folder/(item['id']+'.txt')).read_bytes()
        with closing(sqlite3.connect(folder/'transport.sqlite')) as witness,witness:
            witness.execute('CREATE TABLE IF NOT EXISTS calls (source_id TEXT, sha256 TEXT)')
            witness.execute('INSERT INTO calls VALUES (?, ?)',(item['id'],hashlib.sha256(raw).hexdigest()))
        assert hashlib.sha256(raw).hexdigest()==item['sha256'],'ARCHIVE_SOURCE_FINGERPRINT_MISMATCH'
        notice=LawNotice(item['id'],'https://www.pravno-informacioni-sistem.rs/synthetic/'+item['id'],
                         day,raw.decode(),item['sha256'])
        ledger.observe(FeedResult('ok',(notice,),1));requested.append(item['id'])
        if pause_first:
            (folder/'first-committed.json').write_text(json.dumps({'source_id':item['id'],'pid':os.getpid()}))
            while not (folder/'release').exists():time.sleep(.05)
    body=ledger.archive_items(inventory)
    complete=ledger.accept_archive_day(inventory,FeedResult('ok' if body else 'empty',body,len(body)))
    coverage=ledger.coverage(day,day)
    return {'status':'COMPLETE' if complete else 'INCOMPLETE','requested':requested,
            'source_ids':sorted(n.source_id for n in body),'pid':os.getpid(),
            'through':str(coverage.through),'gaps':[[str(a),str(b)] for a,b in coverage.gaps],
            'network':offline.snapshot()}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--pause-first',action='store_true')
    args=parser.parse_args();print(json.dumps(run(args.folder,args.pause_first)))
