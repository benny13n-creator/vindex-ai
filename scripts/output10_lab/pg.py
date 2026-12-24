"""Native SQL transport double. Real PG, explicitly NOT PostgREST."""
import json
from types import SimpleNamespace
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.pg_transport import Client as BaseClient, Query, identifier, public_value

class NullableMatter(Query):
    def is_(self,key,value):
        if key!='brisanje_zapoceto' or value!='null':raise ValueError('OUTPUT10_NULL_FILTER_REFUSED')
        self.current_only=True;return self
    def execute(self):
        if not getattr(self,'current_only',False):return super().execute()
        if self.action!='select' or any(len(x)!=3 or x[0] not in ('id','user_id') or x[1]!='=' for x in self.filters):
            raise ValueError('OUTPUT10_MATTER_QUERY_REFUSED')
        statement=sql.SQL('SELECT * FROM public.predmeti WHERE brisanje_zapoceto IS NULL AND ')+sql.SQL(' AND ').join(
            sql.SQL('{}=%s').format(identifier(x[0])) for x in self.filters)
        with psycopg.connect(**self.client.db,row_factory=dict_row) as conn:
            conn.execute(sql.SQL('SET LOCAL ROLE {}').format(identifier(self.client.role)))
            rows=conn.execute(statement,[x[2] for x in self.filters]).fetchall()
        if len(rows)>1:raise ValueError('OUTPUT10_AMBIGUOUS_MATTER')
        return SimpleNamespace(data=public_value(rows[0] if rows else None))

class Client(BaseClient):
    def __init__(self,*args,after_commit=None,before_call=None,before_commit=None,**kw):
        super().__init__(*args,**kw);self.after_commit=after_commit;self.before_call=before_call;self.before_commit=before_commit
    def table(self,name):
        if name in ('recurring_templates','klijenti'):return Query(self,name)
        if name=='predmeti':return NullableMatter(self,name)
        if name=='audit_immutable':return AuditQuery(self,name)
        return super().table(name)
    def rpc(self,name,params):
        contracts={'matter_invoice_atomic':{'p_actor','p_body','p_approve'},
          'billing_invoice_atomic':{'p_actor','p_key','p_body','p_readonly'},
          'billing_invoice_convert':{'p_actor','p_invoice'},
          'billing_recurring_atomic':{'p_actor','p_key','p_body','p_readonly'}}
        if name not in contracts or set(params)!=contracts[name]:
            raise ValueError('OUTPUT10_RPC_REFUSED')
        client=self
        class Call:
            def execute(self):
                if client.before_call:client.before_call(params)
                with psycopg.connect(**client.db) as conn:
                    conn.execute(sql.SQL('SET LOCAL ROLE {}').format(identifier(client.role)))
                    conn.execute("SELECT set_config('request.jwt.claims',%s,true)",
                                 (json.dumps({'role':client.role,'sub':client.sub}),))
                    if name=='matter_invoice_atomic':
                        value=conn.execute('SELECT public.matter_invoice_atomic(%s,%s,%s)',
                          (params['p_actor'],Jsonb(params['p_body']),params['p_approve'])).fetchone()[0]
                    elif name in ('billing_invoice_atomic','billing_recurring_atomic'):
                        try:
                            value=conn.execute(sql.SQL('SELECT public.{}(%s,%s,%s,%s)').format(identifier(name)),
                              (params['p_actor'],params['p_key'],Jsonb(params['p_body']),params['p_readonly'])).fetchone()[0]
                        except psycopg.Error as exc:
                            # Owned synthetic LAB only; never print parameters or credentials.
                            print(json.dumps({'lab_rpc':name,'sqlstate':exc.sqlstate,
                              'error_class':type(exc).__name__,'message':exc.diag.message_primary}),flush=True)
                            raise
                    else:value=conn.execute('SELECT public.billing_invoice_convert(%s,%s)',(params['p_actor'],params['p_invoice'])).fetchone()[0]
                    if client.before_commit:client.before_commit(value)
                # The context above has committed. The parent independently reads PG.
                writing=params.get('p_approve') is True or params.get('p_readonly') is False or name=='billing_invoice_convert'
                if client.after_commit and writing:client.after_commit(value)
                return SimpleNamespace(data=value)
        return Call()

class AuditQuery(Query):
    def select(self,columns='*',count=None):
        if count not in (None,'exact'):raise ValueError('OUTPUT10_AUDIT_COUNT_REFUSED')
        self.exact_count=count=='exact';return super().select(columns)
    def execute(self):
        # Preserve JSON string metadata as PostgREST does (not a SQL text cast).
        if self.action=='insert' and isinstance(self.values.get('metadata'),str):
            self.values={**self.values,'metadata':Jsonb(self.values['metadata'])}
        result=super().execute()
        if getattr(self,'exact_count',False):
            if self.filters:raise ValueError('OUTPUT10_AUDIT_COUNT_ONLY_GENESIS')
            with psycopg.connect(**self.client.db) as conn:
                conn.execute(sql.SQL('SET LOCAL ROLE {}').format(identifier(self.client.role)))
                result.count=conn.execute('SELECT count(*) FROM public.audit_immutable').fetchone()[0]
        return result
