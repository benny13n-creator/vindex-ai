"""Small synthetic CMap bounds, no huge allocation or external PDF fixture."""
from io import BytesIO
from pathlib import Path
import hashlib
import pytest
from pypdf import PdfReader,PdfWriter
from pypdf import _cmap
from pypdf.errors import LimitReachedError

class BeforeRejection(bytes):
    def split(self,*args,**kwargs):
        raise AssertionError('CMAP_TOKENIZED_BEFORE_MAPPING_LIMIT_REJECTION')

def test_bfchar_rejects_mapping_count_before_splitting(monkeypatch):
    monkeypatch.setattr(_cmap,'MAPPING_DICTIONARY_SIZE_LIMIT',1)
    with pytest.raises(LimitReachedError):
        _cmap.parse_bfchar(BeforeRejection(b'01 0041 02 0042'),{},[])

def test_bfrange_rejects_existing_count_before_splitting(monkeypatch):
    monkeypatch.setattr(_cmap,'MAPPING_DICTIONARY_SIZE_LIMIT',1)
    with pytest.raises(LimitReachedError):
        _cmap.parse_bfrange(BeforeRejection(b'01 01 0041'),{},[1,2],None)

def test_bfrange_valid_mapping_uses_bounded_tokenization(monkeypatch):
    calls=[]
    class Bounded(bytes):
        def split(self,sep=None,maxsplit=-1):
            calls.append(maxsplit)
            assert 0<=maxsplit<=5,'CMAP_UNBOUNDED_RANGE_TOKENIZATION'
            return super().split(sep,maxsplit)
    monkeypatch.setattr(_cmap,'MAPPING_DICTIONARY_SIZE_LIMIT',1)
    result={};entries=[]
    assert _cmap.parse_bfrange(Bounded(b'01 01 0041'),result,entries,None) is None
    assert calls==[5] and result=={-1:1,'\x01':'A'} and entries==[1]

def test_bfchar_valid_mapping_is_preserved(monkeypatch):
    monkeypatch.setattr(_cmap,'MAPPING_DICTIONARY_SIZE_LIMIT',3)
    result={};entries=[]
    _cmap.parse_bfchar(b'01 0041 02 0042',result,entries)
    assert result=={-1:1,'\x01':'A','\x02':'B'} and entries==[1,2]

@pytest.mark.parametrize('name',['original-1.pdf','original-2.pdf'])
def test_known_synthetic_original_read_write_preserves_text_and_source(name):
    path=Path(__file__).parent/'fixtures/output10'/name;before=path.read_bytes()
    reader=PdfReader(BytesIO(before));expected=[p.extract_text() for p in reader.pages]
    assert len(expected)==1 and 'SYNTHETIC' in expected[0]
    writer=PdfWriter()
    for page in reader.pages:writer.add_page(page)
    target=BytesIO();writer.write(target)
    assert [p.extract_text() for p in PdfReader(BytesIO(target.getvalue())).pages]==expected
    assert hashlib.sha256(path.read_bytes()).digest()==hashlib.sha256(before).digest()
