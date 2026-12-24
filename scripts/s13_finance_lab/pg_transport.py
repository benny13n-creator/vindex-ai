"""Test transport only: the small table-query protocol used by N5/N6.

No business calculation, table simulation, schema writer, approval or replay
logic. Every execute is a real PG transaction. Canonical routers/middleware
decide all effects; PG constraints/RLS decide database access. Not PostgREST
compatibility qualification. Unsupported operations fail explicitly.
"""
from datetime import date,datetime
from decimal import Decimal
import json
import re
from types import SimpleNamespace
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


TABLES={'predmeti','billing_entries','fakture','timer_sessions','v2_mutation_idempotency',
        'zadaci','kancelarije','kancelarija_clanovi','staging_memory','tarifne_stavke_custom'}

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-z_][a-z_0-9]*',value):
        raise ValueError('S13_UNSUPPORTED_SQL_IDENTIFIER')
    return sql.Identifier(value)

def public_value(value):
    if isinstance(value,UUID):return str(value)
    if isinstance(value,(date,datetime)):return value.isoformat()
    if isinstance(value,Decimal):return float(value)  # same JSON numeric boundary as REST; PG remains NUMERIC
    if isinstance(value,dict):return {k:public_value(v) for k,v in value.items()}
    if isinstance(value,list):return [public_value(v) for v in value]
    return value

class Client:
    def __init__(self,db,role='service_role',sub=None):
        if role not in ('service_role','authenticated','anon'):raise ValueError('S13_ROLE_REFUSED')
        if db.get('host')!='127.0.0.1' or db.get('user')!='s13_lab_runtime' or db.get('dbname')!='postgres':
            raise ValueError('S13_DATABASE_TARGET_REFUSED')
        self.db=db;self.role=role;self.sub=sub
    def table(self,name):
        if name not in TABLES:raise ValueError('S13_TABLE_OUTSIDE_SCOPE')
        return Query(self,name)

class Query:
    def __init__(self,client,table):
        self.client=client;self.table=table;self.action='select';self.columns='*'
        self.values=None;self.filters=[];self.sort=None;self.maximum=None;self.single=False
    def select(self,columns='*'):
        self.columns=columns;return self
    def insert(self,value):self.action='insert';self.values=value;return self
    def update(self,value):self.action='update';self.values=value;return self
    def eq(self,key,value):self.filters.append((key,'=',value));return self
    def gte(self,key,value):self.filters.append((key,'>=',value));return self
    def lte(self,key,value):self.filters.append((key,'<=',value));return self
    def lt(self,key,value):self.filters.append((key,'<',value));return self
    def like(self,key,value):
        if not isinstance(value,str) or len(value)>512:raise ValueError('S13_LIKE_SHAPE_REFUSED')
        self.filters.append((key,'LIKE',value));return self
    def in_(self,key,values):
        if not isinstance(values,list) or not 1<=len(values)<=1000:raise ValueError('S13_IN_SHAPE_REFUSED')
        self.filters.append(('OR',[(key,'=',value) for value in values]));return self
    def or_(self,value):
        branches=[]
        for part in value.split(','):
            key,op,val=part.split('.',2)
            if op!='eq':raise ValueError('S13_UNSUPPORTED_OR_OPERATOR')
            branches.append((key,'=',val))
        self.filters.append(('OR',branches));return self
    def order(self,key,desc=False):self.sort=(key,desc);return self
    def limit(self,count):
        if not isinstance(count,int) or not 0<count<=1000:raise ValueError('S13_QUERY_LIMIT_REFUSED')
        self.maximum=count;return self
    def maybe_single(self):self.single=True;return self
    def execute(self):
        params=[]
        def pred(item):
            key,op,value=item;params.append(value)
            if op not in ('=','>=','<=','<','LIKE'):raise ValueError('S13_OPERATOR_REFUSED')
            return sql.SQL('{} '+op+' %s').format(identifier(key))
        where=[]
        table=sql.Identifier('public',self.table)
        if self.action=='select':
            columns=sql.SQL('*') if self.columns=='*' else sql.SQL(',').join(identifier(x.strip()) for x in self.columns.split(','))
            statement=sql.SQL('SELECT {} FROM {}').format(columns,table)
        elif self.action in ('insert','update'):
            if not isinstance(self.values,dict) or not self.values:raise ValueError('S13_MUTATION_SHAPE_REFUSED')
            keys=list(self.values)
            params.extend(Jsonb(self.values[k]) if isinstance(self.values[k],(dict,list)) else self.values[k] for k in keys)
            if self.action=='insert':
                statement=sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(table,
                    sql.SQL(',').join(identifier(k) for k in keys),sql.SQL(',').join(sql.Placeholder() for _ in keys))
            else:
                if not self.filters:raise ValueError('S13_UNFILTERED_UPDATE_REFUSED')
                statement=sql.SQL('UPDATE {} SET {}').format(table,sql.SQL(',').join(
                    sql.SQL('{}=%s').format(identifier(k)) for k in keys))
        else:raise ValueError('S13_OPERATION_REFUSED')
        for item in self.filters:
            if item[0]=='OR':where.append(sql.SQL('({})').format(sql.SQL(' OR ').join(pred(p) for p in item[1])))
            else:where.append(pred(item))
        if where:statement+=sql.SQL(' WHERE ')+sql.SQL(' AND ').join(where)
        if self.action=='select':
            if self.sort:statement+=sql.SQL(' ORDER BY {} {}').format(identifier(self.sort[0]),sql.SQL('DESC' if self.sort[1] else 'ASC'))
            if self.maximum:statement+=sql.SQL(' LIMIT %s');params.append(self.maximum)
        else:statement+=sql.SQL(' RETURNING *')
        with psycopg.connect(**self.client.db,row_factory=dict_row) as conn:
            conn.execute(sql.SQL('SET LOCAL ROLE {}').format(identifier(self.client.role)))
            conn.execute("SELECT set_config('request.jwt.claims',%s,true)",
                (json.dumps({'role':self.client.role,'sub':self.client.sub}),))
            rows=conn.execute(statement,params).fetchall()
        if self.single:
            if len(rows)>1:raise ValueError('S13_SINGLE_RESPONSE_AMBIGUOUS')
            data=rows[0] if rows else None
        else:data=rows
        return SimpleNamespace(data=public_value(data))
