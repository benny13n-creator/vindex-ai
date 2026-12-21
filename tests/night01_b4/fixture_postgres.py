"""Native PG reproduction; HTTP/Auth transport double, not GoTrue/PostgREST acceptance."""
import hashlib,json,os,secrets
from pathlib import Path
from uuid import uuid4
import httpx,psycopg,pytest
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.night01_b4 import contract as contract
from scripts.night01_b4 import fixture as fixture
ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture
def native_fixture(monkeypatch,request):
    parent=Path(os.environ['NIGHT01_RUNTIME']).resolve()
    assert parent.name=='runtime' and parent.parent.name=='night-01-scan-intake'
    home=parent/str(uuid4());home.mkdir(exist_ok=False);control=home/'control';control.mkdir()
    pg=OwnedPostgres(home,Path(os.environ['NIGHT01_PG_BIN']),home.name)
    report={'kind':'B4_FIXTURE_NATIVE_PG','auth':'HTTP_AUTH_DOUBLE','transport':'HTTPX_MOCK_TO_REAL_PSYCOPG','requests':[],'schema':[]}
    try:
        report['server']=pg.start()
        with psycopg.connect(**pg.db,autocommit=True) as c:
            c.execute((ROOT/'scripts/s13_finance_lab/bootstrap.sql').read_text(encoding='utf-8'))
            c.execute('CREATE SCHEMA storage; CREATE TABLE storage.buckets(id text PRIMARY KEY,name text,public boolean)')
            rows=list(contract.schema())
            if getattr(request,'param',None)=='frozen_ci':
                rows=[(m,t) for m,t in rows if m['path']!='migrations/002_klijenti_crm.sql']
                frozen=json.loads((ROOT/'tests/night01_b4/ci-50747582640-schema.json').read_text(encoding='utf-8'))
                assert [{'path':m['path'],'executed_sha256':hashlib.sha256(t.encode()).hexdigest()} for m,t in rows]==frozen['schema']
            for meta,sql in rows:
                c.execute(sql);report['schema'].append({'path':meta['path'],'executed_sha256':hashlib.sha256(sql.encode()).hexdigest()})
        real_client=httpx.Client
        def transport(request):
            path=request.url.path;body=json.loads(request.content);tag={'/auth/v1/admin/users':'AUTH','/rest/v1/profiles':'PROFILE','/rest/v1/user_roles':'ROLE','/rest/v1/predmeti':'MATTER'}[path]
            call={'stage':tag};report['requests'].append(call)
            with psycopg.connect(**pg.db,autocommit=True) as c:
                try:
                    if tag=='AUTH':
                        uid=str(uuid4());c.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(uid,body['email']));answer={'id':uid}
                    else:
                        c.execute('SET ROLE service_role')
                        if tag=='PROFILE':
                            row=c.execute('INSERT INTO profiles(id,email) VALUES(%s,%s) RETURNING id',(body['id'],body['email'])).fetchone();answer=[{'id':str(row[0])}]
                        elif tag=='ROLE':
                            row=c.execute('INSERT INTO user_roles(user_id,rola) VALUES(%s,%s) RETURNING user_id',(body['user_id'],body['rola'])).fetchone();answer=[{'user_id':str(row[0])}]
                        else:
                            row=c.execute('INSERT INTO predmeti(user_id,naziv,tip,opis,postupak,tuzilac) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id',(body['user_id'],body['naziv'],body['tip'],body['opis'],body.get('postupak'),body.get('tuzilac'))).fetchone();answer=[{'id':str(row[0])}]
                    call['status']=201;return httpx.Response(201,json=answer)
                except psycopg.Error as e:
                    call['sqlstate']=e.sqlstate;call['status']=404 if e.sqlstate=='42P01' else 400
                    # PostgREST status mapping is an explicit double. No raw DB
                    # exception, email, JWT, password or response body is logged.
                    return httpx.Response(call['status'],json={'code':'PGRST205' if e.sqlstate=='42P01' else e.sqlstate})
        monkeypatch.setattr(fixture.httpx,'Client',lambda **kw:real_client(**kw,transport=httpx.MockTransport(transport)))
        real_path=Path
        monkeypatch.setattr(fixture,'Path',lambda p:control if p=='/lab/control' else real_path(p))
        monkeypatch.setenv('R13_NIGHT01_B4','1');monkeypatch.setenv('SUPABASE_URL','http://api-gw:8000');monkeypatch.setenv('SUPABASE_SERVICE_KEY','LOCAL_SYNTHETIC_NOT_A_KEY')
        yield pg,control,report
    finally:
        report['cleanup']=pg.cleanup()
        private=control/'b4-private.json'
        assert not control.is_symlink() and control.resolve().parent==home.resolve() and not private.is_symlink()
        private.unlink(missing_ok=True)
        report['private_config_present_after_cleanup']=private.exists()
        (home/'fixture-manifest.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')


def test_fixture_required_dependencies_and_both_actors(native_fixture):
    pg,control,report=native_fixture
    fixture.main()
    assert (control/'b4-private.json').is_file()
    assert all(x['status']==201 for x in report['requests'])
    assert [x['stage'] for x in report['requests']]==['AUTH','PROFILE','ROLE']*2+['MATTER']*2
    with psycopg.connect(**pg.db) as c:
        assert c.execute('SELECT count(*) FROM user_roles').fetchone()[0]==2
        assert c.execute('SELECT count(*) FROM predmeti').fetchone()[0]==2
        assert c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM intake_documents').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM intake_field_applications').fetchone()[0]==0
        assert c.execute("SELECT count(*) FROM predmeti WHERE opis IN ('MANUAL NOTE MUST REMAIN','FOREIGN MATTER UNCHANGED')").fetchone()[0]==2
    safe=json.loads((control/'b4-fixture-result.json').read_text())
    assert safe['ok'] is True and safe['stage']=='COMPLETE' and safe['completed']==list(fixture.STAGES)
    before=list(report['requests'])
    with pytest.raises(fixture.FixtureFailure,match='B4_FIXTURE_REUSE_REFUSED'):fixture.main()
    assert report['requests']==before



@pytest.mark.parametrize('native_fixture',['frozen_ci'],indirect=True)
def test_frozen_ci_schema_proves_missing_role_relation_and_safe_stop(native_fixture):
    pg,control,report=native_fixture
    with psycopg.connect(**pg.db) as c:assert c.execute("SELECT to_regclass('public.user_roles')").fetchone()[0] is None
    with pytest.raises(fixture.FixtureFailure,match='B4_FIXTURE_FAILED'):fixture.main()
    assert report['requests']==[{'stage':'AUTH','status':201},{'stage':'PROFILE','status':201},{'stage':'ROLE','sqlstate':'42P01','status':404}]
    safe=json.loads((control/'b4-fixture-result.json').read_text())
    assert safe=={'ok':False,'stage':'ROLE_OWNER','status':404,'code':'PGRST205','completed':['AUTH_OWNER','PROFILE_OWNER']}
    assert not (control/'b4-private.json').exists()
    before=list(report['requests'])
    with pytest.raises(fixture.FixtureFailure,match='B4_FIXTURE_REUSE_REFUSED'):fixture.main()
    assert report['requests']==before


def test_observer_executes_on_exact_canonical_schema(native_fixture):
    from scripts.night01_b4.runner import OBSERVE
    pg,control,report=native_fixture
    with psycopg.connect(**pg.db,autocommit=True) as c:
        cur=c.cursor()
        cur.execute(OBSERVE,prepare=False)
        while cur.description is None:
            assert cur.nextset()
        result=json.loads(cur.fetchone()[0])
        assert result['job_count']==0 and result['linked_results']==0 and result['field_decisions']==0
        assert len(result['RLS'])==3 and all(r['enabled'] for r in result['RLS'])
