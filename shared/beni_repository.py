"""Server-only Beni storage. No schema creation, policy decisions or memory fallback."""
import os,copy

class Conflict(Exception):pass

MAX_SUPPORTED_ROWS=500

def complete_rows(response,limit=MAX_SUPPORTED_ROWS):
    """Exact count detects server-side caps as well as our explicit bound."""
    rows=getattr(response,'data',None);count=getattr(response,'count',None)
    if type(count) is not int or count<0 or count>limit or not isinstance(rows,list) or len(rows)!=count:
        raise RuntimeError('Beni response is incomplete or not acknowledged')
    if any(not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'] for row in rows):
        raise RuntimeError('Beni response identity is not confirmed')
    if len({row['id'] for row in rows})!=len(rows):
        raise RuntimeError('Beni response contains duplicate identities')
    return copy.deepcopy(rows)

def checked_row(row,uid,item=None):
    if row.get('user_id')!=uid or (item is not None and row.get('id')!=item):
        raise RuntimeError('Beni response identity does not match')
    version=row.get('version');read_version=row.get('read_version')
    if type(version) is not int or version<1 or type(read_version) is not int or not 0<=read_version<=version:
        raise RuntimeError('Beni response version is not confirmed')
    if row.get('record_type') not in ('item','receipt') or row.get('scope')!='user:'+uid or not isinstance(row.get('payload'),dict):
        raise RuntimeError('Beni response shape is not confirmed')
    if any(not isinstance(row.get(key),str) or not row[key] for key in ('predmet_id','task_id')):
        raise RuntimeError('Beni response scope is not confirmed')
    return row

def matching_row(row,expected):
    if any(key not in row or row[key]!=value for key,value in expected.items()):
        raise RuntimeError('Beni write representation does not match')
    return row

class SupabaseRepository:
    def __init__(self,supa):self.supa=supa
    def get(self,uid,item):
        r=self.supa.table('beni_projection').select('*',count='exact').eq('id',item).eq('user_id',uid).limit(1).execute()
        rows=complete_rows(r,1)
        return checked_row(rows[0],uid,item) if rows else None
    def list(self,uid):
        r=self.supa.table('beni_projection').select('*',count='exact').eq('user_id',uid).eq('record_type','item').limit(MAX_SUPPORTED_ROWS+1).execute()
        rows=complete_rows(r)
        for row in rows:
            checked_row(row,uid)
            if row['record_type']!='item':raise RuntimeError('Beni list returned an unexpected record')
        return rows
    def insert(self,row):
        try:
            r=self.supa.table('beni_projection').insert(copy.deepcopy(row),count='exact',returning='representation').execute()
        except Exception as exc:
            if getattr(exc,'code',None)=='23505':return False
            raise
        rows=complete_rows(r,1)
        if len(rows)!=1:raise RuntimeError('Projection insert not acknowledged')
        matching_row(checked_row(rows[0],row['user_id'],row['id']),row)
        return True
    def cas(self,uid,item,expected,payload):
        values={'version':expected+1,'payload':copy.deepcopy(payload)}
        r=self.supa.table('beni_projection').update(values,count='exact',returning='representation').eq('id',item).eq('user_id',uid).eq('version',expected).execute()
        rows=complete_rows(r,1)
        if not rows:return False
        matching_row(checked_row(rows[0],uid,item),values)
        return True
    def mark_read(self,uid,item,version):
        before=self.get(uid,item)
        if not before or before['version']!=version:raise Conflict('Displayed version changed')
        r=self.supa.table('beni_projection').update({'read_version':version},count='exact',returning='representation').eq('id',item).eq('user_id',uid).eq('version',version).execute()
        rows=complete_rows(r,1)
        if not rows:raise Conflict('Displayed version changed')
        expected={key:before[key] for key in ('id','user_id','predmet_id','task_id','scope','record_type','version','payload')}
        expected['read_version']=version
        return matching_row(checked_row(rows[0],uid,item),expected)

def enabled():return os.getenv('VINDEX_BENI_ENABLED','')=='1'
def repository(supa):
    if not enabled():return None
    return SupabaseRepository(supa)
