"""Existing DB/auth/provider boundaries; no rule confirmation or matching double."""
import json, uuid
def office(db):
    row={'id':str(uuid.uuid4()),'admin_uid':'uid-A','naziv':'S15 SYNTHETIC office','settings':{'unrelated':'preserve'}}
    db.tabele.setdefault('kancelarije',[]).append(row)
    return row
def jsonb_equality(monkeypatch):
    from tests.ns005_harness import _Upit
    original=_Upit._poklapa
    def compare(row,op,key,value):
        if key=='settings' and op=='eq' and isinstance(value,str):
            return row.get(key)==json.loads(value)
        return original(row,op,key,value)
    monkeypatch.setattr(_Upit,'_poklapa',staticmethod(compare))
