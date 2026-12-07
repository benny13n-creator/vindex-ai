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


def reaper_filters(monkeypatch):
    """Existing memory adapter lacks PostgREST NOT LIKE; preserve the real reaper."""
    import re
    from tests.ns006_fake import _Negacija,Upit6
    original=Upit6._poklapa
    def matches(row,op,key,value):
        if op=='night_not_like':
            actual=row.get(key)
            if actual is None:return False  # SQL NULL NOT LIKE is not true
            pattern=re.escape(str(value)).replace('%','.*').replace('_','.')
            return re.fullmatch(pattern,str(actual),flags=re.S) is None
        return original(row,op,key,value)
    monkeypatch.setattr(_Negacija,'like',lambda self,key,value:self._u._f('night_not_like',key,value),raising=False)
    monkeypatch.setattr(Upit6,'_poklapa',staticmethod(matches))
