import pytest
from scripts.beni_office_lab.isolation_observer import content_observation,denied_observation,row_changes


def test_403_with_actual_foreign_original_is_not_a_clean_denial():
    marker=b'SYNTHETIC FOREIGN ORIGINAL'
    with pytest.raises(AssertionError,match='FOREIGN_CONTENT_IN_DENIAL'):
        denied_observation(403,b'Forbidden '+marker,[marker])


def test_error_body_bytes_are_not_document_bytes():
    value=denied_observation(403,b'{"error":"denied"}',[b'SYNTHETIC FOREIGN ORIGINAL'])
    assert value=={'response_bytes':18,'foreign_marker_hits':0,'foreign_content_bytes':0}


def test_successful_own_original_has_measured_bytes_and_marker():
    assert content_observation(b'own original',[b'own original'])=={'response_bytes':12,'foreign_marker_hits':1,'foreign_content_bytes':12}


def test_partial_overlap_is_not_double_counted():
    assert content_observation(b'abcdef',[b'abcd',b'cdef'])['foreign_content_bytes']==6


def test_observed_insert_delete_and_mutation_are_counted():
    assert row_changes([(1,'a'),(2,'b')],[(1,'x'),(3,'c')])==3
    assert row_changes([(1,'a')],[(1,'a')])==0


def test_forwarding_witness_counts_foreign_marker_in_real_http_403():
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    import httpx
    from scripts.beni_office_lab.content_proxy import witness
    marker=b'SYNTHETIC FOREIGN ORIGINAL'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            body=b'Forbidden '+marker
            self.send_response(403);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with witness('http://127.0.0.1:'+str(server.server_port),foreign_markers=[marker]) as (origin,snapshot,_):
            r=httpx.get(origin+'/storage/v1/object/intake-dokumenti/synthetic',timeout=5)
            value=snapshot()
            assert r.status_code==403 and value['object_reads']==0
            assert value['response_bytes']==len(r.content)
            assert value['foreign_content_bytes']==len(marker) and value['foreign_marker_hits']==1
            with pytest.raises(AssertionError,match='FOREIGN_CONTENT_IN_DENIAL'):
                denied_observation(r.status_code,r.content,[marker])
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
