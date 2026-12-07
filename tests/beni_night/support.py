"""Reuse the existing synthetic Storage contract for receipt_v1 API proofs."""
def receipt_storage(monkeypatch):
    from tests.ns005_harness import _Kofa
    original=_Kofa.upload;metadata={};calls={'info':0,'upload':0}
    def upload(self,path,file,file_options=None):
        calls['upload']+=1
        result=original(self,path,file,file_options)
        metadata[(self._ime,path)]=dict((file_options or {}).get('metadata') or {})
        return result
    def info(self,path):
        calls['info']+=1
        if (self._ime,path) not in self._s:
            exc=RuntimeError('synthetic not found');exc.status=404;raise exc
        return {'metadata':metadata.get((self._ime,path),{})}
    monkeypatch.setattr(_Kofa,'upload',upload)
    monkeypatch.setattr(_Kofa,'info',info,raising=False)
    return calls
