"""Offline import gate before any PostgreSQL files, schema or fixture write."""
import argparse
from scripts.output10_lab.network import install

parser=argparse.ArgumentParser();parser.add_argument('--output',required=True)
args=parser.parse_args();counts=install(set(),args.output)
from scripts.output10_lab.tls import prepare
prepare()
import api  # noqa: E402,F401; actual startup validation, with generated LAB keys only
import psycopg  # noqa: E402,F401
import uvicorn  # noqa: E402,F401
assert counts['unexpected_outbound_attempts']==0,'OUTPUT10_IMPORT_EGRESS_REFUSED'
print('OUTPUT10_API_OFFLINE_IMPORT_OK')
