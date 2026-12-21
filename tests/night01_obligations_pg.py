"""Narrow LAB SQL transport, not PostgREST. Each execute is a fresh PG session.

No source, approval, reminder or replay business logic is implemented here.
Child readback receives owned loopback connection privately on stdin, never argv.
"""
import json
import sys
from types import SimpleNamespace
from datetime import time
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from scripts.s13_finance_lab.pg_transport import identifier,public_value

TABLES={'predmeti','rocista','predmet_hronologija','predmet_dokumenti','audit_immutable'}


class Client:
    def __init__(self,db):
        assert db['host']=='127.0.0.1' and db['user']=='s13_lab_runtime' and db['dbname']=='postgres'
        self.db=db
    def table(self,name):
        assert name in TABLES
        return Query(self,name)


class Query:
    def __init__(self,client,table):
        self.client=client;self.table=table;self.columns='*';self.filters=[]
        self.sort=None;self.maximum=None;self.values=None;self.count=None
    def select(self,columns='*',count=None):self.columns=columns;self.count=count;return self
    def eq(self,key,value):self.filters.append((key,'=',value));return self
    def gte(self,key,value):self.filters.append((key,'>=',value));return self
    def lte(self,key,value):self.filters.append((key,'<=',value));return self
    def gt(self,key,value):self.filters.append((key,'>',value));return self
    def in_(self,key,value):self.filters.append((key,'IN',value));return self
    def order(self,key,desc=False):self.sort=(key,desc);return self
    def limit(self,n):assert 0<n<=501;self.maximum=n;return self
    def insert(self,value):
        assert self.table=='audit_immutable';self.values=value;return self
    def execute(self):
        args=[];table=sql.Identifier('public',self.table)
        columns=sql.SQL('*') if self.columns=='*' else sql.SQL(',').join(identifier(c) for c in self.columns.split(','))
        statement=sql.SQL('SELECT {} FROM {}').format(columns,table)
        where=[]
        for key,op,value in self.filters:
            assert op in ('=','>=','<=','>','IN')
            if op=='IN':
                where.append(sql.SQL('{}=ANY(%s)').format(identifier(key)));args.append(list(value))
            else:where.append(sql.SQL('{} '+op+' %s').format(identifier(key)));args.append(value)
        predicate=sql.SQL(' WHERE ')+sql.SQL(' AND ').join(where) if where else sql.SQL('')
        statement+=predicate
        if self.sort:statement+=sql.SQL(' ORDER BY {} {}').format(identifier(self.sort[0]),sql.SQL('DESC' if self.sort[1] else 'ASC'))
        count_args=list(args)
        if self.maximum:statement+=sql.SQL(' LIMIT %s');args.append(self.maximum)
        if self.values is not None:
            keys=list(self.values);args=[self.values[k] for k in keys]
            statement=sql.SQL('INSERT INTO {} ({}) VALUES ({}) RETURNING *').format(table,sql.SQL(',').join(identifier(k) for k in keys),sql.SQL(',').join(sql.Placeholder() for _ in keys))
        with psycopg.connect(**self.client.db,row_factory=dict_row) as conn:
            conn.execute('SET LOCAL ROLE service_role')
            count=conn.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(table)+predicate,count_args).fetchone()['n'] if self.count else None
            rows=conn.execute(statement,args).fetchall()
        rows=[{k:(v.isoformat() if isinstance(v,time) else public_value(v)) for k,v in r.items()} for r in rows]
        return SimpleNamespace(data=rows,count=count)


if __name__=='__main__':
    args=json.load(sys.stdin)
    from shared.obligations import overview
    result=overview(Client(args['db']),args['actor'])
    json.dump(result,sys.stdout)
