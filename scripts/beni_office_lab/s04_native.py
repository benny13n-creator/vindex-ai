"""Real scoped LOGIN/SQL proof. This is explicitly not Auth/HTTP/Gmail proof."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from psycopg import sql

from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.pg_rpc import PgRpc
from scripts.beni_office_lab.release_qualification import baseline
from scripts.beni_office_lab.release_schema import package
from scripts.beni_office_lab.resources import seed, ROOT

SOURCE = ROOT / 'migrations/166_beni_office_mailbox_admission.sql'


def qualify(runtime, *, preexisting_membership=True, source_sql=None):
    candidate=source_sql if source_sql is not None else SOURCE.read_text(encoding="utf-8")
    proof = {}
    with cluster(runtime) as (c, db, temp):
        baseline(c)
        c.execute((ROOT / 'migrations/154_beni_mailbox_connections.sql').read_text(encoding='utf-8'))
        for item in package():
            c.execute(item['sql'])
        for signature in ('beni_office_operation(jsonb)', 'beni_office_queue(text,jsonb)'):
            before = c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid=%s::regprocedure", (signature,)).fetchone()[0]
            c.execute('BEGIN')
            c.execute(sql.SQL('GRANT EXECUTE ON FUNCTION public.{} TO PUBLIC').format(sql.SQL(signature)))
            try:
                c.execute(candidate)
            except psycopg.errors.RaiseException as exc:
                assert 'OFFICE_MAILBOX_PREDECESSOR_ACL' in str(exc)
                c.execute('ROLLBACK')
            else:
                raise AssertionError('S04_DEFAULT_PUBLIC_ACL_ACCEPTED')
            assert c.execute("SELECT to_regclass('public.beni_office_mailbox_grants') IS NULL").fetchone()[0]
            assert before == c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid=%s::regprocedure", (signature,)).fetchone()[0]
        proof['unknown_predecessor_acl'] = 'OPERATION_AND_QUEUE_REFUSED_WITHOUT_DDL'
        if preexisting_membership:c.execute('GRANT beni_office_store TO postgres')
        c.execute(candidate)
        assert c.execute("SELECT EXISTS(SELECT FROM pg_auth_members WHERE roleid='beni_office_store'::regrole AND member='postgres'::regrole)").fetchone()[0] is preexisting_membership
        if preexisting_membership:c.execute('REVOKE beni_office_store FROM postgres')
        proof['operator_membership_restored']='PASS'
        users = {label: str(uuid4()) for label in ('A', 'B', 'member')}
        for uid in users.values():
            c.execute('INSERT INTO auth.users VALUES(%s)', (uid,))
        rows = seed(c, db, users)
        controls = {label: PgRpc(row['control']['database']) for label, row in rows.items()}
        def call(label, action, args):
            return controls[label].rpc('beni_office_mailbox', {'action': action, 'a': args}).execute().data
        connections = {}
        for label in ('A', 'B'):
            for index in (1, 2):
                cid = str(uuid4()); connections[label+str(index)] = cid
                c.execute("INSERT INTO beni_mailbox_connections(id,user_id,provider,account_id,mailbox,granted_scopes,selection,credential_envelope,token_expires_at,state,cursor) "
                          "VALUES(%s,%s,'gmail',%s,%s,ARRAY['https://www.googleapis.com/auth/gmail.readonly'],%s::jsonb,%s,clock_timestamp()+interval '1 hour','ACTIVE',%s::jsonb)",
                          (cid, users[label], label+str(index)+'@example.invalid', label+str(index)+'@example.invalid',
                           json.dumps({'kind': 'label', 'id': 'Label-S04', 'allow_processing': False}), 'mbx1:lab:'+('A'*60),
                           json.dumps({'history_id': '10', 'page_token': None})))
        def admission(label, connection=None, occurrence='event1', **changes):
            origin = 'http://127.0.0.1:20001'
            operations = ['source_metadata', 'source_bytes', 'decrypt', 'result_read', 'result_write']
            policy = {'operations': operations, 'destinations': {op: origin for op in operations},
                      'expires_at': (datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()}
            policy['destinations']['decrypt'] = 'local:aes256gcm'
            return dict(actor_id=users[label], matter_id=rows[label]['matter_id'], connection_id=connection or connections[label+'1'],
                        selection_id='Label-S04', occurrence_id=occurrence, raw_sha256='a'*64, content_sha256='b'*64,
                        mime_type='text/plain', classification='SYNTHETIC', policy=policy) | changes
        initial_jobs = c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]
        for data in (admission('A', connections['B1']), admission('A', classification='UNKNOWN'),
                     admission('A', actor_id=users['member'], matter_id=rows['A']['second_matter_id'])):
            try:
                call('A', 'grant', data)
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError('S04_FOREIGN_OR_UNKNOWN_ADMITTED')
        assert c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0] == initial_jobs
        proof['foreign_connection_unknown_class_restricted_matter'] = 'DENIED_BEFORE_RECEIPT'
        grants = {}; frozen = {}
        for label in ('A', 'B'):
            data = admission(label)
            frozen[label] = data
            grants[label] = call(label, 'grant', data)
            assert call(label, 'grant', data) == grants[label]
            assert len(call(label, 'connections', {'actor_id': users[label], 'matter_id': rows[label]['matter_id']})) == 2
            assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s', (grants[label]['id'],)).fetchone()[0] == 1
        proof['owner_scope_replay_two_offices'] = 'PASS'
        try:
            call('B', 'status', {'id': grants['A']['id'], 'actor_id': users['B'], 'matter_id': rows['B']['matter_id']})
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError('S04_FOREIGN_STATUS')
        worker = PgRpc(rows['A']['worker']['database'])
        try:
            worker.rpc('beni_office_mailbox', {'action': 'lease', 'a': {'id': grants['A']['id'], 'revision': 1, 'lease_owner': str(uuid4())}}).execute()
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError('S04_WORKER_CREDENTIAL_ACCESS')
        proof['worker_has_no_mail_credentials_or_repository'] = 'PASS'
        owner = str(uuid4())
        lease = call('A', 'lease', {'id': grants['A']['id'], 'revision': 1, 'lease_owner': owner})
        args = {'id': grants['A']['id'], 'revision': 1, 'lease_owner': owner, 'connection_version': lease['connection_version']}
        assert call('A', 'lease', {'id': grants['A']['id'], 'revision': 1, 'lease_owner': str(uuid4())})['busy']
        result = call('A', 'received', args | {'cursor': {'history_id': '11', 'page_token': None}})
        assert result['ingested'] and call('A', 'readback', {'id': grants['A']['id'], 'revision': 1})['ingested']
        # Feature OFF cannot claim this newly admitted mailbox job. The same
        # actual worker role succeeds only with explicit server-owned opt-in.
        assert worker.rpc('beni_office_queue', {'action': 'claim', 'a': {'lease_seconds': 30}}).execute().data is None
        claimed = worker.rpc('beni_office_queue', {'action': 'claim', 'a': {'lease_seconds': 30, 'mailbox_enabled': True}}).execute().data
        assert claimed['source_id'] == grants['A']['id'] and claimed['mailbox_source'] is True
        c.execute("UPDATE beni_processing_sources SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s", (grants['A']['id'],))
        assert worker.rpc('beni_office_queue', {'action':'reap','a':{}}).execute().data == 0
        assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(grants['A']['id'],)).fetchone()[0] == 'preprocessing'
        proof['single_ingress_lease_publication_readback_off_claim'] = 'PASS'
        changed = frozen['A'] | {'raw_sha256': 'c'*64}
        try:
            call('A', 'grant', changed)
        except psycopg.Error as exc:
            assert exc.sqlstate == 'PT409'
        else:
            raise AssertionError('S04_CHANGED_EVENT_ACCEPTED')
        assert c.execute('SELECT raw_sha256 FROM beni_office_mailbox_grants WHERE id=%s', (grants['A']['id'],)).fetchone()[0] == 'a'*64
        proof['changed_source_conflict_preserves_original'] = 'PASS'
        revoke = call('A', 'revoke', {'id': grants['A']['id'], 'revision': 1, 'actor_id': users['A'], 'matter_id': rows['A']['matter_id']})
        assert revoke['active'] is False and revoke['last_issue'] == 'revoked'
        c.execute("UPDATE beni_processing_sources SET lease_until=clock_timestamp()+interval '30 seconds' WHERE id=%s", (grants['A']['id'],))
        try:
            worker.rpc('beni_office_operation', {'a':{'source_id':claimed['source_id'],'mandate_id':claimed['mandate_id'],
                'revision':claimed['revision'],'lease_revision':claimed['lease_revision'],
                'operation':'result_write','destination':'http://127.0.0.1:20001'}}).execute()
        except psycopg.errors.InsufficientPrivilege as exc:
            assert 'OFFICE_MAILBOX_PERMISSION_CHANGED' in str(exc)
        else:
            raise AssertionError('S04_REVOKED_PUBLICATION_ALLOWED')
        with psycopg.connect(**rows['A']['worker']['database']) as w:
            assert w.execute('SELECT public.beni_office_mailbox_allowed(%s)', (grants['A']['id'],)).fetchone()[0] is False
            assert not w.execute("SELECT has_table_privilege(current_user,'public.beni_mailbox_connections','SELECT')").fetchone()[0]
        proof['processing_revoke_and_no_direct_table_read'] = 'PASS'
        c.execute("UPDATE beni_office_mailbox_grants SET expires_at=clock_timestamp()-interval '1 second' WHERE id=%s", (grants['B']['id'],))
        try:
            call('B', 'lease', {'id': grants['B']['id'], 'revision': 1, 'lease_owner': str(uuid4())})
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError('S04_EXPIRED_MANDATE_ACCEPTED')
        proof['expired_mandate'] = 'DENIED'
        bounded = call('A','grant',admission('A',connections['A2'],occurrence='bounded'))
        for _ in range(3):
            owner=str(uuid4())
            lease=call('A','lease',{'id':bounded['id'],'revision':1,'lease_owner':owner})
            call('A','note',{'id':bounded['id'],'revision':1,'lease_owner':owner,'connection_version':lease['connection_version'],'issue':'rate_limited'})
        stopped=call('A','lease',{'id':bounded['id'],'revision':1,'lease_owner':str(uuid4())})
        assert stopped == {'stopped':True,'issue':'attempt_limit'}
        status=call('A','status',{'id':bounded['id'],'actor_id':users['A'],'matter_id':rows['A']['matter_id']})
        assert status['attempts']==3 and status['last_issue']=='attempt_limit' and not status['result_available']
        proof['bounded_failures_survive_fresh_rpc_connections']='PASS'
        independent=call('A','grant',admission('A',connections['A2'],occurrence='office-mandate-revoke'))
        mid=str(UUID(hashlib.md5(('mailbox-mandate:'+independent['id']).encode(),usedforsecurity=False).hexdigest()))
        controls['A'].rpc('beni_office_mandate',{'action':'revoke','a':{'id':mid,'expected_revision':1}}).execute()
        assert c.execute('SELECT active FROM beni_office_mailbox_grants WHERE id=%s',(independent['id'],)).fetchone()[0]
        try:
            call('A','lease',{'id':independent['id'],'revision':1,'lease_owner':str(uuid4())})
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:raise AssertionError('S04_OFFICE_MANDATE_REVOKED_CONTENT_LEASE')
        proof['independent_office_mandate_revoke_before_content']='PASS'
        changed_binding=call('A','grant',admission('A',connections['A2'],occurrence='changed-binding'))
        c.execute("UPDATE beni_processing_sources SET content_sha256=%s WHERE id=%s",('d'*64,changed_binding['id']))
        try:
            call('A','lease',{'id':changed_binding['id'],'revision':1,'lease_owner':str(uuid4())})
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:raise AssertionError('S04_CHANGED_SOURCE_BINDING_ALLOWED')
        assert c.execute('SELECT content_sha256 FROM beni_office_mailbox_grants WHERE id=%s',(changed_binding['id'],)).fetchone()[0]=='b'*64
        proof['changed_authoritative_source_binding_before_content']='PASS'
        hidden=call('A','grant',admission('A',connections['A2'],occurrence='hidden-connection'))
        hidden_owner=str(uuid4())
        hidden_lease=call('A','lease',{'id':hidden['id'],'revision':1,'lease_owner':hidden_owner})
        call('A','received',{'id':hidden['id'],'revision':1,'lease_owner':hidden_owner,'connection_version':hidden_lease['connection_version'],'cursor':{'history_id':'11','page_token':None}})
        execution=worker.rpc('beni_office_queue',{'action':'claim','a':{'lease_seconds':30,'mailbox_enabled':True}}).execute().data
        assert execution['source_id']==hidden['id']
        c.execute('UPDATE beni_mailbox_connections SET user_id=%s WHERE id=%s',(users['B'],connections['A2']))
        with psycopg.connect(**rows['A']['worker']['database']) as w:
            assert w.execute('SELECT public.beni_office_mailbox_allowed(%s)',(hidden['id'],)).fetchone()[0] is False,'S04_HIDDEN_CONNECTION_NOT_FALSE'
        operation={'source_id':hidden['id'],'mandate_id':execution['mandate_id'],'revision':1,'lease_revision':execution['lease_revision'],'operation':'source_metadata','destination':'http://127.0.0.1:20001'}
        try:worker.rpc('beni_office_operation',{'a':operation}).execute()
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError('S04_HIDDEN_CONNECTION_OPERATION_ALLOWED')
        c.execute('UPDATE beni_mailbox_connections SET user_id=%s WHERE id=%s',(users['A'],connections['A2']))
        assert worker.rpc('beni_office_operation',{'a':operation}).execute().data['id']==hidden['id']
        proof['rls_hidden_connection_is_false_not_null_and_denies_operation']='PASS'



        return {'outcome': 'PASS', 'native_scenarios': proof, 'postgres_version': c.execute('SELECT version()').fetchone()[0],
                'sql_bytes': len(candidate.encode()), 'sql_sha256': hashlib.sha256(candidate.encode()).hexdigest(),
                'real_auth_http_storage_gmail': 'NOT_CLAIMED', 'new_spend': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--runtime', required=True); parser.add_argument('--evidence', required=True)
    parser.add_argument('--baseline-ref')
    args = parser.parse_args()
    from scripts.beni_office_lab.release_schema import git
    candidate=git('show',args.baseline_ref+':migrations/166_beni_office_mailbox_admission.sql').decode() if args.baseline_ref else None
    result = qualify(args.runtime,source_sql=candidate)
    without = qualify(args.runtime+'-without-membership',preexisting_membership=False,source_sql=candidate)
    assert without['outcome']=='PASS'
    result['operator_membership_paths']={'preexisting':'PASS','absent_remains_absent':'PASS'}
    path = Path(args.evidence); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result))
