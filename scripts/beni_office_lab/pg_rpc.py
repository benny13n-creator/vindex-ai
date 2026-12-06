"""Test transport to the exact SQL RPC, under actual PostgreSQL LOGIN roles."""
import json
from types import SimpleNamespace
import psycopg
from psycopg import sql


class PgRpc:
    def __init__(self,config):self.config=config
    def rpc(self,name,args):
        if name not in ('beni_office_mandate','beni_office_resource','beni_office_operation','beni_office_source_control','beni_office_queue','beni_office_receive','beni_office_result','beni_office_attempt','beni_office_user_result','beni_office_mailbox','beni_office_notice','beni_office_notice_delivery','beni_office_notice_watch','beni_office_reply','beni_office_reply_read'):raise ValueError('Unknown lab RPC')
        config=self.config
        class Call:
            def execute(self):
                with psycopg.connect(**config) as c:
                    if name=='beni_office_notice_watch':
                        value=c.execute('SELECT public.beni_office_notice_watch(%s)',(args['action'],)).fetchone()[0]
                    elif name in ('beni_office_operation','beni_office_source_control','beni_office_receive','beni_office_user_result','beni_office_reply_read'):
                        value=c.execute(sql.SQL('SELECT public.{}(%s::jsonb)').format(sql.Identifier(name)),(json.dumps(args['a']),)).fetchone()[0]
                    else:value=c.execute(sql.SQL('SELECT public.{}(%s,%s::jsonb)').format(sql.Identifier(name)),(args['action'],json.dumps(args['a']))).fetchone()[0]
                    return SimpleNamespace(data=value)
        return Call()
