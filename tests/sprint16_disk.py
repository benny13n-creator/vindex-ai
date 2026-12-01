"""TEST ONLY storage adapter. No readiness, permissions, grouping or task logic."""
import sqlite3,json
from shared.beni_repository import Conflict

def create_schema(path):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE projection (id TEXT PRIMARY KEY,user_id TEXT NOT NULL,predmet_id TEXT NOT NULL,task_id TEXT NOT NULL,record_type TEXT NOT NULL,scope TEXT NOT NULL,version INTEGER NOT NULL,payload TEXT NOT NULL,read_version INTEGER NOT NULL DEFAULT 0)')

class SQLiteRepository:
    def __init__(self,path):self.path=str(path)
    def _rows(self,query,args):
        with sqlite3.connect(self.path,timeout=10) as db:
            db.row_factory=sqlite3.Row
            return [{**dict(r),'payload':json.loads(r['payload'])} for r in db.execute(query,args).fetchall()]
    def get(self,uid,item):
        rows=self._rows('SELECT * FROM projection WHERE user_id=? AND id=?',(uid,item));return rows[0] if rows else None
    def list(self,uid):return self._rows("SELECT * FROM projection WHERE user_id=? AND record_type='item'",(uid,))
    def insert(self,row):
        try:
            with sqlite3.connect(self.path,timeout=10) as db:
                db.execute('INSERT INTO projection(id,user_id,predmet_id,task_id,record_type,scope,version,payload,read_version) VALUES(?,?,?,?,?,?,?,?,?)',tuple(json.dumps(row[k],ensure_ascii=False) if k=='payload' else row.get(k,0) for k in ('id','user_id','predmet_id','task_id','record_type','scope','version','payload','read_version')))
            return True
        except sqlite3.IntegrityError:return False
    def cas(self,uid,item,expected,payload):
        with sqlite3.connect(self.path,timeout=10) as db:
            c=db.execute('UPDATE projection SET version=?,payload=? WHERE user_id=? AND id=? AND version=?',(expected+1,json.dumps(payload,ensure_ascii=False),uid,item,expected));return c.rowcount==1
    def mark_read(self,uid,item,version):
        with sqlite3.connect(self.path,timeout=10) as db:
            c=db.execute('UPDATE projection SET read_version=? WHERE user_id=? AND id=? AND version=?',(version,uid,item,version))
            if c.rowcount!=1:raise Conflict('Displayed version changed')
        return self.get(uid,item)
