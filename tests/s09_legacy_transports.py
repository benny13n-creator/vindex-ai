"""Explicit LAB transports only. Actual Auth, SQL, Storage and writers remain real."""
import hashlib,json,os,socket,sqlite3
from pathlib import Path
from types import SimpleNamespace

class UnexpectedOutbound(BaseException):pass

def database():
    p=Path(os.environ['S09_WITNESS']);assert p.parent.name.startswith('s08-archive-') and p.parent.parent==Path('/tmp')
    c=sqlite3.connect(p,timeout=30)
    c.execute('CREATE TABLE IF NOT EXISTS calls(kind text,sha text,detail text)')
    c.execute('CREATE TABLE IF NOT EXISTS vectors(namespace text,id text,detail text,PRIMARY KEY(namespace,id))')
    return c

def record(kind,text='',detail=None):
    with database() as c:c.execute('INSERT INTO calls VALUES(?,?,?)',(kind,hashlib.sha256(text.encode()).hexdigest(),json.dumps(detail or {})))

def snapshot():
    with database() as c:return {'calls':dict(c.execute('SELECT kind,count(*) FROM calls GROUP BY kind').fetchall()),'vectors':c.execute('SELECT count(*) FROM vectors').fetchone()[0]}

def install():
    assert os.environ.get('R13_CI_LAB')=='1' and os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
    assert os.environ.get('VINDEX_BENI_OFFICE_ENABLED')=='0'
    original_dns=socket.getaddrinfo;original_connect=socket.socket.connect
    allowed={'127.0.0.1','::1'}
    for host in ('api-gw','db'):
        allowed.update(x[4][0] for x in original_dns(host,None))
    canary=[False]
    def deny():record('guard_canary' if canary[0] else 'unexpected_outbound');raise UnexpectedOutbound('S09_UNEXPECTED_OUTBOUND')
    def dns(host,*a,**kw):
        if host not in ('api-gw','db','localhost','127.0.0.1','::1'):return deny()
        return original_dns(host,*a,**kw)
    def connect(sock,address):
        if sock.family in (socket.AF_INET,socket.AF_INET6) and address[0] not in allowed:return deny()
        return original_connect(sock,address)
    socket.getaddrinfo=dns;socket.socket.connect=connect
    original_ex=socket.socket.connect_ex
    def connect_ex(sock,address):
        if sock.family in (socket.AF_INET,socket.AF_INET6) and address[0] not in allowed:return deny()
        return original_ex(sock,address)
    socket.socket.connect_ex=connect_ex
    canary[0]=True
    try:
        def socket_canary():
            with socket.socket() as sock:sock.connect(('192.0.2.1',443))
        for action in (lambda:dns('outbound.invalid',443),socket_canary):
            try:action()
            except UnexpectedOutbound:pass
            else:raise AssertionError('S09_NETWORK_GUARD_FAILED')
    finally:canary[0]=False
    import shared.intake_classify as classify
    import shared.intake_extract as entities
    import uploaded_doc.ingest as ingest
    async def classify_model(client,**kw):
        text=kw['messages'][-1]['content'];record('classification_model_double',text)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'document_type':'other','confidence':.5})))])
    async def extract_model(text):record('entity_model_double',text);return {}
    classify._pozovi_classify_api=classify_model
    entities.extract_free_text_entities=extract_model
    class Embeddings:
        def embed_documents(self,texts):
            record('embedding_double','\n'.join(texts),{'chunks':len(texts)})
            return [[0.0]*3072 for _ in texts]
    class Index:
        def upsert(self,vectors,namespace):
            record('vector_upsert_double',detail={'namespace':namespace,'records':len(vectors)})
            with database() as c:
                for item in vectors:c.execute('INSERT OR REPLACE INTO vectors VALUES(?,?,?)',(namespace,item['id'],json.dumps(item['metadata'],sort_keys=True)))
            return {'upserted_count':len(vectors)}
    ingest._get_embeddings_client=lambda:Embeddings()
    ingest._get_pinecone_index=lambda:Index()
    return snapshot
