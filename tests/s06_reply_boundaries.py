"""Real PG role/ACL/source mutation checks for the isolated S06 proposal."""
import copy,json
import psycopg
from psycopg.types.json import Jsonb
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_reply import readback

def denied(operation):
    try:operation()
    except psycopg.Error as exc:
        assert exc.sqlstate in ('42501','PT409','23514'),exc.sqlstate
    else:raise AssertionError('FORBIDDEN_OPERATION_ACCEPTED')

def qualify(c,db,row,other,sid):
    for role in ('anon','authenticated','service_role','beni_office_control','beni_office_worker'):
        assert not c.execute("SELECT has_table_privilege(%s,'beni_office_replies','SELECT,INSERT,UPDATE,DELETE')",(role,)).fetchone()[0]
    for fn in ('beni_office_reply(text,jsonb)','beni_office_reply_read(jsonb)','beni_office_reply_rule(uuid,jsonb)','beni_office_reply_revision_guard()'):
        assert not c.execute('SELECT has_function_privilege(\'anon\',%s,\'EXECUTE\')',(fn,)).fetchone()[0]
        assert not c.execute('SELECT has_function_privilege(\'authenticated\',%s,\'EXECUTE\')',(fn,)).fetchone()[0]
    worker=PgRpc(row['worker']['database'])
    denied(lambda:worker.rpc('beni_office_reply',{'action':'control_status','a':{'source_id':row['job_id'],'actor_id':row['actor_id']}}).execute())
    denied(lambda:PgRpc(other['control']['database']).rpc('beni_office_reply',{'action':'control_status','a':{'source_id':row['job_id'],'actor_id':row['actor_id']}}).execute())
    denied(lambda:worker.rpc('beni_office_reply',{'action':'complete','a':{'source_id':row['job_id'],'mandate_id':row['mandate']['id'],'revision':1,'lease_revision':1,'destination':'http://127.0.0.1:20001','payload':{}}}).execute())
    reader=PgRpc({**db,'user':'service_role'})
    assert readback(reader,row['actor_id'],row['matter_id'],row['job_id'],sid)['fresh'] is True
    assert readback(reader,other['actor_id'],row['matter_id'],row['job_id'],sid) is None
    original=c.execute('SELECT tekst,quality_detail FROM staging_memory WHERE id=%s',(sid,)).fetchone()
    text,detail=original
    candidate=copy.deepcopy(detail);rev=detail['n06_rev'];digest=__import__('hashlib').sha256((text+' Nova izmena.').encode()).hexdigest()
    candidate['n06_rev']=rev+1;candidate['n06_text_sha256']=digest
    candidate['n06_client_reply'].update(rev=rev+1,tekst_sha256=digest)
    candidate['revision_history']=[*detail.get('revision_history',[]),{'rev':rev,'sha256':detail['n06_text_sha256'],'tekst':text}]
    def rejected_edit():
        with psycopg.connect(**{**db,'user':'service_role'}) as web:
            denied(lambda:web.execute('UPDATE staging_memory SET tekst=%s,quality_detail=%s WHERE id=%s',(text+' Nova izmena.',Jsonb(candidate),sid)))
        assert c.execute('SELECT tekst,quality_detail FROM staging_memory WHERE id=%s',(sid,)).fetchone()==original
    settings=c.execute('SELECT settings FROM kancelarije WHERE id=%s',(row['office_id'],)).fetchone()[0]
    modes=('rule_paused','instruction_drift_same_version_hash','case_source_revision','mandate_revoked')
    for mode in modes:
        changed=copy.deepcopy(settings)
        if mode.startswith('rule') or mode.startswith('instruction'):
            rule=next(x for x in changed['preparation_rules']['items'] if x['id']==row['rule_id'])
            if mode=='rule_paused':rule['state']='PAUSED'
            else:rule['instruction']['task']='Drugi zadatak bez odgovarajuće nove revizije.'
            c.execute('UPDATE kancelarije SET settings=%s WHERE id=%s',(Jsonb(changed),row['office_id']))
        elif mode=='case_source_revision':c.execute('UPDATE predmeti SET n06_source_revision=n06_source_revision+1 WHERE id=%s',(row['matter_id'],))
        else:c.execute('UPDATE beni_processing_mandates SET active=false WHERE id=%s',(row['mandate']['id'],))
        try:
            assert readback(reader,row['actor_id'],row['matter_id'],row['job_id'],sid)['fresh'] is False,mode
            rejected_edit()
        finally:
            if mode.startswith('rule') or mode.startswith('instruction'):c.execute('UPDATE kancelarije SET settings=%s WHERE id=%s',(Jsonb(settings),row['office_id']))
            elif mode=='case_source_revision':c.execute('UPDATE predmeti SET n06_source_revision=n06_source_revision-1 WHERE id=%s',(row['matter_id'],))
            else:c.execute('UPDATE beni_processing_mandates SET active=true WHERE id=%s',(row['mandate']['id'],))
    return {'direct_table_and_public_execute':'DENIED','foreign_control_and_reader':'DENIED','stale_lease_publication':'DENIED',
        'changed_basis_update_boundary':list(modes),'preserved_text_history':True,'new_model_calls':0,
        'fixture_reset_scope':'owned temporary LAB only; no production repair/renewal'}
